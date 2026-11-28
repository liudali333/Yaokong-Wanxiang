"""任务管理器风格应用选择器单测（离屏，不碰真实进程/窗口）。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtWidgets import QApplication, QDialog
from PySide6.QtCore import Qt
import unittest.mock
import app as appmod

_app = QApplication.instance() or QApplication([])


class FakeProc:
    def __init__(self, pid, name, exe):
        self.info = {'pid': pid, 'name': name, 'exe': exe}


class TestRunningProcesses(unittest.TestCase):
    def test_only_windowed_apps_dedup_and_sorted_by_title(self):
        procs = [
            FakeProc(10, 'svchost.exe', r'C:\Windows\System32\svchost.exe'),  # 无窗口：过滤
            FakeProc(20, 'WeChat.exe', r'C:\Program Files\WeChat\WeChat.exe'),
            FakeProc(21, 'WeChat.exe', r'C:\Program Files\WeChat\WeChat.exe'),  # 同 exe 去重
            FakeProc(30, 'chrome.exe', r'C:\Program Files\Chrome\chrome.exe'),
            FakeProc(40, 'node.exe', ''),  # 无 exe：过滤
        ]
        with unittest.mock.patch.object(appmod, 'window_titles_by_pid',
                                        return_value={20: '微信', 21: '微信', 30: 'Daly Deck 文档'}), \
             unittest.mock.patch.object(appmod.psutil, 'process_iter', return_value=procs):
            rows = appmod.running_processes()
        names = [r['name'] for r in rows]
        self.assertEqual(names, ['chrome.exe', 'WeChat.exe'])  # 只有窗口应用，按标题排序
        self.assertTrue(all(r['has_window'] for r in rows))
        self.assertEqual(next(r for r in rows if r['name'] == 'chrome.exe')['title'], 'Daly Deck 文档')

    def test_no_windows_returns_empty(self):
        procs = [FakeProc(1, 'System', r'C:\Windows\System32\smss.exe')]
        with unittest.mock.patch.object(appmod, 'window_titles_by_pid', return_value={}), \
             unittest.mock.patch.object(appmod.psutil, 'process_iter', return_value=procs):
            self.assertEqual(appmod.running_processes(), [])


class TestOpenProcessApp(unittest.TestCase):
    def test_activates_existing_and_never_spawns(self):
        with unittest.mock.patch.object(appmod, 'activate_process_window', return_value=True), \
             unittest.mock.patch.object(appmod.subprocess, 'Popen') as popen:
            self.assertEqual(appmod.open_process_app('x.exe', 123), 'activated')
            popen.assert_not_called()

    def test_running_without_window_does_not_spawn(self):
        with unittest.mock.patch.object(appmod, 'activate_process_window', return_value=False), \
             unittest.mock.patch.object(appmod, 'process_running', return_value=True), \
             unittest.mock.patch.object(appmod.subprocess, 'Popen') as popen:
            self.assertEqual(appmod.open_process_app('x.exe'), 'running_no_window')
            popen.assert_not_called()

    def test_not_running_spawns_once(self):
        with unittest.mock.patch.object(appmod, 'activate_process_window', return_value=False), \
             unittest.mock.patch.object(appmod, 'process_running', return_value=False), \
             unittest.mock.patch.object(appmod.subprocess, 'Popen') as popen:
            self.assertEqual(appmod.open_process_app('x.exe'), 'launched')
            popen.assert_called_once_with(['x.exe'], shell=False)


class TestAppPickerDialog(unittest.TestCase):
    ROWS = [
        {'pid': 10, 'name': 'WeChat.exe', 'exe': __file__, 'title': '微信', 'has_window': True},
        {'pid': 20, 'name': 'chrome.exe', 'exe': __file__, 'title': '百度一下', 'has_window': True},
        {'pid': 30, 'name': 'Code.exe', 'exe': __file__, 'title': 'daly-deck-mvp', 'has_window': True},
    ]

    def setUp(self):
        patcher = unittest.mock.patch.object(appmod, 'running_processes', return_value=self.ROWS)
        patcher.start(); self.addCleanup(patcher.stop)
        self.dialog = appmod.AppPickerDialog()

    def tearDown(self):
        self.dialog.close()

    def test_loads_only_running_apps(self):
        self.assertEqual(self.dialog.table.rowCount(), 3)
        self.assertIn('共 3 个正在运行的应用', self.dialog.count_label.text())
        self.assertIsNotNone(self.dialog.table.item(0, 0).icon())

    def test_search_filters_by_name(self):
        self.dialog.search.setText('chrome')
        self.assertEqual(self.dialog.table.rowCount(), 1)
        self.assertIn('chrome.exe', self.dialog.table.item(0, 0).text())

    def test_search_filters_by_window_title(self):
        self.dialog.search.setText('微信')
        self.assertEqual(self.dialog.table.rowCount(), 1)
        self.assertIn('WeChat.exe', self.dialog.table.item(0, 0).text())

    def test_accept_selected_path_and_pid(self):
        self.dialog.table.selectRow(1)
        self.dialog._accept()
        self.assertEqual(self.dialog.result(), QDialog.Accepted)
        self.assertEqual(self.dialog.selected, __file__)
        self.assertEqual(self.dialog.selected_pid, 20)

    def test_accept_without_selection_warns(self):
        with unittest.mock.patch.object(appmod.QMessageBox, 'information') as info:
            self.dialog._accept()
            info.assert_called_once()
        self.assertIsNone(self.dialog.selected)


if __name__ == '__main__':
    unittest.main()
