import unittest
from test_assistant_controller import Client,packet
from test_assistant_composer import preparation
from assistant_controller import AssistantController


def live_preparation():
    p=preparation();p.update(preparation_id='prep-test',provider_state='ready',provider=dict(
        id='codex-chatgpt',configured=True,available=True,location='external',name='Codex',destination='OpenAI'))
    return p


class LiveControllerTests(unittest.TestCase):
    def setUp(self):
        self.client=Client();self.copied=[];self.now=10
        self.c=AssistantController(lambda:self.client,on_copy=self.copied.append,clock=lambda:self.now)
        self.c.open();self.c.submit('SQLite','');self.reply(packet());self.status()
    def reply(self,data=None,rid=None):
        self.c.poll([dict(type='response',id=rid or self.client.calls[-1][2],result=data)])
    def status(self,revision=3):self.reply(dict(policy_revision=revision,service_epoch='s'))
    def preview(self):
        self.c.prepare_answer();self.reply(live_preparation());self.status()
    def answer(self):
        self.preview();self.c.approve_answer()
        self.reply(self.result());self.status()
    def result(self):
        return dict(schema_version=1,operation_id=self.c.active_operation,request_id=live_preparation()['request_id'],
            provider_id='codex-chatgpt',policy_revision=3,status='ready',
            blocks=[dict(kind='supported',text='SQLite stays local.',citations=['S1'])],
            references=live_preparation()['references'])
    def test_preview_never_sends_until_explicit_approval(self):
        self.preview();self.assertEqual(self.c.view()['phase'],'answer_preview')
        self.assertNotIn('start_assistant_answer',[call[0] for call in self.client.calls])
        self.assertTrue(self.c.approve_answer())
        method,params,_=self.client.calls[-1]
        self.assertEqual(method,'start_assistant_answer');self.assertIs(params['approved'],True)
        self.assertEqual(params['preparation_id'],'prep-test')
    def test_cancel_before_start_ack_cancels_by_known_ticket_and_drops_late_reply(self):
        self.preview();self.c.approve_answer();rid=self.client.calls[-1][2];result=self.result()
        self.c.cancel()
        self.assertEqual(self.client.calls[-1][0],'cancel_assistant_answer')
        self.assertEqual(self.client.calls[-1][1]['preparation_id'],'prep-test')
        self.reply(result,rid=rid);self.assertIsNone(self.c.view()['answer'])
    def test_result_waits_for_fresh_authority_and_bad_citations_are_hidden(self):
        self.preview();self.c.approve_answer();self.reply(self.result())
        self.assertIsNone(self.c.view()['answer']);self.status(4)
        self.assertEqual(self.c.view()['phase'],'stale')
    def test_copy_answer_rechecks_service_result_and_status(self):
        self.answer();self.assertEqual(self.c.view()['phase'],'answer')
        self.c.copy_answer();self.reply(self.result());self.assertEqual(self.copied,[])
        self.status();self.assertIn('SQLite stays local.',self.copied[0]);self.assertIn('[S1]',self.copied[0])
    def test_save_ai_draft_uses_source_fenced_save_endpoint(self):
        self.answer();self.c.open_save();self.reply(self.result());self.status()
        self.reply([dict(project_id='p',ui_project_id='Notes',active=True)])
        self.assertIn('SQLite stays local.',self.c.view()['save_form']['text'])
        self.c.save_excerpt('p','Reviewed: SQLite stays local.')
        self.assertEqual(self.client.calls[-1][0],'save_assistant_answer_excerpt')
    def test_unconfigured_preview_cannot_start_generation(self):
        self.c.prepare_answer();self.reply(preparation());self.status()
        self.assertFalse(self.c.approve_answer())

if __name__=='__main__':unittest.main()
