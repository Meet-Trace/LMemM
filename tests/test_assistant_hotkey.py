"""Carbon routes the two registered shortcuts without consuming unrelated keys."""
import unittest
from unittest.mock import patch
import dictation


class Carbon:
    def __init__(self):self.handler=None;self.event=(dictation._fourcc('LMem'),1)
    def GetApplicationEventTarget(self):return 1
    def InstallEventHandler(self,target,callback,*args):self.handler=callback;return 0
    def RegisterEventHotKey(self,*args):return 0
    def GetEventParameter(self,event,name,typ,actual,size,out,result):
        result._obj.signature,result._obj.id=self.event
        return 0


class HotkeyTests(unittest.TestCase):
    def test_note_and_assistant_dispatch_are_distinct_and_release_independently(self):
        carbon=Carbon();events=[]
        with patch.object(dictation,'_carbon',carbon),patch.object(dictation,'_keep',[]), \
             patch.object(dictation,'_hot',{'callback':None,'installed':False}), \
             patch.object(dictation,'_assistant_hot',{'callback':None,'installed':False},create=True), \
             patch.object(dictation,'_event_handler_installed',False,create=True):
            self.assertTrue(dictation.register_hotkey(lambda:events.append('note')))
            self.assertTrue(dictation.register_assistant_hotkey(lambda:events.append('assistant')))
            carbon.event=(dictation._fourcc('LMem'),2);self.assertEqual(carbon.handler(None,None,None),0)
            carbon.event=(dictation._fourcc('LMem'),1);carbon.handler(None,None,None)
            self.assertEqual(events,['assistant','note'])
            dictation.release_hotkey();carbon.handler(None,None,None)
            carbon.event=(dictation._fourcc('LMem'),2);carbon.handler(None,None,None)
            self.assertEqual(events,['assistant','note','assistant'])
            dictation.release_assistant_hotkey();carbon.handler(None,None,None)
            self.assertEqual(events,['assistant','note','assistant'])
            carbon.event=(dictation._fourcc('Else'),1)
            self.assertNotEqual(carbon.handler(None,None,None),0)


if __name__=='__main__':unittest.main()
