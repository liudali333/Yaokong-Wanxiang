"""VibeMote 语音自动拉起逻辑单测（离屏，不碰真实蓝牙/声卡）。"""
import os
import sys
import time
import types
import asyncio
import unittest
import unittest.mock
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton, QLabel, QSystemTrayIcon
from pynput.keyboard import Key
import app as appmod
import vibe_backend
import setup_services

_app = QApplication.instance() or QApplication([])


class FakeVoice:
    def __init__(self, alive=False):
        self._alive = alive
        self.connected = False
        self.misses = 0
    def is_alive(self):
        return self._alive


class FakeVibe:
    last = None
    def __init__(self, *a, **k):
        self.voice = FakeVoice(False)
        self.tap = None
        FakeVibe.last = self
    def start_voice(self, address, audio):
        self.called = (address, audio)
        self.voice._alive = True


class TestVoiceAutoStart(unittest.TestCase):
    def setUp(self):
        self.orig_vibe = vibe_backend.Vibe
        self.orig_devices = setup_services.paired_devices
        vibe_backend.Vibe = FakeVibe
        with unittest.mock.patch.object(appmod.Window,'refresh_pairing'):
            self.w = appmod.Window(True)
        self.w._voice_starting = False

    def tearDown(self):
        vibe_backend.Vibe = self.orig_vibe
        setup_services.paired_devices = self.orig_devices
        # 保持引用到测试结束，避免后台线程访问已析构的 Bridge
        self.w.vibe = None
        self.w = None

    def test_starts_voice_with_paired_address(self):
        setup_services.paired_devices = lambda: asyncio.sleep(
            0, result=[('Chromecast Remote', 'AA:BB:CC:DD:EE:FF', True)])
        self.w.ensure_voice()
        time.sleep(0.4)
        _app.processEvents()
        self.assertIsNotNone(self.w.vibe)
        self.assertEqual(self.w.vibe.called[0], 'AA:BB:CC:DD:EE:FF')
        self.assertFalse(self.w._voice_starting)

    def test_no_duplicate_start_when_already_alive(self):
        vibe = FakeVibe()
        vibe.voice = FakeVoice(True)
        self.w.vibe = vibe
        setup_services.paired_devices = lambda: asyncio.sleep(
            0, result=[('Chromecast Remote', 'AA:BB', True)])
        self.w.ensure_voice()
        time.sleep(0.4)
        _app.processEvents()
        self.assertFalse(hasattr(vibe, 'called'), '已在运行不应重复拉起')

    def test_missing_device_degrades_without_crash(self):
        self.w.vibe = None
        setup_services.paired_devices = lambda: asyncio.sleep(0, result=[])
        self.w.ensure_voice()
        time.sleep(0.4)
        _app.processEvents()
        self.assertIn('未找到已配对', self.w.log.toPlainText())
        self.assertFalse(self.w._voice_starting)

    def test_voice_status_labels(self):
        self.w._voice_starting = False
        self.w.vibe = None
        self.w.poll()
        self.assertEqual(self.w.voice_status.text(), '麦克风：未连接')
        self.w._voice_starting = True
        self.w.poll()
        self.assertEqual(self.w.voice_status.text(), '麦克风：正在连接，可按一下遥控器唤醒')
        self.w.vibe = FakeVibe()
        self.w.vibe.voice = FakeVoice(True)
        self.w.poll()
        self.assertEqual(self.w.voice_status.text(), '麦克风：正在连接，可按一下遥控器唤醒')

    def test_voice_failure_cannot_overwrite_key_status(self):
        self.w.vibe = FakeVibe()
        self.w.vibe.tap = types.SimpleNamespace(is_alive=lambda:True, ready=True)
        self.w.vibe.voice = FakeVoice(True)
        self.w.vibe.voice.misses = 3
        self.w.native_status('未连上')
        self.w.poll()
        self.assertEqual(self.w.device_status.text(), '按键：接收已就绪')
        self.assertIn('未读到语音服务', self.w.voice_status.text())
        self.w.vibe.voice.connected = True
        self.w.poll()
        self.assertIn('已连接', self.w.voice_status.text())

    def test_double_start_only_enumerates_once(self):
        calls=[]
        async def devices():
            calls.append(1)
            await asyncio.sleep(.1)
            return [('Google TV', 'AA:BB', True)]
        setup_services.paired_devices=devices
        self.w.ensure_voice()
        self.w.ensure_voice()
        time.sleep(.3)
        _app.processEvents()
        self.assertEqual(len(calls),1)
        self.assertEqual(self.w.vibe.called[0],'AA:BB')


class TestSystemEndpoints(unittest.TestCase):
    """验证系统端点枚举的字段结构（不依赖真实声卡）。"""

    def test_system_endpoints_shape(self):
        import vibe_backend as vb
        fake_devices = [
            {'name': 'CABLE Output (VB-Audio Virtual Cable)', 'max_input_channels': 2,
             'max_output_channels': 0, 'hostapi': 0},
            {'name': 'CABLE Input (VB-Audio Virtual Cable)', 'max_input_channels': 0,
             'max_output_channels': 2, 'hostapi': 0},
            {'name': '扬声器 (Realtek)', 'max_input_channels': 0,
             'max_output_channels': 8, 'hostapi': 1},
        ]
        fake_apis = [
            {'name': 'Windows WASAPI'}, {'name': 'Windows DirectSound'},
        ]
        fake_sd = types.SimpleNamespace(query_devices=lambda: fake_devices,
                                        query_hostapis=lambda: fake_apis)
        real_import = __import__
        def fake_import(name, *args, **kwargs):
            if name == 'sounddevice':
                return fake_sd
            return real_import(name, *args, **kwargs)
        v = vb.Vibe(lambda *a: None, lambda *a: None)
        with unittest.mock.patch('builtins.__import__', side_effect=fake_import), \
             unittest.mock.patch.object(vb.voice, 'find_cable', return_value=(1, 0)):
            rows, write_idx, read_idx = v.system_endpoints()
        self.assertEqual((write_idx, read_idx), (1, 0))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]['direction'], '输入')
        self.assertTrue(rows[0]['is_cable'])
        self.assertTrue(rows[0]['read'])
        self.assertEqual(rows[1]['direction'], '输出')
        self.assertTrue(rows[1]['write'])
        self.assertFalse(rows[2]['is_cable'])
        self.assertEqual(rows[2]['hostapi'], 'Windows DirectSound')


class FakeEndpointVibe(FakeVibe):
    """提供系统端点与语音启动的最小假实现。"""
    endpoints = []
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.gesture = types.SimpleNamespace(reset=lambda: None)
    def system_endpoints(self):
        return FakeEndpointVibe.endpoints, 1, 0
    def stop(self):
        pass


class TestEndpointDropdown(unittest.TestCase):
    """端点下拉直接加载真实设备，切换后自动重启语音。"""

    def setUp(self):
        FakeEndpointVibe.endpoints = [
            {'index': 0, 'name': 'CABLE Output (VB-Audio Virtual Cable)',
             'hostapi': 'Windows WASAPI', 'direction': '输入', 'is_cable': True,
             'write': False, 'read': True, 'writable': False, 'channels': 2},
            {'index': 1, 'name': 'CABLE Input (VB-Audio Virtual Cable)',
             'hostapi': 'Windows WASAPI', 'direction': '输出', 'is_cable': True,
             'write': True, 'read': False, 'writable': True, 'channels': 2},
            {'index': 2, 'name': '扬声器 (Realtek)',
             'hostapi': 'Windows WASAPI', 'direction': '输出', 'is_cable': False,
             'write': False, 'read': False, 'writable': True, 'channels': 8},
        ]
        self.orig = vibe_backend.Vibe
        vibe_backend.Vibe = FakeEndpointVibe
        # 不写真实 config.json，测试只验证内存中的配置与 UI 行为。
        patcher = unittest.mock.patch.object(appmod, 'save', lambda *a, **k: None)
        patcher.start(); self.addCleanup(patcher.stop)
        with unittest.mock.patch.object(appmod.Window,'refresh_pairing'):
            self.w = appmod.Window(True)
        self.w.restart_voice = lambda: setattr(self.w, '_restart_called', True)
        _app.processEvents()
        time.sleep(0.1)
        _app.processEvents()
        self.combo = self.w.voice_page.findChildren(QComboBox)[0]

    def tearDown(self):
        vibe_backend.Vibe = self.orig
        self.w.vibe = None
        self.w = None

    def test_real_endpoints_loaded_without_refresh_button(self):
        self.assertEqual(self.combo.count(), 4)
        self.assertIn('CABLE Output', self.combo.itemText(1))
        self.assertIn('输入法选这个', self.combo.itemText(1))
        self.assertIn('CABLE Input', self.combo.itemText(2))
        self.assertIn('语音写入端', self.combo.itemText(2))
        buttons = [b.text() for b in self.w.voice_page.findChildren(QPushButton)]
        self.assertNotIn('刷新端点', buttons)
        # 虚拟声卡安装/检查已在连接页统一配置，语音页不应重复出现。
        self.assertNotIn('安装', buttons)
        self.assertNotIn('检查', buttons)
        labels = [x.text() for x in self.w.voice_page.findChildren(QLabel)]
        self.assertNotIn('虚拟音频', labels)
        self.assertNotIn('音频前置', labels)
        self.assertFalse(getattr(self.w, '_restart_called', False), '加载列表不应触发重启')

    def test_select_output_restarts_and_saves(self):
        self.combo.setCurrentIndex(3)  # 扬声器：另一个可写端点
        self.assertTrue(getattr(self.w, '_restart_called', False))
        self.assertEqual(
            self.w.config['extensions']['audio_output'],
            {'name': '扬声器 (Realtek)', 'hostapi': 'Windows WASAPI'})

    def test_select_input_only_shows_guide_without_restart(self):
        self.w._restart_called = False
        self.combo.setCurrentIndex(1)
        self.assertFalse(self.w._restart_called)
        self.assertIn('输入法读取端',
                      ' '.join(x.text() for x in self.w.voice_page.findChildren(QLabel)))

    def test_restart_voice_replaces_thread(self):
        vibe = FakeEndpointVibe()
        vibe.voice = types.SimpleNamespace(
            is_alive=lambda: True, stop=lambda: None, join=lambda **k: None)
        self.w.vibe = vibe
        self.w.restart_voice = appmod.Window.restart_voice.__get__(self.w, appmod.Window)
        original_setup = setup_services.paired_devices
        setup_services.paired_devices = lambda: asyncio.sleep(
            0, result=[('Chromecast Remote', 'AA:BB', True)])
        try:
            self.w.restart_voice()
            time.sleep(0.35)
            _app.processEvents()
            self.assertIsNotNone(vibe.called)
            self.assertEqual(vibe.called[0], 'AA:BB')
            self.assertEqual(vibe.called[1], self.w.config['extensions']['audio_output'])
        finally:
            setup_services.paired_devices = original_setup


class TestWindowChrome(unittest.TestCase):
    """最大化移除；最小化与关闭都收进托盘；图标非空。"""

    def test_maximize_button_removed(self):
        w = appmod.Window(True)
        self.assertFalse(w.windowFlags() & Qt.WindowMaximizeButtonHint)

    def test_minimize_hides_to_tray(self):
        w = appmod.Window(True)
        w.show()
        with unittest.mock.patch.object(QSystemTrayIcon, 'isSystemTrayAvailable', return_value=True), \
             unittest.mock.patch.object(w, 'isMinimized', return_value=True):
            w._minimize_to_tray()
            self.assertTrue(w.isHidden())
        w.tray.hide()

    def test_icons_are_valid(self):
        for name in appmod.NAV_ICONS + ('play', 'stop', 'refresh', 'export', 'log', 'tray',
                                        'dot_on', 'dot_off', 'dot_wait', 'dot_fail'):
            self.assertFalse(appmod.make_icon(name, size=16).isNull(), name)


class FakeController:
    instances = []
    def __init__(self):
        self.pressed = []; self.released = []
        FakeController.instances.append(self)
    def press(self, key): self.pressed.append(key)
    def release(self, key): self.released.append(key)


class TestInjectionAndVoiceKey(unittest.TestCase):
    """SendInput 默认、WinUHid 可选，语音键按住输入法快捷键。"""

    def setUp(self):
        FakeController.instances = []
        for target, replacement in (
            ('Controller', FakeController),
            ('winuhid_ready', lambda *a: False),
            ('save', lambda *a, **k: None),
        ):
            patcher = unittest.mock.patch.object(appmod, target, replacement)
            patcher.start(); self.addCleanup(patcher.stop)
        with unittest.mock.patch.object(appmod.Window,'refresh_pairing'):
            self.w = appmod.Window(True)
        self.w.config['extensions']['ime_voice_hotkey'] = '<cmd>+h'

    def tearDown(self):
        self.w.vibe = None; self.w = None

    def test_hotkey_tokens(self):
        self.assertEqual(appmod.hotkey_tokens('<cmd>+h'), ('win', 'h'))
        self.assertEqual(appmod.hotkey_tokens('<ctrl>+<shift>+h'), ('ctrl', 'shift', 'h'))

    def test_voice_key_hold_and_release(self):
        self.w.voice_key_down()
        self.assertTrue(FakeController.instances)
        self.assertEqual([str(k) for k in FakeController.instances[-1].pressed],
                         ['Key.cmd', "'h'"])
        self.w.voice_key_up()
        self.assertEqual([str(k) for k in FakeController.instances[-1].released],
                         ["'h'", 'Key.cmd'])

    def test_voice_key_ignores_normal_hotkey_action(self):
        self.w.config['actions']['voice'] = {'type': 'hotkey', 'value': '<cmd>+h'}
        before = len(FakeController.instances)
        self.w.voice_key_down()
        self.assertEqual(len(FakeController.instances), before)

    def test_winuhid_tap_and_sendinput_fallback(self):
        self.w.config['extensions']['inject_mode'] = 'winuhid'
        calls = []
        with unittest.mock.patch.object(appmod, 'winuhid_ready', return_value=True), \
             unittest.mock.patch.object(appmod, 'winuhid_send',
                                        side_effect=lambda op, tokens: calls.append((op, tokens))):
            self.w.send_keys('<cmd>+h')
        self.assertEqual(calls, [('key_tap', ('win', 'h'))])
        before = len(FakeController.instances)
        with unittest.mock.patch.object(appmod, 'winuhid_ready', return_value=True), \
             unittest.mock.patch.object(appmod, 'winuhid_send', side_effect=RuntimeError('boom')):
            self.w.send_keys('<cmd>+h')
        self.assertGreater(len(FakeController.instances), before)

    def test_change_inject_mode(self):
        self.w.inject_combo.setCurrentIndex(1)
        self.assertEqual(self.w.config['extensions']['inject_mode'], 'winuhid')
        self.assertIn('WinUHid', self.w.hid_hint.text())

    def test_qt_key_token(self):
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key_H,
                          Qt.ControlModifier | Qt.ShiftModifier, 'H')
        self.assertEqual(appmod.qt_key_token(event), 'h')

    def test_hotkey_dialog_captures_combo(self):
        dialog = appmod.HotkeyDialog(self.w, '<cmd>+h')
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key_H,
                          Qt.ControlModifier | Qt.ShiftModifier, 'H')
        dialog.keyPressEvent(event)
        self.assertEqual(dialog.value, '<ctrl>+<shift>+h')

    def test_hotkey_dialog_captures_ctrl_win(self):
        """微信语音键 Ctrl+Win 是纯修饰键组合，必须能录入。"""
        dialog = appmod.HotkeyDialog(self.w, '<cmd>+h')
        dialog._on_press(Key.ctrl)
        dialog._on_press(Key.cmd)
        dialog._on_release(Key.cmd)
        dialog._on_release(Key.ctrl)
        QApplication.instance().processEvents()
        self.assertEqual(dialog.value, '<ctrl>+<cmd>')
        self.assertEqual(appmod.hotkey_tokens(dialog.value), ('ctrl', 'win'))


if __name__ == '__main__':
    unittest.main()
