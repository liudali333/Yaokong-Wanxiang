import unittest
from unittest.mock import patch
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication
from app import Window
from core import resolve

app=QApplication.instance() or QApplication([])
class TestKeyDispatch(unittest.TestCase):
    def setUp(self):
        self.w=Window(True);self.w.execute=lambda action:self.called.append(action);self.called=[]
        self.w.tabs.setCurrentIndex(1)
    def tearDown(self):self.w.cleanup();self.w.close()
    def test_test_page_blocks_only_when_foreground(self):
        self.w.show()
        with patch.object(QApplication,'activeWindow',return_value=self.w):
            self.w.dispatch('up','single');self.assertEqual(self.called,[])
        with patch.object(QApplication,'activeWindow',return_value=None):
            self.w.dispatch('up','single');self.assertEqual(self.called,[resolve(self.w.config,self.w.process,'up','single')[1]])
    def test_hidden_window_dispatches(self):
        self.w.hide();self.w.dispatch('up','single');self.assertEqual(self.called,[resolve(self.w.config,self.w.process,'up','single')[1]])
    def test_start_uses_vibemote(self):
        class FakeTap:
            ready=False
            def is_alive(self):return False
        class FakeVibe:
            def __init__(self,*args):self.tap=FakeTap();self.voice=None;self.started=False
            def start_keys(self):self.started=True
            def stop(self):pass
        with patch('vibe_backend.Vibe',FakeVibe), patch('app.GlobalHotKeys') as hotkeys, patch.object(self.w,'ensure_voice'):
            hotkeys.return_value.start.return_value=None
            self.w.connect_remote();self.assertTrue(self.w.vibe.started)
    def test_macro_replays_without_confirmation_or_countdown(self):
        import threading
        started=threading.Event()
        finish=threading.Event()
        events=[{'kind':'move','t':0,'x':1,'y':1}]
        self.w.config['actions']['test_macro']={'type':'macro','label':'测试','events':events}
        def fake_replay(recorded,cancel):
            self.assertEqual(recorded,events)
            started.set()
            finish.wait(2)
        with patch('app.replay',side_effect=fake_replay) as playback, patch('app.QMessageBox.question') as confirm:
            try:
                Window.execute(self.w,'test_macro')
                self.assertTrue(started.wait(1),'回放不应等待倒计时')
                Window.execute(self.w,'test_macro')
                self.assertEqual(playback.call_count,1,'回放中不应重复启动')
                confirm.assert_not_called()
                self.w.dispatch('__cancel__','')
                self.assertTrue(self.w.cancel_play.is_set())
            finally:
                finish.set()
if __name__=='__main__':unittest.main()
