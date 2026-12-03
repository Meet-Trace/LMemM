import unittest
from memory_controller import MemoryController

class Client:
    def __init__(self):self.calls=[]
    def request(self,*args):self.calls.append(args)

class JournalControllerTests(unittest.TestCase):
    def setUp(self):
        self.client=Client();self.c=MemoryController(lambda:self.client,lambda:{},lambda:None)
        self.c.bindings=[dict(ui_project_id='zoho',project_id='p-zoho',active=True,workspace_root=None)]
        self.c.select('zoho')
    def test_preview_never_imports_until_explicit_commit(self):
        self.c.action('preview_journal_sources');method,params,rid=self.client.calls[-1]
        self.assertEqual(method,'preview_journal_sources')
        self.c.poll([dict(type='response',id=rid,result={'project_id':'p-zoho','ticket':'ticket','entries':[]})])
        self.assertFalse(any(call[0]=='import_journal_sources' for call in self.client.calls))
        self.c.action('toggle_journal_future');self.c.action('import_journal_sources')
        method,params,_=self.client.calls[-1]
        self.assertEqual(method,'import_journal_sources');self.assertIs(params['approved'],True);self.assertIs(params['follow_future'],True)
    def test_project_switch_drops_late_preview(self):
        self.c.action('preview_journal_sources');rid=self.client.calls[-1][2];self.c.select('other')
        self.c.poll([dict(type='response',id=rid,result={'project_id':'p-zoho','ticket':'ticket','entries':[]})])
        self.assertIsNone(self.c.view().get('journal_preview'))
