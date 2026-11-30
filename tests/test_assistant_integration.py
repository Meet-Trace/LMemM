"""Tracker owns assistant lifecycle without starting capture or stealing Memory events."""
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import config
import tracker
import menu_model


class Panel:
    def __init__(self,controller,**kwargs):self.controller=controller;self.refreshes=0
    def show(self):self.controller.open()
    def close(self):self.controller.close()
    def refresh(self):self.refreshes+=1


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        ctx=config.use_paths(self.tmp.name);ctx.__enter__();self.addCleanup(ctx.__exit__,None,None,None)
        self.t=tracker.Tracker(show_widget=False,trail=False)
    def test_menu_offers_assistant_when_capture_is_paused_or_unavailable(self):
        for status in ({'screen':False},{'paused':'manual'},{'private':True},{}):
            with self.subTest(status=status):
                rows=menu_model.view(status)['rows']
                self.assertIn('ask_trace',[r['id'] for r in rows])
    def test_opening_assistant_is_lazy_and_does_not_enroll_or_read_a_window(self):
        module=SimpleNamespace(AssistantPanel=Panel,copy_source=lambda _:None,open_original=lambda _:None)
        with patch.dict('sys.modules',{'assistant_panel':module}), \
             patch.object(self.t,'start_memory',side_effect=AssertionError('service started before user search')), \
             patch.object(tracker.macos,'front',side_effect=AssertionError('window read')):
            self.t.open_assistant()
            self.assertTrue(self.t.assistant_controller.view()['visible'])
            self.t.assistant_controller.set_inputs('SQLite','explicit text')
            self.t.set_flag('locked',True)
            self.assertFalse(self.t.assistant_controller.view()['visible'])
            self.assertEqual(self.t.assistant_controller.view()['current_text'],'')
    def test_memory_events_are_shared_and_assistant_responses_are_not_buffered(self):
        seen=[];assistant=[]
        events=[{'type':'response','id':'trace-assistant-test-1'},{'type':'response','id':'memory-ui-1'}]
        self.t.memory_client=SimpleNamespace(poll=lambda:events)
        self.t.assistant_controller=SimpleNamespace(poll=assistant.extend)
        self.t.assistant_panel=SimpleNamespace(refresh=lambda:None)
        self.t.memory_controller=SimpleNamespace(poll=seen.extend)
        self.t.poll_memory()
        self.assertEqual(seen,events);self.assertEqual(assistant,events)
        self.t.memory_controller=None;self.t.poll_memory()
        self.assertEqual(self.t.memory_events,[events[1]])


if __name__=='__main__':unittest.main()
