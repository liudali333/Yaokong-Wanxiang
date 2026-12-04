"""Chromecast receiver adapter using MoteDeck v0.3.7 (GPL-3.0).

连接保持策略照 0.3.8 移植：单次连接失败后按 1/2/5/10 秒退避自动重连，
每次尝试都在 finally 里清理，退避期间 stop() 能立即打断。
"""
import asyncio, sys, threading, logging
from pathlib import Path
sys.path.insert(0, str(Path(__file__).with_name('upstream')))
from yaokong_wanxiang.button_gesture import ButtonGestureDispatcher
from yaokong_wanxiang.chromecast_client import Client, message
from yaokong_wanxiang import remote_selection
from supervisor import RuntimeStatus, Supervisor

MAP = {'mic': 'voice', 'volume_mute': 'mute', 'input_source': 'input'}
TRIGGER = {'single_click': 'single', 'double_click': 'double', 'long_press': 'long'}

LOG = logging.getLogger('daly.remote')


async def discover():
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    selector = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    devices = await DeviceInformation.find_all_async_aqs_filter_and_additional_properties(
        selector, ['System.Devices.Aep.ContainerId'])
    found = set()
    for info in devices:
        if (info.name or '').strip().casefold() == 'chromecast remote':
            try:
                found.add(remote_selection.candidate_key(info))
            except (ValueError, OSError, TypeError):
                pass
    return list(found)


class Receiver:
    def __init__(self, emit, status, on_press=None, on_release=None, *, status_path=None):
        self.emit = emit
        self.status = status
        self.on_press = on_press or (lambda key: None)
        self.on_release = on_release or (lambda key: None)
        self.client = None
        self.running = False
        self.cancel = threading.Event()
        self.thread = None
        self.gestures = ButtonGestureDispatcher(
            is_action_configured=lambda k, t: True,
            on_trigger=lambda k, t: self.emit(MAP.get(k, k), TRIGGER[t.value]))
        self.runtime = RuntimeStatus(
            Path(status_path) if status_path else Path(__file__).with_name('daly-runtime-status.json'))
        self.supervisor = Supervisor(
            self._connect_once, self._cleanup, status=self.runtime, cancel=self.cancel,
            on_state=lambda state, reason, delay: self._on_state(state, reason, delay),
            notify=self._notify)

    def edge(self, edge):
        if self.cancel.is_set():
            return
        key = MAP.get(edge.button, edge.button)
        if edge.action == 'down':
            self.on_press(key)
            if key != 'voice':
                self.gestures.press(edge.button)
        elif edge.action == 'up':
            self.on_release(key)
            if key != 'voice':
                self.gestures.release(edge.button)
        elif edge.action == 'cancel':
            self.gestures.reset()

    def _connect_once(self):
        """单次连接：发现设备 -> 启动接收 -> 阻塞到断开或取消，返回失败原因。"""
        LOG.info('开始发现已配对设备')
        self.status('正在查找已配对的 Chromecast Remote…')
        keys = asyncio.run(discover())
        if self.cancel.is_set():
            return 'stopped'
        if len(keys) != 1:
            detail = '需要恰好一台已配对的 Chromecast Remote，当前找到 %d 台。请检查蓝牙配对。' % len(keys)
            LOG.warning('device discovery: %s', detail)
            self.status(detail)
            return 'source_unconfirmed' if not keys else 'radio_ambiguous'
        self.status('正在启动接收器；如 Windows 请求管理员授权，请确认。')
        client = Client(keys[0], mode='run', on_edge=self.edge, on_lost=self.gestures.reset)
        self.client = client
        client.start(cancel_event=self.cancel)
        self.running = True
        LOG.info('按键接收已就绪')
        self.status('遥控器按键接收已就绪')
        while not self.cancel.wait(.2) and not client.finished.is_set():
            pass
        if self.cancel.is_set():
            return 'stopped'
        reason = client.reason or 'capture_failed'
        LOG.warning('接收中断 stage=%s reason=%s code=%s',
                    client.failure_stage, reason, client.failure_code)
        self.status('接收已中断：' + message(reason))
        return reason

    def _cleanup(self):
        """每次尝试结束都执行，不遗漏失败路径。"""
        self.running = False
        self.gestures.reset()
        if self.client:
            try:
                self.client.stop()
            except Exception:
                LOG.exception('接收器未确认退出')
                raise
            self.client = None

    # 人话提示：把内部 reason 翻成用户能照着做的动作。
    _HINTS = {
        'permission_cancelled': '管理员授权未完成——请在弹出的 UAC 窗口点「是」，然后重新启动服务。',
        'permission_required': '需要管理员授权——请允许 UAC 弹窗后重试。',
        'hid_capture_failed': '按键捕获失败——请运行 fix_capture.py 修复蓝牙 ETW 设置，并关闭其他遥控器程序后重试；不需要 WinUHid。',
        'hid_symbol_unavailable': '找不到蓝牙驱动的按键入口——请检查网络后重试，或导出日志核查。',
        'source_unconfirmed': '未找到已配对的 Chromecast Remote——请先在 Windows 蓝牙设置里配对。',
        'unsupported_layout': '当前蓝牙驱动布局不受支持，重连无济于事，请导出日志核查。',
    }

    def _on_state(self, state, reason, delay):
        if state == 'retrying':
            self.status('第 %d 次接收已断开，%.0f 秒后自动重连（%s）'
                        % (self.supervisor.attempt_count, delay, reason or 'unknown'))

    def _notify(self, text):
        """把 supervisor 的原始文案翻成人话再写日志。"""
        for reason, hint in self._HINTS.items():
            if reason in text:
                self.status(hint)
                return
        self.status(text)

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        if self.client is not None:
            self.status('上次接收器尚未确认退出，无法重启服务；请重启应用后检查。')
            return
        self.cancel.clear()
        self.thread = threading.Thread(target=self._run, daemon=True, name='daly-receiver')
        self.thread.start()

    def _run(self):
        try:
            self.supervisor.run()
        except Exception:
            LOG.exception('接收线程异常退出')
            self.status('接收线程异常退出，请查看日志。')
        finally:
            self.running = False
            self.gestures.reset()

    def stop(self):
        LOG.info('请求停止接收')
        self.cancel.set()
        self.gestures.reset()
        self.status('正在停止接收服务…')
