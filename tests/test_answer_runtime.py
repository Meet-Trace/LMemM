import tempfile,threading,time,unittest
from pathlib import Path
from semantic_memory.service import MemoryService


class Provider:
    id='codex-chatgpt';location='external';name='Synthetic provider';destination='Synthetic test'
    def __init__(self):self.calls=0;self.entered=threading.Event();self.release=threading.Event();self.release.set()
    def generate(self,request,cancelled):
        self.calls+=1;self.entered.set()
        while not self.release.wait(.01):
            if cancelled.is_set():raise RuntimeError('cancelled')
        return dict(schema_version=1,blocks=[dict(kind='supported',text='SQLite stays local.',citations=['S1'])])


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.provider=Provider()
        self.s=MemoryService(Path(self.tmp.name)/'memory',focus_provider=lambda:None,answer_provider_factory=lambda:self.provider)
        self.addCleanup(self.s.close)
        self.pid=self.owner('enroll',ui_project_id='Synthetic')['project_id']
        self.owner('save_excerpt',project_id=self.pid,payload={'request_id':'seed','kind':'pasted_excerpt','text':'SQLite stays local.'})
        self.owner('set_answer_provider',provider_id='codex-chatgpt')
    def owner(self,method,**params):return self.s.serve_request(self.s.owner_capability,method,params)
    def prepare(self):return self.owner('prepare_assistant_answer',question='Why SQLite?')
    def start(self,p,op='generation-one',**changes):
        params=dict(preparation_id=p['preparation_id'],request_id=p['request_id'],provider_id='codex-chatgpt',operation_id=op,approved=True)
        params.update(changes);return self.owner('start_assistant_answer',**params)
    def ready(self,op='generation-one'):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            result=self.owner('get_assistant_answer',operation_id=op)
            if result['status']!='generating':return result
            time.sleep(.01)
        self.fail('Generation did not complete')
    def test_async_generation_requires_exact_preview_and_approval(self):
        p=self.prepare()
        for change in ({'approved':False},{'request_id':'other'},{'provider_id':'other'}):
            with self.assertRaises(ValueError):self.start(p,**change)
        self.assertEqual(self.provider.calls,0)
        self.start(p);result=self.ready()
        self.assertEqual(result['status'],'ready');self.assertEqual(result['blocks'][0]['citations'],['S1'])
    def test_cancel_before_start_invalidates_ticket_without_sending(self):
        p=self.prepare();self.owner('cancel_assistant_answer',preparation_id=p['preparation_id'],operation_id='generation-one')
        with self.assertRaises(ValueError):self.start(p)
        self.assertEqual(self.provider.calls,0)
    def test_duplicate_start_is_idempotent_and_cancel_stops_active_work(self):
        self.provider.release.clear();p=self.prepare();self.start(p)
        self.assertTrue(self.provider.entered.wait(2));self.start(p)
        self.assertEqual(self.provider.calls,1)
        self.owner('cancel_assistant_answer',preparation_id=p['preparation_id'],operation_id='generation-one')
        self.assertEqual(self.ready()['status'],'cancelled')
    def test_revocation_hides_a_completed_answer(self):
        p=self.prepare();self.start(p);self.assertEqual(self.ready()['status'],'ready')
        self.owner('revoke_project',project_id=self.pid)
        self.assertEqual(self.owner('get_assistant_answer',operation_id='generation-one')['status'],'stale')
    def test_disconnect_invalidates_preview_and_ready_answer(self):
        p=self.prepare();self.owner('set_answer_provider',provider_id=None)
        with self.assertRaises(ValueError):self.start(p)
    def test_duplicate_start_cannot_bypass_revocation_fence(self):
        p=self.prepare();self.start(p);self.assertEqual(self.ready()['status'],'ready')
        self.owner('revoke_project',project_id=self.pid)
        duplicate=self.start(p)
        self.assertEqual(duplicate['status'],'stale')
        self.assertEqual(duplicate['blocks'],[]);self.assertEqual(duplicate['references'],[])
    def test_unconfigured_service_does_not_generate_and_agents_cannot_start(self):
        self.owner('set_answer_provider',provider_id=None);p=self.prepare()
        self.assertEqual(p['provider_state'],'unconfigured')
        with self.assertRaises(ValueError):self.start(p)
        agent=self.owner('connect_agent',client_id='test',project_ids=[self.pid],app_ids=['com.microsoft.VSCode'],disclosure_approved=True)
        with self.assertRaises(ValueError):self.s.serve_request(agent['capability'],'start_assistant_answer',{})
    def test_ai_excerpt_requires_current_sources_but_committed_retry_is_idempotent(self):
        p=self.prepare();self.start(p);self.assertEqual(self.ready()['status'],'ready')
        params=dict(operation_id='generation-one',project_id=self.pid,
                    payload=dict(request_id='reviewed-answer',kind='pasted_excerpt',text='Reviewed SQLite answer.'))
        a=self.owner('save_assistant_answer_excerpt',**params)
        b=self.owner('save_assistant_answer_excerpt',**params)
        self.assertEqual(a['source_id'],b['source_id']);self.assertTrue(b['duplicate'])
    def test_new_ai_excerpt_is_not_written_after_source_revocation(self):
        p=self.prepare();self.start(p);self.ready()
        destination=self.owner('enroll',ui_project_id='New notes')['project_id']
        self.owner('revoke_project',project_id=self.pid)
        with self.assertRaises(ValueError):self.owner('save_assistant_answer_excerpt',operation_id='generation-one',
            project_id=destination,payload=dict(request_id='stale-answer',kind='pasted_excerpt',text='No stale write.'))
        self.assertEqual(self.s.store.connection.execute('SELECT count(*) FROM sources WHERE project_id=?',(destination,)).fetchone()[0],0)

if __name__=='__main__':unittest.main()
