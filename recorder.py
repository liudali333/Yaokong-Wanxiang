import time, threading
from pynput import keyboard, mouse

class Recorder:
    def __init__(self):
        self.events=[]; self.started=time.monotonic(); self.stopped=False; self.last_move=0
    def add(self,kind,**data):
        if not self.stopped and len(self.events)<3000:
            self.events.append(dict(t=round(time.monotonic()-self.started,3),kind=kind,**data))
    def start(self):
        def key(k,down):
            if k==keyboard.Key.f8: return
            name=k.name if isinstance(k,keyboard.Key) else None
            vk=getattr(k,'vk',None)
            if name or vk is not None: self.add('key',name=name,vk=vk,down=down)
        def move(x,y):
            now=time.monotonic()
            if now-self.last_move>=.1:
                self.last_move=now; self.add('move',x=x,y=y)
        self.kl=keyboard.Listener(on_press=lambda k:key(k,True),on_release=lambda k:key(k,False))
        self.ml=mouse.Listener(on_move=move,on_click=lambda x,y,b,d:self.add('click',x=x,y=y,button=b.name,down=d),on_scroll=lambda x,y,dx,dy:self.add('scroll',x=x,y=y,dx=dx,dy=dy))
        self.kl.start(); self.ml.start()
    def stop(self):
        self.stopped=True; self.kl.stop(); self.ml.stop(); self.kl.join(); self.ml.join()
        return self.events

def replay(events,cancel):
    kb=keyboard.Controller(); ms=mouse.Controller(); heldkeys=set(); heldbuttons=set(); start=time.monotonic()
    try:
        for e in events:
            if cancel.wait(max(0,e['t']-(time.monotonic()-start))): break
            k=e['kind']
            if k=='key':
                key=getattr(keyboard.Key,e['name']) if e.get('name') else keyboard.KeyCode.from_vk(e['vk'])
                if e['down']: kb.press(key); heldkeys.add(key)
                else: kb.release(key); heldkeys.discard(key)
            elif k=='move': ms.position=(e['x'],e['y'])
            elif k=='click':
                ms.position=(e['x'],e['y']); button=getattr(mouse.Button,e['button'])
                if e['down']: ms.press(button); heldbuttons.add(button)
                else: ms.release(button); heldbuttons.discard(button)
            elif k=='scroll': ms.position=(e['x'],e['y']); ms.scroll(e['dx'],e['dy'])
    finally:
        for key in heldkeys: kb.release(key)
        for button in heldbuttons: ms.release(button)
