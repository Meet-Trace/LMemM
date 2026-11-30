import unittest
from test_assistant_controller import Client,packet
from assistant_controller import AssistantController


def preparation():
    p=packet()
    return dict(schema_version=1,request_id='answer-'+'a'*64,policy_revision=3,context=p,
                references=[dict(label='S1',project_id='p',citation_id='c')],provider_state='unconfigured')


class ComposerTests(unittest.TestCase):
    def setUp(self):
        self.client=Client();self.c=AssistantController(lambda:self.client);self.c.open()
        self.c.submit('SQLite','');self.reply(packet());self.reply(dict(policy_revision=3,service_epoch='s'))
    def reply(self,result=None,error=None,rid=None):
        self.c.poll([dict(type='response',id=rid or self.client.calls[-1][2],result=result,error=error)])
    def bindings(self):
        self.c.open_save();self.reply([dict(project_id='p',ui_project_id='notes',active=True),
                                      dict(project_id='revoked',ui_project_id='old',active=False)])
    def test_preview_waits_for_fresh_status_and_never_calls_generate(self):
        self.c.prepare_answer();self.assertEqual(self.client.calls[-1][0],'prepare_assistant_answer')
        self.reply(preparation());self.assertIsNone(self.c.view()['preparation'])
        self.reply(dict(policy_revision=3,service_epoch='s'))
        self.assertEqual(self.c.view()['phase'],'answer_preview')
        self.assertEqual(self.c.view()['preparation']['provider_state'],'unconfigured')
        self.assertNotIn('generate',[call[0] for call in self.client.calls])
    def test_preview_revocation_or_edit_discards_pending_response(self):
        self.c.prepare_answer();self.reply(preparation());self.reply(dict(policy_revision=4,service_epoch='s'))
        self.assertIsNone(self.c.view()['preparation'])
        self.c.submit('SQLite','');self.reply(packet(4));self.reply(dict(policy_revision=4,service_epoch='s'))
        self.c.prepare_answer();rid=self.client.calls[-1][2];self.c.set_inputs('Other','')
        self.reply(preparation(),rid=rid);self.assertIsNone(self.c.view()['preparation'])
    def test_bad_reference_mapping_is_not_shown(self):
        self.c.prepare_answer();p=preparation();p['references'][0]['citation_id']='invented'
        self.reply(p);self.assertEqual(self.c.view()['phase'],'error')
    def test_save_requires_reviewed_text_and_an_existing_active_destination(self):
        self.bindings();self.assertEqual(self.c.view()['phase'],'save_editing')
        self.assertEqual([b['project_id'] for b in self.c.view()['save_form']['bindings']],['p'])
        self.assertFalse(self.c.save_excerpt('revoked','Decision'))
        self.assertFalse(self.c.save_excerpt('p',''))
        self.assertTrue(self.c.save_excerpt('p','We chose SQLite.'))
        method,params,_=self.client.calls[-1]
        self.assertEqual(method,'save_excerpt');self.assertEqual(params['payload']['kind'],'pasted_excerpt')
        self.assertEqual(params['payload']['text'],'We chose SQLite.')
        self.reply(dict(source_id='saved-one',project_id='p',duplicate=False))
        self.assertEqual(self.c.view()['phase'],'saved');self.assertIsNone(self.c.view()['packet'])
    def test_uncertain_save_retry_reuses_id_but_changed_text_gets_a_new_id(self):
        self.bindings();self.c.save_excerpt('p','Original');first=self.client.calls[-1][1]['payload']['request_id']
        self.reply(error='unavailable');self.assertEqual(self.c.view()['phase'],'save_error')
        self.c.save_excerpt('p','Original');self.assertEqual(self.client.calls[-1][1]['payload']['request_id'],first)
        self.reply(error='unavailable');self.c.save_excerpt('p','Edited')
        self.assertNotEqual(self.client.calls[-1][1]['payload']['request_id'],first)
    def test_cancel_does_not_claim_to_undo_an_already_submitted_save(self):
        self.bindings();self.c.save_excerpt('p','Decision');self.c.cancel()
        self.assertEqual(self.c.view()['phase'],'saving')
        rid=self.client.calls[-1][2];self.c.close();self.reply(dict(source_id='saved-one',project_id='p'),rid=rid)
        self.assertEqual(self.c.view()['phase'],'idle');self.assertIsNone(self.c.view()['save_form'])
    def test_no_enabled_project_has_no_implicit_enrollment(self):
        self.c.open_save();self.reply([])
        self.assertEqual(self.c.view()['save_form']['bindings'],[])
        self.assertFalse(self.c.save_excerpt('new','Decision'))
        self.assertNotIn('enroll',[call[0] for call in self.client.calls])
    def test_service_crash_keeps_uncertain_save_identity_for_retry_after_restart(self):
        self.bindings();self.c.save_excerpt('p','Decision')
        first=self.client.calls[-1][1]['payload']['request_id']
        self.c.poll([dict(type='error',error='service stopped')])
        self.assertEqual(self.c.view()['phase'],'save_error')
        self.c.save_excerpt('p','Decision')
        self.assertEqual(self.client.calls[-1][1]['payload']['request_id'],first)
        self.c.poll([dict(type='ready')])
        self.reply(dict(source_id='saved-one',project_id='p',duplicate=True))
        self.assertEqual(self.c.view()['phase'],'saved')

if __name__=='__main__':unittest.main()
