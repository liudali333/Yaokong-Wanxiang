"""快捷键解析与可选 WinUHid 注入。"""
from pynput.keyboard import HotKey


def hotkey_tokens(value):
    """把 <cmd>+h 这类 pynput 快捷键转成 upstream 注入后端使用的 token。"""
    try:
        keys = HotKey.parse(value)
    except Exception:
        return ()
    result = []
    for key in keys:
        char = getattr(key, 'char', None)
        if char:
            result.append(str(char).lower())
            continue
        name = getattr(key, 'name', '') or str(key).replace('Key.', '')
        result.append({'cmd': 'win', 'super': 'win', 'meta': 'win',
                       'esc': 'escape', 'space': 'space'}.get(name, name))
    return tuple(result)


def winuhid_ready(tokens):
    """WinUHid 只有在驱动已装、DLL 完整且按键可注入时才算可用。"""
    if not tokens:
        return False
    try:
        import setup_services as ss
        if ss.winuhid_state().get('installed') is not True:
            return False
        from yaokong_wanxiang import winuhid_windows
        return bool(winuhid_windows.dll_available() and winuhid_windows.supports_tokens(tokens))
    except Exception:
        return False


def winuhid_send(operation, tokens):
    """按需拉起提权宿主并提交一次按键请求。"""
    import setup_services as ss  # noqa: F401  确保 upstream 已进入 sys.path
    from yaokong_wanxiang import winuhid_host_windows
    winuhid_host_windows.ensure_host().request(
        {'op': operation, 'tokens': list(tokens)})


