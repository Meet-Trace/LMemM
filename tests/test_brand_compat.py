from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from semantic_memory.brand_compat import env,installed_data_dir,pid_path


class BrandCompatibilityTests(unittest.TestCase):
    def test_existing_install_keeps_its_exact_data_without_copying_or_resetting(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder);legacy=home/'Library/Application Support/LMemM/data';legacy.mkdir(parents=True)
            (legacy/'retained.txt').write_text('existing source')
            self.assertEqual(installed_data_dir(home),str(legacy))
            self.assertEqual((legacy/'retained.txt').read_text(),'existing source')
            self.assertFalse((home/'Library/Application Support/Trace/data').exists())
    def test_new_installs_use_trace_and_old_runtime_flags_remain_effective(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(installed_data_dir(folder).endswith('/Trace/data'))
        with patch.dict('os.environ',{'LMEMM_NO_CODEX':'1'},clear=True):self.assertEqual(env('TRACE_NO_CODEX'),'1')
        with patch.dict('os.environ',{'LMEMM_CODEX_PATH':'old','TRACE_CODEX_PATH':'new'},clear=True):self.assertEqual(env('TRACE_CODEX_PATH'),'new')
    def test_existing_pid_file_still_prevents_a_second_tracker(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);old=root/'.lmemm.pid';old.write_text('123')
            self.assertEqual(pid_path(root),str(old))
            old.unlink();self.assertEqual(pid_path(root),str(root/'.trace.pid'))
