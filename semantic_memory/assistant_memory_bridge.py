"""Read-only Moment→Activity projection over already-authorized retained sources.

No registry, source ingestion, model call, project inference or new grant. The
producer can replace this module when it supplies durable source/Activity IDs.
"""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

from .api_contracts import Query
from .search import JOINS, hit, resolve_source, scope_filter

MAX_BYTES=4*1024*1024
MAX_RECORDS=1000
MAX_CANDIDATES=2000


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
        separators=(',',':'),allow_nan=False).encode()).hexdigest()


def words(value):return frozenset(re.findall(r'\w+',value.casefold()))


@dataclass(frozen=True)
class MemoryChain:
    moment_id:str
    moment_revision:str
    moment_file:str
    moment_text:str
    activity_id:str
    snapshot_revision:str
    members:tuple[tuple[str,str],...]
    purpose:str|None
    purpose_inferred:bool
    project_id:str
    project_name:str
    identity_scope:str='interim snapshot; not a durable Activity ID'


class MomentBridge:
    def __init__(self,directory,export_path,clock=time.time):
        self.directory=Path(directory);self.export_path=Path(export_path);self.clock=clock

    @staticmethod
    def _read(path):
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            info=os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
                or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1 or info.st_size>MAX_BYTES):
                raise ValueError('Unavailable memory projection')
            with os.fdopen(fd,'rb',closefd=False) as stream:data=stream.read(MAX_BYTES+1)
            if len(data)>MAX_BYTES:raise ValueError('Unavailable memory projection')
            return data
        finally:os.close(fd)

    def _snapshot(self):
        fingerprints=[];records=[];files={};export=None;valid=True;total=0
        try:
            if self.directory.is_symlink():raise ValueError('Unavailable memory projection')
            paths=sorted(self.directory.glob('*.jsonl'))
            if len(paths)>64:raise ValueError('Unavailable memory projection')
            for path in paths:
                raw=self._read(path);total+=len(raw)
                fingerprints.append((str(path),hashlib.sha256(raw).hexdigest()))
                if total>MAX_BYTES:raise ValueError('Unavailable memory projection')
                for line in raw.splitlines():
                    if not line.strip():continue
                    rec=json.loads(line)
                    if not isinstance(rec,dict):raise ValueError('Unavailable memory projection')
                    mid=rec.get('id')
                    if not isinstance(mid,str):raise ValueError('Unavailable memory projection')
                    if mid in files and any(r['id']==mid and r!=rec for r in records):
                        raise ValueError('Conflicting Moment')
                    if mid not in files:records.append(rec);files[mid]=str(path)
                    if len(records)>MAX_RECORDS:raise ValueError('Unavailable memory projection')
        except (OSError,ValueError,TypeError):valid=False;records=[];files={}
        try:
            raw=self._read(self.export_path)
            fingerprints.append(('export',hashlib.sha256(raw).hexdigest()))
            export=json.loads(raw)
            if not isinstance(export,dict):export=None
        except FileNotFoundError:fingerprints.append(('export','absent'))
        except (OSError,ValueError,TypeError):fingerprints.append(('export','invalid'))
        # Invalid directory/records do not turn into recent-source fallback.
        expired=tuple(sorted(r['id'] for r in records
            if isinstance(r.get('t_end'),(int,float)) and r['t_end']<self.clock()-48*3600))
        return digest((valid,fingerprints,expired)),records,files,export

    def revision(self):return self._snapshot()[0]

    def candidates(self,store,ctx,pids,query):
        """Return (EvidenceHit, MemoryChain) pairs, all authorized before ranking."""
        snapshot,records,files,export=self._snapshot()
        if not records or not pids:return snapshot,()
        import activity_input
        import activity_contract
        import activity_inference
        try:
            prepared=activity_input.prepare(records)
        except (activity_input.ActivityInputError,ValueError,TypeError):return snapshot,()
        rows=[];names={}
        for pid in pids:
            where,args=scope_filter(store,ctx,Query(pid,''))
            rows.extend((pid,r) for r in store.connection.execute(
                '''SELECT c.*,s.artifact_id,a.locator,s.at,s.origin_type,s.app_id,o.truncated
                   FROM memory_chunks c '''+JOINS+' WHERE '+where+
                ' ORDER BY s.at DESC,c.id LIMIT ?',[*args,MAX_CANDIDATES]).fetchall())
            binding=store.connection.execute('SELECT ui_project_id FROM project_bindings WHERE project_id=?',(pid,)).fetchone()
            names[pid]=binding[0] if binding else pid
        linked={}
        for rec in prepared.records:
            if rec['t_end']<self.clock()-48*3600:continue
            locator=rec.get('target')
            if not isinstance(locator,str) or not Path(locator).is_absolute():locator=rec.get('ref')
            lines=(rec.get('digest') or {}).get('lines') or []
            if (not isinstance(locator,str) or not Path(locator).is_absolute() or not lines
                or any(not isinstance(line,str) or not line.strip() for line in lines)):continue
            for pid,row in rows:
                if row['locator']!=locator or row['app_id']!=rec.get('bundle_id'):continue
                try:captured=datetime.fromisoformat(row['at']).timestamp()
                except (TypeError,ValueError,OverflowError):continue
                if not rec['t_start']<=captured<=rec['t_end']:continue
                if not all(line in row['text'] for line in lines):continue
                # The same exact resolver used by ordinary retrieval, not a grant shortcut.
                if resolve_source(store,ctx,pid,row['occurrence_id']) is None:continue
                linked[rec['id']]=(pid,hit(row));break
        memberships={}
        record_revisions={r['id']:digest(r) for r in prepared.records}
        if export is not None:
            try:
                em=export['moments'];models=export['models']
                selected=[value for key,value in models.items() if key.endswith(' (purpose)')]
                if len(selected)!=1 or not isinstance(em,list) or len(em)>MAX_RECORDS:raise ValueError
                ids=[m['id'] for m in em]
                if len(ids)!=len(set(ids)):raise ValueError
                exported_revisions={m['id']:m.get('record_digest') for m in em}
                model=selected[0];goals={g['moment_id']:g['goal'] for g in model['goals']}
                groups=model['groups'];used=set()
                if not isinstance(groups,list) or len(groups)>MAX_RECORDS:raise ValueError
                for indexes in groups:
                    if (not isinstance(indexes,list) or not indexes or len(indexes)>100
                        or any(type(i) is not int or not 0<=i<len(ids) for i in indexes)
                        or len(set(indexes))!=len(indexes) or used.intersection(indexes)):raise ValueError
                    used.update(indexes)
                    members=tuple(sorted(ids[i] for i in indexes))
                    if any(mid not in linked or exported_revisions.get(mid)!=record_revisions[mid] for mid in members):continue
                    aid='projection-'+digest(members)[:24]
                    for mid in members:
                        purpose=goals.get(mid)
                        if (not isinstance(purpose,str) or len(purpose.encode())>1024 or '\x00' in purpose
                            or purpose.casefold().strip() in {'','unclear','unclear purpose','unknown'}):purpose=None
                        memberships[mid]=(aid,members,purpose)
            except (KeyError,ValueError,TypeError,AttributeError,UnicodeError):memberships={}
        # Existing replay supplies grouping when no accepted experiment group exists.
        # Infer only fully authorized visits, so other projects cannot affect output.
        permitted=[r for r in prepared.records if r['id'] in linked]
        visits={r['visit_id'] for r in prepared.records if r['id'] not in linked}
        permitted=[r for r in permitted if r['visit_id'] not in visits]
        if permitted:
            try:
                replay=activity_contract.replay(activity_inference.infer,permitted,activity_contract.ReplayParams())
                by_visit={}
                for rec in permitted:by_visit.setdefault(rec['visit_id'],[]).append(rec['id'])
                for activity in replay['activities']:
                    members=tuple(sorted(mid for vid in activity['members'] for mid in by_visit[vid]))
                    for mid in members:memberships.setdefault(mid,(activity['id'],members,None))
            except (activity_input.ActivityInputError,ValueError,TypeError,KeyError):pass
        by_id={r['id']:r for r in prepared.records};out=[];wanted=words(query)
        for mid,(aid,members,purpose) in memberships.items():
            pid,source=linked[mid];rec=by_id[mid]
            text='\n'.join(rec['digest']['lines'])
            if not wanted.intersection(words(source.text+' '+text+' '+(purpose or '')+' '+names[pid])):continue
            chain=MemoryChain(mid,digest(rec),files[mid],text,aid,snapshot,
                tuple((m,digest(by_id[m])) for m in members),purpose,purpose is not None,pid,names[pid])
            out.append((source,chain))
        return snapshot,tuple(out)


def describe(chain):
    """Shared display copy; inferred purpose is never presented as a saved decision."""
    if not chain:return ''
    return ('Moment '+chain['moment_id']+' → Activity '+chain['activity_id']+
        ' → Project '+chain['project_name']+'\n'+
        ('Inferred purpose: '+chain['purpose'] if chain.get('purpose') else 'Purpose unavailable')+
        '\nInterim Activity projection · snapshot '+chain['snapshot_revision'][:12])
