"""Native assistant state fences late results and revalidates source actions."""
import unittest
from assistant_controller import AssistantController


class Client:
    def __init__(self):self.calls=[]
    def request(self,method,params,rid):self.calls.append((method,params,rid))


def packet(revision=3,status='ready'):
    return {'schema_version':1,'status':status,'policy_revision':revision,
        'evidence':[] if status!='ready' else [{'project_id':'p','citation_id':'c','text':'SQLite stays local.',
        'origin_type':'user_note','at':'2026-11-15T10:00:00Z','title':'Storage decision'}]}


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.client=Client();self.copied=[];self.opened=[];self.now=10
        self.c=AssistantController(lambda:self.client,on_copy=self.copied.append,on_open=self.opened.append,clock=lambda:self.now)
        self.c.open()
    def reply(self,data=None,error=None,rid=None):
        rid=rid or self.client.calls[-1][2]
        self.c.poll([{'type':'response','id':rid,'result':data,'error':error}])
    def ready(self):
        self.c.submit('Why SQLite?','Storage migration')
        self.reply(packet())
        self.reply({'policy_revision':3,'service_epoch':'s'})
    def test_result_waits_for_fresh_status_before_display(self):
        self.c.submit('Why SQLite?','Storage migration')
        self.assertEqual(self.c.view()['phase'],'searching')
        self.reply(packet())
        self.assertIsNone(self.c.view()['packet'])
        self.assertEqual(self.client.calls[-1][0],'status')
        self.reply({'policy_revision':3,'service_epoch':'s'})
        self.assertEqual(self.c.view()['packet']['evidence'][0]['text'],'SQLite stays local.')
    def test_cancel_close_and_edit_drop_late_responses(self):
        for action in ('cancel','close','edit'):
            with self.subTest(action=action):
                self.c.open();self.c.submit('SQLite','first');rid=self.client.calls[-1][2]
                if action=='cancel':self.c.cancel()
                elif action=='close':self.c.close()
                else:self.c.set_inputs('PostgreSQL','second')
                self.reply(packet(),rid=rid)
                self.assertIsNone(self.c.view()['packet'])
        self.c.close()
        self.assertEqual((self.c.view()['question'],self.c.view()['current_text']),('',''))
    def test_first_service_ready_does_not_lose_initial_query(self):
        self.c.submit('SQLite','');rid=self.client.calls[-1][2]
        self.c.poll([{'type':'ready'}]);self.reply(packet(),rid=rid)
        self.reply({'policy_revision':3,'service_epoch':'s'})
        self.assertEqual(self.c.view()['phase'],'ready')
    def test_revocation_between_search_and_status_never_displays_result(self):
        self.c.submit('SQLite','');self.reply(packet())
        self.reply({'policy_revision':4,'service_epoch':'s'})
        self.assertIsNone(self.c.view()['packet'])
        self.assertEqual(self.c.view()['phase'],'stale')
    def test_policy_change_or_service_restart_clears_visible_sources(self):
        self.ready();self.now+=2;self.c.poll([])
        self.reply({'policy_revision':4,'service_epoch':'s'})
        self.assertIsNone(self.c.view()['packet'])
        self.ready();self.c.poll([{'type':'ready'}])
        self.assertIsNone(self.c.view()['packet'])
    def test_no_history_and_missing_context_are_distinct_states(self):
        for status in ('no_history','needs_context','context_limit'):
            with self.subTest(status=status):
                self.c.submit('Explain','supplied text');self.reply(packet(status=status))
                self.reply({'policy_revision':3,'service_epoch':'s'})
                self.assertEqual(self.c.view()['phase'],status)
                self.assertFalse(self.c.view()['busy'])
    def test_source_inspection_rechecks_authority_and_matches_identity(self):
        self.ready();self.c.source_action('p','c')
        self.reply({'project_id':'p','citation_id':'c','text':'SQLite stays local.'})
        self.assertIsNone(self.c.view()['source'])
        self.reply({'policy_revision':3,'service_epoch':'s'})
        self.assertEqual(self.c.view()['source']['text'],'SQLite stays local.')
        self.assertFalse(self.c.source_action('other','unseen'))
    def test_copy_and_open_use_fresh_resolve_and_status(self):
        self.ready()
        for action,events in [('copy',self.copied),('open',self.opened)]:
            self.c.source_action('p','c',action)
            self.reply({'project_id':'p','citation_id':'c','text':'SQLite stays local.','url':'https://example.org'})
            self.assertEqual(events,[])
            self.reply({'policy_revision':3,'service_epoch':'s'})
            self.assertEqual(len(events),1)
        self.assertEqual(self.copied,['SQLite stays local.'])
        self.assertEqual(self.opened[0]['url'],'https://example.org')
    def test_deleted_or_wrong_source_cannot_be_opened_or_copied(self):
        for response in (None,{'project_id':'other','citation_id':'c','text':'private'}):
            self.ready();self.c.source_action('p','c','copy')
            self.reply(response,error='unavailable' if response is None else None)
            self.assertEqual(self.copied,[])
            self.assertIsNone(self.c.view()['source'])
    def test_source_revoked_during_final_status_cannot_escape_to_clipboard(self):
        self.ready();self.c.source_action('p','c','copy')
        self.reply({'project_id':'p','citation_id':'c','text':'SQLite stays local.'})
        self.reply({'policy_revision':4,'service_epoch':'s'})
        self.assertEqual(self.copied,[])
        self.assertIsNone(self.c.view()['packet'])
    def test_validation_error_and_client_failure_are_recoverable(self):
        self.c.submit('é'*1025,'')
        self.assertEqual(self.c.view()['phase'],'error')
        self.c.submit('SQLite','');self.reply(error='unavailable')
        self.assertEqual(self.c.view()['phase'],'error')
        self.c.submit('SQLite','');self.reply({'bad':'packet'})
        self.assertEqual(self.c.view()['phase'],'error')
        self.c.poll([{'type':'error','error':'service stopped'}])
        self.assertIsNone(self.c.view()['packet'])
    def test_controllers_have_distinct_request_ids(self):
        other=AssistantController(lambda:self.client)
        self.c.submit('SQLite','');rid=self.client.calls[-1][2]
        other.open();other.submit('SQLite','')
        self.assertNotEqual(rid,self.client.calls[-1][2])


if __name__=='__main__':unittest.main()
