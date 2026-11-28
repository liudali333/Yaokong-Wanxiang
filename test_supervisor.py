"""自愈重连策略与状态文件的单测，不依赖硬件、winrt 或 Qt。"""
import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from supervisor import (RETRY_DELAYS, RuntimeStatus, Supervisor, is_recoverable,
                        reason_from_exception, retry_delay)


class TestPolicy(unittest.TestCase):
    def test_backoff_sequence(self):
        self.assertEqual([retry_delay(n) for n in (1, 2, 3, 4)], [1, 2, 5, 10])

    def test_backoff_caps(self):
        self.assertEqual(retry_delay(99), 10)
        self.assertEqual(retry_delay(0), 1)

    def test_recoverable(self):
        for reason in ('capture_lost', 'hid_host_detached', 'source_unconfirmed',
                       'radio_ambiguous', 'pipe_connect_failed'):
            self.assertTrue(is_recoverable(reason), reason)

    def test_non_recoverable(self):
        for reason in ('permission_cancelled', 'unsupported_layout',
                       'input_identity_unconfirmed', 'sensitive_logging_disabled'):
            self.assertFalse(is_recoverable(reason), reason)

    def test_reason_from_exception_keeps_permission(self):
        # 上游 Client.start() 抛 RuntimeError(中文 message)，必须保留真实原因
        exc = RuntimeError('管理员授权未完成，本次没有接收按键。')
        self.assertEqual(reason_from_exception(exc), 'permission_cancelled')
        self.assertFalse(is_recoverable(reason_from_exception(exc)))

    def test_reason_from_exception_literal_and_fallback(self):
        self.assertEqual(reason_from_exception(RuntimeError('hid_capture_failed')),
                         'hid_capture_failed')
        self.assertEqual(reason_from_exception(RuntimeError('当前蓝牙驱动布局不受支持')),
                         'unsupported_layout')
        self.assertEqual(reason_from_exception(RuntimeError('boom')), 'capture_failed')


class TestRuntimeStatus(unittest.TestCase):
    def test_atomic_write_and_read(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'status.json'
            status = RuntimeStatus(path)
            status.update(state='retrying', reason='capture_lost', attempt=3, next_retry_in=5.0)
            data = json.loads(path.read_text('utf-8'))
            self.assertEqual(data['state'], 'retrying')
            self.assertEqual(data['attempt'], 3)
            self.assertEqual(data['next_retry_in'], 5.0)
            self.assertTrue(data['updated_at'])
            self.assertEqual(status.read()['reason'], 'capture_lost')

    def test_no_device_address(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'status.json'
            status = RuntimeStatus(path)
            status.update(state='connecting', attempt=1)
            text = path.read_text('utf-8')
            self.assertNotIn('addr', text)
            self.assertNotIn('address', text)


class TestSupervisor(unittest.TestCase):
    def test_retries_with_exponential_backoff_then_succeeds(self):
        delays_seen = []
        attempts = {'n': 0}

        def connect():
            attempts['n'] += 1
            return 'capture_lost' if attempts['n'] < 3 else ''

        sup = Supervisor(connect, lambda: None, cancel=threading.Event(),
                         sleep=lambda d: (delays_seen.append(d), False)[1])
        sup.run()
        self.assertEqual(delays_seen, [1, 2])          # 前两次失败 -> 1s、2s
        self.assertEqual(sup.attempt_count, 3)
        self.assertEqual(sup.last_reason, '')

    def test_non_recoverable_stops_immediately(self):
        calls = {'n': 0}

        def connect():
            calls['n'] += 1
            return 'permission_cancelled'

        slept = []
        sup = Supervisor(connect, lambda: None, cancel=threading.Event(),
                         sleep=lambda d: (slept.append(d), False)[1])
        sup.run()
        self.assertEqual(calls['n'], 1)
        self.assertEqual(slept, [])

    def test_exception_reason_kept_and_stops_when_non_recoverable(self):
        # 回归：管理员授权失败曾吞成 capture_failed 导致无限重连
        calls = {'n': 0}
        slept = []
        def connect():
            calls['n'] += 1
            raise RuntimeError('管理员授权未完成，本次没有接收按键。')

        sup = Supervisor(connect, lambda: None, cancel=threading.Event(),
                         sleep=lambda d: (slept.append(d), False)[1])
        sup.run()
        self.assertEqual(calls['n'], 1)
        self.assertEqual(slept, [])
        self.assertEqual(sup.last_reason, 'permission_cancelled')

    def test_consecutive_same_recoverable_reason_stops(self):
        # 即使原因被判为可恢复，连续 5 次相同失败也应停下，避免无限空转
        calls = {'n': 0}
        slept = []
        def connect():
            calls['n'] += 1
            return 'hid_capture_failed'

        sup = Supervisor(connect, lambda: None, cancel=threading.Event(),
                         sleep=lambda d: (slept.append(d), False)[1], max_consecutive=3)
        sup.run()
        self.assertEqual(calls['n'], 3)
        self.assertEqual(len(slept), 2)               # 第三次失败后停，不睡第三次
        self.assertEqual(sup.last_reason, 'hid_capture_failed')

    def test_different_reasons_do_not_count_as_consecutive(self):
        # 交替出现的不同失败原因不算「连续相同」，不会被误停。
        seq = ['capture_lost', 'hid_capture_failed', 'capture_lost', '']
        slept = []
        def connect():
            return seq.pop(0) if seq else ''

        sup = Supervisor(connect, lambda: None, cancel=threading.Event(),
                         sleep=lambda d: (slept.append(d), False)[1], max_consecutive=2)
        sup.run()
        self.assertEqual(slept, [1, 2, 5])            # 三次失败都各自退避，第 4 次成功
        self.assertEqual(sup.last_reason, '')

    def test_cleanup_runs_every_attempt(self):
        cleaned = []

        def connect():
            if len(cleaned) < 2:
                raise RuntimeError('boom')
            return ''

        sup = Supervisor(connect, lambda: cleaned.append(1), cancel=threading.Event(),
                         sleep=lambda d: False)
        sup.run()
        self.assertEqual(len(cleaned), 3)             # 失败失败成功，三次都清理

    def test_stop_during_backoff(self):
        cancel = threading.Event()
        entered = threading.Event()

        def connect():
            return 'capture_lost'

        sup = Supervisor(connect, lambda: None, cancel=cancel,
                         sleep=lambda d: (entered.set(), cancel.wait(d))[1])
        threading.Timer(.05, cancel.set).start()
        sup.run()
        self.assertTrue(entered.is_set())
        self.assertEqual(sup.attempt_count, 1)

    def test_state_written_to_status_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'status.json'
            status = RuntimeStatus(path)
            calls = {'n': 0}

            def connect():
                calls['n'] += 1
                return '' if calls['n'] >= 2 else 'capture_lost'

            sup = Supervisor(connect, lambda: None, status=status,
                             cancel=threading.Event(), sleep=lambda delay: False)
            sup.run()
            self.assertEqual(status.read()['state'], 'idle')
            self.assertEqual(status.read()['attempt'], 2)


class TestDriverPackages(unittest.TestCase):
    def test_bundled_winuhid_package_complete(self):
        import setup_services as ss
        package = ss.bundled_package()
        if package is None:self.skipTest('公开仓库不附带可选 WinUHid 驱动包')
        for name in ('WinUHidDriver.inf', 'WinUHidDriver.cat',
                     'WinUHidDriver.dll', 'WinUHidCertificate.cer'):
            self.assertTrue((Path(package) / name).is_file(), name)

    def test_install_script_bundled(self):
        import setup_services as ss
        self.assertTrue((ss.SCRIPTS / 'install-winuhid.ps1').is_file())

    def test_driver_state_shape(self):
        import setup_services as ss
        state = ss.winuhid_state()
        for key in ('installed', 'installer', 'package', 'missing'):
            self.assertIn(key, state)
        if ss.bundled_package() is not None:
            self.assertTrue(state['installer'])
            self.assertEqual(state['missing'], ())


class ReviewRegression(unittest.TestCase):
    def test_cleanup_failure_stops_retry(self):
        attempts=[]; messages=[]
        def connect(): attempts.append(1); return 'capture_failed'
        def cleanup(): raise RuntimeError('not stopped')
        with tempfile.TemporaryDirectory() as folder:
            status=RuntimeStatus(Path(folder)/'state.json')
            supervisor=Supervisor(connect,cleanup,status=status,notify=messages.append,sleep=lambda _:False)
            supervisor.run()
            self.assertEqual(len(attempts),1)
            self.assertEqual(status.read()['state'],'failed')
            self.assertEqual(status.read()['reason'],'cleanup_failed')
    def test_uninstall_does_not_start_installer_if_cache_missing(self):
        import setup_services
        with patch.object(setup_services,'_cached_installer',return_value=None), patch.object(setup_services,'download_installer') as download:
            with self.assertRaises(RuntimeError):setup_services.vb_cable_uninstall()
            download.assert_not_called()

if __name__ == '__main__':
    unittest.main()
