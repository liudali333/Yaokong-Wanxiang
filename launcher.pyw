import ctypes
import runpy
import traceback
from pathlib import Path
try:
    runpy.run_path(str(Path(__file__).with_name('app.py')), run_name='__main__')
except Exception:
    details = traceback.format_exc()
    log = Path(__file__).with_name('startup-error.log')
    try:
        log.write_text(details, encoding='utf-8')
    except OSError:
        pass
    ctypes.windll.user32.MessageBoxW(None, '程序未能启动，请查看项目目录中的 startup-error.log。\n\n' + details[-1200:], '遥控万象启动失败', 0x10)
