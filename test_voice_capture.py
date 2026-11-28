import unittest,struct
from voice_test import VoiceTest
class VoiceCaptureTest(unittest.TestCase):
    def test_records_only_when_active_and_resets(self):
        v=VoiceTest();sample=struct.pack('<hhhh',1000,-1000,1000,-1000)
        v.feed(sample);self.assertEqual(v.snapshot(),b'')
        v.begin();v.feed(sample);self.assertGreater(v.level,0);self.assertEqual(v.end(),len(sample));self.assertEqual(v.snapshot(),sample)
        v.feed(sample);self.assertEqual(v.snapshot(),sample);v.begin();self.assertEqual(v.snapshot(),b'')
    def test_empty_play_rejected(self):
        with self.assertRaises(ValueError):VoiceTest().play()
if __name__=='__main__':unittest.main()
