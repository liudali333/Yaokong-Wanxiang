import array, threading

class VoiceTest:
    """Temporary PCM in memory only; fed by the remote's decoded audio."""
    def __init__(self):
        self.lock=threading.Lock();self.buffer=bytearray();self.recording=False;self.level=0
    def begin(self):
        with self.lock:self.buffer.clear();self.level=0;self.recording=True
    def feed(self,pcm):
        with self.lock:
            if not self.recording:return
            remaining=48000*2*2*30-len(self.buffer)
            if remaining>0:self.buffer.extend(pcm[:remaining])
            samples=array.array('h');samples.frombytes(pcm[:len(pcm)//2*2])
            self.level=min(1.0, (sum(x*x for x in samples)/len(samples))**0.5/5000) if samples else 0
    def end(self):
        with self.lock:self.recording=False;self.level=0;return len(self.buffer)
    def snapshot(self):
        with self.lock:return bytes(self.buffer)
    def play(self,on_error=lambda message:None):
        data=self.snapshot()
        if not data:raise ValueError('没有录到声音，请检查语音连接和虚拟声卡。')
        import sounddevice as sd
        def run():
            try:
                with sd.RawOutputStream(samplerate=48000,channels=2,dtype='int16') as stream:
                    for offset in range(0,len(data),16384):stream.write(data[offset:offset+16384])
            except Exception as e:on_error(str(e))
        threading.Thread(target=run,daemon=True).start()
