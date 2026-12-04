"""Windows 前台窗口和应用进程操作。"""
import ctypes
import subprocess
import sys
from pathlib import Path

import psutil


def foreground():
    if sys.platform!='win32': return ''
    user=ctypes.windll.user32
    user.GetForegroundWindow.restype=ctypes.c_void_p
    user.GetWindowThreadProcessId.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong)]
    pid=ctypes.c_ulong(); user.GetWindowThreadProcessId(user.GetForegroundWindow(),ctypes.byref(pid))
    try: return psutil.Process(pid.value).name()
    except psutil.Error: return ''

def window_titles_by_pid():
    """枚举所有可见窗口，返回 {pid: 窗口标题}，用于标记“有界面”的进程。"""
    result={}
    if sys.platform!='win32':return result
    user=ctypes.windll.user32
    callback=ctypes.WINFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p)
    @callback
    def visit(hwnd,param):
        if not user.IsWindowVisible(ctypes.c_void_p(hwnd)): return True
        length=user.GetWindowTextLengthW(ctypes.c_void_p(hwnd))
        if not length: return True
        buf=ctypes.create_unicode_buffer(length+1)
        user.GetWindowTextW(ctypes.c_void_p(hwnd),buf,length+1)
        pid=ctypes.c_ulong()
        user.GetWindowThreadProcessId(ctypes.c_void_p(hwnd),ctypes.byref(pid))
        if buf.value and pid.value not in result: result[pid.value]=buf.value
        return True
    try: user.EnumWindows(visit,0)
    except Exception: pass
    return result


def running_processes():
    """只列真正在运行、有可见窗口的应用（任务管理器“应用”那一类），按窗口标题排序。"""
    titles=window_titles_by_pid()
    seen={}; rows=[]
    for proc in psutil.process_iter(['pid','name','exe']):
        try:
            info=proc.info; pid=info.get('pid'); exe=info.get('exe') or ''
            name=info.get('name') or (Path(exe).name if exe else '')
            if not pid or not name or not exe: continue
            # 只保留有可见窗口、且窗口有标题的进程——这就是“正在运行的应用”。
            title=titles.get(pid)
            if not title: continue
            key=exe.casefold()
            if key in seen: continue  # 同一程序多实例只列一条
            rows.append({'pid':pid,'name':name,'exe':exe,'title':title,'has_window':True})
            seen[key]=True
        except (psutil.Error,OSError,ValueError): pass
    rows.sort(key=lambda r:(r['title'] or r['name']).casefold())
    return rows


def process_running(path, pid=None):
    """目标程序是否仍在运行；给了 pid 时该 pid 还活着就算。"""
    target=str(Path(path)).casefold()
    for proc in psutil.process_iter(['pid','exe']):
        try:
            if pid is not None:
                if proc.info.get('pid')==pid: return True
            elif (proc.info.get('exe') or '').casefold()==target: return True
        except (psutil.Error,OSError):pass
    return False


def activate_process_window(path, pid=None):
    """激活已运行程序的窗口（含最小化），返回是否成功；不新开进程。"""
    if sys.platform!='win32':return False
    target=str(Path(path)).casefold()
    pids=set()
    if pid is not None and process_running(path,pid):
        pids.add(pid)
    else:
        for proc in psutil.process_iter(['pid','exe']):
            try:
                if (proc.info.get('exe') or '').casefold()==target:pids.add(proc.info['pid'])
            except (psutil.Error,OSError):pass
    if not pids:return False
    user=ctypes.windll.user32;candidates=[]
    callback=ctypes.WINFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p)
    @callback
    def visit(hwnd,param):
        wp=ctypes.c_void_p(hwnd)
        pidv=ctypes.c_ulong();user.GetWindowThreadProcessId(wp,ctypes.byref(pidv))
        if pidv.value in pids and user.IsWindowVisible(wp):
            has_title=user.GetWindowTextLengthW(wp)>0
            candidates.append((0 if has_title else 1,hwnd))
        return True
    try: user.EnumWindows(visit,0)
    except Exception: return False
    if not candidates:return False
    candidates.sort()
    hwnd=ctypes.c_void_p(candidates[0][1])
    user.ShowWindow(hwnd,9)  # SW_RESTORE：最小化也恢复
    try: user.SetForegroundWindow(hwnd)
    except Exception: pass
    return True


def open_process_app(path, pid=None):
    """优先激活旧进程窗口；进程已退出才新开，绝不对运行中的程序再开一个。"""
    if activate_process_window(path,pid): return 'activated'
    if process_running(path,pid): return 'running_no_window'
    subprocess.Popen([path],shell=False)
    return 'launched'


