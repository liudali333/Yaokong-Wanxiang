"""配置模型：默认值、迁移、校验、场景解析与原子保存。"""
import copy
import json
import shutil
from pathlib import Path

KEYS = ('up', 'down', 'left', 'right', 'ok', 'back', 'voice', 'home', 'mute',
        'youtube', 'netflix', 'power', 'input', 'volume_up', 'volume_down')
LABELS = ('↑', '↓', '←', '→', '确定', '返回', '语音', '主页', '静音', 'YouTube',
          'Netflix', '电源', '信源', '音量＋', '音量－')
GESTURES = ('single', 'double', 'long')
GESTURE_LABELS = {'single': '单击', 'double': '双击', 'long': '长按'}
ACTION_TYPES = ('none', 'menu', 'draft', 'hotkey', 'remote_voice', 'url', 'launch', 'macro', 'wechat_draft', 'sequence')
INJECT_MODES = ('sendinput', 'winuhid')
DEFAULT_INJECT_MODE = 'sendinput'
DEFAULT_IME_VOICE_HOTKEY = '<ctrl>+<cmd>'
EVENT_KINDS = ('key', 'move', 'click', 'scroll')
LEGACY_LABELS = {
    'up': '方向上', 'down': '方向下', 'left': '复制', 'right': '粘贴',
    'back': 'Esc', 'next': '下一个标签', 'prev': '上一个标签',
    'search': '地址栏', 'tab': '新建标签',
}

# 系统控制：全部是 pynput 可解析的快捷键，立即执行，不需要确认或等待。
# 媒体键 <media_*> 会解析成带虚拟键码的 KeyCode，Controller 可直接发送。
SYSTEM_CONTROLS = (
    ('sys_vol_up',      '音量＋',        '<media_volume_up>'),
    ('sys_vol_down',    '音量－',        '<media_volume_down>'),
    ('sys_mute',        '静音切换',      '<media_volume_mute>'),
    ('sys_play_pause',  '播放 / 暂停',   '<media_play_pause>'),
    ('sys_next',        '下一曲',        '<media_next>'),
    ('sys_prev',        '上一曲',        '<media_previous>'),
    ('sys_lock',        '锁屏（Win+L）', '<cmd>+l'),
    ('sys_desktop',     '显示桌面',      '<cmd>+d'),
    ('sys_taskview',    '任务视图',      '<cmd>+<tab>'),
    ('sys_screenshot',  '截图',          '<cmd>+<shift>+s'),
    ('sys_close',       '关闭窗口',      '<alt>+<f4>'),
    ('sys_switch',      '切换应用',      '<alt>+<tab>'),
    ('sys_taskmgr',     '任务管理器',    '<ctrl>+<shift>+<esc>'),
    ('sys_explorer',    '文件资源管理器', '<cmd>+e'),
    ('sys_search',      '系统搜索',      '<cmd>+s'),
    ('sys_input_language', '切换输入法', '<ctrl>+<shift>'),
    ('sys_enter',       '回车',          '<enter>'),
    ('sys_backspace',   '退格',          '<backspace>'),
    ('sys_arrow_left',  '方向左',        '<left>'),
    ('sys_arrow_right', '方向右',        '<right>'),
    ('sys_copy',        '复制',          '<ctrl>+c'),
    ('sys_paste',       '粘贴',          '<ctrl>+v'),
    ('sys_select_all',  '全选',          '<ctrl>+a'),
    ('sys_find',        '查找',          '<ctrl>+f'),
    ('sys_maximize',    '窗口最大化',    '<cmd>+<up>'),
    ('sys_force_refresh', '强制刷新',    '<ctrl>+<shift>+r'),
)

# 仅限制添加对话框的选项；旧动作继续保留，避免破坏已有配置。
SYSTEM_CONTROL_OPTIONS = (
    'sys_vol_up', 'sys_vol_down', 'sys_mute', 'sys_copy', 'sys_paste',
    'sys_select_all', 'sys_find', 'sys_switch', 'sys_taskview',
    'sys_maximize', 'sys_screenshot', 'sys_force_refresh',
)



def system_actions():
    return {aid: {'type': 'hotkey', 'value': value, 'confirm': False,
                  'label': '系统 · ' + label}
            for aid, label, value in SYSTEM_CONTROLS}


def _actions():
    actions = {
        'none': {'type': 'none', 'label': '不操作'},
        'menu': {'type': 'menu', 'label': '打开主页面'},
        'draft': {'type': 'draft', 'label': '微信草稿'},
        'voice': {'type': 'remote_voice', 'label': '遥控器麦克风（输入法语音）'},
        'windows_voice': {'type': 'hotkey', 'value': DEFAULT_IME_VOICE_HOTKEY, 'confirm': True, 'label': 'Windows 语音输入'},
        'ai': {'type': 'url', 'value': 'https://chatgpt.com', 'label': 'ChatGPT'},
        'shop': {'type': 'url', 'value': 'https://mms.pinduoduo.com', 'label': '商家后台'},
    }
    navigation = {
        'up': '方向上', 'down': '方向下', 'left': '复制', 'right': '粘贴',
        'back': '返回（Esc）', 'next': '下一个标签', 'prev': '上一个标签',
        'search': '地址栏', 'tab': '新建标签',
    }
    values = {
        'up': '<up>', 'down': '<down>', 'left': '<ctrl>+c', 'right': '<ctrl>+v',
        'back': '<esc>', 'next': '<ctrl>+<tab>', 'prev': '<ctrl>+<shift>+<tab>',
        'search': '<ctrl>+l', 'tab': '<ctrl>+t',
    }
    for name, label in navigation.items():
        actions[name] = {'type': 'hotkey', 'value': values[name], 'label': label}
    actions.update(system_actions())
    return actions


def defaults():
    actions = _actions()
    bindings = {key + '.single': key if key in actions else 'none' for key in KEYS}
    bindings.update({'voice.single': 'none', 'voice.long': 'voice'})
    bindings.update({'ok.single':'sys_enter', 'back.single':'sys_backspace',
                     'home.single':'sys_taskview', 'mute.single':'sys_mute',
                     'volume_up.single':'sys_vol_up', 'volume_down.single':'sys_vol_down',
                     'left.single':'sys_arrow_left','right.single':'sys_arrow_right',
                     'youtube.single':'sys_copy','netflix.single':'sys_paste'})
    bindings.update({'input.single': 'none'})
    return {
        'version': 1,
        'actions': actions,
        'profiles': {
            '全局': {'processes': [], 'bindings': bindings},
            '浏览器': {
                'processes': ['chrome.exe', 'msedge.exe'],
                'bindings': {
                    'input.double': 'search',
                },
            },
        },
        'contacts': ['请填写联系人备注'],
        'extensions': {
            'agent': None, 'nas': None, 'browser': None, 'winuhid_package': None,
            'inject_mode': DEFAULT_INJECT_MODE,
            'ime_voice_hotkey': DEFAULT_IME_VOICE_HOTKEY,
            'default_keys_v2': True,
            'home_taskview_v1': True,
            'direction_copy_v1': True,
            'audio_output': None,  # 自动优先选择 CABLE Input · Windows WASAPI
        },
    }


def validate(c):
    """完整校验，任何问题都抛出可读的 ValueError，不泄漏 KeyError。"""
    if not isinstance(c, dict):
        raise ValueError('配置根节点必须是对象')
    if c.get('version') != 1:
        raise ValueError('配置版本不受支持')
    profiles = c.get('profiles')
    actions = c.get('actions')
    if not isinstance(profiles, dict) or '全局' not in profiles:
        raise ValueError('缺少全局档案')
    if not isinstance(actions, dict) or not actions:
        raise ValueError('动作库无效')
    for aid, action in actions.items():
        if not isinstance(action, dict):
            raise ValueError('动作 ' + aid + ' 格式无效')
        typ = action.get('type')
        if typ not in ACTION_TYPES:
            raise ValueError('动作 ' + aid + ' 的类型不受支持：' + str(typ))
        if 'confirm' in action and not isinstance(action['confirm'], bool):
            raise ValueError('动作 ' + aid + ' 的 confirm 必须是布尔值')
        if typ in ('hotkey', 'url', 'launch'):
            value = action.get('value')
            if not isinstance(value, str) or not value.strip():
                raise ValueError('动作 ' + aid + ' 缺少有效 value')
        if typ == 'url' and not action['value'].startswith(('https://', 'http://')):
            raise ValueError('网址必须是 HTTP(S)')
        if typ == 'wechat_draft':
            if not all(isinstance(action.get(k), str) and action[k].strip() for k in ('value','contact','message')):
                raise ValueError('微信草稿需要应用路径、联系人和消息内容')
        if typ == 'macro':
            if 'app_path' in action and (not isinstance(action['app_path'],str) or not action['app_path'].strip()):
                raise ValueError('录制动作的应用路径无效')
            events = action.get('events')
            if not isinstance(events, list) or len(events) > 3000:
                raise ValueError('动作 ' + aid + ' 的录制内容无效（最多 3000 个事件）')
            for event in events:
                if (not isinstance(event, dict) or not isinstance(event.get('t'), (int, float))
                        or event.get('kind') not in EVENT_KINDS):
                    raise ValueError('动作 ' + aid + ' 含有无效的录制事件')
        if typ == 'sequence':
            seq = action.get('actions')
            if not isinstance(seq, list) or not seq or len(seq) > 20:
                raise ValueError('动作 ' + aid + ' 的动作序列无效（1~20 个）')
            for sub in seq:
                if not isinstance(sub, str) or sub not in actions or sub == aid:
                    raise ValueError('动作 ' + aid + ' 含有无效的子动作')
                if actions[sub].get('type') == 'sequence':
                    raise ValueError('动作 ' + aid + ' 不能嵌套组合动作')
    for name, profile in profiles.items():
        if not isinstance(profile, dict):
            raise ValueError('档案 ' + name + ' 格式无效')
        processes = profile.get('processes', [])
        bindings = profile.get('bindings', {})
        if not isinstance(processes, list) or not all(isinstance(x, str) for x in processes):
            raise ValueError('档案 ' + name + ' 的进程列表无效')
        if not isinstance(bindings, dict):
            raise ValueError('档案 ' + name + ' 的映射表无效')
        for binding, aid in bindings.items():
            key, sep, gesture = binding.rpartition('.')
            if not sep or key not in KEYS or gesture not in GESTURES or aid not in actions:
                raise ValueError('档案 ' + name + ' 的映射 ' + binding + ' 无效')
    contacts = c.get('contacts', [])
    if not isinstance(contacts, list) or not all(isinstance(x, str) for x in contacts):
        raise ValueError('联系人列表无效')
    extensions = c.get('extensions', {})
    if not isinstance(extensions, dict):
        raise ValueError('扩展配置无效')
    audio = extensions.get('audio_output')
    if audio is not None and (not isinstance(audio, dict)
                              or not isinstance(audio.get('hostapi'), str)
                              or not isinstance(audio.get('name'), str)):
        raise ValueError('虚拟声卡端点配置无效')
    package = extensions.get('winuhid_package')
    if package is not None and not isinstance(package, str):
        raise ValueError('WinUHid 驱动包路径无效')
    if extensions.get('inject_mode', DEFAULT_INJECT_MODE) not in INJECT_MODES:
        raise ValueError('注入方法无效，只支持 SendInput 或 WinUHid')
    hotkey = extensions.get('ime_voice_hotkey', DEFAULT_IME_VOICE_HOTKEY)
    if not isinstance(hotkey, str) or not hotkey.strip():
        raise ValueError('输入法语音键快捷键无效')
    return c


def migrate(c):
    """补齐可选字段，不改动用户已有动作与映射。"""
    out = copy.deepcopy(c)
    out.setdefault('contacts', ['请填写联系人备注'])
    extensions = out.setdefault('extensions', {})
    for name in ('agent', 'nas', 'browser', 'winuhid_package', 'audio_output'):
        extensions.setdefault(name, None)
    extensions.setdefault('inject_mode', DEFAULT_INJECT_MODE)
    extensions.setdefault('ime_voice_hotkey', DEFAULT_IME_VOICE_HOTKEY)
    migrate_keys = not extensions.get('default_keys_v2', False)
    extensions['default_keys_v2'] = True
    migrate_home = not extensions.get('home_taskview_v1', False)
    extensions['home_taskview_v1'] = True
    migrate_direction = not extensions.get('direction_copy_v1', False)
    extensions['direction_copy_v1'] = True
    migrate_voice = not extensions.get('voice_gestures_v2', False)
    extensions['voice_gestures_v2'] = True
    actions = out.setdefault('actions', {})
    voice = actions.get('voice')
    if isinstance(voice, dict) and voice.get('type') == 'hotkey':
        # 旧配置的语音键走 Win+H（电脑麦克风），改成遥控器麦克风；
        # 用户改过的快捷键保留为输入法语音键，不直接丢掉。
        custom = voice.get('value')
        if isinstance(custom, str) and custom.strip() and custom.strip() != DEFAULT_IME_VOICE_HOTKEY:
            extensions['ime_voice_hotkey'] = custom.strip()
        legacy = actions.get('windows_voice')
        if (not isinstance(legacy, dict)
                or legacy.get('value') == DEFAULT_IME_VOICE_HOTKEY):
            actions['windows_voice'] = {
                'type': 'hotkey', 'value': custom or DEFAULT_IME_VOICE_HOTKEY,
                'confirm': True, 'label': 'Windows 语音输入'}
        actions['voice'] = {'type': 'remote_voice', 'label': '遥控器麦克风（输入法语音）'}
    actions.setdefault('voice', {'type': 'remote_voice', 'label': '遥控器麦克风（输入法语音）'})
    actions.setdefault('windows_voice', {
        'type': 'hotkey', 'value': DEFAULT_IME_VOICE_HOTKEY,
        'confirm': True, 'label': 'Windows 语音输入'})
    for aid, system_action in system_actions().items():
        actions.setdefault(aid, system_action)
    if actions.get('sys_input_language', {}).get('value') == '<cmd>+<space>':
        actions['sys_input_language'] = system_actions()['sys_input_language']
    for profile in out['profiles'].values():
        profile.setdefault('processes', [])
        profile.setdefault('bindings', {})
        if migrate_voice:
            bindings=profile['bindings']
            if bindings.get('voice.single') == 'voice':
                bindings.setdefault('voice.long','voice')
                bindings['voice.single']='sys_input_language'
    if migrate_keys:
        bindings=out['profiles']['全局']['bindings']
        for key,old,new in (('ok','none','sys_enter'),('back','back','sys_backspace'),
                            ('home','none','sys_taskview'),('mute','none','sys_mute'),
                            ('volume_up','none','sys_vol_up'),('volume_down','none','sys_vol_down')):
            slot=key+'.single'
            if bindings.get(slot,'none')==old:bindings[slot]=new
        browser=out['profiles'].get('浏览器',{}).get('bindings',{})
        if browser.get('home.single')=='tab':browser.pop('home.single')
    if migrate_home:
        bindings=out['profiles']['全局']['bindings']
        if bindings.get('home.single')=='sys_switch':bindings['home.single']='sys_taskview'
    if migrate_direction:
        bindings=out['profiles']['全局']['bindings']
        for slot,old,new in (('left.single','left','sys_arrow_left'),('right.single','right','sys_arrow_right'),
                             ('youtube.single','draft','sys_copy'),('netflix.single','ai','sys_paste')):
            if bindings.get(slot)==old:bindings[slot]=new
        browser=out['profiles'].get('浏览器',{}).get('bindings',{})
        for slot,old in (('left.single','prev'),('right.single','next')):
            if browser.get(slot)==old:browser.pop(slot)
    return out


def load(path):
    target = Path(path)
    if not target.exists():
        return defaults()
    config = json.loads(target.read_text(encoding='utf-8'))
    return migrate(validate(config))


def binding_target(c, profile_name, key, gesture):
    """返回 (动作 ID, 是否继承全局)；场景没有显式映射时继承全局。"""
    if key not in KEYS or gesture not in GESTURES:
        raise ValueError('无效的键位或手势')
    binding = key + '.' + gesture
    if profile_name not in c['profiles']:
        raise ValueError('档案不存在：' + profile_name)
    profile = c['profiles'][profile_name]
    if binding in profile['bindings']:
        return profile['bindings'][binding], False
    if profile_name != '全局':
        return c['profiles']['全局']['bindings'].get(binding, 'none'), True
    return 'none', False


def set_binding(c, profile_name, key, gesture, aid):
    """aid 为 None 时删除显式映射，即恢复继承。"""
    if profile_name not in c['profiles']:
        raise ValueError('档案不存在：' + profile_name)
    if aid is not None and aid not in c['actions']:
        raise ValueError('动作不存在：' + str(aid))
    binding = key + '.' + gesture
    bindings = c['profiles'][profile_name]['bindings']
    if aid is None or (profile_name == '全局' and aid == 'none'):
        bindings.pop(binding, None)
    else:
        bindings[binding] = aid
    return c


def resolve(c, process, key, gesture):
    """按前台进程选场景；场景优先，未映射的动作继承全局。"""
    binding = key + '.' + gesture
    current = (process or '').casefold()
    for name, profile in c['profiles'].items():
        if name == '全局' or not current:
            continue
        if any(current == str(item).casefold() for item in profile.get('processes', [])):
            return name, profile['bindings'].get(binding, c['profiles']['全局']['bindings'].get(binding, 'none'))
    return '全局', c['profiles']['全局']['bindings'].get(binding, 'none')


def display_label(c, aid):
    action = c['actions'].get(aid, {})
    if aid == 'none' or action.get('type') == 'none':
        return '未设置'
    if action.get('type') == 'menu':
        return '打开主页面'
    if action.get('type') == 'sequence':
        parts = [display_label(c, sub) for sub in action.get('actions', [])]
        return ' → '.join(parts) or '未设置'
    return LEGACY_LABELS.get(aid, action.get('label') or aid)


def normalize_inject_mode(value):
    """未知注入模式一律回落到 SendInput，避免旧配置让按键失效。"""
    return value if value in INJECT_MODES else DEFAULT_INJECT_MODE


def needs_confirm(action):
    """导航热键即时执行；启动程序默认确认；语音类动作可在配置里单独声明。"""
    typ = action.get('type')
    if typ == 'launch':
        return action.get('confirm', True)
    if typ == 'hotkey':
        return action.get('confirm', False)
    return False


def save(path, c, backup=True):
    validate(c)
    target = Path(path)
    if backup and target.exists():
        try:
            shutil.copy2(target, str(target) + '.bak')
        except OSError:
            pass
    temp = Path(str(target) + '.tmp')
    temp.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(target)
