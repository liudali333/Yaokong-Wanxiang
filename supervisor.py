"""连接自愈策略与会话状态（照 MoteDeck 0.3.8 的 ConnectionSupervisor / runtime status 思路）。

刻意不依赖 Qt、winrt 或具体 BLE 后端，便于用假的连接函数单测。

- 可恢复原因按 1/2/5/10 秒退避，之后固定 10 秒；失败会重置退避。
- 明确的不可恢复原因（权限、设备身份、不支持的布局）不重试，避免无限循环。
- 状态文件只写连接态/尝试次数/倒计时/原因，不写设备地址或录音数据。
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

LOG = logging.getLogger('daly.supervisor')

# 0.3.8 RECOVERABLE_REASONS：蓝牙休眠、驱动宿主重启等短暂消失，重枚举即可恢复。
RECOVERABLE_REASONS = frozenset({
    'hid_host_detached', 'hid_callback_failed', 'hid_queue_overflow',
    'hid_capture_failed', 'hid_source_unconfirmed', 'capture_lost',
    'capture_failed', 'radio_ambiguous',
    # 0.3.7 Client 的等价原因：设备未唤醒 / 接口尚未就绪 / 子进程握手失败。
    'source_unconfirmed', 'input_interface_unavailable',
    'pipe_connect_failed', 'peer_identity_failed',
})
# 这些原因重连解决不了，必须由用户处理（授权、选设备、换遥控器）。
NON_RECOVERABLE_REASONS = frozenset({
    'permission_cancelled', 'sensitive_logging_disabled',
    'sensitive_logging_enable_failed', 'unsupported_layout',
    'input_identity_unconfirmed', 'input_payload_unavailable',
})
RETRY_DELAYS = (1.0, 2.0, 5.0, 10.0)


def retry_delay(attempt: int) -> float:
    """第 N 次重连前的等待秒数：1/2/5/10，之后固定 10 秒。"""
    return RETRY_DELAYS[min(max(attempt, 1), len(RETRY_DELAYS)) - 1]


def is_recoverable(reason: str) -> bool:
    if reason in NON_RECOVERABLE_REASONS:
        return False
    return reason in RECOVERABLE_REASONS


_KNOWN_REASONS = RECOVERABLE_REASONS | NON_RECOVERABLE_REASONS


def reason_from_exception(exc: Exception) -> str:
    """从上游异常里提取真实 reason；识别不了才回落 capture_failed。

    上游 Client.start() 抛的是 RuntimeError(message(reason))，消息是中文，
    所以除了 reason 字面量，也用中文关键短语兜底（授权/权限/布局不受支持）。
    """
    text = str(exc)
    for reason in sorted(_KNOWN_REASONS, key=len, reverse=True):
        if reason in text:
            return reason
    lowered = text.casefold()
    if '管理员授权' in text or 'permission' in lowered or '授权未完成' in text:
        return 'permission_cancelled'
    if '布局' in text or 'layout' in lowered or '不支持' in text:
        return 'unsupported_layout'
    if '身份' in text or 'identity' in lowered:
        return 'peer_identity_failed'
    return 'capture_failed'


class RuntimeStatus:
    """会话内原子 JSON 状态，供 UI 和外部诊断读取；进程启动时重置。"""

    FIELDS = ('state', 'reason', 'attempt', 'next_retry_in', 'updated_at')

    def __init__(self, path: Path, *, reset: bool = True):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.data = dict(state='idle', reason='', attempt=0, next_retry_in=0.0, updated_at='')
        if reset:
            self.data['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
            self.write()

    def update(self, **fields) -> None:
        with self._lock:
            for key, value in fields.items():
                if key in self.FIELDS:
                    self.data[key] = value
            self.data['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
            self.write()

    def write(self) -> None:
        """原子写：临时文件 + os.replace，避免读到半个 JSON。"""
        payload = json.dumps(self.data, ensure_ascii=False, indent=2)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(prefix=self.path.name + '.', dir=str(self.path.parent))
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                handle.write(payload)
            os.replace(temp, self.path)
        except BaseException:
            try:
                os.unlink(temp)
            except OSError:
                pass
            raise

    def read(self) -> dict:
        with self._lock:
            try:
                return dict(self.data)
            except OSError:
                return dict(self.data)


class Supervisor:
    """线程版 connect -> wait -> finally cleanup -> 退避重试循环。

    与上游 asyncio 版同构，但用 threading.Event 以适配 Daly Deck 现有的
    Receiver 线程模型；stop() 在退避等待中也能立即打断。
    """

    def __init__(self, connect: Callable[[], Optional[str]], cleanup: Callable[[], None],
                 status: Optional[RuntimeStatus] = None, cancel: Optional[threading.Event] = None,
                 on_state: Optional[Callable[[str, str, float], None]] = None,
                 notify: Optional[Callable[[str], None]] = None,
                 *, recover: Callable[[str], bool] = is_recoverable,
                 delays: tuple = RETRY_DELAYS, sleep: Callable[[float], bool] = None,
                 max_consecutive: int = 5):
        self._connect = connect
        self._cleanup = cleanup
        self.status = status
        self.cancel = cancel or threading.Event()
        self.on_state = on_state or (lambda state, reason, delay: None)
        self.notify = notify or (lambda text: None)
        self._recover = recover
        self._delays = tuple(delays) or RETRY_DELAYS
        # sleep(delay) -> True 表示被外部取消打断；默认用 cancel.wait，退避中立即可停。
        self._sleep = sleep or (lambda delay: self.cancel.wait(delay))
        self.attempt_count = 0
        self.last_reason = ''
        self._consecutive_reason = ''
        self._consecutive_count = 0
        self._max_consecutive = max(2, max_consecutive)

    def _state(self, state: str, reason: str = '', next_retry_in: float = 0.0) -> None:
        if self.status:
            self.status.update(state=state, reason=reason, attempt=self.attempt_count,
                               next_retry_in=round(next_retry_in, 2))
        self.on_state(state, reason, next_retry_in)

    def stop(self) -> None:
        self.cancel.set()
        self._state('stopping', self.last_reason)

    def run(self) -> None:
        while not self.cancel.is_set():
            self.attempt_count += 1
            reason = ''
            cleanup_failed = False
            try:
                self._state('connecting')
                reason = self._connect() or ''
            except Exception as exc:  # 任何连接异常都要进 cleanup 与重试判断
                # 关键：优先保留上游抛出的真实 reason（如 permission_cancelled）。
                # 一律吞成 capture_failed 会把「授权未确认」这种需人工处理的
                # 失败变成无限重连，用户看到的只有 10 秒一次的空转。
                reason = reason_from_exception(exc)
                LOG.warning('connect failed attempt=%d reason=%s type=%s detail=%s',
                            self.attempt_count, reason, type(exc).__name__, exc)
            finally:
                # 结构性地保证每次尝试都清理，失败路径不遗留半开的接收器。
                try:
                    self._cleanup()
                except Exception:
                    LOG.exception('cleanup failed attempt=%d', self.attempt_count)
                    cleanup_failed = True
            if cleanup_failed:
                self.last_reason = 'cleanup_failed'
                self._state('failed', self.last_reason)
                self.notify('接收器退出未确认，已停止自动重连，请重启应用后检查。')
                return
            self.last_reason = reason
            if self.cancel.is_set():
                break                      # 主动停止
            if not reason:
                # 连接曾成功保持到结束：重置连续失败计数，下次再断从头退避。
                self._consecutive_reason = ''
                self._consecutive_count = 0
                break
            # 同一原因连续失败：说明重连解决不了（驱动/授权/固件），停下来提示。
            if reason == self._consecutive_reason:
                self._consecutive_count += 1
            else:
                self._consecutive_reason = reason
                self._consecutive_count = 1
            if not self._recover(reason):
                self._state('failed', reason)
                self.notify('接收已停止：该原因需要人工处理（' + reason + '）')
                break
            if self._consecutive_count >= self._max_consecutive:
                self._state('failed', reason)
                self.notify('接收已停止：连续 %d 次都是「%s」，重连无法解决，请先处理该问题再启动。'
                            % (self._consecutive_count, reason))
                LOG.warning('stop after %d consecutive failures reason=%s',
                            self._consecutive_count, reason)
                break
            delay = self._delays[min(max(self.attempt_count, 1), len(self._delays)) - 1]
            self._state('retrying', reason, delay)
            self.notify('接收中断（%s），%.0f 秒后自动重连…' % (reason or 'unknown', delay))
            if self._sleep(delay):
                break
        self._state('stopped' if self.cancel.is_set() else 'idle', self.last_reason)
