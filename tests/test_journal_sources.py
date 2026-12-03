import json
from pathlib import Path
import tempfile
import unittest
from semantic_memory.service import MemoryService


class JournalSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name);self.journal=self.base/'memory/memory.json';self.journal.parent.mkdir()
        self.items=[dict(id='zoho',project_id='zoho',title='Zoho mail setup',app='Safari',notes=[],
            content={'excerpts':[dict(id='a',text='Zoho mail uses the mx.zoho.com MX record.',first_seen='2026-11-01T12:00:00+00:00',last_seen='2026-11-01T12:00:00+00:00',source={'app':'Safari','url':'https://example.org/zoho'})]})]
        self.write();self.now=1796000000
        self.service=MemoryService(self.base/'project-memory',focus_provider=lambda:None,clock=lambda:self.now)
        self.addCleanup(lambda:self.service.close())
        self.pid=self.call('enroll',ui_project_id='zoho')['project_id']
    def write(self):self.journal.write_text(json.dumps({'items':self.items}));self.journal.chmod(0o600)
    def call(self,method,**params):return self.service.serve_request(self.service.owner_capability,method,params)
    def preview(self):return self.call('preview_journal_sources',project_id=self.pid)
    def commit(self,preview=None,follow=False):
        return self.call('import_journal_sources',project_id=self.pid,ticket=(preview or self.preview())['ticket'],approved=True,follow_future=follow)
    def retrieve(self):return self.call('get_assistant_context',question='Zoho mail')
    def test_explicit_preview_import_retrieves_exact_retained_source(self):
        self.assertEqual(self.retrieve()['evidence'],[])
        preview=self.preview();self.assertEqual(preview['entries'][0]['text'],'Zoho mail uses the mx.zoho.com MX record.')
        self.assertEqual(self.retrieve()['evidence'],[])
        self.commit(preview);packet=self.retrieve();self.assertEqual(len(packet['evidence']),1)
        self.assertEqual(packet['evidence'][0]['text'],'Zoho mail uses the mx.zoho.com MX record.')
        self.assertIn('2026-11-01',packet['evidence'][0]['title'])
    def test_import_rejects_changed_snapshot_and_missing_approval(self):
        preview=self.preview()
        with self.assertRaises(ValueError):self.call('import_journal_sources',project_id=self.pid,ticket=preview['ticket'],approved=False,follow_future=False)
        self.items[0]['content']['excerpts'][0]['text']='Changed Zoho mail record.';self.write()
        with self.assertRaises(ValueError):self.commit(preview)
        self.assertEqual(self.retrieve()['evidence'],[])
    def test_removed_or_moved_journal_source_revokes_prepared_context(self):
        self.commit();prepared=self.call('prepare_assistant_answer',question='Zoho mail')
        self.items[0]['project_id']='other';self.write()
        self.assertEqual(self.retrieve()['evidence'],[])
        self.assertEqual(self.service.store.count('sources'),0)
    def test_source_deletion_cannot_be_undone_by_sync_or_import_retry(self):
        self.commit();sid=self.retrieve()['evidence'][0]['citation_id']
        source=self.service.store.connection.execute('SELECT source_id FROM occurrences WHERE id=?',(sid,)).fetchone()[0]
        self.call('delete_saved_source',source_id=source)
        self.service.journal_sources.sync();self.commit()
        self.assertEqual(self.retrieve()['evidence'],[])
    def test_future_capture_requires_opt_in_and_post_gate_proof(self):
        self.commit(follow=True)
        from datetime import datetime,timezone
        self.now+=2;at=datetime.fromtimestamp(self.now,timezone.utc).isoformat()
        e=dict(id='b',text='Zoho mail SPF includes zoho.com.',first_seen=at,last_seen=at,source={'app':'Safari'})
        self.items[0]['content']['excerpts'].append(e);self.write()
        self.service.journal_sources.sync();self.assertEqual(self.service.store.count('sources'),1)
        e['memory_capture']={'allowed':True,'at':e['last_seen'],'bundle_id':'com.apple.Safari','private':False};self.write()
        self.service.journal_sources.sync();self.assertEqual(self.service.store.count('sources'),2)
    def test_missing_authority_clears_imported_evidence_and_restart_keeps_fences(self):
        self.commit();self.service.close();self.service=MemoryService(self.base/'project-memory',focus_provider=lambda:None,clock=lambda:self.now)
        self.assertEqual(len(self.retrieve()['evidence']),1)
        self.journal.unlink();self.assertEqual(self.retrieve()['evidence'],[])
    def test_final_output_fence_notices_removal_without_another_retrieval(self):
        self.commit();ctx,context=self.service._assistant_context('Zoho mail')
        self.journal.unlink()
        from semantic_memory.assistant_context import serialize
        with self.assertRaises(ValueError):serialize(self.service.store,ctx,context)
    def test_wrong_project_and_paused_import_cannot_create_sources(self):
        preview=self.preview();other=self.call('enroll',ui_project_id='other')['project_id']
        with self.assertRaises(ValueError):self.call('import_journal_sources',project_id=other,ticket=preview['ticket'],approved=True,follow_future=True)
        self.call('pause')
        with self.assertRaises(ValueError):self.preview()
        self.assertEqual(self.service.store.count('sources'),0)
    def test_future_work_is_not_added_without_opt_in(self):
        self.commit();self.now+=2
        from datetime import datetime,timezone
        at=datetime.fromtimestamp(self.now,timezone.utc).isoformat()
        self.items[0]['content']['excerpts'].append(dict(id='new',text='Zoho mail verification is pending.',first_seen=at,source={},memory_capture={'allowed':True,'at':at,'bundle_id':'com.apple.Safari','private':False}))
        self.write();self.service.journal_sources.sync();self.assertEqual(self.service.store.count('sources'),1)
    def test_private_marker_clears_derived_source_before_output(self):
        self.commit();e=self.items[0]['content']['excerpts'][0]
        e['memory_capture']={'allowed':True,'at':e['first_seen'],'bundle_id':'com.apple.Safari','private':True};self.write()
        self.assertEqual(self.retrieve()['evidence'],[])
    def test_project_name_finds_source_without_name_in_its_body(self):
        (self.journal.parent/'projects.json').write_text(json.dumps({'projects':{'zoho':{'name':'Zoho Email Stuff'}}}))
        self.items[0]['title']='DNS configuration'
        self.items[0]['content']['excerpts'][0]['text']='The MX priority is ten and SPF verification is pending.';self.write()
        self.commit();packet=self.retrieve()
        self.assertEqual(len(packet['evidence']),1)
        self.assertEqual(packet['evidence'][0]['text'],'The MX priority is ten and SPF verification is pending.')
