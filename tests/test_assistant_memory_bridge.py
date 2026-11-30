"""Bridge joins real retained Moments to existing authorized SQLite evidence."""
import dataclasses
import hashlib
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from memory_helpers import make_memory_fixture, memory_source, APP, AT
from semantic_memory import assistant_context as ac
from semantic_memory.chunks import index_source
from semantic_memory.contracts import SourceScope
from semantic_memory.grants import authorize, enroll_grant
from semantic_memory.project_scope import bind_project
from semantic_memory.retention import delete_sources
from semantic_memory.assistant_answer import prepare_answer
from moments import Moment


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.store,self.roots,self.policy=make_memory_fixture(self.tmp.name,2)
        self.addCleanup(self.store.close)
        self.bindings=[bind_project(self.store,str(i),root,AT) for i,root in enumerate(self.roots)]
        self.pids=[b.project_id for b in self.bindings]
        grant=enroll_grant(self.store,'native-owner',self.pids[:1],SourceScope(frozenset({APP})))
        self.ctx=authorize(self.store,grant.id,self.pids[0])
        self.directory=self.base/'moments';self.directory.mkdir(mode=0o700)
        self.export=self.base/'assistant-moment-goals.json'
        self.records=[];self.now=time.time()

    def add(self,n=0,project=0,text='Friday export is local.',locator=None):
        t=self.now+n*100
        at=datetime.fromtimestamp(t+1,timezone.utc).isoformat()
        source=dataclasses.replace(memory_source('source'+str(n),self.roots[project],text),at=at)
        if locator:source=dataclasses.replace(source,artifact_locator=locator)
        result=self.store.ingest(source,self.policy);index_source(self.store,result.source_id)
        vid=f'v{int(t)}-{n+1}'
        moment=Moment(vid+'.0',vid,0,t,t+60,'item'+str(n),app='VS Code',bundle_id=APP,
            kind='code_file',target=source.artifact_locator,ref='VS Code|code_file|'+source.artifact_locator,n_frames=5,
            digest={'terms':['export'],'identifiers':[],'lines':[text],'text_hash':'fixture'})
        self.records.append(moment.to_dict());self.write()
        return result

    def write(self):
        path=self.directory/'2026-11-30.jsonl'
        path.write_text(''.join(json.dumps(r)+'\n' for r in self.records));path.chmod(0o600)

    def purposes(self,groups=None):
        def record_digest(r):return hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        self.export.write_text(json.dumps({'moments':[{'id':r['id'],'record_digest':record_digest(r)} for r in self.records],
            'models':{'fixture (purpose)':{'groups':groups or [list(range(len(self.records)))],
                'goals':[{'moment_id':r['id'],'goal':'Recover quasar releases safely'} for r in self.records]}}}))
        self.export.chmod(0o600)

    def attach(self):
        try:from semantic_memory.assistant_memory_bridge import MomentBridge
        except ModuleNotFoundError:self.fail('The approved Moment bridge is not implemented')
        self.store.assistant_memory_bridge=MomentBridge(self.directory,self.export)

    def retrieve(self,query='quasar'):
        return ac.retrieve(self.store,None,self.ctx,query)

    def test_purpose_query_discovers_exact_source_and_chain_without_ingestion(self):
        result=self.add();self.purposes();self.attach();before=self.store.connection.total_changes
        packet=json.loads(ac.serialize(self.store,self.ctx,self.retrieve()))
        self.assertEqual(packet['status'],'ready')
        e=packet['evidence'][0];chain=e['memory_chain']
        self.assertEqual(e['citation_id'],result.occurrence_ids[0])
        self.assertEqual(chain['moment_id'],self.records[0]['id'])
        self.assertEqual(chain['project_id'],self.pids[0])
        self.assertEqual(chain['purpose'],'Recover quasar releases safely')
        self.assertTrue(chain['purpose_inferred']);self.assertIn('snapshot',chain['identity_scope'])
        request=prepare_answer(self.store,self.ctx,self.retrieve())
        self.assertIn(chain['purpose'],request.request.data_json)
        self.assertEqual(self.store.connection.total_changes,before)

    def test_unauthorized_group_member_does_not_leak_purpose(self):
        self.add();self.add(1,1);self.purposes();self.attach()
        packet=json.loads(ac.serialize(self.store,self.ctx,self.retrieve()))
        self.assertNotIn('Recover quasar',json.dumps(packet));self.assertEqual(packet['evidence'],[])

    def test_same_locator_without_exact_retained_text_never_links(self):
        self.add();self.records[0]['digest']['lines']=['Unretained claim about quasar'];self.write()
        self.purposes();self.attach()
        self.assertEqual(self.retrieve().evidence,())

    def test_moment_edit_or_forget_invalidates_prepared_context(self):
        self.add();self.purposes();self.attach();context=self.retrieve()
        self.records[0]['window']='changed';self.write()
        with self.assertRaises(ValueError):ac.serialize(self.store,self.ctx,context)
        self.records=[];self.write()
        with self.assertRaises(ValueError):ac.serialize(self.store,self.ctx,context)

    def test_source_deletion_keeps_existing_revocation_fence(self):
        source=self.add();self.purposes();self.attach();context=self.retrieve()
        delete_sources(self.store,{source.source_id})
        with self.assertRaises(ValueError):ac.serialize(self.store,self.ctx,context)

    def test_missing_purpose_keeps_ordinary_retrieval_and_honest_chain(self):
        self.add();self.attach()
        packet=json.loads(ac.serialize(self.store,self.ctx,self.retrieve('Friday')))
        self.assertEqual(packet['status'],'ready')
        self.assertIsNone(packet['evidence'][0]['memory_chain']['purpose'])

    def test_symlink_or_malformed_export_fails_closed_for_purpose(self):
        self.add();self.purposes();self.attach()
        self.export.write_text('{broken')
        self.assertEqual(self.retrieve().evidence,())
        self.export.unlink();other=self.base/'elsewhere';other.write_text('{}');self.export.symlink_to(other)
        self.assertEqual(self.retrieve().evidence,())

    def test_group_reindexing_is_resolved_against_export_not_current_file_order(self):
        self.add();self.add(1);self.purposes();self.attach()
        first=json.loads(ac.serialize(self.store,self.ctx,self.retrieve()))['evidence'][0]['memory_chain']
        self.records.reverse();self.write()
        second=json.loads(ac.serialize(self.store,self.ctx,self.retrieve()))['evidence'][0]['memory_chain']
        self.assertEqual(first['activity_id'],second['activity_id'])
        self.assertNotEqual(first['snapshot_revision'],second['snapshot_revision'])

    def test_purpose_candidate_beyond_ten_primary_results_is_discovered(self):
        self.add();self.purposes();self.attach()
        for n in range(20):
            source=memory_source('noise'+str(n),self.roots[0],'quasar '*30)
            self.store.ingest(source,self.policy);index_source(self.store,source.source_id)
        packet=json.loads(ac.serialize(self.store,self.ctx,self.retrieve('quasar releases')))
        self.assertEqual(packet['evidence'][0]['memory_chain']['moment_id'],self.records[0]['id'])

    def test_retention_expiry_changes_revision_without_rewriting_files(self):
        self.add();self.purposes();self.attach();context=self.retrieve()
        self.store.assistant_memory_bridge.clock=lambda:self.now+49*3600
        with self.assertRaises(ValueError):ac.serialize(self.store,self.ctx,context)

    def test_revised_moment_does_not_inherit_stale_exported_purpose(self):
        self.add();self.purposes();self.attach()
        self.records[0]['window']='revised under the same ID';self.write()
        self.assertEqual(self.retrieve('quasar').evidence,())

    def test_export_without_exact_content_revision_cannot_supply_purpose(self):
        self.add();self.purposes();self.attach()
        value=json.loads(self.export.read_text());value['moments'][0].pop('record_digest')
        self.export.write_text(json.dumps(value))
        self.assertEqual(self.retrieve('quasar').evidence,())


class BridgeHeartbeatTests(unittest.TestCase):
    def test_upstream_deletion_clears_visible_output_on_heartbeat(self):
        from test_assistant_controller import ControllerTests,packet
        fixture=ControllerTests();fixture.setUp()
        try:
            fixture.c.submit('SQLite');value=dict(packet(),coverage={'memory_bridge_revision':'before'})
            fixture.reply(value)
            fixture.reply(dict(policy_revision=3,service_epoch='epoch',memory_bridge_revision='before'))
            self.assertEqual(fixture.c.phase,'ready')
            fixture.now+=2;fixture.c.poll([])
            fixture.reply(dict(policy_revision=3,service_epoch='epoch',memory_bridge_revision='after'))
            self.assertEqual(fixture.c.phase,'stale');self.assertIsNone(fixture.c.packet)
        finally:fixture.doCleanups()


if __name__=='__main__':unittest.main()
