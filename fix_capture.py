"""One-click repair for Google Chromecast Remote button capture.

Root cause this fixes: Windows Bluetooth ETW detailed-events registry values
required by the receiver are missing, which produces reason=hid_capture_failed.

Double-click this file and accept the UAC prompt, or run:
    python fix_capture.py
The script re-launches itself elevated automatically.
"""
import sys
import ctypes
from pathlib import Path

KEY = r"SYSTEM\CurrentControlSet\Services\BthPort\Parameters"
SETTINGS = {
    "EtwLogSensitiveData": 1,
    "MaxEtwBytes": 0x400,
    "EtwDropLargeEvents": 0,
}


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False


def snapshot():
    import winreg
    rows = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_READ) as key:
            for name in SETTINGS:
                try:
                    value, kind = winreg.QueryValueEx(key, name)
                    rows[name] = (kind == winreg.REG_DWORD and value == SETTINGS[name], value)
                except FileNotFoundError:
                    rows[name] = (False, "missing")
    except FileNotFoundError:
        rows = {name: (False, "key missing") for name in SETTINGS}
    return rows


def apply():
    import winreg
    before = snapshot()
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_SET_VALUE) as key:
        for name, value in SETTINGS.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
    after = snapshot()
    print("Before:", before)
    print("After :", after)
    if all(ok for ok, _ in after.values()):
        print("OK: Bluetooth detailed events enabled. Restart Daly Deck and start the service again.")
    else:
        print("FAILED: values not confirmed. Check administrator rights / security software.")


def main():
    if not is_admin():
        script = Path(__file__).resolve()
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, '"%s" --apply' % script, None, 1)
        sys.exit(0 if rc > 32 else 1)
    apply()
    if sys.stdout.isatty():
        input("Press Enter to close...")


if __name__ == "__main__":
    main()
