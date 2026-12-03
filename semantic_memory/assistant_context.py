"""Provider-free assistant packets over existing project-scoped retrieval.

Current text is explicit caller input, never a capture permission or enrollment.
No source ingestion, answer generation, Activity grouping or cloud disclosure.
"""
import dataclasses
import json
import re
from dataclasses import dataclass

from .api_contracts import Query
from .grants import current_grant, revision
from .search import search_project, resolve_source
from .assistant_ranking import METHOD, rank_evidence

MAX_PACKET_BYTES = 16384
MAX_CURRENT_BYTES = 8192
GENERIC = frozenset('help me with this that please what why how can you explain tell about the a an is are we our'.split())


@dataclass(frozen=True)
class AssistantEvidence:
    project_id: str
    chunk_id: str
    citation_id: str
    text: str
    locator: str
    at: str
    origin_type: str
    truncated: bool
    title: str
    url: str | None
    memory_chain: object = None


@dataclass(frozen=True)
class AssistantContext:
    question: str
    current_text: str | None
    policy_revision: int
    project_ids: tuple[str, ...]
    evidence: tuple[AssistantEvidence, ...]
    modes: tuple[tuple[str, str], ...]
    status: str
    candidate_count: int = 0
    bridge_revision: str | None = None


def _text(value, limit):
    if not isinstance(value, str) or '\x00' in value:
        raise ValueError('Invalid assistant context')
    try:
        if len(value.encode('utf-8')) > limit:raise ValueError('Invalid assistant context')
    except UnicodeError:
        raise ValueError('Invalid assistant context') from None
    return value


def _projects(store, ctx):
    """Discover scope from the server-owned grant; never grant access here."""
    if ctx is None:return ()
    row=store.connection.execute('SELECT project_ids FROM memory_grants WHERE id=? AND revoked=0',(ctx.grant_id,)).fetchone()
    if row is None or ctx.policy_revision != revision(store.connection):raise ValueError('unavailable')
    pids=tuple(sorted(json.loads(row['project_ids'])))
    for pid in pids:current_grant(store,ctx,pid)
    return pids


def _query(question, current_text):
    # Bounded deterministic lexical seed; retrieval ranks evidence, not truth.
    tokens=[]
    for word in re.findall(r'\w+', question+' '+(current_text or ''),flags=re.UNICODE):
        if word.casefold() in GENERIC or word.casefold() in {t.casefold() for t in tokens}:continue
        if len(word.encode()) > 128:continue
        if len((' '.join(tokens+[word])).encode('utf-8')) > 2048:break
        tokens.append(word)
        if len(tokens)==32:break
    return ' '.join(tokens)


def retrieve(store, backend, ctx, question, *, current_text=None, preferred_project_id=None, limit=6):
    """Return an immutable internal result; serialize() rechecks it at output.

    ctx=None explicitly means no memory access, useful before any enrollment.
    Native callers supply a server-created RequestContext. No project picker is
    needed; a preferred ID can prioritize an already authorized scope only.
    """
    question=_text(question,2048)
    if current_text is not None:current_text=_text(current_text,MAX_CURRENT_BYTES)
    if type(limit) is not int or not 1 <= limit <= 10:raise ValueError('Invalid assistant limit')
    query=_query(question,current_text)
    with store.lock:
        pids=_projects(store,ctx)
        policy=revision(store.connection)
        if preferred_project_id is not None and preferred_project_id not in pids:raise ValueError('unavailable')
    candidates=[];modes=[]
    if query:
        for pid in pids:
            result=search_project(store,backend,ctx,Query(pid,query,limit=10))
            modes.append((pid,result.mode))
            # Candidate depth is independent of the final packet size. Scores
            # from different projects are not comparable relevance probabilities.
            for rank,hit in enumerate(result.primary):
                candidates.append((rank,pid,hit))
            # Retained titles include the authorized Project's display name.
            # A project question need not repeat a word in the source body.
            from .search import JOINS,scope_filter,hit
            wanted=frozenset(re.findall(r'\w+',query.casefold()))
            patterns=['%'+word.replace('_','\\_')+'%' for word in sorted(wanted)]
            with store.lock:
                where,args=scope_filter(store,ctx,Query(pid,query))
                title_match=' OR '.join("sd.title LIKE ? ESCAPE '\\'" for _ in patterns)
                rows=store.connection.execute('SELECT c.*,s.artifact_id,a.locator,s.at,s.origin_type,o.truncated,sd.title AS source_title FROM memory_chunks c '+JOINS+
                    ' JOIN source_details sd ON sd.source_id=s.id WHERE '+where+' AND ('+title_match+') ORDER BY s.at DESC,c.id LIMIT 50',[*args,*patterns]).fetchall()
                for rank,row in enumerate(rows):
                    if wanted.intersection(re.findall(r'\w+',row['source_title'].casefold())):
                        candidates.append((rank,pid,hit(row)))
    evidence=[];seen=set();resolved=[]
    with store.lock:
        if _projects(store,ctx)!=pids or revision(store.connection)!=policy:raise ValueError('unavailable')
        bridge=getattr(store,'assistant_memory_bridge',None)
        bridge_revision=None;chains={}
        if bridge is not None:
            bridge_revision,extra=bridge.candidates(store,ctx,pids,query)
            for rank,(hit,chain) in enumerate(extra):
                chains[(chain.project_id,hit.citation_id)]=chain
                candidates.append((rank,chain.project_id,hit))
        for rank,pid,hit in candidates:
            detail=resolve_source(store,ctx,pid,hit.citation_id)
            if detail is None:continue
            resolved.append((rank,AssistantEvidence(pid,hit.chunk_id,hit.citation_id,hit.text,detail.locator,
                detail.at,detail.origin_type,hit.truncated,detail.title,detail.url,
                chains.get((pid,hit.citation_id)))))
        for _,item in rank_evidence(query,resolved,preferred_project_id):
            if (item.project_id,item.citation_id) in seen:continue
            evidence.append(item)
            seen.add((item.project_id,item.citation_id))
            if len(evidence)==limit:break
        status='needs_context' if not query else 'ready' if evidence else 'no_history'
        return AssistantContext(question,current_text,policy,pids,tuple(evidence),tuple(modes),status,len(resolved),bridge_revision)


def serialize(store, ctx, result):
    """Final local output fence. Reject stale packets, then drop whole hits to fit."""
    if not isinstance(result,AssistantContext):raise ValueError('Invalid assistant result')
    journal=getattr(store,'journal_sources',None)
    if journal:journal.sync()
    with store.lock:
        if revision(store.connection)!=result.policy_revision or _projects(store,ctx)!=result.project_ids:
            raise ValueError('unavailable')
        bridge=getattr(store,'assistant_memory_bridge',None)
        if result.bridge_revision is not None:
            if bridge is None or bridge.revision()!=result.bridge_revision:raise ValueError('unavailable')
        for item in result.evidence:
            detail=resolve_source(store,ctx,item.project_id,item.citation_id)
            if detail is None or item.text not in detail.text:raise ValueError('unavailable')
        doc={'schema_version':1,'status':result.status,'question':result.question,
             'current_context':None if result.current_text is None else
                 {'text':result.current_text,'origin':'explicit_input','retained':False},
             'policy_revision':result.policy_revision,
             'evidence':[dataclasses.asdict(e) for e in result.evidence],
             'coverage':{'authorized_projects':len(result.project_ids),'searched_projects':len(result.modes),
                         'modes':dict(result.modes),'packet_truncated':False,
                         'matching_is_not_an_answer':True,'ranking':METHOD,
                         'memory_bridge_revision':result.bridge_revision,
                         'candidates_considered':result.candidate_count}}
        def encode():return json.dumps(doc,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        raw=encode()
        while len(raw)>MAX_PACKET_BYTES and doc['evidence']:
            doc['evidence'].pop();doc['coverage']['packet_truncated']=True
            raw=encode()
        if not doc['evidence'] and result.evidence:
            doc['status']='context_limit';raw=encode()
        if len(raw)>MAX_PACKET_BYTES:raise ValueError('Assistant packet exceeds limit')
        return raw
