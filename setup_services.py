import asyncio, ctypes, hashlib, os, re, subprocess, sys, tempfile, urllib.request, zipfile
from pathlib import Path

OFFICIAL_URL='https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip'
WINUHID_REQUIRED=('WinUHidDriver.inf','WinUHidDriver.cat','WinUHidDriver.dll','WinUHidCertificate.cer')
_UPSTREAM=str(Path(__file__).with_name('upstream'))
if _UPSTREAM not in sys.path: sys.path.insert(0,_UPSTREAM)

CACHE=Path(__file__).with_name('.driver-cache')


def _cached_installer():
    """返回已缓存的官方安装程序（安装/卸载共用），没有则返回 None。"""
    exe=CACHE/'VBCABLE_Setup_x64.exe'
    return str(exe) if exe.is_file() else None


def download_installer(progress, uninstall=False, *, vac=False):
    if os.name!='nt': raise RuntimeError('仅支持 Windows')
    CACHE.mkdir(exist_ok=True)
    target=Path(tempfile.mkdtemp(dir=CACHE)); archive=target/'driver.zip'
    url='https://software.muzychenko.net/freeware/vac471lite.zip' if vac else OFFICIAL_URL
    progress('正在从官网下载驱动…')
    headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36',
             'Referer':'https://vac.muzychenko.net/en/download.htm'} if vac else {'User-Agent':'DalyDeck/1.0'}
    request=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(request, timeout=30) as source, archive.open('wb') as out:
        if not source.geturl().startswith(url.rsplit('/',1)[0]+'/'): raise ValueError('下载地址发生非官方跳转')
        size=0
        while True:
            chunk=source.read(65536)
            if not chunk:break
            size+=len(chunk)
            if size>20_000_000:raise ValueError('安装包大小异常')
            out.write(chunk)
    if vac and hashlib.sha256(archive.read_bytes()).hexdigest()!='1ed42a7e763bf6237438fb62191ae88b2922f014b37658b29d7801d72c9d5357':
        raise ValueError('VAC Lite 安装包校验失败，已停止安装。')
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        if sum(i.file_size for i in entries)>50_000_000:raise ValueError('解压大小异常')
        for info in entries:
            path=(target/info.filename).resolve()
            if not path.is_relative_to(target.resolve()):raise ValueError('压缩包路径异常')
        z.extractall(target)
    if vac:
        progress('校验通过，正在打开 VAC Lite 安装程序…')
        os.startfile(str(target/'setup64.exe'),'runas',cwd=str(target))
        return '请在 VAC 安装向导中完成安装，重启后在语音页选择 VAC。'
    candidates=list(target.rglob('VBCABLE_Setup_x64.exe'))
    if len(candidates)!=1:raise ValueError('未找到唯一的官方 x64 安装程序')
    exe=candidates[0]
    # Windows Authenticode validation, with no string-built command or shell.
    command=['powershell.exe','-NoProfile','-NonInteractive','-Command',"Import-Module (Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop; $s=Get-AuthenticodeSignature -LiteralPath $env:DALY_VBCABLE_EXE; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch '(?i)(VB-Audio|Vincent Burel|Burel Vincent)') { exit 2 }"]
    env=os.environ.copy();env['DALY_VBCABLE_EXE']=str(exe)
    result=subprocess.run(command,capture_output=True,timeout=30,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:raise RuntimeError('安装程序签名未通过验证，已停止。请使用官方页面手动安装。')
    progress('已验证签名，正在打开官方程序…')
    code=ctypes.windll.shell32.ShellExecuteW(None,'runas',str(exe),None,str(exe.parent),1)
    if code<=32:raise RuntimeError('安装程序未启动或管理员授权被取消（代码 %s）'%code)
    if uninstall:
        return '官方程序已打开，请点击 Remove Driver 完成卸载，然后重启电脑并检查状态。'
    return '安装程序已打开，请在安装窗口完成安装；重启电脑后返回检查。'


def vb_cable_uninstall(progress=None):
    """下载完整官方包并打开卸载界面，由用户确认驱动操作。"""
    if os.name!='nt': raise RuntimeError('仅支持 Windows')
    progress=progress or (lambda text:None)
    return download_installer(progress, uninstall=True)

async def paired_devices():
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    selector=BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    infos=await DeviceInformation.find_all_async_aqs_filter_and_additional_properties(selector,['System.Devices.Aep.IsConnected'])
    results=[];seen=set()
    for info in infos:
        name=(info.name or '').strip()
        if not name: continue
        try:
            dev=await BluetoothLEDevice.from_id_async(info.id)
            if dev is None:continue
            value=int(dev.bluetooth_address); dev.close()
            if not value or value in seen:continue
            seen.add(value);address=':'.join(f'{value:012X}'[i:i+2] for i in range(0,12,2))
            connected=bool(info.properties.get('System.Devices.Aep.IsConnected',False))
            results.append((name,address,connected))
        except (OSError,ValueError,AttributeError):continue
    return sorted(results,key=lambda x:(not x[2], x[0].casefold()))


async def connected_remote_battery(devices=None):
    """Read Windows cached battery property for the paired remote's PnP node."""
    import ctypes
    from ctypes import wintypes
    if devices is None: devices=await paired_devices()
    matches=[d for d in devices if d[2] and any(n in d[0].casefold() for n in ('chromecast','google tv','g9n9n'))]
    if not matches:return None
    class GUID(ctypes.Structure):
        _fields_=[('data1',wintypes.DWORD),('data2',wintypes.WORD),('data3',wintypes.WORD),('data4',ctypes.c_ubyte*8)]
    class KEY(ctypes.Structure):
        _fields_=[('guid',GUID),('pid',wintypes.DWORD)]
    class INFO(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('guid',GUID),('devinst',wintypes.DWORD),('reserved',ctypes.c_void_p)]
    api=ctypes.WinDLL('setupapi',use_last_error=True)
    api.SetupDiGetClassDevsW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR,wintypes.HWND,wintypes.DWORD]
    api.SetupDiGetClassDevsW.restype=ctypes.c_void_p
    api.SetupDiEnumDeviceInfo.argtypes=[ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(INFO)]
    api.SetupDiGetDeviceInstanceIdW.argtypes=[ctypes.c_void_p,ctypes.POINTER(INFO),wintypes.LPWSTR,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD)]
    api.SetupDiGetDevicePropertyW.argtypes=[ctypes.c_void_p,ctypes.POINTER(INFO),ctypes.POINTER(KEY),ctypes.POINTER(wintypes.DWORD),ctypes.POINTER(ctypes.c_ubyte),wintypes.DWORD,ctypes.POINTER(wintypes.DWORD),wintypes.DWORD]
    api.SetupDiDestroyDeviceInfoList.argtypes=[ctypes.c_void_p]
    handle=api.SetupDiGetClassDevsW(None,None,None,0x06)  # DIGCF_PRESENT | DIGCF_ALLCLASSES
    if handle == ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
    key=KEY(GUID(0x104ea319,0x6ee2,0x4701,(ctypes.c_ubyte*8)(0xbd,0x47,0x8d,0xdb,0xf4,0x25,0xbb,0xe5)),2)
    addresses={d[1].replace(':','').upper() for d in matches}
    try:
        index=0
        while True:
            info=INFO();info.size=ctypes.sizeof(INFO)
            if not api.SetupDiEnumDeviceInfo(handle,index,ctypes.byref(info)):break
            index+=1
            name=ctypes.create_unicode_buffer(512)
            if not api.SetupDiGetDeviceInstanceIdW(handle,ctypes.byref(info),name,len(name),None):continue
            instance=name.value.upper()
            if not any(address in instance for address in addresses):continue
            data=(ctypes.c_ubyte*16)();kind=wintypes.DWORD();needed=wintypes.DWORD()
            if api.SetupDiGetDevicePropertyW(handle,ctypes.byref(info),ctypes.byref(key),ctypes.byref(kind),data,len(data),ctypes.byref(needed),0):
                width={3:1,5:2,7:4}.get(kind.value)
                if width and needed.value==width:
                    value=int.from_bytes(bytes(data[:width]), "little")
                    if 0<=value<=100:return value
    finally:api.SetupDiDestroyDeviceInfoList(handle)
    return None


def _winuhid_module():
    from yaokong_wanxiang import winuhid_driver_install
    return winuhid_driver_install


BASE=Path(__file__).with_name('winuhid')
SCRIPTS=Path(__file__).with_name('scripts')


def bundled_package():
    """返回项目内置的驱动包目录（随程序一起，不要求用户选择）。"""
    if all((BASE/name).is_file() for name in WINUHID_REQUIRED):
        return str(BASE)
    return None


def _prepare_module(package_dir=None):
    """始终把环境变量指向可用驱动包与内置安装脚本。"""
    package=package_dir or bundled_package()
    if package:
        missing=[name for name in WINUHID_REQUIRED if not (Path(package)/name).is_file()]
        if missing:
            raise RuntimeError('驱动包不完整，缺少：'+'、'.join(missing))
        os.environ['MOTEDECK_WINUHID_PACKAGE']=str(package)
    script=SCRIPTS/'install-winuhid.ps1'
    if script.is_file():
        os.environ['MOTEDECK_WINUHID_INSTALL_SCRIPT']=str(script)
    return _winuhid_module(),package


def winuhid_state(package_dir=None):
    """返回 WinUHid 安装状态；installer 表示内置驱动包是否可用。"""
    package=package_dir or bundled_package()
    if package:
        os.environ['MOTEDECK_WINUHID_PACKAGE']=str(package)
    script=SCRIPTS/'install-winuhid.ps1'
    if script.is_file():
        os.environ['MOTEDECK_WINUHID_INSTALL_SCRIPT']=str(script)
    module=_winuhid_module()
    try: installed=module.driver_installed()
    except Exception: installed=None
    return {
        'installed':installed,
        'installer':module.installer_available(),
        'package':package,
        'missing':module.missing_package_files(),
    }


def winuhid_install(package_dir=None,progress=None):
    """一键安装：默认用项目内置驱动包，不再要求用户手动选择。"""
    progress=progress or (lambda text:None)
    module,package=_prepare_module(package_dir)
    if not package:
        raise RuntimeError('内置驱动包缺失，请检查 winuhid 目录')
    progress('正在请求管理员权限并安装 WinUHid 虚拟键盘驱动…')
    code=module.install_driver()
    if code==3010:
        return 'WinUHid 驱动已安装，重启电脑后生效。'
    return 'WinUHid 虚拟键盘驱动已安装。'


def winuhid_uninstall(progress=None):
    progress=progress or (lambda text:None)
    module,_=_prepare_module()
    progress('正在请求管理员权限并卸载 WinUHid 虚拟键盘驱动…')
    module.uninstall_driver()
    return 'WinUHid 虚拟键盘驱动已卸载。'


def vb_cable_state():
    """检测 VB-CABLE 的输入/输出端点是否同时存在。"""
    try:
        import sounddevice as sd
        names=[str(d.get('name','')).casefold() for d in sd.query_devices()]
        has_in=any('cable input' in name for name in names)
        has_out=any('cable output' in name for name in names)
        return has_in and has_out
    except Exception:
        return None


def vb_cable_install(progress=None):
    return download_installer(progress or (lambda text:None))

def vac_state():
    try:
        import sounddevice as sd
        devices=[d for d in sd.query_devices() if 'virtual audio cable' in d['name'].casefold()]
        return any(d['max_output_channels'] for d in devices) and any(d['max_input_channels'] for d in devices)
    except Exception:
        return None
