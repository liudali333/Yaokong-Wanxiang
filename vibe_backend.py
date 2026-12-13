"""VibeMote adapter. MIT licensed code in vibemote/; hardware unverified."""
import sys, logging, threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).with_name('upstream')))
sys.path.insert(0,str(Path(__file__).with_name('vibemote')))
import voice, keys
from yaokong_wanxiang.button_gesture import ButtonGestureDispatcher

MAP = {'mic': 'voice', 'volume_mute': 'mute', 'input_source': 'input'}
TRIGGER = {'single_click': 'single', 'double_click': 'double', 'long_press': 'long'}

class Vibe:
    def __init__(self, emit, status, on_press=None, on_release=None, *, configured=None):
        self.emit=emit;self.status=status;self.voice=None;self.tap=None
        self._tap_lock=threading.Lock();self._stopping=False
        self.on_press=on_press or (lambda key:None)
        self.on_release=on_release or (lambda key:None)
        # 只需要手势识别器本身。不要 new Receiver：那会重写运行态文件，
        # 还创建一套永远不启动的 Supervisor，污染主界面的连接状态。
        self.gesture=ButtonGestureDispatcher(
            is_action_configured=lambda k, t: configured is None or configured(MAP.get(k, k), TRIGGER[t.value]),
            on_trigger=lambda k, t: self.emit(MAP.get(k, k), TRIGGER[t.value]))
    def event(self,kind,payload):
        if kind=='log':
            logging.getLogger('daly.vibe').info('%s',payload);self.status(str(payload))
        elif kind=='status':
            logging.getLogger('daly.vibe').info('status ready=%s note=%s',payload.get('ready'),payload.get('note',''));self.status(str(payload.get('note','状态更新')))
        elif kind=='key':
            key={'volup':'volume_up','voldown':'volume_down'}.get(payload['id'],payload['id'])
            key=MAP.get(key,key)
            if key=='voice':
                if payload.get('cancel'):
                    self.on_release('voice_cancel')
                    return
                if payload['down']: self.on_press(key)
                else: self.on_release(key)
                return
            if not self.tap:return
            if payload['down']: self.on_press(key);self.gesture.press(key)
            else: self.gesture.release(key)
    def start_voice(self,address,output_choice=None,low_bandwidth=False,transport='winrt'):
        if self.voice and self.voice.is_alive(): raise RuntimeError('语音服务已经启动')
        # No automatic shortcut injection, no relay of the computer microphone, no Bluetooth reset.
        self.voice=voice.VoiceRole(self.event,addr=address,audio={'transport':transport,'defer_output':True,'low_bandwidth':low_bandwidth,'output_choice':output_choice, 'agc':False, 'gain':4.0},voice_spec={'mode':'hold','key':'','mods':[],'auto_unstick':False},relay=False)
        self.voice.recover_input=self._recover_input
        self.voice.test_audio_callback=getattr(self,'test_audio_callback',lambda data:None)
        self.voice.start()
    def start_keys(self):
        if self.tap and self.tap.is_alive(): raise RuntimeError('按键接收已经启动')
        logging.getLogger('daly.vibe').info('启动 VibeMote 按键接收')
        self.tap=keys.KeyTap(self.event)
        self.tap.on_activity=lambda: self.voice.poke() if self.voice and self.voice.is_alive() else None
        self.tap.start()
    def stop(self):
        self._stopping=True
        self.gesture.reset()
        if self.voice:self.voice.stop()
        if self.tap:self.tap.stop()
    def _recover_input(self):
        with self._tap_lock:
            if self._stopping or not self.tap:return False
            old=self.tap
            if old:
                old.stop()
                old.join(timeout=10)
                if old.is_alive():
                    self.event('log','语音恢复：按键接收器尚未退出，停止重建')
                    return False
            if self._stopping:return False
            self.tap=None
            self.start_keys()
            self.event('log','语音恢复：已重建按键接收器')
            return True
    def cable(self): return voice.cable_device_names()
    def audio_endpoints(self):
        import sounddevice as sd
        devices=sd.query_devices(); apis=sd.query_hostapis()
        out_idx,in_idx=voice.find_cable()
        choices=[]
        for i,dev in enumerate(devices):
            if voice._score_render(i,dev,apis) is not None or (dev['max_output_channels']>0 and 'cable input' in dev['name'].lower()):
                choices.append({'name':dev['name'],'hostapi':apis[dev['hostapi']]['name']})
        return out_idx is not None and in_idx is not None,choices

    def system_endpoints(self):
        """列出系统当前所有音频端点，供界面显示、指导输入法选择。

        返回 (rows, write_idx, read_idx)：
          rows 每项 {index,name,hostapi,direction,is_cable,write,read}
            direction '输出'/'输入'/'双向'; write/read 标注 VB-CABLE 的两端用途。
          write_idx 我们往里写音频的渲染端点（CABLE Input 一侧）；
          read_idx 输入法当麦克风读的采集端点（CABLE Output 一侧）。
        """
        import sounddevice as sd
        devices=sd.query_devices(); apis=sd.query_hostapis()
        try:
            write_idx,read_idx=voice.find_cable()
        except Exception:
            write_idx=read_idx=None
        rows=[]
        for i,dev in enumerate(devices):
            n_in=dev['max_input_channels']; n_out=dev['max_output_channels']
            direction='双向' if n_in>0 and n_out>0 else ('输出' if n_out>0 else '输入')
            name=dev['name']; hostapi=apis[dev['hostapi']]['name']
            low=name.lower()
            is_cable=('vb-audio' in low or 'cable ' in low or low.startswith('cable'))
            rows.append({
                'index':i,'name':name,'hostapi':hostapi,'direction':direction,
                'is_cable':is_cable,'write':i==write_idx,'read':i==read_idx,
                'readable':n_in>0,'writable':n_out>0,'channels':n_in if n_in else n_out,
            })
        return rows,write_idx,read_idx
