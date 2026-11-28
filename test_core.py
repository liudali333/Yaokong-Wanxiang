import unittest, tempfile
from pathlib import Path
from core import *
class Tests(unittest.TestCase):
    def test_keys(self): self.assertEqual(len(set(KEYS)),15)
    def test_default(self): validate(defaults())
    def test_browser(self): self.assertEqual(resolve(defaults(),'CHROME.EXE','right','single'),('浏览器','next'))
    def test_fallback(self): self.assertEqual(resolve(defaults(),'msedge.exe','youtube','single')[1],'draft')
    def test_empty(self): self.assertEqual(resolve(defaults(),'unknown','power','long')[1],'none')
    def test_reject_command(self):
        c=defaults(); c['actions']['bad']={'type':'shell'}
        with self.assertRaises(ValueError):validate(c)
    def test_reject_url(self):
        c=defaults(); c['actions']['ai']['value']='file:///x'
        with self.assertRaises(ValueError):validate(c)
    def test_save(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.json';save(p,defaults());self.assertEqual(json.loads(p.read_text('utf-8')),defaults())
    def test_migrate(self):
        c=defaults(); del c['extensions']['audio_output']; del c['contacts']
        m=migrate(validate(c))
        self.assertIn('contacts',m); self.assertIn('audio_output',m['extensions'])
    def test_inherit(self):
        c=defaults()
        self.assertEqual(binding_target(c,'浏览器','up','single'),('up',True))
        set_binding(c,'浏览器','up','single','down')
        self.assertEqual(binding_target(c,'浏览器','up','single'),('down',False))
        self.assertEqual(resolve(c,'chrome.exe','up','single'),('浏览器','down'))
        set_binding(c,'浏览器','up','single',None)
        self.assertEqual(binding_target(c,'浏览器','up','single'),('up',True))
    def test_confirm_policy(self):
        c=defaults()
        self.assertFalse(needs_confirm(c['actions']['left']))
        self.assertFalse(needs_confirm(c['actions']['voice']))
        self.assertTrue(needs_confirm(c['actions']['windows_voice']))
    def test_injection_defaults(self):
        c=defaults()
        self.assertEqual(c['extensions']['inject_mode'],'sendinput')
        self.assertEqual(c['extensions']['ime_voice_hotkey'],'<ctrl>+<cmd>')
        self.assertEqual(c['actions']['voice']['type'],'remote_voice')
        self.assertEqual(normalize_inject_mode('unknown'),'sendinput')
    def test_reject_bad_injection_config(self):
        c=defaults(); c['extensions']['inject_mode']='interception'
        with self.assertRaises(ValueError):validate(c)
        c=defaults(); c['extensions']['ime_voice_hotkey']=''
        with self.assertRaises(ValueError):validate(c)
    def test_migrate_legacy_voice(self):
        c=defaults()
        c['actions']['voice']={'type':'hotkey','value':'<ctrl>+<shift>+h','confirm':True,'label':'Windows 语音输入'}
        m=migrate(validate(c))
        self.assertEqual(m['actions']['voice']['type'],'remote_voice')
        self.assertEqual(m['actions']['windows_voice']['value'],'<ctrl>+<shift>+h')
        self.assertEqual(m['extensions']['ime_voice_hotkey'],'<ctrl>+<shift>+h')
    def test_reject_binding(self):
        c=defaults(); c['profiles']['浏览器']['bindings']['notkey.single']='none'
        with self.assertRaises(ValueError):validate(c)
    def test_load_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(load(Path(d)/'none.json'),defaults())
if __name__=='__main__':unittest.main()
