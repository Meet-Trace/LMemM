"""Denied capture access must never reach prompt-producing pixel APIs."""
import unittest
from unittest.mock import patch
import macos
import Quartz


class CapturePermissionGateTests(unittest.TestCase):
    def test_denied_or_unknown_access_blocks_every_capture_backend(self):
        for denied in (False, RuntimeError('permission probe unavailable')):
            for name, args in (('grab', (1,)), ('grab_strip', (None, 100)),
                               ('grab_with_screencapture', (1,))):
                with self.subTest(denied=denied, backend=name), \
                     patch.object(macos, 'screen_recording_allowed', **(
                         {'side_effect': denied} if isinstance(denied, Exception)
                         else {'return_value': denied})) as probe, \
                     patch.object(Quartz, 'CGWindowListCreateImage', side_effect=AssertionError('pixel API reached')) as pixels, \
                     patch.object(macos.subprocess, 'run', side_effect=AssertionError('capture subprocess reached')) as fallback:
                    for _ in range(3):
                        self.assertIsNone(getattr(macos, name)(*args, window_id=42))
                    self.assertEqual(probe.call_count, 3)
                    probe.assert_called_with(request=False)
                    pixels.assert_not_called()
                    fallback.assert_not_called()

    def test_revocation_blocks_capture_after_an_allowed_attempt(self):
        with patch.object(macos, 'screen_recording_allowed', side_effect=[True, False]), \
             patch.object(Quartz, 'CGWindowListCreateImage', return_value=None) as pixels:
            self.assertIsNone(macos.grab(1, window_id=42))
            self.assertIsNone(macos.grab(1, window_id=42))
            pixels.assert_called_once()
