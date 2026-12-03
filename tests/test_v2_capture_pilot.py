"""Pilot fences exercise the real producer pipeline without capturing a real screen."""
import json
import math
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
import v2_capture_pilot as pilot
from trace_v2.observations import Context, ScreenshotCapture
from trace_v2.observations.events import EventBuffer
from trace_v2.observations.pipeline import build_draft

APP = 'com.apple.TextEdit'

class Source:
    capture_version = 'macos-capture/1'
    screenshot_scope = 'front_app'
    def __init__(self):
        self.calls = []
        self.ocr = Reader(self.calls, 'ocr')
        self.accessibility = Reader(self.calls, 'accessibility')
    def context(self):
        self.calls.append('context')
        return Context({'bundle_id': APP, 'pid': 7}, {'title': 'Controlled note'}, {})
    def secure_input(self):
        return False
    def screenshot(self):
        self.calls.append('screenshot')
        return ScreenshotCapture(b'fixture-png', 'png', 100, 100, 1000, 'front_app')

class Reader:
    version = 'fixture/1'
    def __init__(self, calls, name):
        self.calls, self.name = calls, name
    def read(self, *args):
        self.calls.append(self.name)
        return {'text': 'Controlled note'}, 'Controlled note'

class PilotPaths(unittest.TestCase):
    def test_session_is_new_private_and_stays_inside_pilot_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'pilot'
            path = pilot.prepare_session('session-01', 30, {'screen_recording': True, 'accessibility': True}, True, root=root)
            self.assertEqual(path, root / 'session-01')
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
            with self.assertRaises(FileExistsError):
                pilot.prepare_session('session-01', 30, {'screen_recording': True, 'accessibility': True}, True, root=root)
    def test_bad_duration_and_paths_never_create_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'pilot'
            for name in ('../legacy', '/tmp/elsewhere', '.', 'a/b', 'a' * 81):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    pilot.prepare_session(name, 30, {'screen_recording': True, 'accessibility': True}, True, root=root)
            for duration in (0, 9, 301, math.inf, math.nan):
                with self.subTest(duration=duration), self.assertRaises(ValueError):
                    pilot.prepare_session('valid', duration, {'screen_recording': True, 'accessibility': True}, True, root=root)
            self.assertFalse(root.exists())
    def test_denied_unknown_or_active_legacy_prevents_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'pilot'
            for facts, idle in (({}, True), ({'screen_recording': True}, True),
                                ({'screen_recording': True, 'accessibility': False}, True),
                                ({'screen_recording': True, 'accessibility': True}, False)):
                with self.assertRaises(PermissionError):
                    pilot.prepare_session('blocked', 30, facts, idle, root=root)
            self.assertFalse(root.exists())
    def test_symlinked_root_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'target'; target.mkdir()
            root = Path(tmp) / 'link'; root.symlink_to(target)
            with self.assertRaises(ValueError):
                pilot.prepare_session('session', 30, {'screen_recording': True, 'accessibility': True}, True, root=root)
            self.assertEqual(list(target.iterdir()), [])

class LegacyState(unittest.TestCase):
    def test_live_legacy_requires_matching_manual_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.trace.pid').write_text('42')
            status = root / '.trace.status.json'
            self.assertFalse(pilot.legacy_idle([root], alive=lambda pid: True))
            status.write_text(json.dumps({'pid': 42, 'paused': True}))
            self.assertTrue(pilot.legacy_idle([root], alive=lambda pid: True))
            for doc in ({'pid': 42, 'paused': False}, {'pid': 41, 'paused': True}, {'pid': 42, 'paused': 1}):
                status.write_text(json.dumps(doc))
                self.assertFalse(pilot.legacy_idle([root], alive=lambda pid: True))
            self.assertTrue(pilot.legacy_idle([root], alive=lambda pid: False))

class CaptureFences(unittest.TestCase):
    def wrap(self, source, front=None, facts=None, idle=None):
        return pilot.RestrictedSources(source, front or (lambda: {'bundle_id': APP, 'pid': 7}),
            facts or (lambda: {'screen_recording': True, 'accessibility': True}), idle or (lambda: True))
    def draft(self, sources):
        return build_draft(sources, EventBuffer(start_ns=0), 'pilot:test', clock_ns=lambda: 1000)[0]
    def test_allowed_app_uses_actual_producer_readers(self):
        source = Source(); draft = self.draft(self.wrap(source))
        self.assertFalse(draft.privacy['withheld'])
        self.assertEqual(source.calls, ['context', 'screenshot', 'ocr', 'accessibility'])
    def test_other_apps_denied_before_metadata_pixels_or_text(self):
        source = Source(); wrapped = self.wrap(source, front=lambda: {'bundle_id': 'com.apple.Safari', 'pid': 8})
        draft = self.draft(wrapped)
        self.assertTrue(draft.privacy['withheld'])
        self.assertEqual(source.calls, [])
        self.assertEqual(draft.context.window, {})
    def test_app_switch_after_context_is_withheld(self):
        states = iter([{'bundle_id': APP, 'pid': 7}, {'bundle_id': 'com.apple.Safari', 'pid': 8}])
        source = Source(); draft = self.draft(self.wrap(source, front=lambda: next(states)))
        self.assertTrue(draft.privacy['withheld'])
        self.assertEqual(source.calls, ['context'])
    def test_permission_loss_and_resumed_legacy_block_content(self):
        for facts, idle in ((lambda: {}, lambda: True),
                            (lambda: {'screen_recording': True, 'accessibility': True}, lambda: False)):
            source = Source(); draft = self.draft(self.wrap(source, facts=facts, idle=idle))
            self.assertTrue(draft.privacy['withheld']); self.assertEqual(source.calls, [])
    def test_wrapped_ocr_preserves_worker_cleanup_and_stats(self):
        source = Source()
        source.ocr.close = lambda: source.calls.append('close')
        source.ocr.stats = lambda: {'state': 'closed'}
        wrapped = self.wrap(source)
        wrapped.ocr.close()
        self.assertEqual(source.calls, ['close'])
        self.assertEqual(wrapped.ocr.stats(), {'state': 'closed'})

    def test_screenshot_scope_cannot_be_widened(self):
        wrapped = self.wrap(Source())
        with self.assertRaises(ValueError): wrapped.screenshot_scope = 'display'
        self.assertEqual(wrapped.screenshot_scope, 'front_app')
    def test_permission_revoked_between_context_and_pixels_is_rechecked(self):
        source = Source(); enabled = [True]
        wrapped = self.wrap(source, facts=lambda: {'screen_recording': enabled[0], 'accessibility': enabled[0]})
        ctx = wrapped.context(); enabled[0] = False
        with self.assertRaises(PermissionError): wrapped.screenshot()
        with self.assertRaises(PermissionError): wrapped.accessibility.read(ctx)
        self.assertEqual(source.calls, ['context'])

class WorkerDispatch(unittest.TestCase):
    def test_frozen_runtime_only_dispatches_the_fixed_ocr_worker(self):
        self.assertEqual(pilot.worker_target(['-m', 'trace_v2.macos.ocr_worker']), 'trace_v2.macos.ocr_worker')
        for args in (['-m'], ['-m', 'trace_v2.run'], ['-m', 'os'], ['-m', 'http.server']):
            with self.assertRaises(ValueError): pilot.worker_target(args)
        self.assertIsNone(pilot.worker_target(['status']))

if __name__ == '__main__': unittest.main()
