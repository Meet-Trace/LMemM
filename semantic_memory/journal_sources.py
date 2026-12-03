"""Explicit retained-work intake into existing sources; no capture or hierarchy.

The journal remains authoritative. This private manifest tracks source mirrors
and opt-in only; existing grants, source tombstones and SQLite own retrieval.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat
import time
from datetime import datetime,timezone
from .live_bridge import read_private_json,write_private_json
from .intentional_sources import save_intentional
from .retention import delete_sources
from .index_worker import paused


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def record_revision(record):return digest({k:v for k,v in record.items() if k!='capture_proof'})


class JournalSources:
    def __init__(self,service):
        self.service=service;self.store=service.store
        self.path=service.directory/'journal-sources.json'
        self.authority=service.directory.parent/'memory/memory.json'
        self.state=read_private_json(self.path) if self.path.exists() else {'projects':{}}
        if set(self.state)!={'projects'} or not isinstance(self.state['projects'],dict):raise ValueError('Retained-work state unavailable')
        self.tickets={};self.syncing=False

    def binding(self,pid):
        row=self.store.connection.execute('SELECT * FROM project_bindings WHERE project_id=? AND active=1',(pid,)).fetchone()
        if row is None:raise ValueError('Enable Memory for this Project first')
        return row

    def records(self):
        try:fd=os.open(self.authority,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except FileNotFoundError:return {}
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_size>16*1024*1024:raise ValueError('Retained-work journal unavailable')
            with os.fdopen(fd,'rb',closefd=False) as stream:raw=stream.read(16*1024*1024+1)
        finally:os.close(fd)
        document=json.loads(raw)
        if len(raw)>16*1024*1024 or not isinstance(document,dict) or not isinstance(document.get('items'),list):raise ValueError('Retained-work journal unavailable')
        if len(document['items'])>10000:raise ValueError('Retained-work journal too large')
        names={}
        try:
            fd=os.open(self.authority.parent/'projects.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            try:
                info=os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_size>1024*1024:raise ValueError('Project names unavailable')
                with os.fdopen(fd,'rb',closefd=False) as stream:projects=json.loads(stream.read(1024*1024+1))['projects']
                if isinstance(projects,dict):names={k:v.get('name',k) for k,v in projects.items() if isinstance(v,dict)}
            finally:os.close(fd)
        except (OSError,ValueError,KeyError,TypeError):pass
        out={};seen=set()
        for item in document['items']:
            if not isinstance(item,dict) or not isinstance(item.get('id'),str) or item['id'] in seen:raise ValueError('Invalid retained identity')
            seen.add(item['id']);ui=item.get('project_id')
            if not isinstance(ui,str) or item.get('private_context') or item.get('browser_private'):continue
            app=item.get('app','Unknown app')
            if app in {'1Password','Passwords','Keychain Access','Bitwarden','LastPass'}:continue
            for kind,entries in [('capture',(item.get('content') or {}).get('excerpts',[])),('note',item.get('notes',[]))]:
                if not isinstance(entries,list):raise ValueError('Invalid retained work')
                for index,e in enumerate(entries):
                    if not isinstance(e,dict):raise ValueError('Invalid retained work')
                    text=e.get('text');source=e.get('source') or {}
                    if not isinstance(text,str) or not text.strip() or len(text.encode())>8192 or '\x00' in text:continue
                    if not isinstance(source,dict) or source.get('private_context') or source.get('browser_private'):continue
                    proof=e.get('memory_capture')
                    if proof is not None and (not isinstance(proof,dict) or proof.get('allowed') is not True or proof.get('private') is not False):continue
                    # Explicit Memory notes already have their own fenced mirror.
                    if kind=='note' and e.get('memory_project_id'):continue
                    captured=e.get('first_seen') or e.get('at') or 'Unknown capture time'
                    url=source.get('url')
                    if url:
                        from .policy import origin
                        try:origin(url)
                        except (ValueError,TypeError):url=None
                    key=digest([ui,item['id'],kind,e.get('id') or e.get('memory_id') or index])
                    record={'key':key,'ui_project_id':ui,'text':text,'title':str(item.get('title') or item.get('doing') or 'Retained work')[:160],
                        'project_name':str(names.get(ui) or item.get('project') or ui)[:160],
                        'app':str(app)[:80],'captured_at':str(captured)[:80],'url':url,
                        'capture_proof':proof if kind=='capture' else None}
                    out[key]=record
        if len(out)>10000:raise ValueError('Too many retained snapshots')
        return out

    def preview(self,project_id):
        with self.store.lock:
            if paused(self.store):raise ValueError('Memory is paused')
            binding=self.binding(project_id);all_records=self.records()
            records=[v for v in all_records.values() if v['ui_project_id']==binding['ui_project_id']]
            mirrors=self.state['projects'].get(project_id,{}).get('sources',{})
            pending=[r for r in records if r['key'] not in mirrors or mirrors[r['key']]['revision']!=record_revision(r)]
            selected=[];size=0
            for record in pending:
                if len(selected)>=32 or size+len(json.dumps(record).encode())>65536:break
                selected.append(record);size+=len(json.dumps(record).encode())
            now=time.monotonic();self.tickets={k:v for k,v in self.tickets.items() if now-v[0]<300}
            while len(self.tickets)>=8:self.tickets.pop(next(iter(self.tickets)))
            ticket='journal-'+secrets.token_hex(16)
            from .grants import revision
            self.tickets[ticket]=(now,project_id,revision(self.store.connection),digest(records),selected)
            return {'ticket':ticket,'project_id':project_id,'entries':selected,'remaining':len(pending)-len(selected),
                'follow_future':False,'disclosure':'Local retained snapshots only. Nothing is sent externally. Existing authorized Project connections can access imported sources.'}

    def import_sources(self,project_id,ticket,approved,follow_future=False):
        if approved is not True or type(follow_future) is not bool:raise ValueError('Approve the exact retained-work preview')
        with self.store.lock:
            if paused(self.store):raise ValueError('Memory is paused')
            entry=self.tickets.pop(ticket,None)
            if entry is None or time.monotonic()-entry[0]>=300 or entry[1]!=project_id:raise ValueError('Review retained work again')
            from .grants import revision
            binding=self.binding(project_id)
            records=[v for v in self.records().values() if v['ui_project_id']==binding['ui_project_id']]
            if entry[2]!=revision(self.store.connection) or entry[3]!=digest(records):raise ValueError('Retained work changed; review it again')
            state=self.state['projects'].setdefault(project_id,{'sources':{},'since':self.service.clock(),'follow':False})
            if follow_future and not state['follow']:state['since']=self.service.clock()
            state['follow']=follow_future
            # Persist consent before ingestion, so a crash cannot leave invisible mirrors.
            for record in entry[4]:state['sources'][record['key']]={'revision':record_revision(record),'source_id':None,'approved':True}
            write_private_json(self.path,self.state)
            imported=self.sync()
            return {'imported':imported,'follow_future':follow_future,'remaining':len(records)-len(entry[4])}

    def stop_following(self,project_id):
        with self.store.lock:
            self.binding(project_id)
            state=self.state['projects'].get(project_id)
            if state:state['follow']=False;write_private_json(self.path,self.state)
            return {'follow_future':False}

    def _future_allowed(self,record,state):
        proof=record['capture_proof']
        if not state['follow'] or not isinstance(proof,dict) or proof.get('allowed') is not True or proof.get('private') is not False:return False
        import config
        if not isinstance(proof.get('bundle_id'),str) or proof['bundle_id'] in config.SKIP_APPS:return False
        try:at=datetime.fromisoformat(proof['at']).timestamp()
        except (KeyError,ValueError,TypeError):return False
        return state['since']<=at<=self.service.clock()+60

    def sync(self):
        with self.store.lock:
            if self.syncing:return 0
            self.syncing=True
            try:return self._sync()
            finally:self.syncing=False

    def _sync(self):
        try:records=self.records()
        except (OSError,ValueError,TypeError):records={}
        added=0;changed=False
        for pid,state in self.state['projects'].items():
            active=self.store.connection.execute('SELECT ui_project_id FROM project_bindings WHERE project_id=? AND active=1',(pid,)).fetchone()
            if not active:continue
            sources=state['sources'];current={k:r for k,r in records.items() if r['ui_project_id']==active[0]}
            for key,mirror in list(sources.items()):
                record=current.get(key)
                if record is None or record_revision(record)!=mirror['revision']:
                    if mirror['source_id']:delete_sources(self.store,{mirror['source_id']})
                    # Keep a removed marker; unchanged old text cannot reappear silently.
                    mirror['source_id']=None;mirror['approved']=False;changed=True
            if paused(self.store):continue
            for key,record in current.items():
                mirror=sources.get(key);revision=record_revision(record)
                approved=bool(mirror and mirror['approved'] and mirror['revision']==revision)
                if not approved and not self._future_allowed(record,state):continue
                if mirror and mirror['revision']==revision and mirror['source_id']:continue
                if len(sources)>=1000 and key not in sources:continue
                request='journal-'+digest([pid,key,revision])[:48]
                title=(record['project_name']+' · '+record['title']+' · '+record['app']+' · Captured '+record['captured_at'])[:512]
                try:
                    result=save_intentional(self.store,pid,{'request_id':request,'kind':'retained_work','title':title,'text':record['text'],'url':record['url']},owner='journal-import')
                except ValueError as error:
                    if str(error)=='Saved source was removed':continue
                    raise
                sources[key]={'revision':revision,'source_id':result['source_id'],'approved':approved}
                if not approved:
                    with self.store.transaction() as c:c.execute('UPDATE sources SET pinned=0 WHERE id=?',(result['source_id'],))
                changed=True;added+=1
            if changed:write_private_json(self.path,self.state)
        return added
