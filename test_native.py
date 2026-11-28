import unittest,time
from types import SimpleNamespace
from native_remote import Receiver
class NativeTest(unittest.TestCase):
    def setUp(self): self.events=[]; self.r=Receiver(lambda *e:self.events.append(e),lambda s:None)
    def edge(self,action): self.r.edge(SimpleNamespace(action=action,button='ok'))
    def test_single(self):
        self.edge('down');self.edge('up');time.sleep(.4);self.assertEqual(self.events,[('ok','single')])
    def test_double(self):
        self.edge('down');self.edge('up');self.edge('down');self.edge('up');time.sleep(.05);self.assertEqual(self.events,[('ok','double')])
    def test_long_and_cancel(self):
        self.edge('down');time.sleep(.65);self.edge('up');self.assertEqual(self.events,[('ok','long')]);self.edge('down');self.edge('cancel');time.sleep(.65);self.assertEqual(len(self.events),1)
    def test_voice_key_release_callback(self):
        seen=[]
        r=Receiver(lambda *e:None,lambda s:None,lambda k:seen.append('down:'+k),lambda k:seen.append('up:'+k))
        for action in ('down','up'):
            r.edge(SimpleNamespace(action=action,button='mic'))
        self.assertEqual(seen,['down:voice','up:voice'])
if __name__=='__main__':unittest.main()
