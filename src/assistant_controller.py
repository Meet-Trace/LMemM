"""AppKit-free native assistant state and asynchronous authorization fences."""
import re
import secrets
import time


MESSAGES={
    'idle':'Ask a question or add context to find relevant saved work.',
    'searching':'Finding relevant saved context…',
    'checking':'Checking that these sources are still available…',
    'ready':'Matching saved sources. Open a source to inspect the evidence.',
    'source':'Retained source snapshot',
    'source_loading':'Checking the retained source…',
    'no_history':'No matching saved sources yet. Try different words or add context.',
    'needs_context':'Add a question or a little context to get started.',
    'context_limit':'The source packet was too large. Try a more focused question.',
    'stale':'Memory changed. Search again to refresh these sources.',
    'error':'Memory is unavailable. Try again.',
    'cancelled':'Search cancelled.',
    'preparing':'Preparing the answer context…',
    'answer_preview':'Answer backend not chosen. Nothing has been sent.',
    'save_loading':'Loading enabled destinations…',
    'save_editing':'Review the excerpt and choose where to save it.',
    'saving':'Saving the excerpt. Closing will not cancel a submitted save.',
    'save_error':'Could not confirm the save. Retry the same text safely.',
    'saved':'Excerpt saved. Search again to retrieve it.',
    'connecting':'Connecting your installed Codex…',
    'generating':'Codex is writing an answer. You can cancel.',
    'answer':'AI draft · verify the cited sources before relying on it.',
    'answer_error':'Codex could not answer. Check sign-in, then review and try again.',
}


class AssistantController:
    def __init__(self,client,*,on_copy=None,on_open=None,clock=time.monotonic):
        self.client=client;self.on_copy=on_copy;self.on_open=on_open;self.clock=clock
        self.namespace='trace-assistant-'+secrets.token_hex(6)
        self.serial=0;self.epoch=0;self.pending={};self.visible=False
        self.question='';self.current_text='';self.phase='idle';self.message=MESSAGES['idle']
        self.packet=None;self.source=None;self.version=0;self.service_epoch=None
        self.packet_token=None;self.last_status=0
        self.preparation=None;self.save_form=None;self.save_id=None;self.save_value=None
        self.answer=None;self.provider=None;self.active_operation=None;self.last_answer_poll=0

    def _state(self,phase,message=None):
        self.phase=phase;self.message=message or MESSAGES[phase];self.version+=1

    def _cancel_requests(self):
        self.epoch+=1;self.pending.clear()

    def _discard_answer(self):
        p=self.preparation
        if p and p.get('preparation_id'):
            self.serial+=1
            try:self.client().request('cancel_assistant_answer',{
                'preparation_id':p['preparation_id'],'operation_id':self.active_operation},
                self.namespace+'-discard-'+str(self.serial))
            except Exception:pass
        self.preparation=None;self.answer=None;self.active_operation=None

    def _clear(self,phase,preserve_answer=False):
        if not preserve_answer:self._discard_answer()
        self._cancel_requests();self.source=None
        if not preserve_answer:self.packet=None;self.packet_token=None
        self.save_form=None;self.save_id=None;self.save_value=None
        self._state(phase)

    def open(self):
        self.visible=True;self.version+=1

    def close(self):
        self.visible=False;self.question='';self.current_text='';self._clear('idle')

    def cancel(self):
        if self.phase=='saving':return False
        self._clear('cancelled');return True

    def set_inputs(self,question,current_text):
        if self.phase=='saving':return False
        if (question,current_text)!=(self.question,self.current_text):
            self.question=question;self.current_text=current_text;self._clear('idle')

    def _send(self,method,params,kind,token=None):
        self.serial+=1;rid=self.namespace+'-'+str(self.serial)
        self.pending[rid]=(self.epoch,kind,token)
        self.client().request(method,params,rid)
        return rid

    def submit(self,question,current_text=''):
        if self.phase=='saving':return
        self.set_inputs(question,current_text);self._clear('idle')
        if not self.visible:return
        try:
            if not isinstance(question,str) or not isinstance(current_text,str):raise ValueError
            if '\x00' in question+current_text or len(question.encode())>2048 or len(current_text.encode())>8192:raise ValueError
        except (ValueError,UnicodeError):
            self._state('error','Keep the question under 2 KB and the added context under 8 KB.');return
        if not (question.strip() or current_text.strip()):self._state('needs_context');return
        retry=getattr(self.client(),'retry',None)
        if retry:retry()
        self._state('searching')
        self._send('get_assistant_context',{'question':question,'current_text':current_text or None},'query')

    def source_action(self,project_id,citation_id,action='inspect'):
        if not self.visible or not self.packet or self.phase=='generating' or action not in {'inspect','copy','open'}:return False
        if not any((e['project_id'],e['citation_id'])==(project_id,citation_id) for e in self.packet['evidence']):return False
        self._cancel_requests();self.source=None
        if self.answer is None:self._discard_answer()
        self._state('source_loading')
        self._send('resolve_citation',{'project_id':project_id,'citation_id':citation_id},'source',
                   {'project_id':project_id,'citation_id':citation_id,'action':action,'policy_revision':self.packet['policy_revision']})
        return True

    def back(self):
        if self.phase=='saving':return
        self._cancel_requests();self.source=None;self.save_form=None
        if self.answer:self._state('answer')
        else:
            self._discard_answer();self._state(self.packet['status'] if self.packet else 'idle')

    def prepare_answer(self):
        if not self.visible or not self.packet or self.view()['busy']:return False
        self._discard_answer();self._cancel_requests();self.source=None;self._state('preparing')
        self._send('prepare_assistant_answer',{'question':self.question,'current_text':self.current_text or None},'prepare')
        return True

    def open_save(self):
        if not self.visible or self.view()['busy']:return False
        if self.answer:
            self._send('get_assistant_answer',{'operation_id':self.active_operation},'answer_result','save')
            self._state('checking');return True
        return self._begin_save(self.current_text)

    def _begin_save(self,text,derived=False):
        origin=self.active_operation if derived else None
        self._clear('save_loading',preserve_answer=derived)
        self.save_form={'bindings':[],'text':text,'project_id':None,'origin_operation':origin}
        retry=getattr(self.client(),'retry',None)
        if retry:retry()
        self._send('bindings',{},'save_bindings');return True

    def update_draft(self,project_id,text):
        if self.save_form and self.phase in {'save_editing','save_error'}:
            self.save_form.update(project_id=project_id,text=text)

    def save_excerpt(self,project_id,text):
        if not self.visible or self.phase not in {'save_editing','save_error'} or not self.save_form:return False
        if not any(b['project_id']==project_id for b in self.save_form['bindings']):return False
        try:
            if not isinstance(text,str) or not text.strip() or '\x00' in text or len(text.encode())>8192:return False
        except UnicodeError:return False
        value=(project_id,text)
        if value!=self.save_value:self.save_id='assistant-save-'+secrets.token_hex(16);self.save_value=value
        self.save_form.update(text=text,project_id=project_id)
        self._cancel_requests();self.packet=None;self.packet_token=None
        self._state('saving')
        retry=getattr(self.client(),'retry',None)
        if retry:retry()
        params={'project_id':project_id,'payload':{'request_id':self.save_id,'kind':'pasted_excerpt','text':text,'title':'Saved from Ask Trace'}}
        origin=self.save_form.get('origin_operation')
        if origin:params['operation_id']=origin
        self._send('save_assistant_answer_excerpt' if origin else 'save_excerpt',params,'save',project_id)
        return True

    @classmethod
    def _preparation_ok(cls,value):
        if not isinstance(value,dict) or value.get('schema_version')!=1 or value.get('provider_state') not in {'unconfigured','ready'}:return False
        if not isinstance(value.get('request_id'),str) or not re.fullmatch('answer-[0-9a-f]{64}',value['request_id']):return False
        packet=value.get('context')
        if not cls._packet_ok(packet) or value.get('policy_revision')!=packet['policy_revision']:return False
        expected=[dict(label='S'+str(n),project_id=e['project_id'],citation_id=e['citation_id'])
                  for n,e in enumerate(packet['evidence'],1)]
        current=packet.get('current_context')
        if current and isinstance(current,dict) and isinstance(current.get('text'),str) and current['text'].strip():
            expected.append(dict(label='C0',project_id=None,citation_id=None))
        if value.get('provider_state')=='ready':
            provider=value.get('provider')
            if (not isinstance(provider,dict) or provider.get('id')!='codex-chatgpt' or provider.get('configured') is not True
                or provider.get('location')!='external' or not isinstance(value.get('preparation_id'),str)):return False
        return value.get('references')==expected

    def connect_provider(self):
        if not self.visible or self.view()['busy']:return False
        self._discard_answer();self._cancel_requests();self._state('connecting')
        self._send('set_answer_provider',{'provider_id':'codex-chatgpt'},'provider');return True

    def approve_answer(self):
        p=self.preparation
        if not self.visible or self.phase!='answer_preview' or not p or p.get('provider_state')!='ready':return False
        self.active_operation='generation-'+secrets.token_hex(16);self.answer=None
        self._state('generating');self.last_answer_poll=self.clock()
        self._send('start_assistant_answer',dict(preparation_id=p['preparation_id'],request_id=p['request_id'],
            provider_id=p['provider']['id'],operation_id=self.active_operation,approved=True),'answer_result','display')
        return True

    def copy_answer(self):
        if not self.answer or self.view()['busy']:return False
        self._send('get_assistant_answer',{'operation_id':self.active_operation},'answer_result','copy')
        self._state('checking');return True

    def answer_text(self):
        if not self.answer:return ''
        lines=[]
        for b in self.answer['blocks']:
            prefix={'supported':'','inference':'Interpretation: ','suggestion':'Suggested next step: '}[b['kind']]
            lines.append(prefix+b['text']+(' '+' '.join('['+c+']' for c in b['citations']) if b['citations'] else ''))
        for n,e in enumerate((self.packet or {}).get('evidence',[]),1):
            lines.append('[S'+str(n)+'] '+(e.get('title') or 'Retained source'))
        return '\n\n'.join(lines)

    def _answer_reply(self,value,action):
        p=self.preparation
        if (not p or not isinstance(value,dict) or value.get('schema_version')!=1
            or value.get('operation_id')!=self.active_operation or value.get('request_id')!=p['request_id']
            or value.get('provider_id')!=p['provider']['id'] or value.get('policy_revision')!=p['policy_revision']):
            self._clear('error');return
        status=value.get('status')
        if status=='generating':
            self.last_answer_poll=self.clock()
            if self.phase!='generating':self._state('generating')
            return
        if status=='ready':
            try:
                from semantic_memory.assistant_answer import ProviderRequest,Reference,validate_answer
                if value.get('references')!=p['references']:raise ValueError
                request=ProviderRequest(p['request_id'],'','',tuple(Reference(**r) for r in p['references']))
                validate_answer(request,{'schema_version':1,'blocks':value['blocks']})
            except (ValueError,KeyError,TypeError):self._clear('error');return
            self._validate('answer',value,value['policy_revision'],action)
        elif status=='cancelled':self._clear('cancelled')
        elif status in {'stale','invalid_or_stale'}:self._clear('stale')
        else:
            self._discard_answer();self._state('answer_error')

    def _validate(self,kind,payload,revision,extra=None):
        self._state('checking')
        self._send('status',{},'validate',{'kind':kind,'payload':payload,'revision':revision,'extra':extra})

    @staticmethod
    def _packet_ok(value):
        return (isinstance(value,dict) and value.get('schema_version')==1
                and type(value.get('policy_revision')) is int
                and value.get('status') in {'ready','no_history','needs_context','context_limit'}
                and isinstance(value.get('evidence'),list) and len(value['evidence'])<=10
                and all(isinstance(e,dict) and all(isinstance(e.get(k),str) for k in ('project_id','citation_id','text')) for e in value['evidence']))

    def poll(self,events):
        for event in events:
            if event.get('type')=='ready':
                # First startup can happen after submit; keep that first query.
                if self.service_epoch is not None:
                    if self.save_form is not None:
                        self._cancel_requests();self.service_epoch=None;self._state('save_error')
                    else:self._clear('stale')
                continue
            if event.get('type')=='error':
                self.service_epoch=None
                if self.save_form is not None:
                    self._cancel_requests();self._state('save_error')
                else:self._clear('error')
                continue
            pending=self.pending.pop(event.get('id'),None)
            if pending is None or not self.visible:continue
            epoch,kind,token=pending
            if epoch!=self.epoch:continue
            value=event.get('result')
            if event.get('error'):
                if kind=='save':self._state('save_error')
                elif kind=='provider':self._state('answer_error','Could not connect Codex. Update it and sign in with ChatGPT, then try again.')
                else:self._clear('error')
                continue
            if kind=='provider':
                if not isinstance(value,dict) or value.get('id')!='codex-chatgpt' or value.get('configured') is not True:
                    self._state('answer_error');continue
                self.provider=value;self._state(self.packet['status'] if self.packet else 'idle')
                if self.packet:self.prepare_answer()
            elif kind=='answer_result':self._answer_reply(value,token)
            elif kind=='save_bindings':
                if (not isinstance(value,list) or len(value)>256 or any(not isinstance(b,dict) or
                    not isinstance(b.get('project_id'),str) or not isinstance(b.get('ui_project_id'),str)
                    or type(b.get('active')) not in {int,bool} for b in value)):
                    self._clear('error');continue
                self.save_form['bindings']=[dict(project_id=b['project_id'],ui_project_id=b['ui_project_id']) for b in value if b['active']]
                self._state('save_editing','Enable Memory for a project in the main window first.' if not self.save_form['bindings'] else None)
            elif kind=='save':
                if not isinstance(value,dict) or value.get('project_id')!=token or not isinstance(value.get('source_id'),str):
                    self._state('save_error');continue
                self._clear('saved')
            elif kind=='prepare':
                if not self._preparation_ok(value):self._clear('error');continue
                self._validate('preparation',value,value['policy_revision'])
            elif kind=='query':
                if not self._packet_ok(value):self._clear('error');continue
                self._validate('packet',value,value['policy_revision'])
            elif kind=='source':
                if (not isinstance(value,dict) or value.get('project_id')!=token['project_id']
                    or value.get('citation_id')!=token['citation_id'] or not isinstance(value.get('text'),str)):
                    self._clear('error');continue
                self._validate('source',value,token['policy_revision'],token)
            elif kind in {'validate','heartbeat'}:
                if (not isinstance(value,dict) or type(value.get('policy_revision')) is not int
                    or not isinstance(value.get('service_epoch'),str)):
                    self._clear('error');continue
                current=(value['service_epoch'],value['policy_revision'],value.get('memory_bridge_revision'));self.last_status=self.clock()
                if self.service_epoch is not None and self.service_epoch!=current[0]:
                    self.service_epoch=current[0];self._clear('stale');continue
                self.service_epoch=current[0]
                if kind=='heartbeat':
                    if current!=self.packet_token:self._clear('stale')
                    continue
                if current[1]!=token['revision']:
                    self._clear('stale');continue
                packet=token['payload'].get('context',{}) if token['kind']=='preparation' else token['payload'] if token['kind']=='packet' else self.packet or {}
                expected=packet.get('coverage',{}).get('memory_bridge_revision')
                if expected is not None and current[2]!=expected:
                    self._clear('stale');continue
                if token['kind']=='answer':
                    self.answer=token['payload'];self._state('answer')
                    if token['extra']=='copy':
                        if self.on_copy:self.on_copy(self.answer_text())
                        self._state('answer','Answer copied with source labels.')
                    elif token['extra']=='save':self._begin_save(self.answer_text(),derived=True)
                elif token['kind']=='preparation':
                    self.preparation=token['payload'];self.packet=self.preparation['context']
                    self.packet_token=current;self.source=None;self.provider=self.preparation.get('provider');
                    self._state('answer_preview','Review this context before sending it to OpenAI through Codex.' if self.preparation.get('provider_state')=='ready' else None)
                elif token['kind']=='packet':
                    self.packet=token['payload'];self.packet_token=current;self.source=None
                    self._state(self.packet['status'])
                else:
                    self.source=token['payload'];action=token['extra']['action']
                    matching=next((e for e in (self.packet or {}).get('evidence',[])
                        if (e['project_id'],e['citation_id'])==(self.source['project_id'],self.source['citation_id'])),{})
                    self.source=dict(self.source,memory_chain=matching.get('memory_chain'))
                    try:
                        if action=='copy' and self.on_copy:self.on_copy(self.source['text'])
                        if action=='open' and self.on_open:self.on_open(self.source)
                        self._state('source','Source copied.' if action=='copy' else None)
                    except Exception:
                        self._clear('error')
        if self.visible and self.phase=='generating' and self.active_operation and not self.pending and self.clock()-self.last_answer_poll>=.35:
            self.last_answer_poll=self.clock();self._send('get_assistant_answer',{'operation_id':self.active_operation},'answer_result','display')
        if self.visible and self.packet and not self.pending and self.clock()-self.last_status>=1:
            self.last_status=self.clock();self._send('status',{},'heartbeat')

    def view(self):
        return {'visible':self.visible,'phase':self.phase,'message':self.message,'packet':self.packet,
                'source':self.source,'answer':self.answer,'provider':self.provider,'preparation':self.preparation,'save_form':self.save_form,'question':self.question,'current_text':self.current_text,
                'busy':self.phase in {'searching','checking','source_loading','preparing','save_loading','saving','connecting','generating'},'version':self.version}
