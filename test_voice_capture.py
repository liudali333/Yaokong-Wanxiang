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
    def test_protocol_logs_actual_audio_bytes_and_resets_decoder(self):
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).with_name('vibemote')))
        import voice
        events=[]
        role=voice.VoiceRole(lambda k,p:events.append((k,p)),relay=False)
        role.sink=voice.Sink(None)
        role.sink.decoder.predictor=123
        role._on_status(bytes([4,0,2,1]))
        self.assertEqual(role.sink.decoder.predictor,0)
        role._on_status(bytes([10,0,0,0,0,99,8]))
        self.assertEqual((role.sink.decoder.predictor,role.sink.decoder.index),(99,8))
        role._session_bytes=8000;role._session_frames=40
        role._on_status(bytes([0]))
        self.assertTrue(any('8000 字节' in p and '1.0s' in p for k,p in events if k=='log'))

if __name__=='__main__':unittest.main()
