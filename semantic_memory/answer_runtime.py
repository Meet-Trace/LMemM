"""Bounded, owner-only async answer jobs; no SQLite lock during model calls."""
from dataclasses import asdict,dataclass
import secrets,threading,time
from .assistant_answer import DisclosureApproval,AnswerResult,run_answer
from .assistant_context import serialize
from .codex_answer_provider import CodexAnswerProvider,find_codex
from .live_bridge import read_private_json,write_private_json


@dataclass
class Job:
    preparation_id:str
    ctx:object
    prepared:object
    provider:object
    epoch:int
    created:float
    cancelled:threading.Event
    result:object=None
    thread:object=None


class AnswerRuntime:
    TTL=180;LIMIT=8
    def __init__(self,service,factory=None):
        self.service=service;self.injected=factory is not None
        self.factory=factory or CodexAnswerProvider
        self.lock=threading.RLock();self.preparations={};self.jobs={};self.active=None
        self.provider=None;self.epoch=0;self.closed=False
        self.path=service.directory/'answer-provider.json'
        try:
            if read_private_json(self.path).get('id')=='codex-chatgpt':self.provider=self.factory()
        except (OSError,ValueError):pass
    def status(self):
        with self.lock:configured=self.provider is not None
        available=configured or self.injected or bool(find_codex())
        return dict(id='codex-chatgpt',name='Codex · ChatGPT sign-in',location='external',
            destination='OpenAI through your signed-in Codex account',model='Codex default',
            configured=configured,available=available,state='ready' if configured else 'available' if available else 'not_installed')
    def configure(self,provider_id):
        if provider_id not in {None,'codex-chatgpt'}:raise ValueError('Unsupported answer provider')
        provider=self.factory() if provider_id else None
        with self.lock:
            if self.closed:raise ValueError('unavailable')
            self.epoch+=1;self.preparations.clear()
            for job in self.jobs.values():job.cancelled.set();job.result=AnswerResult('cancelled')
            write_private_json(self.path,{'id':provider_id});self.provider=provider
        return self.status()
    def _prune(self):
        now=time.monotonic()
        self.preparations={k:v for k,v in self.preparations.items() if now-v[0]<=self.TTL}
        self.jobs={k:j for k,j in self.jobs.items() if j.thread and j.thread.is_alive() or now-j.created<=self.TTL}
    def remember(self,ctx,prepared):
        with self.lock:
            if self.closed:raise ValueError('unavailable')
            self._prune()
            while len(self.preparations)>=self.LIMIT:self.preparations.pop(next(iter(self.preparations)))
            ticket='prep-'+secrets.token_hex(16)
            self.preparations[ticket]=(time.monotonic(),ctx,prepared,self.epoch)
            return ticket
    def start(self,preparation_id,request_id,provider_id,operation_id,approved):
        if type(approved) is not bool or not approved:raise ValueError('Approve the shown context before sending')
        if not isinstance(operation_id,str) or not 1<=len(operation_id)<=100 or not operation_id.replace('-','').isalnum():raise ValueError('Invalid answer operation')
        with self.lock:
            self._prune();prior=self.jobs.get(operation_id)
            if prior and (prior.prepared.request.request_id!=request_id or prior.provider.id!=provider_id):
                raise ValueError('Conflicting answer retry')
        if prior:return self.result(operation_id)
        with self.lock:
            entry=self.preparations.get(preparation_id);provider=self.provider;epoch=self.epoch
            if self.closed or not entry or provider is None or provider.id!=provider_id:raise ValueError('Refresh the answer preview')
            _,ctx,prepared,ticket_epoch=entry
            if ticket_epoch!=epoch or prepared.request.request_id!=request_id:raise ValueError('Refresh the answer preview')
        serialize(self.service.store,ctx,prepared.context)
        with self.lock:
            prior=self.jobs.get(operation_id)
            if prior:
                if prior.prepared.request.request_id!=request_id or prior.provider.id!=provider_id:raise ValueError('Conflicting answer retry')
            else:
                if (self.closed or self.provider is not provider or self.epoch!=epoch
                    or self.preparations.get(preparation_id) is not entry):raise ValueError('Answer preparation cancelled')
                if self.active and self.jobs.get(self.active) and self.jobs[self.active].thread.is_alive():raise ValueError('An answer is still stopping; try again')
                self._prune()
                while len(self.jobs)>=self.LIMIT:
                    old=next((k for k,j in self.jobs.items() if not j.thread.is_alive()),None)
                    if old is None:raise ValueError('Answer queue is full')
                    self.jobs.pop(old)
                self.preparations.pop(preparation_id)
                job=Job(preparation_id,ctx,prepared,provider,epoch,time.monotonic(),threading.Event())
                job.thread=threading.Thread(target=self._work,args=(operation_id,job),name='trace-answer',daemon=True)
                self.jobs[operation_id]=job;self.active=operation_id;job.thread.start()
        # Duplicate delivery has exactly the same source fence as an ordinary poll.
        return self.result(operation_id)
    def _work(self,operation_id,job):
        try:
            answer=run_answer(self.service.store,job.ctx,job.prepared,job.provider,job.cancelled,
                approval=DisclosureApproval(job.prepared.request.request_id,job.provider.id))
        except ValueError:answer=AnswerResult('invalid_or_stale')
        except Exception:answer=AnswerResult('provider_error')
        with self.lock:
            job.result=AnswerResult('cancelled') if job.cancelled.is_set() or job.epoch!=self.epoch else answer
            if self.active==operation_id:self.active=None
    def _reply(self,operation_id,job):
        result=job.result or AnswerResult('generating')
        return dict(schema_version=1,operation_id=operation_id,request_id=job.prepared.request.request_id,
            provider_id=job.provider.id,policy_revision=job.prepared.context.policy_revision,
            status=result.status,blocks=[dict(kind=b.kind,text=b.text,citations=list(b.citations)) for b in result.blocks],
            references=[asdict(r) for r in job.prepared.request.references] if result.status=='ready' else [])
    def result(self,operation_id):
        with self.lock:
            self._prune();job=self.jobs.get(operation_id)
            if not job:raise ValueError('Answer expired; prepare again')
            if job.cancelled.is_set():return self._reply(operation_id,job)
        try:serialize(self.service.store,job.ctx,job.prepared.context)
        except ValueError:
            with self.lock:job.cancelled.set();job.result=AnswerResult('stale')
        with self.lock:return self._reply(operation_id,job)
    def context_for_save(self,operation_id):
        with self.lock:
            self._prune();job=self.jobs.get(operation_id)
            if not job or job.cancelled.is_set() or not job.result or job.result.status!='ready':raise ValueError('Refresh the answer before saving')
            return job.ctx,job.prepared.context

    def cancel(self,preparation_id,operation_id=None):
        with self.lock:
            self.preparations.pop(preparation_id,None)
            job=self.jobs.get(operation_id)
            if job and job.preparation_id==preparation_id:
                job.cancelled.set();job.result=AnswerResult('cancelled')
        return dict(status='cancelled')
    def close(self):
        with self.lock:
            self.closed=True;self.preparations.clear();jobs=list(self.jobs.values())
            for job in jobs:job.cancelled.set()
        for job in jobs:
            if job.thread:job.thread.join(timeout=5)
        with self.lock:self.jobs.clear()
