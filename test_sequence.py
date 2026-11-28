"""多动作序列、系统控制、立即执行与编辑器改造的回归测试（离屏）。"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QPushButton, QComboBox, QListWidget, QDialog, QLabel
from pynput.keyboard import HotKey

import core
import app as appmod

_app = QApplication.instance() or QApplication([])


def button(dialog, text):
    for b in dialog.findChildren(QPushButton):
        if b.text() == text:
            return b
    return None


class TestSequenceConfig(unittest.TestCase):
    def test_defaults_and_migrate_include_system_controls(self):
        c = core.defaults()
        for aid, label, value in core.SYSTEM_CONTROLS:
            self.assertIn(aid, c['actions'])
            self.assertEqual(c['actions'][aid]['type'], 'hotkey')
            self.assertFalse(c['actions'][aid]['confirm'])
        old = {'version': 1,
               'actions': {'none': {'type': 'none', 'label': '不操作'}},
               'profiles': {'全局': {'processes': [], 'bindings': {}}}}
        migrated = core.migrate(old)
        self.assertIn('sys_vol_up', migrated['actions'])

    def test_every_system_hotkey_is_parseable(self):
        for aid, label, value in core.SYSTEM_CONTROLS:
            with self.subTest(aid=aid):
                self.assertTrue(HotKey.parse(value), value)

    def test_validate_accepts_and_rejects_sequences(self):
        c = core.defaults()
        c['actions']['seq_ok'] = {'type': 'sequence', 'label': '组合',
                                  'actions': ['up', 'sys_vol_up', 'down']}
        core.validate(c)
        c2 = core.defaults()
        c2['actions']['seq_ok'] = {'type': 'sequence', 'label': 'x', 'actions': ['up']}
        core.validate(c2)  # 只有一个子动作也合法
        for bad in ([], ['up'] * 21, ['missing'], ['seq_ok'], ['seq_nested']):
            with self.subTest(bad=bad):
                c3 = core.defaults()
                c3['actions']['seq_nested'] = {'type': 'sequence', 'actions': ['up']}
                c3['actions']['seq_ok'] = {'type': 'sequence', 'label': 'x', 'actions': bad}
                with self.assertRaises(ValueError):
                    core.validate(c3)

    def test_display_label_joins_steps(self):
        c = core.defaults()
        c['actions']['seq_ok'] = {'type': 'sequence', 'label': '组合',
                                  'actions': ['up', 'sys_vol_up', 'down']}
        self.assertIn('→', core.display_label(c, 'seq_ok'))
        self.assertIn('音量＋', core.display_label(c, 'seq_ok'))

    def test_needs_confirm_false_for_sequence(self):
        self.assertFalse(core.needs_confirm({'type': 'sequence', 'actions': ['up']}))


class TestImmediateExecution(unittest.TestCase):
    def setUp(self):
        with patch.object(appmod.Window, 'refresh_pairing'):
            self.w = appmod.Window(True)
        self.sent = []
        self.w.send_keys = lambda value: self.sent.append(value)

    def tearDown(self):
        self.w.cleanup()
        self.w.close()

    def test_sequence_runs_in_order_without_confirmation(self):
        for aid in ('a', 'b', 'c'):
            self.w.config['actions'][aid] = {'type': 'hotkey', 'value': aid, 'label': aid}
        self.w.config['actions']['seq1'] = {'type': 'sequence', 'label': '组合',
                                            'actions': ['a', 'b', 'c']}
        with patch('app.QMessageBox.question') as confirm, patch('app.QTimer.singleShot') as timer:
            self.w.execute('seq1')
            confirm.assert_not_called()
            timer.assert_not_called()
        self.assertEqual(self.sent, ['a', 'b', 'c'])

    def test_sequence_waits_for_recording_before_next_action(self):
        import threading, time
        started=threading.Event();finish=threading.Event()
        self.w.config['actions']['m']={'type':'macro','label':'录制','events':[]}
        self.w.config['actions']['h']={'type':'hotkey','label':'后续','value':'after'}
        self.w.config['actions']['seqwait']={'type':'sequence','label':'组合','actions':['m','h']}
        def replay(_events,_cancel):started.set();finish.wait(2)
        with patch('app.replay',side_effect=replay):
            try:
                self.w.execute('seqwait');self.assertTrue(started.wait(1));self.assertEqual(self.sent,[])
                finish.set()
                deadline=time.monotonic()+2
                while not self.sent and time.monotonic()<deadline:
                    _app.processEvents();time.sleep(.01)
                self.assertEqual(self.sent,['after'])
            finally:finish.set()

    def test_hotkey_with_confirm_flag_still_runs_immediately(self):
        self.w.config['actions']['h'] = {'type': 'hotkey', 'value': '<ctrl>+c',
                                         'confirm': True, 'label': '测试'}
        with patch('app.QMessageBox.question') as confirm, patch('app.QTimer.singleShot') as timer:
            self.w.execute('h')
            confirm.assert_not_called()
            timer.assert_not_called()
        self.assertEqual(self.sent, ['<ctrl>+c'])

    def test_launch_does_not_confirm(self):
        self.w.config['actions']['l'] = {'type': 'launch', 'value': 'C:/x.exe',
                                         'confirm': True, 'label': '测试'}
        with patch('app.QMessageBox.question') as confirm, patch('app.open_process_app',
                                                                  return_value='launched'):
            self.w.execute('l')
            confirm.assert_not_called()



class FakeRecorder:
    last = None

    def __init__(self):
        self.started = False
        FakeRecorder.last = self

    def start(self):
        self.started = True

    def stop(self):
        return [{'kind': 'move', 't': 0, 'x': 1, 'y': 1}]


class TestRecording(unittest.TestCase):
    def setUp(self):
        with patch.object(appmod.Window, 'refresh_pairing'):
            self.w = appmod.Window(True)
        self.w.key = 'up'
        self.w.gesture = 'single'

    def tearDown(self):
        self.w.recording = None
        self.w.cleanup()
        self.w.close()

    def test_f8_starts_then_ends_recording(self):
        with patch('app.Recorder', FakeRecorder), patch('app.GlobalHotKeys'), \
             patch('app.QInputDialog.getText',return_value=('录制',True)), patch('app.save'):
            FakeRecorder.last=None
            self.w.start_recording()
            self.assertEqual(self.w.recording,'waiting')
            self.assertIsNone(FakeRecorder.last)
            self.w.dispatch('__stop__','')
            self.assertIs(self.w.recording,FakeRecorder.last)
            self.assertTrue(FakeRecorder.last.started)
            self.w.dispatch('__stop__','')
            self.assertIsNone(self.w.recording)

    def test_stop_appends_to_editor_list_not_binding(self):
        added = []
        created = []
        self.w._record_add = added.append
        self.w._record_created = created
        self.w.recording = FakeRecorder()
        before = dict(self.w.config['profiles']['全局']['bindings'])
        with patch('app.QInputDialog.getText', return_value=('我的录制', True)), \
             patch('app.save') as saved:
            self.w.stop_recording()
            saved.assert_not_called()
        self.assertEqual(len(added), 1)
        aid = added[0]
        self.assertEqual(self.w.config['actions'][aid]['type'], 'macro')
        self.assertIn(aid, created)
        self.assertEqual(self.w.config['profiles']['全局']['bindings'], before)
        self.assertIsNone(getattr(self.w, '_record_add', None))


class TestMultiActionEditor(unittest.TestCase):
    def setUp(self):
        with patch.object(appmod.Window, 'refresh_pairing'):
            self.w = appmod.Window(True)
        # 隔离磁盘上的历史配置：编辑器测试只验证保存逻辑，不依赖用户实机留下的组合动作。
        self.w.config = core.defaults()
        self.w.tabs.setCurrentIndex(1)
        self.w.config['profiles']['全局']['bindings']['up.single'] = 'none'
        self.observed = {}

    def tearDown(self):
        self.w.cleanup()
        self.w.close()

    def _open(self, driver):
        QTimer.singleShot(0, driver)
        with patch('app.save'):
            self.w.open_editor('up', 'single')

    def test_three_add_buttons_and_no_stop_recording_button(self):
        def drive():
            d = self.w.editor
            self.observed['texts'] = [b.text() for b in d.findChildren(QPushButton)]
            d.reject()
        self._open(drive)
        texts = self.observed['texts']
        self.assertIn('+ 添加 打开应用', texts)
        self.assertIn('+ 添加 系统控制', texts)
        self.assertIn('+ 添加 录制鼠标和键盘', texts)
        self.assertFalse(any('停止录制' in t for t in texts))
        self.assertFalse(any('新建应用动作' in t for t in texts))

    def test_system_controls_add_and_save_as_sequence(self):
        def drive_system():
            sub = next(x for x in self.w.findChildren(QDialog)
                       if x.windowTitle() == '添加系统控制')
            lw = sub.findChild(QListWidget)
            lw.item(0).setCheckState(Qt.Checked)
            lw.item(1).setCheckState(Qt.Checked)
            button(sub, '添加').click()

        def drive():
            d = self.w.editor
            QTimer.singleShot(0, drive_system)
            button(d, '+ 添加 系统控制').click()
            self.observed['rows'] = [self.w.action_list.item(i).text()
                                     for i in range(self.w.action_list.count())]
            button(d, '保存').click()

        self._open(drive)
        self.assertEqual(len(self.observed['rows']), 2)
        aid = self.w.config['profiles']['全局']['bindings']['up.single']
        action = self.w.config['actions'][aid]
        self.assertEqual(action['type'], 'sequence')
        self.assertEqual(action['actions'], ['sys_vol_up', 'sys_vol_down'])
        core.validate(self.w.config)

    def test_single_action_saves_without_sequence(self):
        def drive_system():
            sub = next(x for x in self.w.findChildren(QDialog)
                       if x.windowTitle() == '添加系统控制')
            lw = sub.findChild(QListWidget)
            lw.item(0).setCheckState(Qt.Checked)
            button(sub, '添加').click()

        def drive():
            d = self.w.editor
            QTimer.singleShot(0, drive_system)
            button(d, '+ 添加 系统控制').click()
            button(d, '保存').click()

        before = {k for k, a in self.w.config['actions'].items()
                  if a.get('type') == 'sequence'}
        self._open(drive)
        self.assertEqual(self.w.config['profiles']['全局']['bindings']['up.single'],
                         'sys_vol_up')
        # 只选一个动作时不应新建组合动作（磁盘上已有的组合动作不算数）
        after = {k for k, a in self.w.config['actions'].items()
                 if a.get('type') == 'sequence'}
        self.assertEqual(after, before)

    def test_clear_list_restores_inheritance(self):
        self.w.config['profiles']['全局']['bindings']['up.single'] = 'sys_vol_up'

        def drive():
            d = self.w.editor
            button(d, '清空').click()
            button(d, '保存').click()

        self._open(drive)
        self.assertNotIn('up.single', self.w.config['profiles']['全局']['bindings'])

    def test_cancel_does_not_change_binding(self):
        def drive():
            d = self.w.editor
            lib = d.findChildren(QComboBox)[-1]
            lib.setCurrentIndex(lib.findData('sys_vol_up'))
            button(d, '添加').click()
            self.observed['rows'] = self.w.action_list.count()
            button(d, '取消').click()

        self._open(drive)
        self.assertEqual(self.observed['rows'], 1)
        self.assertEqual(self.w.config['profiles']['全局']['bindings']['up.single'], 'none')


class TestAppPickerAndRecordingTray(unittest.TestCase):
    """添加打开应用＝一步选择；添加录制＝自动收进托盘，F8 结束自动恢复。"""
    def setUp(self):
        with patch.object(appmod.Window, 'refresh_pairing'):
            self.w = appmod.Window(True)
        self.w.config = core.defaults()   # 隔离磁盘上的实机配置
        self.w.tabs.setCurrentIndex(1)
        self.w.config['profiles']['全局']['bindings']['up.single'] = 'none'

    def tearDown(self):
        self.w.recording = None
        self.w.cleanup()
        self.w.close()

    def _open(self, driver):
        QTimer.singleShot(0, driver)
        with patch('app.save'):
            self.w.open_editor('up', 'single')

    def test_add_app_opens_picker_directly_without_steps(self):
        exe = sys.executable   # 真实存在的文件，能通过 is_file 检查
        picker = MagicMock()
        picker.exec.return_value = QDialog.Accepted
        picker.selected = exe
        picker.selected_pid = 4321
        seen = {}
        def drive():
            d = self.w.editor
            seen['labels'] = [x.text() for x in d.findChildren(QLabel)]
            with patch('app.AppPickerDialog', return_value=picker) as factory:
                button(d, '+ 添加 打开应用').click()
                seen['factory_called'] = factory.call_count
            seen['rows'] = [self.w.action_list.item(i).text()
                            for i in range(self.w.action_list.count())]
            button(d, '保存').click()   # 取消会丢弃草稿动作，保存才会留在配置里
        self._open(drive)
        self.assertFalse(any('第一步' in t or '第二步' in t for t in seen['labels']),
                         '编辑器里不应再有分步标签')
        self.assertEqual(seen['factory_called'], 1, '应直接弹运行应用选择器')
        self.assertEqual(len(seen['rows']), 1, '选中后应直接加入动作列表')
        launches = [a for a in self.w.config['actions'].values()
                    if a.get('type') == 'launch' and a.get('value') == exe]
        self.assertEqual(len(launches), 1)
        self.assertEqual(launches[0]['pid'], 4321)

    def test_add_app_cancel_does_not_add_action(self):
        picker = MagicMock()
        picker.exec.return_value = QDialog.Rejected
        picker.selected = None
        before = len(self.w.config['actions'])
        def drive():
            d = self.w.editor
            with patch('app.AppPickerDialog', return_value=picker):
                button(d, '+ 添加 打开应用').click()
            d.reject()
        self._open(drive)
        self.assertEqual(len(self.w.config['actions']), before)

    def test_add_recording_minimizes_to_tray(self):
        seen = {}
        def drive():
            d = self.w.editor
            with patch('app.Recorder', FakeRecorder), patch('app.GlobalHotKeys'):
                button(d, '+ 添加 录制鼠标和键盘').click()
            seen['main_hidden'] = self.w.isHidden()
            seen['editor_minimized'] = d.isMinimized()
            seen['editor_alive'] = self.w.editor is not None
            seen['recording'] = self.w.recording
            self.w.recording = None   # 清理，避免编辑器关闭时误判为未结束录制
            d.reject()
        self._open(drive)
        self.assertTrue(seen['main_hidden'], '录制时主窗口应收进托盘')
        self.assertTrue(seen['editor_minimized'], '录制时编辑器应最小化到任务栏')
        self.assertTrue(seen['editor_alive'], '最小化不能终止编辑器的事件循环')
        self.assertIsNotNone(seen['recording'])

    def test_f8_pops_window_and_keeps_editor(self):
        """回归：hide() 正在 exec 的编辑器会结束它，导致 F8 后什么都不弹。"""
        seen = {}
        def on_dialog(*args, **kwargs):
            seen['at_dialog'] = (self.w.isHidden(),
                                 self.w.editor.isMinimized() if self.w.editor else None)
            return ('录制A', True)
        def step_f8():
            with patch('app.QInputDialog.getText', side_effect=on_dialog), patch('app.save'), patch('app.Recorder',FakeRecorder):
                self.w.bridge.event.emit('__stop__', '')
                self.assertTrue(self.w.isHidden())
                self.w.bridge.event.emit('__stop__', '')
            QApplication.processEvents()
            seen['after'] = (self.w.isHidden(), self.w.editor is not None,
                             self.w.editor.isVisible() if self.w.editor else False)
            seen['rows'] = [self.w.action_list.item(i).text()
                            for i in range(self.w.action_list.count())]
            self.w.recording = None
            self.w.editor.reject()
        def drive():
            d = self.w.editor
            with patch('app.Recorder', FakeRecorder), patch('app.GlobalHotKeys'):
                button(d, '+ 添加 录制鼠标和键盘').click()
            seen['during'] = (self.w.isHidden(), d.isMinimized(), self.w.editor is not None)
            QTimer.singleShot(0, step_f8)
        self._open(drive)
        self.assertTrue(seen['during'][0], '录制时主窗口应收起')
        self.assertTrue(seen['during'][1], '编辑器应最小化而不是被 hide 掉')
        self.assertTrue(seen['during'][2], '编辑器事件循环不应被终止')
        self.assertEqual(seen['at_dialog'], (False, False),
                         '命名框弹出时窗口和编辑器都应已恢复可见')
        self.assertFalse(seen['after'][0], 'F8 后主窗口应弹出')
        self.assertTrue(seen['after'][1] and seen['after'][2], 'F8 后编辑器应保持显示')
        self.assertIn('录制A', ' '.join(seen['rows']), '录制动作应加入列表')

    def test_stop_recording_restores_window(self):
        self.w.hide()
        self.w.recording = FakeRecorder()
        self.assertTrue(self.w.isHidden())
        with patch('app.QInputDialog.getText', return_value=('', False)):
            self.w.stop_recording()
        self.assertFalse(self.w.isHidden(), 'F8 结束录制应把窗口从托盘恢复')
        self.assertIsNone(self.w.recording)


if __name__ == '__main__':
    unittest.main()
