import json
import tempfile
import unittest
from pathlib import Path
from semantic_memory.service import MemoryService,APP


class PrepareServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'memory'
        self.s=MemoryService(self.path,focus_provider=lambda:None)
        self.addCleanup(lambda:self.s.close())
        self.pid=self.owner('enroll',ui_project_id='decision-notes')['project_id']
    def owner(self,method,**params):return self.s.serve_request(self.s.owner_capability,method,params)
    def save(self,request='save-one',text='We chose SQLite because storage stays local.'):
        return self.owner('save_excerpt',project_id=self.pid,payload={
            'request_id':request,'kind':'pasted_excerpt','title':'User-reviewed excerpt','text':text})
    def test_owner_previews_fresh_exact_context_without_configuring_generation(self):
        self.save();p=self.owner('prepare_assistant_answer',question='Why SQLite?')
        self.assertEqual(p['provider_state'],'unconfigured')
        self.assertEqual(p['context']['evidence'][0]['text'],'We chose SQLite because storage stays local.')
        self.assertEqual(p['references'][0]['label'],'S1')
        self.assertLessEqual(len(json.dumps(p).encode()),24576)
        self.assertIsNone(self.s.backend)
    def test_preview_fingerprint_changes_when_explicit_context_changes(self):
        a=self.owner('prepare_assistant_answer',question='Help me',current_text='SQLite backup')
        b=self.owner('prepare_assistant_answer',question='Help me',current_text='SQLite migration')
        self.assertNotEqual(a['request_id'],b['request_id'])
        self.assertEqual(a['context']['current_context']['retained'],False)
        self.assertEqual(a['context']['evidence'],[])
    def test_agent_cannot_prepare_owner_context(self):
        agent=self.owner('connect_agent',client_id='test',project_ids=[self.pid],app_ids=[APP],disclosure_approved=True)
        with self.assertRaises(ValueError):self.s.serve_request(agent['capability'],'prepare_assistant_answer',{'question':'SQLite'})
    def test_explicit_saved_excerpt_survives_service_restart_and_is_not_a_mirror_orphan(self):
        saved=self.save();self.s.close();self.s=MemoryService(self.path,focus_provider=lambda:None)
        p=self.owner('get_assistant_context',question='SQLite')
        self.assertEqual(len(p['evidence']),1)
        detail=self.owner('resolve_citation',project_id=self.pid,citation_id=p['evidence'][0]['citation_id'])
        self.assertEqual(detail['source_id'],saved['source_id'])
    def test_retry_same_explicit_save_is_idempotent_but_revoked_destination_rejects(self):
        a=self.save();b=self.save();self.assertEqual(a['source_id'],b['source_id']);self.assertTrue(b['duplicate'])
        self.owner('revoke_project',project_id=self.pid)
        with self.assertRaises(ValueError):self.save('after-revoke')

if __name__=='__main__':unittest.main()
