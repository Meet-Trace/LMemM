"""Privacy changes during queued OCR cannot become shared evidence or Moments."""
import tempfile
import unittest
from unittest.mock import patch
import config
import macos
import tracker
from moment_store import Recorder, MomentStore
from observation import ObservationLog
from frames import fake_frame
from test_content import observation


class RetentionFenceTests(unittest.TestCase):
    def test_queued_browser_frame_is_dropped_before_or_after_ocr_when_private(self):
        for phase in ('before','after'):
            with self.subTest(phase=phase),tempfile.TemporaryDirectory() as tmp,config.use_paths(tmp):
                c=tracker.Tracker(show_widget=False,trail=False)
                c.moments=Recorder(MomentStore());c.observations=ObservationLog()
                res,meta=observation('SQLite decision, permitted only while public.')
                meta.update(ts='20261115-120000',image='synthetic.jpg',app='Brave Browser',bundle_id='com.brave.Browser',
                    pid=42,win_id=7,url='https://example.org',tab_title='Example',capture_scope='window',browser_private=False)
                frame=fake_frame();c.frames[meta['ts']]=frame
                calls=[(None,None,True)] if phase=='before' else [('https://example.org','Example',False),(None,None,True)]
                with patch.object(macos,'browser_info',side_effect=calls),patch.object(c,'read',return_value=res) as read:
                    c.handle('synthetic.json',meta,'timer',False)
                self.assertEqual(c.items,{})
                self.assertEqual(len(c.observations),0)
                c.moments.close()
                self.assertEqual(c.moments.store.read(),[])
                self.assertIsNone(frame.gray)
                if phase=='before':read.assert_not_called()


if __name__=='__main__':unittest.main()
