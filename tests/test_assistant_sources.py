import tempfile
import unittest
from pathlib import Path
from assistant_sources import local_original


class LocalOriginalTests(unittest.TestCase):
    def test_rechecks_symlink_target_and_opens_only_canonical_in_root_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);root=base/'workspace';root.mkdir()
            original=root/'notes.md';original.write_text('allowed')
            outside=base/'outside.md';outside.write_text('outside')
            link=root/'source.md';link.symlink_to(original)
            detail=dict(can_open_file=True,workspace_root=str(root),locator=str(link))
            self.assertEqual(local_original(detail),original.resolve())
            link.unlink();link.symlink_to(outside)
            with self.assertRaises(ValueError):local_original(detail)
    def test_missing_root_or_revoked_permission_fails_closed(self):
        for detail in ({'can_open_file':True,'locator':'/tmp/file'},
                       {'can_open_file':False,'workspace_root':'/tmp','locator':'/tmp/file'}):
            with self.assertRaises(ValueError):local_original(detail)

if __name__=='__main__':unittest.main()
