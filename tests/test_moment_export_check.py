import json
from pathlib import Path
import tempfile
import unittest

from semantic_memory.assistant_memory_bridge import digest
from scripts.check_moment_export import check_sources


class ExportSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.moments=self.root/'moments';self.moments.mkdir()
        self.record={'id':'fixture.0','digest':{'lines':['Invented source.']}}
        self.path=self.moments/'fixture.jsonl';self.export=self.root/'goals.json'
        self.write()

    def write(self,revision=True):
        self.path.write_text(json.dumps(self.record)+'\n');self.path.chmod(0o600)
        moment={'id':self.record['id']}
        if revision:moment['record_digest']=digest(self.record)
        self.export.write_text(json.dumps({'moments':[moment]}));self.export.chmod(0o600)

    def test_exact_source_check_never_rewrites_either_input(self):
        before=(self.path.read_bytes(),self.export.read_bytes())
        result=check_sources(self.moments,self.export)
        self.assertTrue(result['source_digests_match'])
        self.assertFalse(result['authorization_checked'])
        self.assertEqual(before,(self.path.read_bytes(),self.export.read_bytes()))

    def test_missing_digest_is_not_backfilled_from_current_record(self):
        self.write(False)
        self.assertEqual(check_sources(self.moments,self.export)['missing_digest'],1)
        self.assertNotIn('record_digest',self.export.read_text())

    def test_same_id_edited_source_rejects_stale_purpose_binding(self):
        self.record['digest']['lines']=['Changed source.']
        self.path.write_text(json.dumps(self.record)+'\n')
        self.assertEqual(check_sources(self.moments,self.export)['mismatched_digest'],1)

    def test_unavailable_retained_source_is_rejected(self):
        self.path.unlink()
        self.assertEqual(check_sources(self.moments,self.export)['unavailable_source'],1)

    def test_duplicate_export_identity_is_rejected(self):
        item={'id':'fixture.0','record_digest':digest(self.record)}
        self.export.write_text(json.dumps({'moments':[item,item]}))
        with self.assertRaises(ValueError):check_sources(self.moments,self.export)
