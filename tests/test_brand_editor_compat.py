import unittest
from dataclasses import replace
import test_semantic_live_bridge as fixtures


class BrandEditorCompatibilityTests(unittest.TestCase):
    def test_already_installed_editor_can_complete_its_bound_handshake(self):
        fixture=fixtures.BridgeTests();fixture.setUp();self.addCleanup(fixture.tearDown)
        message=fixture.msg();message.pop('spans')
        fixture.bridge.accept(message,replace(fixture.focus,title='LMemM '+message['client']))
        result=fixture.bridge.accept(fixture.msg('snapshot'),fixture.focus)
        self.assertIsNotNone(result)
