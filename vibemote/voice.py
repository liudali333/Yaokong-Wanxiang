# -*- coding: utf-8 -*-
"""语音通道：遥控器语音键 + 遥控器麦克风 → 虚拟声卡。

两条链路都在 ATVV 私有服务（ab5e0001）上，和普通按键走的 HID 完全不同：

    ab5e0002  控制特征（写）   —— 连上后发一次 GET_CAPS 让遥控器进录音态
    ab5e0003  音频特征（通知） —— 16kHz IMA ADPCM，128 字节一帧，无帧头
    ab5e0004  状态特征（通知） —— b[0]==0x04 按住语音键 / 0x00 松开

音频处理全部用纯 Python（不依赖 numpy）：128B ADPCM → 256 个 16k 样本 →
去直流 → 线性插值升到 48k → 增益 / AGC → 软限幅 → 虚拟声卡。
16k 解码 + 48k 输出一共才 6.4 万样本/秒，纯 Python 绰绰有余。

★ 铁律：遥控器的 BLE 通道同一时间只能有一个客户端。第二个客户端拿到的
  服务表只剩 4 个基础服务（1800/1801/180a/180f），ATVV 会整个消失 ——
  日志表现就是「缺少 ATVV 特征」。所以每次开新会话前必须先把上一条关干净。
"""
from __future__ import annotations

import asyncio
import ctypes
import math
import threading
import time

import i18n
import keys

ADDR_DEFAULT = ""
_VOICE_SESSION_LOCK = threading.Lock()

ATVV_CTL = "ab5e0002"
ATVV_AUDIO = "ab5e0003"
ATVV_STATUS = "ab5e0004"

SR_IN, SR_OUT = 16000, 48000


def probe_mic(seconds=1.0):
    """读一秒**系统默认输入设备**，报出峰值 —— 给"声音输入不进去"这类问题定性。

    为什么要它：用户报"不管电脑麦克风阵列还是遥控器，电平都是 0"时，第一件要分清的是
    **系统这边本来就没声音**（隐私设置/设备静音/驱动卡死/硬件静音键）还是**我们没读到**。
    这里用和普通应用完全一样的方式（WASAPI 默认输入端点）读一秒，把原始峰值写进日志 ——
    连 0 都是 0 的话，就是系统侧的事，跟本程序无关。

    ⚠ 不用 sd.rec / numpy：本项目刻意不依赖 numpy（声音处理是纯 Python），
    所以走 RawInputStream + int16 字节，峰值用标准库 array 算。
    """
    import sounddevice as sd
    from array import array
    try:
        dev = sd.default.device[0]
    except Exception:
        dev = None
    name = i18n.L("（没有默认输入设备）", "(no default input device)")
    try:
        if dev is not None and int(dev) >= 0:
            name = str(sd.query_devices(int(dev))["name"])
    except Exception:
        pass
    frames = max(1, int(16000 * seconds))
    try:
        with sd.RawInputStream(device=dev, samplerate=16000, channels=1,
                               dtype="int16", blocksize=1600) as st:
            raw = bytes(st.read(frames)[0])
        a = array("h")
        a.frombytes(raw[:len(raw) - (len(raw) % 2)])
        peak = max((abs(v) for v in a), default=0)
    except Exception as e:
        return i18n.L(f"麦克风自检失败：{type(e).__name__}: {e}",
                      f"Microphone self-check failed: {type(e).__name__}: {e}")
    lvl = 100.0 * peak / 32768.0
    if lvl < 0.5:
        verdict = i18n.L(
            "→ 读数几乎是 0，说明**系统这边就没有声音进来**（跟本程序无关）。按顺序查："
            "① 设置 → 隐私和安全性 → 麦克风（允许访问 + 允许桌面应用）；"
            "② 该设备的「级别」有没有被拉到 0 或被静音；"
            "③ 笔记本的**麦克风静音键/指示灯**（硬件静音会让所有输入都是 0）；"
            "④ 重启一次电脑（音频驱动卡死时只有重启能救）；"
            "⑤ 关掉可能独占麦克风的其他程序（会议/变声/OBS）。",
            "→ Essentially 0, which means **no audio is reaching Windows at all** (nothing to do "
            "with this program). Check in order: (1) Settings → Privacy & security → Microphone "
            "(allow access + allow desktop apps); (2) that device's Level slider / mute; (3) a laptop's "
            "microphone-mute key or LED (hardware mute zeroes every input); (4) reboot (a stuck audio "
            "driver only recovers on reboot); (5) close programs that may hold the mic exclusively "
            "(meetings / voice changers / OBS).")
    else:
        verdict = i18n.L("→ 电平正常（对着麦克风说话时应有明显读数）。",
                         "→ Level looks normal (talking into the mic should read clearly).")
    return i18n.L(
        f"麦克风自检：默认输入设备「{name}」，{seconds:.0f} 秒内峰值 {lvl:.1f}%"
        f"（原始 {peak}/32768）。{verdict}"
        + _cable_naming_hint(),
        f"Microphone self-check: default input “{name}”, peak over {seconds:.0f}s is {lvl:.1f}% "
        f"(raw {peak}/32768). {verdict}"
        + _cable_naming_hint(en=True))


def _dev_name(idx):
    """设备索引 → 名字（find_cable 返回的是索引；日志给用户看要用名字）。"""
    try:
        import sounddevice as sd
        return str(sd.query_devices(int(idx))["name"])
    except Exception:
        return ""


def _cable_naming_hint(en=False):
    """把 VB-CABLE 那对"反直觉"的名字说清楚 —— 每个用户都会问一次。"""
    try:
        cable_in, cable_out = find_cable()
    except Exception:
        cable_in = cable_out = None
    n_in = _dev_name(cable_in) or "CABLE Input"
    n_out = _dev_name(cable_out) or "CABLE Output"
    if not (cable_in is not None or cable_out is not None):
        return ""
    if en:
        return (f" Note: VB-CABLE names its ends from the cable's point of view — "
                f"「{n_in}」 shows up under **Playback** (programs write into it) "
                f"and 「{n_out}」 shows up under **Recording** (programs read from it). "
                f"So the IME must pick the Output end: this program writes into the Input end.")
    return (f" 注：VB-CABLE 的名字是「从线缆角度」起的 —— "
            f"「{n_in}」出现在**播放设备**里（程序往里写），"
            f"「{n_out}」出现在**录制设备**里（程序从它读）。"
            f"所以输入法要选的是 **Output** 那一个：本程序往 Input 那一端写。")


UNSTICK_COOLDOWN = 600.0        # 自动解卡最短间隔（秒）：别把用户蓝牙反复关开


async def unstick_bluetooth():
    """把蓝牙电台关开一次 —— 拆掉"被系统 HID 攥住"的那条唯一 BLE 连接。

    为什么用 Windows 的 Radio API（而不是 PnP）：
      ① 它跟「设置 → 蓝牙」那个开关是**同一个机制**，实测**不需要管理员**；
      ② PnP 那条路在真机上根本走不通（`Disable-PnpDevice` 对某些 Intel 电台直接报
         "不支持" HRESULT 0x8004100c，`pnputil /restart-device` 又要求重启系统）；
      ③ 它能**读回状态** —— 所以可以确认"确实开回来了"，绝不会把电台丢在关闭状态
         （这正是用户最怕的事："我的蓝牙设备全没了"）。

    返回 (结果, 说明)：restarted / turned-on / unavailable / failed
    """
    try:
        from winrt.windows.devices.radios import Radio, RadioKind, RadioState
    except Exception as e:
        return "unavailable", i18n.L(f"没有 Radio API（{e!r}）",
                                     f"the Radio API is unavailable ({e!r})")
    radio = None
    try:
        for r in await Radio.get_radios_async():
            if r.kind == RadioKind.BLUETOOTH:
                radio = r
                break
    except Exception as e:
        return "unavailable", i18n.L(f"读蓝牙电台失败：{type(e).__name__}: {e}",
                                     f"could not read the Bluetooth radio: "
                                     f"{type(e).__name__}: {e}")
    if radio is None:
        return "unavailable", i18n.L("系统里没有蓝牙电台", "no Bluetooth radio on this system")
    if radio.state != RadioState.ON:
        # 本来就关着：只打开，不再去关它（少一个动作少一份风险）
        for _ in range(3):
            try:
                await radio.set_state_async(RadioState.ON)
            except Exception:
                pass
            await asyncio.sleep(1.5)
            if radio.state == RadioState.ON:
                return "turned-on", i18n.L("电台原本是关的，已打开", "it was off; turned it on")
        return "failed", i18n.L(f"打不开蓝牙（当前状态 {radio.state}）",
                                f"could not turn Bluetooth on (state {radio.state})")
    try:
        await radio.set_state_async(RadioState.OFF)
    except Exception as e:
        return "failed", i18n.L(f"关闭蓝牙失败：{type(e).__name__}: {e}",
                                f"could not turn Bluetooth off: {type(e).__name__}: {e}")
    await asyncio.sleep(3.0)
    for attempt in range(1, 4):
        try:
            await radio.set_state_async(RadioState.ON)
        except Exception:
            pass
        await asyncio.sleep(2.0)
        if radio.state == RadioState.ON:
            return "restarted", i18n.L(f"第 {attempt} 次确认已开回",
                                       f"confirmed back on (attempt {attempt})")
    return "failed", i18n.L(f"关开之后没能开回来（当前状态 {radio.state}）—— "
                            f"请立刻到「设置 → 蓝牙」手动打开",
                            f"it did not come back on (state {radio.state}) — "
                            f"turn Bluetooth back on in Settings right away")


def pairing_hint(name, text):
    """把蓝牙那几句"天书"翻译成该干什么。

    真机见过两次（别人机器上）：
      · `BleakGATTProtocolError: (5, 'GATT Protocol Error: Insufficient Authentication')`
        —— 遥控器的 ATT 服务要求一条**已加密**的链路，而 Windows 这边没拿那对密钥，
        **几乎都是配对没配好**：最有效的是"删掉设备重新配对"，不是重启程序、更不是动驱动。
      · 连接直接被拒/找不到设备 —— 系统里根本没配好这台设备。
    返回空串表示"这句我认不出来，不瞎猜"。
    """
    t = f"{name} {text}".lower()
    if "insufficient authentication" in t or "insufficient_authentication" in t:
        return i18n.L(
            "语音：遥控器要求一条已加密的链路（GATT Insufficient Authentication）—— "
            "通常是配对没配好。请到「设置 → 蓝牙和其他设备」把遥控器**删除设备**，"
            "然后按住遥控器的【返回 + 主页】重新配对，回来再点「重启」。"
            "（不用动驱动、不用重装程序）",
            "Voice: the remote requires an encrypted link (GATT Insufficient Authentication) — "
            "this is almost always an incomplete pairing. Remove the device under "
            "Settings → Bluetooth & devices, then hold 【Back + Home】 on the remote to pair it "
            "again, and click Restart afterwards. (No drivers, no reinstall.)")
    if "not paired" in t or "unreachable" in t or "not found" in t or "device not found" in t:
        return i18n.L(
            "语音：系统里找不到这台设备 —— 先在「设置 → 蓝牙和其他设备」把它配上，再点「重启」。",
            "Voice: the device was not found in Windows — pair it under "
            "Settings → Bluetooth & devices first, then click Restart.")
    return ""
FRAME_BYTES = 128
# 高通截止频率：人声主体在 300–3400 Hz，男声基频最低 ~85 Hz，
# 所以 100 Hz 既安全又够用（ASR 前端一般 80–100 Hz 起）。
# 实测不切的时候 0–50 Hz 占了 7.4% 的能量、还有 ±600 的直流漂移在带偏 AGC。
HP_FC = 100.0

STEP_TABLE = [
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230,
    253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963,
    1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327,
    3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442,
    11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24686, 27086, 29794,
    32767,
]
INDEX_TABLE = [-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8]


# ============================================================ 音频元件
class ImaDecoder:
    """跨帧连续的 IMA/DVI ADPCM 解码器，输出 int16 列表。

    ATVV 是**高 nibble 先**（与 IMA 标准相反）。写反了会让
    直流偏移到 43.8% 满量程 —— 这是判断 nibble 顺序的决定性证据。
    """

    def __init__(self):
        self.predictor = 0
        self.index = 0

    def reset(self):
        self.predictor = 0
        self.index = 0

    def decode(self, data: bytes) -> list:
        pred, idx = self.predictor, self.index
        out = []
        for byte in data:
            for nib in (byte >> 4, byte & 0x0F):
                step = STEP_TABLE[idx]
                diff = step >> 3
                if nib & 1:
                    diff += step >> 2
                if nib & 2:
                    diff += step >> 1
                if nib & 4:
                    diff += step
                pred = pred - diff if nib & 8 else pred + diff
                if pred > 32767:
                    pred = 32767
                elif pred < -32768:
                    pred = -32768
                idx += INDEX_TABLE[nib]
                if idx < 0:
                    idx = 0
                elif idx > 88:
                    idx = 88
                out.append(pred)
        self.predictor, self.index = pred, idx
        return out


class DcBlocker:
    """一阶高通，抹掉遥控器麦克风的直流偏置。y[n]=x[n]-x[n-1]+a*y[n-1]"""

    def __init__(self, a=0.995):
        self.a = a
        self.x1 = 0.0
        self.y1 = 0.0

    def process(self, x):
        out = []
        for v in x:
            y = v - self.x1 + self.a * self.y1
            self.x1 = v
            self.y1 = y
            out.append(y)
        return out


class HighPass:
    r"""二阶高通（RBJ biquad）：把**不属于人声的低频**整段拿掉。

    为什么需要（实测数据）：把虚拟声卡线上的语音拿去算频谱，得到
        0–20 Hz 3.4% / 20–50 Hz 4.0% / 50–100 Hz 10.5% / 100–200 Hz 17.2%
    而对照（同一套分析跑标准语音）0–50 Hz 只有 1.1%。
    更要命的是**每 170 ms 的直流均值在 ±600 之间漂移**（满量程 32768）——
    那是 IMA ADPCM 在低码率下步长自适应慢留下的**缓慢漂移**，不是人声。

    它有两个直接危害：
      · 占掉了 AGC 的动态范围：AGC 盯的是**峰值**，而峰值被这个漂移/隆隆声顶着，
        于是增益被压低，真正的人声（300–3400 Hz）反而录得偏小；
      · 识别器看的是语音特征，这些低频纯属噪声。

    人声主体在 300–3400 Hz，男声基频最低到 ~85 Hz，所以切在 100 Hz 既安全又够用
    （电话带宽的标准做法是 300 Hz 起，ASR 前端一般 80–100 Hz 起）。
    """

    def __init__(self, fc=100.0, sr=16000.0, q=0.707):
        w0 = 2.0 * math.pi * fc / sr
        cw, sw = math.cos(w0), math.sin(w0)
        alpha = sw / (2.0 * q)
        b0, b1, b2 = (1.0 + cw) / 2.0, -(1.0 + cw), (1.0 + cw) / 2.0
        a0, a1, a2 = 1.0 + alpha, -2.0 * cw, 1.0 - alpha
        self.b0, self.b1, self.b2 = b0 / a0, b1 / a0, b2 / a0
        self.a1, self.a2 = a1 / a0, a2 / a0
        self.x1 = self.x2 = self.y1 = self.y2 = 0.0

    def process(self, x):
        out = []
        b0, b1, b2, a1, a2 = self.b0, self.b1, self.b2, self.a1, self.a2
        x1, x2, y1, y2 = self.x1, self.x2, self.y1, self.y2
        for v in x:
            y = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2, x1 = x1, v
            y2, y1 = y1, y
            out.append(y)
        self.x1, self.x2, self.y1, self.y2 = x1, x2, y1, y2
        return out

    def reset(self):
        self.x1 = self.x2 = self.y1 = self.y2 = 0.0


class Resampler3x:
    """16k → 48k：整数倍线性插值，跨块保持相位。"""

    def __init__(self, factor=3):
        self.f = factor
        self.prev = 0.0

    def process(self, x):
        if not x:
            return []
        out = []
        prev = self.prev
        f = self.f
        for v in x:
            step = (v - prev) / f
            cur = prev
            for _ in range(f):
                cur += step
                out.append(cur)
            prev = v
        self.prev = prev
        return out


class Agc:
    """极简自动增益：跟踪近段峰值，向目标电平靠拢（带上下限）。"""

    def __init__(self, target=0.35, lo=1.0, hi=12.0, decay=0.995):
        self.target, self.lo, self.hi, self.decay = target, lo, hi, decay
        self.peak = 0.0
        self.gain = 1.0
        self.blocks = 0

    def process(self, x):
        peak = 0.0
        for v in x:
            a = v if v >= 0 else -v
            if a > peak:
                peak = a
        self.peak = max(peak, self.peak * self.decay)
        if self.blocks % 20 == 0 and self.peak > 1e-4:
            want = self.target / self.peak
            self.gain = max(self.lo, min(self.hi, want))
        self.blocks += 1
        g = self.gain
        return [v * g for v in x]


class Sink:
    """把 PCM 写进虚拟声卡的输出端点（CABLE Input）。

    用 RawOutputStream + 阻塞写：不需要 numpy，也不需要处理回调缓冲区类型。
    实时缓冲约 3 秒，延迟输出时最多缓存 30 秒。采集和播放是两个独立时钟，
    速率微差会让积压一路涨，延迟就变成「听到几百毫秒前的声音」。
    """

    def __init__(self, device, gain=4.0, agc=True, soft_k=0.9, on_log=None, on_pcm=None):
        self.device = device
        self.gain = gain
        self.use_agc = agc
        self.soft_k = soft_k
        self.on_log = on_log or (lambda m: None)
        self.on_pcm = on_pcm
        self.lock = threading.Lock()
        self.buf = bytearray()
        self.max_bytes = SR_OUT * 3 * 4
        self.resume_at = 0.0
        self.stream = None
        self.thread = None
        self.run_flag = threading.Event()
        self.alive = False                  # 出口是否可用（看护任务据此重建）
        self.decoder = ImaDecoder()
        self.dc = DcBlocker()
        self.sample_rate = SR_IN
        self.hp = HighPass(HP_FC, self.sample_rate)     # ★ 去掉低频漂移/隆隆声，让 AGC 盯着人声
        self.rs = Resampler3x()
        self.agc = Agc()
        self.frames = 0
        self.underruns = 0

    def start(self):
        import sounddevice as sd
        self.stream = sd.RawOutputStream(device=self.device, samplerate=SR_OUT,
                                         channels=2, dtype="int16",
                                         blocksize=int(SR_OUT * 0.02))
        self.stream.start()
        self.run_flag.set()
        self.alive = True
        self.thread = threading.Thread(target=self._pump, daemon=True, name="audio-out")
        self.thread.start()

    def _pump(self):
        chunk = int(SR_OUT * 0.02) * 4              # 20ms 立体声 int16
        silent = b"\x00" * chunk
        fails = 0
        while self.run_flag.is_set():
            with self.lock:
                if time.monotonic() < self.resume_at:
                    data = silent
                elif len(self.buf) >= chunk:
                    data = bytes(self.buf[:chunk])
                    del self.buf[:chunk]
                else:
                    # 不足一个输出块时保留已有音频，补静音而不是一直等待。
                    data = bytes(self.buf) + silent[len(self.buf):]
                    self.buf.clear()
                    self.underruns += 1
            try:
                self.stream.write(data)
                fails = 0
            except Exception:
                # 连续半秒都写不进去 = 设备被拔了/音频服务重启了 → 判掉线，
                # 让看护任务重建一条（开机时尤其常见）。
                fails += 1
                if fails > 25:
                    self.alive = False
                    return
                time.sleep(0.02)

    def feed_adpcm(self, frame: bytes):
        if not self.alive:
            return
        self.frames += 1
        pcm = self.decoder.decode(frame)
        x = self.dc.process(pcm)
        x = self.hp.process(x)                      # 高通：低频漂移在这里被拿掉
        x = self.rs.process(x)                      # -> 48k float
        if self.use_agc:
            x = self.agc.process([v / 32768.0 for v in x])
        else:
            x = [v / 32768.0 * self.gain for v in x]
        k = self.soft_k
        out = bytearray()
        for v in x:
            s = int(k * math.tanh(v / k) * 32767.0)
            if s > 32767:
                s = 32767
            elif s < -32768:
                s = -32768
            out += (s & 0xFFFF).to_bytes(2, "little") * 2      # 左右同相
        if self.on_pcm:
            try: self.on_pcm(bytes(out))
            except Exception: pass
        with self.lock:
            self.buf += out
            if len(self.buf) > self.max_bytes:                 # 超了丢最旧的
                del self.buf[:len(self.buf) - self.max_bytes]

    def set_sample_rate(self, sample_rate):
        if sample_rate not in (8000, 16000):
            raise ValueError("不支持的音频采样率")
        self.sample_rate = sample_rate
        self.hp = HighPass(HP_FC, sample_rate)
        self.rs = Resampler3x(factor=SR_OUT // sample_rate)

    def begin_output(self):
        with self.lock:
            # Give the input method time to open its recording device.
            self.resume_at = time.monotonic() + 0.18

    def remaining_ms(self):
        with self.lock:
            if not self.alive or self.resume_at == float('inf'):
                return 0
            delay = max(0, self.resume_at - time.monotonic())
            return math.ceil(1000 * (delay + len(self.buf) / (SR_OUT * 4)))

    def reset(self, defer_output=False):
        with self.lock:
            self.max_bytes = SR_OUT * (30 if defer_output else 3) * 4
            self.resume_at = float('inf') if defer_output else 0.0
            self.buf.clear()
        self.decoder.reset()
        self.dc.x1 = self.dc.y1 = 0.0
        self.hp.reset()
        self.rs.prev = 0.0

    def stop(self):
        self.alive = False
        self.run_flag.clear()
        if self.thread:
            self.thread.join(timeout=1.0)
            self.thread = None
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None


class MicRelay:
    """系统默认麦克风 → 同一个 CABLE Input 的实时直通。

    为什么需要：输入法把麦克风**钉死在配置里**（千问的 deviceId 且
    isDefault=false），改系统默认录音设备对它无效；而遥控器音频必须经
    虚拟声卡才能被输入法读到。于是让 CABLE 这一路在「按住键盘语音快捷键」
    时永远有声音 —— 日常用键盘说话照旧，其他应用仍走真实麦克风，互不影响。
    """

    def __init__(self, sink, on_log=None):
        self.sink = sink
        self.on_log = on_log or (lambda m: None)
        self.stream = None
        self.thread = None
        self.run_flag = threading.Event()
        self.active_holder = False          # 由 _alt_watch 置位
        self.device = None
        self.name = "?"
        self.sr = SR_OUT
        self._prev = 0.0
        self._t = 0.0
        self.frames = 0

    @staticmethod
    def _usable(d):
        """这个录音端点能不能当"直通源"。

        ★ 虚拟声卡自己的端点绝对不行：机器上很常见的一种配置是把系统默认
          录音设备就设成 `CABLE Output`（为了让输入法/微信听到遥控器）。
          这时候如果直通还去读"默认录音设备"，就等于**把虚拟声卡的输出
          再灌回它自己的输入** —— 自己喂自己。遥控器的声音会在声卡里
          叠上一层延迟副本（听起来发闷、像有混响），输入法的识别率会
          明显下降。所以这里必须把虚拟声卡/回环端点排除掉。
        """
        if d["max_input_channels"] <= 0:
            return False
        raw = d["name"]
        n = raw.lower()
        if _is_vb_audio(n) or "cable" in n:
            return False
        if "voicemeeter" in n or "point" in n:
            return False
        # 立体声混音 / What U Hear 这类是"回放的回环"，同样会自己喂自己
        if "stereo mix" in n or "what u hear" in n or "立体声混音" in raw:
            return False
        return True

    def probe(self):
        """挑一个**真实**麦克风当直通源（默认设备优先，但绝不选虚拟声卡）。"""
        import sounddevice as sd
        devs, hosts = sd.query_devices(), sd.query_hostapis()
        wasapi = [h for h in hosts if "wasapi" in h["name"].lower()]
        order, seen = [], set()

        def push(i):
            if i is None or i < 0 or i in seen or i >= len(devs):
                return
            seen.add(i)
            if self._usable(devs[i]):
                order.append(i)

        for h in wasapi:                       # 1) WASAPI 的默认录音设备（用户自己选的那个）
            push(h.get("default_input_device"))
        for i in range(len(devs)):             # 2) 其余 WASAPI 录音端点
            try:
                is_wasapi = "wasapi" in hosts[devs[i]["hostapi"]]["name"].lower()
            except Exception:
                is_wasapi = False
            if is_wasapi:
                push(i)
        for i in range(len(devs)):             # 3) 兜底：别的 host API 也行（延迟差一点，总比没有好）
            push(i)

        if not order:
            return False
        i = order[0]
        self.device = i
        self.name = devs[i]["name"]
        self.sr = int(devs[i].get("default_samplerate") or 0) or SR_OUT
        return True

    def start(self):
        import sounddevice as sd
        self.stream = sd.RawInputStream(device=self.device, samplerate=self.sr,
                                        channels=1, dtype="int16",
                                        blocksize=int(self.sr * 0.02))
        self.stream.start()
        self.run_flag.set()
        self.thread = threading.Thread(target=self._pump, daemon=True, name="mic-relay")
        self.thread.start()

    def _pump(self):
        step = self.sr / float(SR_OUT)
        while self.run_flag.is_set():
            try:
                data, _overflow = self.stream.read(int(self.sr * 0.02))
            except Exception:
                time.sleep(0.05)
                continue
            if not self.active_holder:
                self._t = 0.0
                continue
            samples = memoryview(data).cast("h")
            out = bytearray()
            pos = self._t
            n = len(samples)
            while pos < n - 1:
                i = int(pos)
                f = pos - i
                v = samples[i] * (1 - f) + samples[i + 1] * f
                s = int(v)
                out += (s & 0xFFFF).to_bytes(2, "little") * 2
                pos += step
            self._t = pos - n
            self._prev = samples[-1] if n else self._prev
            self.frames += 1
            with self.sink.lock:
                self.sink.buf += out
                if len(self.sink.buf) > self.sink.max_bytes:
                    del self.sink.buf[:len(self.sink.buf) - self.sink.max_bytes]

    def stop(self):
        self.run_flag.clear()
        if self.thread:
            self.thread.join(timeout=1.0)
            self.thread = None
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None


def _is_vb_audio(name):
    n = name.lower()
    return ("vb-audio" in n or "vbaudio" in n or "vb audio" in n)


def _score_render(idx, dev, apis):
    """给"可能是那根线的输出端"打分，分高者优先。

    ⚠ 优先顺序很重要：VB-CABLE 会建**两个**渲染端点 ——
      · "CABLE Input"（2 声道）这是规范的那一个，输入法读的 "CABLE Output" 就是它的对面；
      · "CABLE In 16 Ch"（16 声道）是另一个端点，不是输入法那一侧。
    所以必须让 2 声道那个赢：只按"CABLE In"给高分，会选中 16 声道那路
    —— 而 Windows 把规范端点改名成「扬声器 (2- VB-Audio Virtual Cable)」之后，
    "扬声器"这个名字一个关键字都不含，很容易被 16 声道那路挤掉。
    """
    n = dev["name"].lower()
    if dev["max_output_channels"] <= 0:
        return None
    if not _is_vb_audio(n):
        return None
    # 别家的产品：Voicemeeter 的 "Point" 系列也带 VB-Audio 的名字，但它不是我们要的线
    if "point" in n or "voicemeeter" in n:
        return None
    score = 0
    if "cable input" in n:
        score += 100            # 规范名，最好
    elif "16 ch" in n or "16ch" in n:
        score -= 40             # 16 声道那路：不是输入法读的那一侧
    else:
        score += 25             # 其他 VB-Audio 渲染端点（被改名成"扬声器"时就是这种）
    try:
        if apis[dev["hostapi"]]["name"].lower().startswith("windows wasapi"):
            score += 20         # WASAPI：延迟和质量都更好
    except Exception:
        pass
    return score


def find_cable():
    """找 VB-CABLE 的两端：输出=我们往里写的那一侧，输入=输入法读的那一侧。

    ⚠ **不能只认 "cable input" / "cable output" 这两个字样。**
    驱动被 PnP 重装（卸载后重启，Windows 从 DriverStore 里又把它装回来）之后，
    Windows 会把**渲染端点**改名成「扬声器 (2- VB-Audio Virtual Cable)」——
    名字里根本没有 "cable input"。后果是语音桥接找不到输出端点、完全没有声音，
    而设备在设备管理器里明明是好的。

    所以分两步：
      ① 先按规范名找 —— 绝大多数机器上就是它，行为完全不变；
      ② 找不到再按**厂商名**兜底：名字里有 vb-audio、有输出通道、且不是
         Voicemeeter 的 "Point" 那一侧；优先规范名 > 非 16 声道 > WASAPI。
    """
    import sounddevice as sd
    devs = sd.query_devices()
    apis = sd.query_hostapis()
    out_idx = in_idx = None
    # 名称和接口一起评分，避免同名的 MME/DirectSound 覆盖 WASAPI。
    best = None
    for i, d in enumerate(devs):
        score = _score_render(i, d, apis)
        if score is not None and (best is None or score > best[0]):
            best = (score, i)
        name = d["name"].lower()
        if ("cable output" in name and d["max_input_channels"] > 0
                and "point" not in name and "voicemeeter" not in name):
            if in_idx is None or apis[d["hostapi"]]["name"].lower().startswith("windows wasapi"):
                in_idx = i
    if best is not None:
        out_idx = best[1]
    # ② 兜底：输入端（"CABLE Output ..." 通常不会被改名，但一并兜住）
    if in_idx is None:
        for i, d in enumerate(devs):
            n = d["name"].lower()
            if d["max_input_channels"] > 0 and _is_vb_audio(n) \
                    and "point" not in n and "voicemeeter" not in n:
                if in_idx is None or "cable output" in n:
                    in_idx = i
    return out_idx, in_idx


def cable_device_names():
    """给"状态显示"用：先给**我们真正会写入的那个端点**，再补输入端。

    app.py 的 cable_state() 靠它判断"声卡到底能不能用"，所以这里必须走
    find_cable() 那套（含兜底）逻辑 —— 两边判断不一致的话，就会出现
    "体检说没找到、清单说已装"这种自相矛盾的诊断。
    """
    try:
        import sounddevice as sd
        devs = sd.query_devices()
    except Exception:
        return []
    out_idx, in_idx = find_cable()
    names = []
    for i in (out_idx, in_idx):
        if i is not None:
            names.append(devs[i]["name"])
    if names:
        return names
    # 真的一个可用端点都没有：把名字里带 cable 的都列出来（至少让用户看到"有东西在"）
    return [d["name"] for d in devs if "cable" in d["name"].lower()]


# ============================================================ 语音键
def spec_to_vk(spec):
    """{'mode','key','mods'} -> (mode, [修饰 VK], 主键 VK)；认不出返回 None。"""
    key = keys.vk_of(spec.get("key"))
    if not key:
        return None
    mods = [v for v in (keys.vk_of(m) for m in (spec.get("mods") or [])) if v]
    return (spec.get("mode") or "hold"), mods, key


class VoiceKey:
    """把「语音键按下/松开」变成键盘动作。

    hold（按住）：先按修饰键再按主键，松开时反序抬起 —— 输入法的
                  「按住说话」要的就是这个。
    tap（按一下）：给 Windows 语音输入（Win+H）那种开关式快捷键。
    """

    def __init__(self, spec):
        self.spec = spec or {}
        parsed = spec_to_vk(self.spec)
        self.ok = parsed is not None
        self.mode, self.mods, self.key = parsed or ("hold", [], 0)
        self.down = False

    @property
    def label(self):
        names = [m for m in (self.spec.get("mods") or [])]
        return "+".join(names + [str(self.spec.get("key") or "")])

    def press(self):
        if not self.ok or self.down:
            return
        self.down = True
        for m in self.mods:
            keys.key_down(m)
        keys.key_down(self.key)

    def release(self):
        if not self.ok or not self.down:
            return
        self.down = False
        keys.key_up(self.key)
        for m in reversed(self.mods):
            keys.key_up(m)

    def tap(self):
        if not self.ok:
            return
        for m in self.mods:
            keys.key_down(m)
        keys.key_down(self.key)
        keys.key_up(self.key)
        for m in reversed(self.mods):
            keys.key_up(m)

    def clear_stuck(self):
        """启动时补一次抬起：上次进程在「按住」期间被杀，键会一直处于按下态。"""
        if not self.ok:
            return False
        vks = self.mods + [self.key]
        if not any(keys.key_is_down(v) for v in vks):
            return False
        keys.key_up(self.key)
        for m in reversed(self.mods):
            keys.key_up(m)
        return True


# ============================================================ 语音角色
class VoiceRole(threading.Thread):
    """独立线程里跑一个 asyncio 事件循环，保持 ATVV 长连接。"""

    def __init__(self, on_event, addr=ADDR_DEFAULT, audio=None, voice_spec=None,
                 relay=True):
        super().__init__(daemon=True, name="VoiceRole")
        self.on_event = on_event
        self.addr = addr
        cfg = dict(audio or {})
        self.transport = cfg.get('transport', 'winrt')
        self.defer_output = cfg.get('defer_output', False)
        self.low_bandwidth = bool(cfg.get("low_bandwidth", False))
        self.output_choice = cfg.get("output_choice")  # Daly Deck: optional chosen output endpoint
        self.gain = float(cfg.get("gain", 4.0))
        self.agc = bool(cfg.get("agc", True))
        self.want_relay = bool(relay)
        self.voice_spec = voice_spec or {"mode": "hold", "key": "RALT", "mods": []}
        self.voice = VoiceKey(self.voice_spec)
        self.stop_flag = threading.Event()
        self._poke = threading.Event()      # 遥控器有按键活动 → 立刻重试连接
        self.sink = None
        self.relay_obj = None
        self.connected = False
        self.note = i18n.L("未启动", "Not started")
        self.sessions = 0
        self.frames = 0
        self.misses = 0
        self._session_frames = 0
        self._session_bytes = 0
        self._session_started = 0.0
        self._sample_rate = SR_IN
        self._audio_last_at = None
        self._audio_first_at = None
        self._audio_max_gap = 0.0
        self._audio_sizes = set()
        self._active = False
        self._cable_warned = False
        self._relay_warned = False
        self._audio_task = None
        self._watch = None
        self._client = None
        self._pending_connect = None
        self._loop = None

    # ---------- 对外 ----------
    def poke(self):
        """遥控器刚有按键活动 —— 现在它醒着，立刻重试一次连接。

        为什么关键：BLE 外设只在刚醒的一小段时间里能被连上（之后又睡，
        或被系统 HID 拿走那唯一的连接），而失败退避最长要等 45 秒 ——
        靠"等"就把窗口全错过去了。按键钩子（keys.KeyTap.on_activity）负责叫醒这里。
        """
        self._poke.set()

    async def _maybe_unstick(self):
        """连续几次"扫不到广播"之后**自动解卡**：把蓝牙关开一次。

        只在**确认特征**时动手，并且处处留退路：
          · 连续 ≥3 次「没扫到广播」（= 系统 HID 攥着唯一那条连接）才触发；
          · 限流：10 分钟最多一次（别把用户蓝牙反复关开）；
          · 用 Radio API（和设置里那个开关同一机制、不要管理员），**每次都读回状态确认**；
          · 关开失败/开不回来 → 日志里立刻给出手动补救（设置里打开蓝牙 / 设备管理器启用）。
        可用 `voice` 配置里的 `auto_unstick: false` 关掉这个行为。
        """
        if not bool((self.voice_spec or {}).get("auto_unstick", True)):
            return
        if getattr(self, "_stuck", 0) < 3:
            return
        now = time.time()
        if now - getattr(self, "_unstuck_at", 0.0) < UNSTICK_COOLDOWN:
            return
        self._unstuck_at = now
        self._stuck = 0
        self._log(i18n.L("语音：连续几次都扫不到广播 —— 自动把蓝牙关开一次解卡"
                         "（蓝牙设备会断开几秒，马上恢复）…",
                         "Voice: several scans in a row found no advertisement — auto-cycling "
                         "Bluetooth to unstick it (Bluetooth devices drop for a few seconds)…"))
        try:
            kind, detail = await unstick_bluetooth()
        except Exception as e:
            kind, detail = "failed", f"{type(e).__name__}: {e}"
        if kind == "restarted":
            self._log(i18n.L(f"语音：蓝牙已关开一次（{detail}）—— 继续重连。"
                             f"若还不行，请把遥控器**电池取出 10 秒**再装回。",
                             f"Voice: Bluetooth was cycled ({detail}) — reconnecting. If it still "
                             f"fails, take the remote's battery out for 10 seconds."))
        elif kind == "turned-on":
            self._log(i18n.L(f"语音：蓝牙原本是关的，已帮你打开（{detail}）",
                             f"Voice: Bluetooth was off; turned it on ({detail})"))
        elif kind == "unavailable":
            self._log(i18n.L(f"语音：自动解卡用不了（{detail}）—— 请手动在「设置 → 蓝牙」里"
                             f"关开一次，或把遥控器电池取出 10 秒。",
                             f"Voice: auto-unstick is unavailable ({detail}) — cycle Bluetooth by "
                             f"hand in Settings, or take the remote's battery out for 10 seconds."))
        else:
            self._log(i18n.L(f"语音：⚠ 自动解卡没能把蓝牙开回来（{detail}）",
                             f"Voice: ⚠ auto-unstick could not turn Bluetooth back on ({detail})"))
        self._poke.set()                    # 立刻再试一次连接

    def set_addr(self, addr):
        """遥控器蓝牙地址热更新。

        ⚠ 以前这里没有：界面里把地址改好、保存之后，**运行中的语音角色还用着旧地址**，
        表现就是"地址明明填对了，语音键还是没反应"，非得重启客户端才行。
        返回 True 表示地址真的变了（调用方拿来决定要不要记日志 / 立刻重连）。
        """
        new = (addr or "").strip()
        if new == (self.addr or "").strip():
            return False
        self.addr = new
        self._addr_warned = False
        self._no_addr = not new
        self._fails = 0
        self.poke()                      # 停止退避，马上按新地址试一次
        return True

    def _emit(self, kind, payload=None):
        try:
            self.on_event(kind, payload)
        except Exception:
            pass

    def _log(self, msg):
        self._emit("log", msg)

    def set_voice_spec(self, spec):
        self.voice_spec = spec or self.voice_spec
        self.voice = VoiceKey(self.voice_spec)

    # ---------- 线程主体 ----------
    def run(self):
        if not _VOICE_SESSION_LOCK.acquire(blocking=False):
            self._log("语音：等待上一条语音连接完全退出…")
            while not self.stop_flag.is_set():
                if _VOICE_SESSION_LOCK.acquire(timeout=0.2):
                    break
            else:
                return
        try:
            # 监听线程里必须自己初始化 COM，否则 WinRT 会报
            # "Illegal attempt to resolve or release an IAgileReference after uninitializing COM"
            ctypes.windll.ole32.CoInitializeEx(None, 0x0)      # COINIT_MULTITHREADED
        except Exception:
            pass
        try:
            try:
                if not self.stop_flag.is_set():
                    asyncio.run(self._main())
            except Exception as e:
                self._emit("status", {"connected": False,
                                      "note": i18n.L(f"语音线程退出：{e}",
                                                     f"Voice thread exited: {e}")})
        finally:
            _VOICE_SESSION_LOCK.release()

    async def _main(self):
        self._loop = asyncio.get_running_loop()
        if self.voice.clear_stuck():
            self._log("语音键：清掉上次残留的按下状态")

        # ★ 音频出口交给「看护任务」，不在启动这一刻一锤定音。
        #   开机自启时，虚拟声卡 / Windows 音频服务往往比我们晚就绪；
        #   只在启动时 find_cable() 一次的话，找不到就**永远**没声音 ——
        #   这正是「开机后按语音键没反应」的真因。现在改成每 5 秒重试，
        #   声卡一就绪就自动接上，中途掉了也会重建。
        self._audio_task = asyncio.ensure_future(self._audio_supervisor())
        self._watch = asyncio.ensure_future(self._alt_watch())

        try:
            await self._loop_sessions()
        finally:
            for t in (self._watch, self._audio_task):
                if t:
                    t.cancel()
            if self.relay_obj:
                self.relay_obj.stop()
                self.relay_obj = None
            if self.sink:
                self.sink.stop()
                self.sink = None
            self.voice.release()

    async def _audio_supervisor(self):
        """看护「音频出口 + 内置麦克风直通」：没有就建，坏了就重建。"""
        while not self.stop_flag.is_set():
            if self.sink is not None and not self.sink.alive:
                self._log("语音：音频出口掉线，正在重开…")
                self.sink.stop()
                self.sink = None
                if self.relay_obj:
                    self.relay_obj.stop()
                    self.relay_obj = None

            if self.sink is None:
                if not self.output_choice:
                    out_idx, _in_idx = find_cable()
                else:
                    import sounddevice as sd
                    devs, apis = sd.query_devices(), sd.query_hostapis()
                    out_idx = next((i for i, dev in enumerate(devs)
                        if dev["max_output_channels"] > 0
                        and dev["name"] == self.output_choice.get("name")
                        and apis[dev["hostapi"]]["name"] == self.output_choice.get("hostapi")), None)
                if out_idx is None:
                    if not self._cable_warned:
                        self._cable_warned = True
                        self.note = i18n.L("等虚拟声卡就绪…",
                                           "Waiting for the virtual audio cable…")
                        self._emit("status", {"connected": False, "note": self.note})
                        self._log("语音：暂时找不到所选虚拟声卡"
                                  "（开机后声卡常比程序晚就绪）—— 每 5 秒重试")
                else:
                    try:
                        s = Sink(out_idx, gain=self.gain, agc=self.agc,
                                 on_log=self._log, on_pcm=lambda pcm: getattr(self, 'test_audio_callback', lambda data: None)(pcm))
                        s.start()
                        self.sink = s
                        self._cable_warned = False
                        # ★ 把**设备名**一起写进日志：用户最常问的就是"虚拟声卡的 in/out
                        #   到底哪个是哪个"。日志里直接说清"程序往哪写、输入法该读哪个"，
                        #   能省一整轮来回（真机上被问过两次）。
                        dev_out = ""
                        try:
                            import sounddevice as sd
                            dev_out = str(sd.query_devices(out_idx)["name"])
                        except Exception:
                            pass
                        try:
                            if "virtual audio cable" in dev_out.casefold():
                                _co = next((i for i,d in enumerate(sd.query_devices())
                                            if d["max_input_channels"] and d["name"] == dev_out), None)
                            else:
                                _, _co = find_cable()
                        except Exception:
                            _ci = _co = None
                        self._log("语音：音频出口已开启（"
                                  + ("AGC" if self.agc else f"固定增益 {self.gain}x")
                                  + "）" + (f" → 写入「{dev_out}」" if dev_out else "")
                                  + (f"；输入法那边请选「{_dev_name(_co)}」（录制设备）"
                                     if _co is not None else ""))
                    except Exception as e:
                        if not self._cable_warned:
                            self._cable_warned = True
                            self._log(f"语音：打开音频出口失败 "
                                      f"{type(e).__name__}: {e}（每 5 秒重试）")

            if self.want_relay and self.sink is not None and self.relay_obj is None:
                try:
                    r = MicRelay(self.sink, on_log=self._log)
                    if r.probe():
                        r.start()
                        self.relay_obj = r
                        self._log(f"语音：麦克风直通已就绪（{r.name}，"
                                  f"按住键盘语音快捷键时转发）")
                        self._relay_warned = False
                    elif not self._relay_warned:
                        self._relay_warned = True
                        self._log("语音：没找到可用的真实麦克风，直通暂时不开"
                                  "（系统默认录音设备若是 CABLE Output，"
                                  "直通会自己喂自己，所以这里故意不用）")
                except Exception:
                    pass
            elif not self.want_relay and self.relay_obj is not None:
                self.relay_obj.stop()
                self.relay_obj = None

            await asyncio.sleep(5)

    async def _alt_watch(self):
        """轮询键盘语音键状态，决定麦克风直通开不开。

        ⚠ 遥控器正在送音频时必须关掉直通：遥控器的声音本来就是从
        CABLE 这一路出去的，这时候再直通一路进来，输入法会同时听到
        **同一句话的两份**（真实麦克风还会早到几百毫秒），识别率会
        明显变差 —— 这个「双份」曾被认为是"千问不认虚拟声卡"。
        所以：只有「按住键盘语音键、且遥控器没在说话」时才直通。
        """
        vks = self.voice.mods + [self.voice.key] if self.voice.ok else []
        while not self.stop_flag.is_set():
            if self.relay_obj and vks:
                # `all` 而不是 `any`：组合键要**整组**按住才算"在按语音键"。
                # 写成 any 的话，只要碰一下 Ctrl（很多组合键的修饰键）就开直通，
                # 真实麦克风会被悄悄混进虚拟声卡里。
                held = all(keys.key_is_down(v) for v in vks)
                self.relay_obj.active_holder = bool(held) and not bool(
                    getattr(self, "_active", False))
            await asyncio.sleep(0.05)

    # ---------- 连接 ----------
    def _new_client(self, dev, timeout):
        """统一构造 BleakClient。

        明确要求 UNCACHED 服务发现：bleak 在 Windows 上默认调的
        GetGattServicesAsync() 无参重载是**走缓存**的，缓存有机会骗人。
        （它不是「缺少 ATVV」的原因，但少一个变量总是好的。）
        老版本 bleak 不认这个关键字就退回默认。
        """
        from bleak import BleakClient
        from bleak.backends.winrt.client import BleakClientWinRT
        class PairedClient(BleakClientWinRT):
            async def _get_services(backend, **kwargs):
                from bleak.exc import BleakError
                from winrt.windows.devices.bluetooth import BluetoothCacheMode
                try:
                    result = await super(PairedClient, backend)._get_services(**kwargs)
                    self._log(f"语音诊断：实时服务枚举完成，服务数={len(result.services)}，等待 GATT 会话激活")
                    return result
                except BleakError as error:
                    if "Could not get GATT services: Unreachable" not in str(error):
                        raise
                    self._log("语音：实时服务发现不可达，尝试 Windows 已配对服务缓存；仍需实际订阅成功才算连接")
                    result = await super(PairedClient, backend)._get_services(
                        service_cache_mode=BluetoothCacheMode.CACHED,
                        cache_mode=BluetoothCacheMode.CACHED)
                    self._log(f"语音诊断：缓存服务枚举完成，服务数={len(result.services)}，等待 GATT 会话激活")
                    return result
            async def _create_requester(backend, bluetooth_address):
                # 使用 Windows 的配对设备 ID，保留其地址类型和配对身份。
                # 仅按 MAC 重新构造设备可能命中不可达的地址记录。
                from winrt.windows.devices.bluetooth import BluetoothLEDevice
                from winrt.windows.devices.enumeration import DeviceInformation
                selector = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
                infos = await DeviceInformation.find_all_async_aqs_filter(selector)
                for info in infos:
                    candidate = await BluetoothLEDevice.from_id_async(info.id)
                    if candidate is None:
                        continue
                    if int(candidate.bluetooth_address) == bluetooth_address:
                        self._log(f"语音：使用已配对设备身份，地址类型={candidate.bluetooth_address_type}，Windows连接状态={candidate.connection_status}")
                        return candidate
                    candidate.close()
                raise RuntimeError("Windows 配对列表中没有当前遥控器，请刷新设备列表")
        try:
            return BleakClient(dev, timeout=timeout,
                               backend=PairedClient,
                               services=["ab5e0001-5a21-4f05-bc7d-af01f617b664"],
                               winrt={"use_cached_services": False})
        except TypeError:
            return BleakClient(dev, timeout=timeout)

    async def _connect_wait(self, client, timeout):
        """超时后**不等**这个连接：bleak 的 WinRT 连接底层是 COM IAsyncAction，
        被 asyncio.wait_for 取消时不会真正中断（会卡死 30s+）。
        所以只等一段时间，没完成就放手，另挂回调收尾。"""
        task = asyncio.ensure_future(client.connect())
        done, _ = await asyncio.wait({task}, timeout=timeout)
        if done:
            try:
                task.result()
                return True
            except Exception as e:
                self._log(f"语音：连接失败 {type(e).__name__}: {e}")
                return False
        self._log(f"语音：连接等待超时（{timeout:.0f}s）；Windows 仍在处理连接，等待其结束后重试")
        self._pending_connect = asyncio.create_task(self._reap(task, client))
        return None

    async def _reap(self, task, client):
        """迟到的连接：真连上了就关掉，别占着设备。"""
        try:
            await task
        except Exception:
            self._log("语音诊断：后台连接已失败，释放重试等待")
            return
        try:
            if client.is_connected:
                await client.disconnect()
        except Exception:
            pass

    async def _close_current(self):
        """开新会话前，把上一条连接彻底关掉。

        ★ 这是「缺少 ATVV 特征」死循环的真因：遥控器的 GATT 通道只给第一个
        客户端完整服务表，第二个客户端只剩 4 个基础服务。本进程里只要挂着
        一条没关干净的会话（典型来源：connect 超时后那个迟到的连接），之后
        每次新连接都会被当成第二个客户端 —— 重连治不好，只有换进程才行。
        """
        c, self._client = self._client, None
        if c is None:
            return
        if self._pending_connect is not None and not self._pending_connect.done():
            return  # 连接完成后由 _reap 清理，避免与 connect 并发操作
        try:
            await c.disconnect()
        except Exception:
            pass

    async def _loop_sessions(self):
        while not self.stop_flag.is_set():
            try:
                try:
                    self._log('语音接收方式：' + self.transport)
                    if self.transport == 'bleak':
                        await self._bleak_session()
                    else:
                        await self._session()
                finally:
                    self.connected = False
                    await self._close_current()
            except asyncio.CancelledError:
                raise
            except (ImportError, ModuleNotFoundError) as e:
                # 依赖没装：每 3 秒重试一万次也没用，只会把日志刷爆。
                # 明确停下来说清楚该干什么。
                self.note = i18n.L(
                    f"缺依赖（{e}）—— 装完依赖重启客户端即可",
                    f"Missing dependency ({e}) — install dependencies, then restart the client")
                self._emit("status", {"connected": False, "note": self.note})
                self._log(f"语音：{self.note}；本角色已停止（不会反复重试）")
                return
            except Exception as e:
                self._log(f"语音：连接异常 {type(e).__name__}: {e}")
                if getattr(self, '_recoverable_gatt', False) and getattr(self, '_input_recoveries', 0) < 2:
                    self._input_recoveries = getattr(self, '_input_recoveries', 0) + 1
                    recover = getattr(self, 'recover_input', None)
                    if recover:
                        self._log('语音：服务不可达，正在重建接收器后重试')
                        await asyncio.to_thread(recover)
                    self._recoverable_gatt = False
                hint = pairing_hint(type(e).__name__, str(e))
                if hint and hint != getattr(self, "_last_hint", None):
                    self._last_hint = hint
                    self._log(hint)
            if self.stop_flag.is_set():
                break
            self._emit("status", {"connected": False, "note": self.note})
            # ★ 退避：原来固定 3 秒重试一轮，一晚上能发起上万次连接，而每次超时都是
            #   一条"半开"的 WinRT 连接留在蓝牙栈里 —— 反倒更容易把设备拖在"已连接"
            #   状态、再也不广播。改成成功即重置、失败越久越慢（3→6→12→24→45 封顶）。
            if getattr(self, "_no_addr", False):
                # 还没填遥控器地址：这不是"连不上"，别拿它刷"已连续 N 次没连上"
                # （新用户首启会看到这条，容易误读成程序坏了）。
                fails = getattr(self, "_fails", 0)
                delay = 10.0
            else:
                fails = 0 if getattr(self, "_session_ok", False) else getattr(self, "_fails", 0) + 1
                self._fails = fails
                delay = min(3.0 * (2 ** min(fails, 4)), 45.0)
                if fails >= 8 and fails % 8 == 0:
                    self._log(f"语音：已连续 {fails} 次没连上，退避到 {delay:.0f} 秒；"
                              f"若一直这样，关开一次蓝牙开关再重试")
            # 等退避，但遥控器一有按键活动就立刻重试（那会儿它刚醒，成功率最高）
            end = time.time() + delay
            while (time.time() < end and not self.stop_flag.is_set()
                   and not self._poke.is_set()):
                await asyncio.sleep(0.2)
            if self._poke.is_set():
                self._poke.clear()
                self._log("语音：遥控器有按键活动 —— 不再退避，立刻重试连接")

    async def _device_with_details(self):
        """不靠广播拿到设备对象，塞进 BLEDevice.details。

        为什么必须这么做（真机实测）：BLE 外设只接受**一个**连接。Windows 的 HID
        栈一旦拿住遥控器，它就不再广播 —— 同一秒里"按键能进 Windows、扫描却什么都
        看不到"。而原来的流程是「details=None 硬连 → 扫广播 → 再连」，于是只要
        HID 拿着连接，**扫不到就永远连不上**，一卡就是一整晚（重启程序、重启电脑都
        治不好，因为开机自启起来立刻又进这个循环）。

        Windows 自己有配对记录，`FromBluetoothAddressAsync` 拿设备对象**不需要广播**，
        把对象塞进 details 后 bleak 就能直接连（实测这一步能走到真正的 connect）。
        """
        try:
            from winrt.windows.devices.bluetooth import BluetoothLEDevice
            from bleak.backends.device import BLEDevice
        except Exception:
            return None
        try:
            n = int(str(self.addr).replace(":", "").replace("-", ""), 16)
        except Exception:
            return None
        try:
            dev = await BluetoothLEDevice.from_bluetooth_address_async(n)
        except Exception as e:
            self._log(f"语音：按地址取设备对象失败 {type(e).__name__}: {e}")
            return None
        if dev is None:
            return None
        h = "%012X" % int(dev.bluetooth_address)
        mac = ":".join(h[i:i + 2] for i in range(0, 12, 2))
        return BLEDevice(mac, dev.name or "Chromecast Remote", dev)

    async def _session(self):
        """MoteDeck Chromecast 直连路径：服务、订阅、能力确认依次完成。"""
        from yaokong_wanxiang.chromecast_device_windows import SelectedDevice
        from yaokong_wanxiang.chromecast_voice import GET_CAPABILITIES, GET_CAPABILITIES_8K, supported_capabilities
        from winrt.windows.devices.bluetooth import BluetoothLEDevice, BluetoothConnectionStatus
        from winrt.windows.devices.enumeration import DeviceInformation
        self._session_ok = False
        device = SelectedDevice(None)
        connection_request = None
        try:
            self._log("语音：正在查找已配对设备")
            selector = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
            infos = await asyncio.wait_for(DeviceInformation.find_all_async_aqs_filter(selector), 10)
            address = int(self.addr.replace(':', '').replace('-', ''), 16)
            for info in infos:
                candidate = await asyncio.wait_for(BluetoothLEDevice.from_id_async(info.id), 10)
                if candidate is None:
                    continue
                if int(candidate.bluetooth_address) == address:
                    device.device = candidate
                    device.device_id = str(info.id)
                    break
                candidate.close()
            if device.device is None:
                raise RuntimeError('未找到已配对的遥控器')
            if self.stop_flag.is_set():
                return
            await device.open_voice(direct=True, discovery_timeout=10)
            self._log('语音：ATVV 服务与两路通知订阅完成，正在确认能力')
            try:
                from winrt.windows.devices.bluetooth import BluetoothLEPreferredConnectionParameters
                preferred = BluetoothLEPreferredConnectionParameters.throughput_optimized
                connection_request = device.voice_device.request_preferred_connection_parameters(preferred)
                self._log(f'语音诊断：已请求高吞吐蓝牙参数，状态={connection_request.status}')
            except Exception as error:
                self._log(f'语音诊断：高吞吐参数请求不可用：{type(error).__name__}: {error}')
            try:
                params = device.voice_device.get_connection_parameters()
                self._log(f'语音诊断：蓝牙连接间隔={params.connection_interval}，延迟={params.connection_latency}，超时={params.link_timeout}')
            except Exception as error:
                self._log(f'语音诊断：无法读取蓝牙连接参数：{type(error).__name__}: {error}')
            # Request 8 kHz ADPCM only when explicitly selected. Decode at
            # the actual AUDIO_START rate even if firmware ignores the request.
            narrow = self.low_bandwidth
            if narrow:
                try:
                    await device.write_voice(GET_CAPABILITIES_8K)
                except Exception:
                    narrow = self.low_bandwidth = False
                    self._log('语音：低带宽请求失败，恢复标准模式')
            if not narrow:
                await device.write_voice(GET_CAPABILITIES)
            deadline = time.monotonic() + 3
            confirmed = False
            stream_id = None
            next_extend = 0.0
            while not self.stop_flag.is_set():
                for attribute, payload, timestamp in device.poll_voice():
                    kind = device.voice_attributes.get(attribute)
                    if kind == 'control':
                        if payload[:1] == b'\x0b':
                            if narrow and not supported_capabilities(payload, codec_mask=1):
                                narrow = self.low_bandwidth = False
                                await device.write_voice(GET_CAPABILITIES)
                                deadline = time.monotonic() + 3
                                continue
                            if not narrow and not supported_capabilities(payload):
                                raise RuntimeError('遥控器能力响应不支持当前音频格式')
                            confirmed = True
                            self.connected = self._session_ok = True
                            self._input_recoveries = 0
                            self.note = '已连接'
                            self._emit('status', {'connected': True, 'note': self.note})
                            self._log('语音：能力协商成功，语音已就绪')
                        elif confirmed:
                            if payload[:1] == b'\x04' and len(payload) == 4:
                                stream_id = payload[3]
                                device.voice_notifications = 0
                                device.voice_notification_bytes = 0
                                next_extend = time.monotonic() + 2.5
                                try:
                                    params = device.voice_device.get_connection_parameters()
                                    self._log(f'语音诊断：录音时连接间隔={params.connection_interval}，延迟={params.connection_latency}，请求状态={connection_request.status if connection_request else "无"}')
                                except Exception as error:
                                    self._log(f'语音诊断：录音参数读取失败：{type(error).__name__}: {error}')
                            elif payload[:1] == b'\x00':
                                stream_id = None
                                self._log(f'语音诊断：通知入口={device.voice_notifications}包/{device.voice_notification_bytes}字节，解码入口={self._session_frames}包/{self._session_bytes}字节')
                            self._on_status(payload)
                    elif kind == 'audio' and confirmed:
                        self.frames += 1
                        self._session_frames += 1
                        self._session_bytes += len(payload)
                        self._audio_sizes.add(len(payload))
                        if self._audio_first_at is None: self._audio_first_at = timestamp
                        if self._audio_last_at is not None:
                            self._audio_max_gap = max(self._audio_max_gap, timestamp - self._audio_last_at)
                        self._audio_last_at = timestamp
                        if self.sink:
                            self.sink.feed_adpcm(payload)
                if confirmed and stream_id is not None and self._active and time.monotonic() >= next_extend:
                    await device.write_voice(bytes((0x0e, stream_id)))
                    next_extend = time.monotonic() + 2.5
                    self._log('语音：已发送录音续期')
                if not confirmed and time.monotonic() >= deadline:
                    if narrow:
                        narrow = self.low_bandwidth = False
                        await device.write_voice(GET_CAPABILITIES)
                        deadline = time.monotonic() + 3
                        continue
                    raise RuntimeError('ATVV 能力响应超时')
                if device.voice_device.connection_status != BluetoothConnectionStatus.CONNECTED:
                    raise RuntimeError('Windows 报告遥控器已断开')
                await asyncio.sleep(.01)
        except Exception as error:
            self._recoverable_gatt = (getattr(device, 'voice_evidence', {}).get('step') == 'service'
                                      and getattr(device, 'voice_evidence', {}).get('status') == 1)
            reason = {'gatt_unreachable': 'Windows 无法访问遥控器语音服务（不是声卡故障）',
                      'gatt_access_denied': 'Windows 拒绝访问遥控器语音服务',
                      'gatt_protocol_error': '遥控器 GATT 协议请求失败'}.get(str(error), str(error))
            self.note = '语音连接失败：' + reason
            self._log(f"语音：WinRT 阶段诊断 {getattr(device, 'voice_evidence', {})}；{type(error).__name__}: {error}")
            raise
        finally:
            self.connected = False
            self.voice.release()
            if connection_request is not None:
                try: connection_request.close()
                except Exception: pass
            try:
                await device.close_voice()
            finally:
                device.close()

    async def _bleak_session(self):
        from bleak import BleakScanner
        from bleak.backends.device import BLEDevice

        self._session_ok = False
        pending = self._pending_connect
        if pending is not None:
            if not pending.done():
                self.note = "Windows 正在处理上一次蓝牙连接，请稍候"
                return
            self._pending_connect = None
        if not (self.addr or "").strip():
            # 出厂默认地址是空的（不把开发机那支遥控器的地址写进公开仓库），
            # 所以新用户第一次启动会走到这里：说清楚该干什么，别刷超时。
            self._no_addr = True
            if not getattr(self, "_addr_warned", False):
                self._addr_warned = True
                self._log("语音：还没填遥控器蓝牙地址 —— 到「设置」点「扫描」选中它，或直接粘贴地址")
            self.note = i18n.L("还没填遥控器蓝牙地址（到设置页扫描一次）",
                               "No remote address yet (scan it on the Settings page)")
            return
        self._no_addr = False
        await self._close_current()
        self._log(f"语音：连接遥控器 {self.addr} …")
        # Bleak 3 的 Windows 后端从 BLEDevice.address 建立连接，并不使用
        # details 中的 BluetoothLEDevice。无需额外创建一个未关闭的 WinRT 对象。
        dev = BLEDevice(self.addr, "Chromecast Remote", None)
        client = self._new_client(dev, 30.0)
        self._client = client
        ok = await self._connect_wait(client, 30.0)

        if ok is None:
            self.note = "Windows 正在处理蓝牙连接，请稍候"
            return

        if not ok:
            await self._close_current()
            if self.stop_flag.is_set():
                return
            # 兜底：扫一次（只在设备正好在广播时有用；HID 拿着连接时它不会广播）
            self._log("语音：直连没成，扫一次看它在不在广播（它平时不广播，属正常）…")
            found = None
            try:
                found = await BleakScanner.find_device_by_address(self.addr, timeout=4.0)
            except Exception as e:
                self._log(f"语音：扫描异常 {type(e).__name__}: {e}")
            if self.stop_flag.is_set():
                return
            if found is None:
                self._log("语音：没扫到广播（多半被系统 HID 拿着连接）—— 重试连接")
                # ★ 这就是"按键能用、只有语音不行"的特征：系统 HID 攥着那唯一一条 BLE 连接，
                #   遥控器因此不广播，我们也建不起自己的 GATT 连接。连续几次都这样 → 自动解卡
                #   （用 Windows 的 Radio API 把蓝牙关开一次；跟设置里那个开关同一个机制，
                #    不需要管理员，也不会把电台留在禁用状态）。
                self._stuck = getattr(self, "_stuck", 0) + 1
                await self._maybe_unstick()
            client = self._new_client(found or dev, 30.0)
            self._client = client
            ok = await self._connect_wait(client, 30.0)

            if ok is None:
                self.note = "Windows 正在处理蓝牙连接，请稍候"
                return

        if not ok:
            self.note = i18n.L(
                "未连上（按一下遥控器任意键会重试；一直不行就点「重置蓝牙电台」）",
                "Not connected (press any remote button to retry; if it keeps failing use "
                "“Reset Bluetooth radio”)")
            return
        self._log(f"语音：已连接遥控器 {self.addr}")
        self._stuck = 0                     # 连上了 → "卡住"计数清零（自动解卡的依据）

        chars, uuids = [], []
        try:
            for s in client.services:
                uuids.append(str(s.uuid).lower()[:8])
                chars.extend(s.characteristics)
        except Exception as e:
            self._log(f"语音：枚举服务失败 {type(e).__name__}: {e}")
            await self._close_current()
            return

        def find(prefix):
            for c in chars:
                if str(c.uuid).lower().startswith(prefix):
                    return c
            return None

        audio, status = find(ATVV_AUDIO), find(ATVV_STATUS)
        ctl = find(ATVV_CTL)
        if not (audio and status and ctl):
            self.misses += 1
            self._log(f"语音：缺少 ATVV 特征（本次枚举到 {len(uuids)} 个服务："
                      f"{', '.join(uuids) or '空'}）")
            self.note = "未读到遥控器语音服务，稍后自动重试；按键可独立使用"
            if self.misses == 3:
                self._log("语音：多次未读到语音服务。可能与连接会话或设备兼容性有关，不能据此判断遥控器真伪。")
            await self._close_current()
            return

        self.misses = 0
        if self.sink:
            self.sink.reset()

        await self._receive_bleak(client, audio, status, ctl)

    async def _receive_bleak(self, client, audio, status, ctl):
        from yaokong_wanxiang.chromecast_voice import (
            GET_CAPABILITIES, GET_CAPABILITIES_8K, supported_capabilities)
        # Bleak delivers callbacks on the event loop. Preserve control/audio order.
        events = asyncio.Queue(maxsize=512)
        overflow = False

        def enqueue(is_audio, data):
            nonlocal overflow
            if not data:
                return
            try:
                events.put_nowait((is_audio, bytes(data), time.monotonic()))
            except asyncio.QueueFull:
                overflow = True

        async def write(data):
            await asyncio.wait_for(client.write_gatt_char(
                ctl, data, response='write' in ctl.properties), 3)

        await client.start_notify(audio, lambda _, data: enqueue(True, data))
        await client.start_notify(status, lambda _, data: enqueue(False, data))
        pending_stop = None
        late_packets = 0
        narrow = self.low_bandwidth
        confirmed = False
        stream_id = None
        next_extend = 0
        self._active = False
        try:
            if narrow:
                try:
                    await write(GET_CAPABILITIES_8K)
                except Exception:
                    narrow = False
            if not narrow:
                await write(GET_CAPABILITIES)
            deadline = time.monotonic() + 3
            while client.is_connected and not self.stop_flag.is_set():
                if overflow:
                    raise RuntimeError('Bleak 语音通知队列已满')
                now = time.monotonic()
                if pending_stop and events.empty() and now >= tail_deadline:
                    self._log(f'语音诊断：松手后补收 {late_packets} 包')
                    self._on_status(pending_stop)
                    pending_stop = None
                if not confirmed and now >= deadline:
                    if not narrow:
                        raise RuntimeError('Bleak 语音能力确认超时')
                    narrow = False
                    await write(GET_CAPABILITIES)
                    deadline = time.monotonic() + 3
                if stream_id is not None and now >= next_extend:
                    await write(bytes((0x0e, stream_id)))
                    next_extend = time.monotonic() + 2.5
                try:
                    is_audio, data, stamp = await asyncio.wait_for(events.get(), .1)
                except asyncio.TimeoutError:
                    continue
                if pending_stop and not is_audio and data[0] == 4:
                    self._on_status(pending_stop)
                    pending_stop = None
                if not is_audio and data[0] == 0x0b:
                    if confirmed:
                        continue
                    self._log(f'语音诊断：请求 {8 if narrow else 16} kHz，能力回复 {data.hex()}')
                    if not supported_capabilities(data, codec_mask=1 if narrow else 2):
                        if narrow:
                            narrow = False
                            await write(GET_CAPABILITIES)
                            deadline = time.monotonic() + 3
                            continue
                        raise RuntimeError('Bleak 语音格式不支持')
                    confirmed = self.connected = self._session_ok = True
                    self.note = 'Bleak 已连接'
                    self._emit('status', {'connected': True, 'note': self.note})
                    continue
                if not confirmed:
                    continue
                if is_audio:
                    if not self._active:
                        continue
                    if pending_stop:
                        late_packets += 1
                        tail_deadline = min(tail_limit, stamp + .20)
                    self.frames += 1
                    self._session_frames += 1
                    self._session_bytes += len(data)
                    self._audio_sizes.add(len(data))
                    if self._audio_first_at is None:
                        self._audio_first_at = stamp
                    if self._audio_last_at is not None:
                        self._audio_max_gap = max(self._audio_max_gap, stamp-self._audio_last_at)
                    self._audio_last_at = stamp
                    if self.sink:
                        self.sink.feed_adpcm(data)
                else:
                    if data[0] == 4 and len(data) == 4:
                        stream_id = data[3]
                        next_extend = time.monotonic() + 2.5
                    elif data[0] == 0:
                        stream_id = None
                        if self._active and self.low_bandwidth and stamp-self._session_started >= 1.8:
                            if not pending_stop:
                                pending_stop = data
                                late_packets = 0
                                tail_deadline = stamp + .20
                                tail_limit = stamp + 2
                            continue
                    self._on_status(data)
        finally:
            self.connected = False
            self.note = 'Bleak 已断开'
            if self._active:
                self._active = False
                self._emit('key', {'id':'voice', 'down':False, 'cancel':True})
            self.voice.release()

    # ---------- 语音键事件 ----------
    def _on_status(self, b: bytes):
        active = getattr(self, "_active", False)
        if b[0] == 0x04 and not active:
            self._active = True
            self.sessions += 1
            self._session_frames = 0
            self._session_bytes = 0
            self._session_started = time.monotonic()
            self._audio_last_at=None;self._audio_first_at=None;self._audio_max_gap=0.0;self._audio_sizes.clear()
            codec=b[2] if len(b)>=3 else None
            if codec in (1,2):self._sample_rate=8000 if codec==1 else 16000
            self._log(f"语音：音频启动参数 {b.hex()}，采样率 {self._sample_rate} Hz")
            if self.sink:
                self.sink.set_sample_rate(self._sample_rate)
                self.sink.reset(defer_output=self.defer_output)
            self._emit("key", {"id": "voice", "down": True})
            self._log(f"语音：▼ 开始（第 {self.sessions} 次会话）")
            if self.voice.mode == "tap":
                self.voice.tap()
            else:
                self.voice.press()
        elif b[0] == 0x00 and active:
            self._active = False
            self._emit("key", {"id": "voice", "down": False})
            self.voice.release()
            n = self._session_frames
            elapsed=time.monotonic()-self._session_started
            audio_seconds=self._session_bytes*2/self._sample_rate
            self._log(f"语音：▲ 结束（按住 {elapsed:.1f}s，收到 {n} 个数据包、{self._session_bytes} 字节，解码约 {audio_seconds:.1f}s）")
            if self._audio_first_at is not None and self._audio_last_at is not None:
                audio_span=self._audio_last_at-self._audio_first_at
                first_delay=max(0.0,self._audio_first_at-self._session_started)
                last_delay=max(0.0,time.monotonic()-self._audio_last_at)
                self._log(f"语音诊断：包长度 {sorted(self._audio_sizes)} 字节，首包延迟 {first_delay:.2f}s，音频跨度 {audio_span:.2f}s，末包至松开 {last_delay:.2f}s，最大间隔 {self._audio_max_gap*1000:.0f}ms")
            if elapsed>1.5 and audio_seconds<elapsed*0.7:
                self._log("语音：音频数据不足，请检查蓝牙适配器和连接；录音回放也会缺少这部分声音。")
                self._emit('status', {'ready': True, 'note': '语音音频接收不完整，请检查蓝牙连接和适配器。'})
            if n < 20:
                # 按键通了、但遥控器没送音频 —— 这是另一类问题（没真正进录音态），
                # 跟「语音键读不到」完全不是一回事，日志里必须分开说。
                self._log("语音：⚠ 音频帧太少 —— 遥控器没在送音频（多半没真正进录音态）")
            elif self.sink is None:
                self._log("语音：⚠ 音频出口还没就绪，这段没送出去（看护任务正在重试）")
        elif b[0] == 0x0b:
            self._log(f"语音：设备能力 {b.hex()}")
        elif b[0] == 0x0a and len(b)>=7:
            if self.sink:
                self.sink.decoder.predictor=int.from_bytes(b[4:6],"big",signed=True)
                self.sink.decoder.index=min(88,b[6])
        elif b[0] not in (0x00,):
            # 既不是"开始说话"(0x04) 也不是"结束"(0x00)：把原始字节打出来。
            # 遥控器换过固件/重新配对之后，通知里的操作码**有可能不一样** ——
            # 以前这种情况会被静默丢掉，表现就是"按语音键日志一行都没有"，
            # 让排查变成瞎猜。这里留一行原始帧，一眼就能看出它到底发了什么。
            self._log(f"语音：未识别的状态帧 {b.hex()}（首字节 0x{b[0]:02x}）")

    def stop(self):
        self.stop_flag.set()
        self.voice.release()
