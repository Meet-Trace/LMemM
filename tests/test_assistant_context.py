"""Provider-free assistant context uses real SQLite evidence and server-owned grants."""
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

from memory_helpers import make_memory_fixture, memory_source, APP, AT
from semantic_memory import assistant_context as ac
from semantic_memory.chunks import index_source
from semantic_memory.contracts import SourceScope
from semantic_memory.grants import authorize, enroll_grant, revoke_grant
from semantic_memory.project_scope import bind_project
from semantic_memory.retention import delete_sources
from semantic_memory.service import MemoryService
from test_memory_index_worker import FakeEmbedder
from semantic_memory import vector_index, index_worker


class AssistantContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store,self.roots,self.policy=make_memory_fixture(self.tmp.name,3)
        self.addCleanup(self.store.close)
        self.bindings=[bind_project(self.store,str(i),root,AT) for i,root in enumerate(self.roots)]
        self.pids=[b.project_id for b in self.bindings]
        self.grant=enroll_grant(self.store,'assistant-test',set(self.pids[:2]),SourceScope(frozenset({APP})))
        self.ctx=authorize(self.store,self.grant.id,self.pids[0])

    def note(self,sid,p,text,**kwargs):
        result=self.store.ingest(memory_source(sid,self.roots[p],text,origin_type='user_note',**kwargs),self.policy)
        index_source(self.store,sid)
        return result.occurrence_ids[0]

    def packet(self,question='Why SQLite?',**kwargs):
        result=ac.retrieve(self.store,None,self.ctx,question,**kwargs)
        return json.loads(ac.serialize(self.store,self.ctx,result))

    def test_recalls_exact_saved_decision_across_authorized_projects(self):
        a=self.note('choice',0,'We chose SQLite because the data stays on this Mac.')
        b=self.note('other',1,'SQLite supports our offline workflow.')
        self.note('secret',2,'SQLite SECRET_UNAUTHORIZED_PROJECT')
        packet=self.packet()
        self.assertEqual({e['citation_id'] for e in packet['evidence']},{a,b})
        self.assertEqual(packet['status'],'ready')
        self.assertIn('We chose SQLite because the data stays on this Mac.',[e['text'] for e in packet['evidence']])
        self.assertNotIn('SECRET_UNAUTHORIZED_PROJECT',json.dumps(packet))

    def test_source_scope_still_filters_inside_an_authorized_project(self):
        from semantic_memory.intentional_sources import save_intentional
        save_intentional(self.store,self.pids[0],{'request_id':'other-app','kind':'native_note',
            'text':'SQLite HIDDEN_OTHER_APP'})
        self.ctx=authorize(self.store,self.grant.id,self.pids[0])
        self.assertEqual(self.packet()['evidence'],[])

    def test_explicit_current_context_drives_generic_question_without_being_saved(self):
        oid=self.note('choice',1,'SQLite was selected for local storage.')
        before=self.store.connection.total_changes
        packet=self.packet('Help me with this',current_text='SQLite database migration')
        self.assertEqual(packet['evidence'][0]['citation_id'],oid)
        self.assertEqual(packet['current_context'],{'text':'SQLite database migration','origin':'explicit_input','retained':False})
        self.assertEqual(self.store.connection.total_changes,before)

    def test_no_history_and_no_authorized_projects_remain_useful(self):
        self.assertEqual(self.packet(current_text='SQLite migration')['status'],'no_history')
        r=ac.retrieve(self.store,None,None,'Explain this',current_text='Some supplied context')
        p=json.loads(ac.serialize(self.store,None,r))
        self.assertEqual(p['status'],'no_history')
        self.assertEqual(p['evidence'],[])
        self.assertEqual(p['current_context']['text'],'Some supplied context')

    def test_empty_or_only_generic_question_needs_context(self):
        for q in ('','Help me with this'):
            with self.subTest(q=q):
                p=self.packet(q)
                self.assertEqual(p['status'],'needs_context')
                self.assertEqual(p['evidence'],[])

    def test_preferred_project_prioritizes_but_never_expands_authority(self):
        self.note('one',0,'SQLite local decision.')
        self.note('two',1,'SQLite other decision.')
        self.assertEqual(self.packet(preferred_project_id=self.pids[1])['evidence'][0]['project_id'],self.pids[1])
        with self.assertRaises(ValueError):self.packet(preferred_project_id=self.pids[2])

    def test_revoked_or_stale_grant_fails_even_with_no_matches(self):
        revoke_grant(self.store,self.grant.id)
        with self.assertRaises(ValueError):self.packet('no matches')

    def test_delete_or_revoke_after_retrieval_prevents_serialization(self):
        self.note('one',0,'SQLite local decision.')
        r=ac.retrieve(self.store,None,self.ctx,'SQLite')
        delete_sources(self.store,{'one'})
        with self.assertRaises(ValueError):ac.serialize(self.store,self.ctx,r)
        self.ctx=authorize(self.store,self.grant.id,self.pids[0])
        r=ac.retrieve(self.store,None,self.ctx,'SQLite')
        revoke_grant(self.store,self.grant.id)
        with self.assertRaises(ValueError):ac.serialize(self.store,self.ctx,r)

    def test_packet_is_bounded_by_removing_whole_evidence_items(self):
        for i in range(10):self.note('big'+str(i),i%2,'SQLite '+str(i)+' '+('évidence '*600))
        r=ac.retrieve(self.store,None,self.ctx,'SQLite',current_text='x'*8192,limit=10)
        raw=ac.serialize(self.store,self.ctx,r);p=json.loads(raw)
        self.assertLessEqual(len(raw),16384)
        self.assertTrue(p['coverage']['packet_truncated'])
        for e in p['evidence']:
            original=self.store.connection.execute('SELECT text FROM memory_chunks WHERE id=?',(e['chunk_id'],)).fetchone()[0]
            self.assertEqual(e['text'],original)

    def test_input_limits_reject_invalid_data_without_echoing_content(self):
        for kwargs in ({'question':'é'*1025},{'question':'fine','current_text':'é'*4097},
                       {'question':'secret\x00value'},{'question':123},{'question':'fine','limit':True},
                       {'question':'fine','current_text':{}}):
            with self.subTest(kwargs=list(kwargs)):
                with self.assertRaises(ValueError) as cm:ac.retrieve(self.store,None,self.ctx,**kwargs)
                self.assertNotIn('secret',str(cm.exception))

    def test_large_explicit_context_builds_a_valid_bounded_search_seed(self):
        for token in ('a'*100, 'é'*50):
            with self.subTest(token_type='ascii' if token[0]=='a' else 'unicode'):
                text=' '.join(token+str(i) for i in range(32))
                packet=self.packet('Help me with this',current_text=text)
                self.assertEqual(packet['status'],'no_history')
                self.assertEqual(packet['current_context']['text'],text)

    def test_hybrid_revocation_during_embedding_discards_the_entire_packet(self):
        self.note('one',0,'SQLite local decision.')
        backend=FakeEmbedder();gen=vector_index.begin_generation(self.store,backend.manifest)
        worker=index_worker.IndexWorker(self.store,backend)
        while worker.run_one():pass
        vector_index.activate_generation(self.store,gen)
        backend.on_embed=lambda:revoke_grant(self.store,self.grant.id)
        with self.assertRaises(ValueError):ac.retrieve(self.store,backend,self.ctx,'SQLite')


class AssistantServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.service=MemoryService(Path(self.tmp.name)/'memory',focus_provider=lambda:None)
        self.addCleanup(self.service.close)

    def owner(self,method,**kwargs):return self.service.serve_request(self.service.owner_capability,method,kwargs)

    def test_owner_can_get_context_without_a_project_picker(self):
        b=self.owner('enroll',ui_project_id='notes')
        self.owner('save_excerpt',project_id=b['project_id'],payload={'request_id':'choice','kind':'pasted_excerpt','text':'We chose SQLite because it stays local.'})
        p=self.owner('get_assistant_context',question='Why SQLite?',current_text='SQLite storage')
        self.assertEqual(p['status'],'ready')
        self.assertIn('SQLite',p['evidence'][0]['text'])
        self.assertEqual(self.owner('resolve_citation',project_id=p['evidence'][0]['project_id'],citation_id=p['evidence'][0]['citation_id'])['text'],p['evidence'][0]['text'])

    def test_local_source_resolution_supplies_only_owner_authorized_root(self):
        root=Path(self.tmp.name)/'workspace';root.mkdir()
        b=self.owner('enroll',ui_project_id='local',root=str(root))
        self.owner('save_excerpt',project_id=b['project_id'],payload={
            'request_id':'root-check','kind':'pasted_excerpt','text':'SQLite root authority.'})
        entry=self.owner('get_assistant_context',question='SQLite')['evidence'][0]
        detail=self.owner('resolve_citation',project_id=b['project_id'],citation_id=entry['citation_id'])
        self.assertEqual(detail['workspace_root'],str(root.resolve()))

    def test_owner_without_enrollment_gets_no_history(self):
        p=self.owner('get_assistant_context',question='Explain this',current_text='Some explicit text')
        self.assertEqual(p['status'],'no_history')

    def test_agent_cannot_use_owner_assistant_route(self):
        b=self.owner('enroll',ui_project_id='notes')
        agent=self.owner('connect_agent',client_id='agent',project_ids=[b['project_id']],app_ids=[APP],disclosure_approved=True)
        with self.assertRaises(ValueError):self.service.serve_request(agent['capability'],'get_assistant_context',{'question':'SQLite'})


if __name__=='__main__':unittest.main()
