import tempfile
import unittest
from pathlib import Path
from scripts.run_retrieval_acceptance import create_test_directory


class AcceptanceIsolationTests(unittest.TestCase):
    def test_existing_data_and_symlinks_are_rejected_without_touching_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);existing=base/'personal';existing.mkdir()
            sentinel=existing/'memory.sqlite';sentinel.write_text('must stay untouched')
            link=base/'alias';link.symlink_to(existing,target_is_directory=True)
            for path in (existing,link):
                with self.assertRaises(FileExistsError):create_test_directory(path)
                self.assertEqual(sentinel.read_text(),'must stay untouched')
    def test_fresh_private_child_is_created_and_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'fresh'
            self.assertEqual(create_test_directory(path),path.resolve())
            self.assertEqual(list(path.iterdir()),[])
            self.assertEqual(path.stat().st_mode&0o777,0o700)
            with self.assertRaises(FileExistsError):create_test_directory(path)

if __name__=='__main__':unittest.main()
