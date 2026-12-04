"""Packaging changes a separate fixture bundle and preserves its donor."""
import hashlib
import json
import plistlib
import sys
import subprocess
from unittest import mock
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_v2_capture_pilot as builder

class PilotBuild(unittest.TestCase):
    def fixture(self, root):
        runtime = root / 'Trace.app'
        resources = runtime / 'Contents/Resources';resources.mkdir(parents=True)
        (runtime / 'Contents/MacOS').mkdir()
        (runtime / 'Contents/MacOS/Trace').write_bytes(b'fixture-native-runtime')
        (resources / 'standalone.json').write_text('{}')
        (resources / 'app_main.py').write_text('raise SystemExit("original")')
        (runtime / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'com.adityakhuntia.lmemm', 'CFBundleExecutable': 'Trace'}))
        producer = root / 'source';(producer / 'trace_v2').mkdir(parents=True)
        (producer / 'trace_v2/__init__.py').write_text('VERSION = "fixture"\n')
        (producer / 'scripts').mkdir()
        (producer / 'scripts/v2_capture_pilot.py').write_text('def main(): return 0\n')
        return runtime,producer
    def test_separate_bundle_has_unique_identity_and_exact_engine_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime,source=self.fixture(root)
            before=(runtime/'Contents/Resources/app_main.py').read_bytes()
            result=builder.stage_bundle(runtime,source,root/'Trace V2 Capture.app',source_revision='fixture-head')
            info=plistlib.loads((result/'Contents/Info.plist').read_bytes())
            self.assertEqual(info['CFBundleIdentifier'],'com.meettrace.v2.capture-pilot')
            self.assertEqual(info['CFBundleDisplayName'],'Trace V2 Capture')
            self.assertEqual((runtime/'Contents/Resources/app_main.py').read_bytes(),before)
            manifest=json.loads((result/'Contents/Resources/v2-pilot-build.json').read_text())
            self.assertEqual(manifest['engine_sha256']['__init__.py'],hashlib.sha256(b'VERSION = "fixture"\n').hexdigest())
            self.assertEqual(manifest['source_revision'],'fixture-head')
    def test_runtime_with_an_existing_producer_leaves_no_partial_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime,source=self.fixture(root)
            (runtime/'Contents/Resources/trace_v2').mkdir()
            target=root/'pilot.app'
            with self.assertRaises(ValueError):builder.stage_bundle(runtime,source,target,source_revision='fixture')
            self.assertFalse(target.exists())

    def test_untracked_engine_code_cannot_claim_the_pinned_producer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime,source=self.fixture(root)
            subprocess.run(['git','init','-q'],cwd=source,check=True)
            subprocess.run(['git','add','trace_v2'],cwd=source,check=True)
            subprocess.run(['git','-c','user.name=Fixture','-c','user.email=fixture@example.invalid',
                            'commit','-qm','Fixture producer'],cwd=source,check=True)
            revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip()
            with mock.patch.object(builder,'PRODUCER',revision):
                self.assertTrue(builder.verify_producer(source))
                (source/'trace_v2/untracked.py').write_text('unexpected code')
                with self.assertRaises(ValueError):builder.verify_producer(source)

    def test_existing_destination_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime,source=self.fixture(root);target=root/'existing';target.mkdir()
            (target/'keep').write_text('preserve')
            with self.assertRaises(FileExistsError):builder.stage_bundle(runtime,source,target,source_revision='fixture')
            self.assertEqual((target/'keep').read_text(),'preserve')
    def test_symlinked_engine_source_is_refused_before_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime,source=self.fixture(root)
            (source/'outside').write_text('not engine source')
            (source/'trace_v2/escape.py').symlink_to(source/'outside')
            with self.assertRaises(ValueError):builder.stage_bundle(runtime,source,root/'pilot.app',source_revision='fixture')
            self.assertFalse((root/'pilot.app').exists())
    def test_wrong_producer_identity_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime,source=self.fixture(root)
            target=builder.stage_bundle(runtime,source,root/'pilot.app',source_revision='fixture')
            file=target/'Contents/Resources/v2-pilot-build.json'
            manifest=json.loads(file.read_text());manifest['producer_revision']='other-producer'
            file.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):builder.verify_sources(target)

    def test_source_edit_is_detected_by_bundle_provenance_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime,source=self.fixture(root)
            target=builder.stage_bundle(runtime,source,root/'pilot.app',source_revision='fixture')
            self.assertTrue(builder.verify_sources(target))
            (target/'Contents/Resources/trace_v2/__init__.py').write_text('changed')
            with self.assertRaises(ValueError):builder.verify_sources(target)

if __name__=='__main__':unittest.main()
