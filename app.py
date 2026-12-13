import sys, json, ctypes, subprocess, webbrowser
from pathlib import Path
import psutil, threading, uuid, asyncio, logging
from logging.handlers import RotatingFileHandler
from recorder import Recorder, replay
from voice_test import VoiceTest
from PySide6.QtCore import Qt, QTimer, QObject, Signal, QRectF, QPointF, QEvent, QSize, QByteArray, QFileInfo
from PySide6.QtGui import QPainter, QColor, QPen, QLinearGradient, QRadialGradient, QFont, QIcon, QPixmap, QPainterPath, QRegion
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication,QCheckBox,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QToolButton,QComboBox,QLabel,QTextEdit,QDialog,QSystemTrayIcon,QMenu,QStyle,QMessageBox,QFrame,QInputDialog,QTabWidget,QScrollArea,QFileDialog,QStatusBar,QLineEdit,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QFileIconProvider,QListWidget,QListWidgetItem,QSizePolicy
from pynput.keyboard import GlobalHotKeys, Controller, HotKey, Key, Listener
from core import (KEYS, LABELS, GESTURES, GESTURE_LABELS, DEFAULT_INJECT_MODE,
                  DEFAULT_IME_VOICE_HOTKEY, SYSTEM_CONTROLS, SYSTEM_CONTROL_OPTIONS, system_actions,
                  defaults, validate, migrate, load, binding_target, set_binding,
                  resolve, display_label, normalize_inject_mode, save)
from hotkey_backend import hotkey_tokens, winuhid_ready, winuhid_send
from process_windows import foreground, running_processes, process_running, open_process_app

class Bridge(QObject):
    event=Signal(str,str)
    native_status=Signal(str)
    scan_result=Signal(list)
    setup_status=Signal(str)
    endpoint_list=Signal(str)
    pairing_status=Signal(str)
    battery_status=Signal(str)
    config_status=Signal(str)
    key_pressed=Signal(str)
    voice_pressed=Signal()
    voice_released=Signal()
    voice_cancelled=Signal()
    playback_error=Signal(str)
    voice_done=Signal()
    macro_finished=Signal(str)

from glass_theme import APP_STYLE, GlassCanvas

_ICON_PATHS = {
    'remote_home': '<path d="M3 11.5 12 3l9 8.5h-2v9h-5v-6h-4v6H5v-9z" fill="COLOR" stroke="none"/>',
    'remote_voice': '<circle cx="7" cy="8" r="4" fill="COLOR" stroke="none"/><circle cx="15" cy="11" r="2.2" fill="COLOR" stroke="none"/><circle cx="16" cy="18" r="3" fill="COLOR" stroke="none"/><circle cx="21" cy="5" r="1.5" fill="COLOR" stroke="none"/>',
    'remote_mute': '<path d="M3 9h4l5-4v14l-5-4H3z" fill="COLOR" stroke="none"/><path d="m16 9 5 6m0-6-5 6" stroke-width="2.3"/>',
    'remote_power': '<path d="M12 2v10M7 5.5a8 8 0 1 0 10 0" stroke-width="2.3"/>',
    'remote_input': '<path d="M8 4h12v16H8v-4M8 4v4M3 12h12m-4-4 4 4-4 4" stroke-width="2.1"/>',
    'link': '<path d="M10 13.8a4.2 4.2 0 0 0 5.9 0l2.5-2.5a4.2 4.2 0 0 0-5.9-5.9L11.2 6.7"/><path d="M14 10.2a4.2 4.2 0 0 0-5.9 0l-2.5 2.5a4.2 4.2 0 1 0 5.9 5.9l1.3-1.3"/>',
    'keys': '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M7.5 14h9"/>',
    'mic': '<rect x="9" y="2.5" width="6" height="11.5" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/>',
    'play': '<path d="M8 5.2 19 12 8 18.8z" fill="COLOR" stroke="none"/>',
    'stop': '<rect x="6" y="6" width="12" height="12" rx="2.5" fill="COLOR" stroke="none"/>',
    'refresh': '<path d="M20 11a8 8 0 1 0-2.4 6.1"/><path d="M20 4.8v6.2h-6.2"/>',
    'export': '<path d="M12 3.5v11"/><path d="M8 7.5 12 3.5l4 4"/><path d="M4.5 14.5v3.6a2.4 2.4 0 0 0 2.4 2.4h10.2a2.4 2.4 0 0 0 2.4-2.4v-3.6"/>',
    'log': '<rect x="3.5" y="4" width="17" height="16" rx="2.2"/><path d="M7.5 9h9M7.5 13h9M7.5 17h6"/>',
    'tray': '<rect x="1" y="1" width="22" height="22" rx="6.5" fill="#202b40" stroke="none"/><path d="M12 4.1 15 7.1 12 9.2 9 7.1Z" fill="#c5d7f0" stroke="none"/><path d="M19.9 12 16.9 15 14.8 12 16.9 9Z" fill="#9cbbe1" stroke="none"/><path d="M12 19.9 9 16.9 12 14.8 15 16.9Z" fill="#789bc8" stroke="none"/><path d="M4.1 12 7.1 9 9.2 12 7.1 15Z" fill="#aec9ea" stroke="none"/><circle cx="12" cy="12" r="1.45" fill="#ffffff" stroke="none"/>',
    'dot_on': '<circle cx="12" cy="12" r="7" fill="#2E8B57" stroke="#C9E6D7" stroke-width="1.5"/><circle cx="12" cy="12" r="2.4" fill="#FFFFFF" stroke="none"/>',
    'dot_off': '<circle cx="12" cy="12" r="7" fill="#D8DAD5" stroke="#B9B4AC" stroke-width="1.5"/>',
    'dot_wait': '<circle cx="12" cy="12" r="7" fill="#4A8C96" stroke="#C5DEDF" stroke-width="1.5"/><circle cx="12" cy="12" r="2.4" fill="#FFFFFF" stroke="none"/>',
    'dot_fail': '<circle cx="12" cy="12" r="7" fill="#B05252" stroke="#E3C4C4" stroke-width="1.5"/>',
}
_ICON_CACHE = {}
NAV_ICONS = ('link', 'keys', 'mic')


def make_icon(name, color='#4A8C96', size=22):
    """内嵌 SVG 单色图标，统一线宽与圆角，避免系统默认图标的廉价感。"""
    key = (name, color, size)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           'stroke="%s" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">%s</svg>'
           % (color, _ICON_PATHS[name].replace('COLOR', color)))
    renderer = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    pixmap = QPixmap(size, size); pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap); painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter); painter.end()
    result = QIcon(pixmap); _ICON_CACHE[key] = result
    return result


_ICON_PROVIDER=None
def app_icon(path):
    """从 exe 取系统应用图标，带缓存。"""
    global _ICON_PROVIDER
    key=str(path).casefold()
    if key in _ICON_CACHE: return _ICON_CACHE[key]
    if _ICON_PROVIDER is None: _ICON_PROVIDER=QFileIconProvider()
    try: icon=_ICON_PROVIDER.icon(QFileInfo(str(path)))
    except Exception: icon=QIcon()
    _ICON_CACHE[key]=icon
    return icon

class BatteryGauge(QWidget):
    """电量未知时显示空轮廓，不把读取失败误显示为零电量。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.level=None
        self.setFixedSize(48, 24)

    def set_status(self, text):
        import re
        match=re.search(r'(\d{1,3})%', text)
        self.level=min(100, int(match.group(1))) if match else None
        self.setToolTip(text)
        self.update()

    def paintEvent(self, event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor('#d4e6ff'), 1.5));p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(1, 3, 41, 18), 4, 4)
        p.setPen(Qt.NoPen);p.setBrush(QColor('#d4e6ff'));p.drawRoundedRect(QRectF(43, 9, 3, 6), 1, 1)
        if self.level is not None and self.level > 0:
            color='#ef9e86' if self.level <= 20 else '#8bd4ba'
            p.setBrush(QColor(color));p.drawRoundedRect(QRectF(4, 6, 35*self.level/100, 12), 2, 2)
        p.end()


class MappingButton(QPushButton):
    """动作名称不参与布局宽度计算，完整名称保留在提示中。"""
    def __init__(self, text=''):
        super().__init__()
        self._full_text=text
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.setMinimumWidth(0)
        self._update_text()
    def setText(self,text):
        self._full_text=text
        self._update_text()
    def _update_text(self):
        text=self.fontMetrics().elidedText(self._full_text,Qt.ElideRight,max(0,self.width()-16))
        super().setText(text)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self._update_text()


class RemoteView(QWidget):
    selected = Signal(str)
    def __init__(self):
        super().__init__(); self.current='input'; self.setFixedSize(300,580)
        self.points={'up':(142,76,'↑'), 'down':(142,174,'↓'), 'left':(93,125,'‹'), 'right':(191,125,'›'), 'ok':(142,125,'OK'), 'back':(101,245,'←'), 'voice':(183,245,'●'), 'home':(101,313,'⌂'), 'mute':(183,313,'×'), 'youtube':(101,381,'YouTube'), 'netflix':(183,381,'NETFLIX'), 'power':(101,449,'⏻'), 'input':(183,449,'⇥'), 'volume_up':(251,165,'+'), 'volume_down':(251,208,'−')}
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        # Right-side volume rocker sits behind the body, like the physical remote.
        for key,y in (('volume_up',146),('volume_down',190)):
            selected=key==self.current
            p.setPen(QPen(QColor('#096ade' if selected else '#c1c9d2'),1))
            p.setBrush(QColor('#096ade' if selected else '#e1e7ee'))
            p.drawRoundedRect(QRectF(238,y,20,39),8,8)
        p.setPen(Qt.NoPen); p.setBrush(QColor('#d9ddd6')); p.drawRoundedRect(QRectF(36,17,218,550),105,105)
        grad=QLinearGradient(45,20,240,560); grad.setColorAt(0,QColor('#ffffff'));grad.setColorAt(1,QColor('#eef1ec'))
        p.setBrush(grad); p.setPen(QPen(QColor('#dcdfd9'),1));p.drawRoundedRect(QRectF(30,10,218,550),105,105)
        p.setBrush(QColor('#f2f5f0'));p.setPen(QPen(QColor('#dfe4dd'),1));p.drawEllipse(QRectF(65,48,154,154))
        for key,(x,y,label) in self.points.items():
            if key.startswith('volume_'): continue
            radius=14 if key.startswith('volume_') else (27 if key=='ok' else (17 if key in ('up','down','left','right','power','input') else 24))
            selected=key==self.current; direction=key in ('up','down','left','right')
            if not direction or selected:
                if selected:
                    p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor('#096ade'),2))
                    p.drawEllipse(QPointF(x,y),radius+3,radius+3)
                fill='#096ade' if selected else '#202b40' if key=='voice' else '#ffffff'
                p.setBrush(QColor(fill)); p.setPen(QPen(QColor('#096ade' if selected else '#dcdfd9'),1))
                p.drawEllipse(QPointF(x,y),radius,radius)
            ink=QColor('#ffffff' if selected or key=='voice' else '#39454a')
            if key=='power':
                p.setPen(QPen(ink,2.3,Qt.SolidLine,Qt.RoundCap));p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(x-8,y-8,16,16),50*16,-280*16)
                p.drawLine(x,y-10,x,y-1)
                continue
            if key=='input':
                p.setPen(QPen(ink,2,Qt.SolidLine,Qt.SquareCap));p.setBrush(Qt.NoBrush)
                p.drawLine(x-9,y-8,x+9,y-8);p.drawLine(x+9,y-8,x+9,y+8);p.drawLine(x+9,y+8,x-9,y+8)
                p.drawLine(x-9,y-8,x-9,y-4);p.drawLine(x-9,y+4,x-9,y+8)
                p.drawLine(x-10,y,x+4,y);p.drawLine(x+4,y,x,y-4);p.drawLine(x+4,y,x,y+4)
                continue
            if key=='voice':
                p.setPen(Qt.NoPen);p.setBrush(ink)
                for dx,dy,r in ((-6,-4,5),(3,-1,2.8),(4,7,3.5),(9,-6,1.5)):
                    p.drawEllipse(QPointF(x+dx,y+dy),r,r)
                continue
            if key=='mute':
                p.setPen(QPen(ink,2));p.setBrush(ink)
                path=QPainterPath();path.moveTo(x-12,y-4);path.lineTo(x-7,y-4);path.lineTo(x-2,y-8);path.lineTo(x-2,y+8);path.lineTo(x-7,y+4);path.lineTo(x-12,y+4);path.closeSubpath();p.drawPath(path)
                p.drawLine(x+4,y-4,x+11,y+4);p.drawLine(x+11,y-4,x+4,y+4)
                continue
            if key=='home':
                p.setPen(Qt.NoPen);p.setBrush(ink)
                path=QPainterPath();path.moveTo(x-10,y-1);path.lineTo(x,y-10);path.lineTo(x+10,y-1);path.lineTo(x+8,y-1);path.lineTo(x+8,y+9);path.lineTo(x+2,y+9);path.lineTo(x+2,y+3);path.lineTo(x-2,y+3);path.lineTo(x-2,y+9);path.lineTo(x-8,y+9);path.lineTo(x-8,y-1);path.closeSubpath();p.drawPath(path)
                continue
            p.setPen(ink)
            font=QFont('Arial Narrow' if key in ('youtube','netflix') else 'Segoe UI', 7 if key in ('youtube','netflix') else 13);font.setBold(True);p.setFont(font)
            p.drawText(QRectF(x-radius,y-radius,radius*2,radius*2),Qt.AlignCenter,label)
        p.setPen(Qt.NoPen);p.setBrush(QColor('#687377'));p.drawRoundedRect(QRectF(138,447,9,4),2,2)
        p.setPen(QPen(QColor('#a9b4bd'),1.5));p.setBrush(QColor('#ffffff'));p.drawEllipse(QPointF(142,493),7,7)
        p.setPen(QColor('#9aa39c')); p.setFont(QFont('Microsoft YaHei',8));p.drawText(QRectF(60,506,165,20),Qt.AlignCenter,'Daly未下线')
    def mousePressEvent(self,event):
        pt=event.position(); candidates=[]
        for key,(x,y,_) in self.points.items():
            d=(pt.x()-x)**2+(pt.y()-y)**2
            if key.startswith('volume_'):
                if 237<=pt.x()<=264 and abs(pt.y()-y)<=20:candidates.append((d,key))
            elif d<(30 if key=='ok' else 24)**2: candidates.append((d,key))
        if candidates: self.current=min(candidates)[1];self.update();self.selected.emit(self.current)

MODIFIER_TOKENS = ('ctrl', 'shift', 'alt', 'cmd')


def qt_key_token(event):
    """把 Qt 按键事件转成 pynput HotKey 能解析的 token（修饰键也返回 token）。"""
    key = event.key()
    modifier_keys = {Qt.Key_Control: 'ctrl', Qt.Key_Shift: 'shift',
                     Qt.Key_Alt: 'alt', Qt.Key_Meta: 'cmd'}
    if key in modifier_keys:
        return modifier_keys[key]
    special = {
        Qt.Key_Space: 'space', Qt.Key_Return: 'enter', Qt.Key_Enter: 'enter',
        Qt.Key_Tab: 'tab', Qt.Key_Backspace: 'backspace', Qt.Key_Delete: 'delete',
        Qt.Key_Escape: 'esc', Qt.Key_Up: 'up', Qt.Key_Down: 'down',
        Qt.Key_Left: 'left', Qt.Key_Right: 'right', Qt.Key_Home: 'home',
        Qt.Key_End: 'end', Qt.Key_PageUp: 'pageup', Qt.Key_PageDown: 'pagedown',
    }
    if Qt.Key_F1 <= key <= Qt.Key_F35:
        return 'f%d' % (key - Qt.Key_F1 + 1)
    if key in special:
        return special[key]
    text = event.text().strip()
    return text.lower() if len(text) == 1 and text.isalnum() else ''


def pynput_key_token(key):
    """把 pynput 按键对象转成 HotKey 可解析的 token。"""
    for attr, name in (('ctrl', 'ctrl'), ('ctrl_l', 'ctrl'), ('ctrl_r', 'ctrl'),
                       ('shift', 'shift'), ('shift_l', 'shift'), ('shift_r', 'shift'),
                       ('alt', 'alt'), ('alt_l', 'alt'), ('alt_gr', 'alt'),
                       ('cmd', 'cmd'), ('cmd_l', 'cmd'), ('cmd_r', 'cmd')):
        candidate = getattr(Key, attr, None)
        if candidate is not None and key == candidate:
            return name
    name = getattr(key, 'name', '') or ''
    alias = {'escape': 'esc', 'return': 'enter', 'super': 'cmd', 'meta': 'cmd'}
    if name in alias:
        return alias[name]
    char = getattr(key, 'char', None)
    if char is not None:
        c = str(char).lower()
        if len(c) == 1 and c.isalnum():
            return c
    if name.startswith('f') and name[1:].isdigit():
        return name
    return None


class HotkeyDialog(QDialog):
    """录一次输入法语音键；支持 Ctrl+Win 这类纯修饰键组合，Esc 取消。"""

    captured = Signal(str)  # 空串表示取消

    def __init__(self, parent, current=''):
        super().__init__(parent)
        self.setWindowTitle('录入输入法语音键'); self.resize(380, 150)
        self.value = None
        self._done = False
        self._down = []   # 仍按着的键
        self._seen = []   # 本轮按过的全部键（松开后据此提交）
        box = QVBoxLayout(self); box.setContentsMargins(22, 18, 22, 18); box.setSpacing(10)
        hint = QLabel('按下要绑定的组合键（例如 Ctrl+Win 或 Ctrl+Shift+H），松开后自动录入。按 Ctrl+Win 时开始菜单可能弹出，属正常现象。')
        hint.setWordWrap(True); hint.setObjectName('muted'); box.addWidget(hint)
        self.view = QLabel('请按下组合键并松开…   Esc 取消')
        self.view.setStyleSheet('font-size:18px;font-weight:700;color:#096ade;padding:12px;background:#f1f5f4;border-radius:8px;')
        self.view.setAlignment(Qt.AlignCenter); box.addWidget(self.view)
        current_label = QLabel('当前：'+current); current_label.setObjectName('muted'); box.addWidget(current_label)
        self.captured.connect(self._finish)
        # Windows 会把 Win 键抢给开始菜单，Qt 事件收不到，必须全局低级钩子捕获。
        self._listener = None
        try:
            self._listener = Listener(on_press=self._on_press, on_release=self._on_release)
            self._listener.start()
        except Exception:
            self._listener = None

    def _combo_value(self, tokens):
        ordered = []
        for token in tokens:
            if token and token not in ordered:
                ordered.append(token)
        ordered = ([t for t in ordered if t in MODIFIER_TOKENS] +
                   [t for t in ordered if t not in MODIFIER_TOKENS])
        if not ordered or (len(ordered) == 1 and ordered[0] in MODIFIER_TOKENS):
            return ''
        return '+'.join('<%s>' % t if len(t) > 1 else t for t in ordered)

    def _finish(self, value):
        if self._done:
            return
        self._done = True
        if value:
            self.value = value
            self.view.setText(value)
        self.accept()

    def _on_press(self, key):
        if self._done:
            return False
        if key == Key.esc:
            self.captured.emit('')
            return False
        token = pynput_key_token(key)
        if token:
            if token not in self._down: self._down.append(token)
            if token not in self._seen: self._seen.append(token)

    def _on_release(self, key):
        if self._done:
            return
        token = pynput_key_token(key)
        if token in self._down:
            self._down.remove(token)
        if not self._down and self._seen:
            value = self._combo_value(self._seen)
            self._seen = []
            if value:
                self.captured.emit(value)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.captured.emit(''); return
        for flag, name in ((Qt.ControlModifier, 'ctrl'), (Qt.AltModifier, 'alt'),
                           (Qt.ShiftModifier, 'shift'), (Qt.MetaModifier, 'cmd')):
            if event.modifiers() & flag and name not in self._seen:
                self._seen.append(name)
        token = qt_key_token(event)
        if token and token not in self._seen:
            self._seen.append(token)
        value = self._combo_value(self._seen)
        if value:
            self.captured.emit(value)

    def closeEvent(self, event):
        if self._listener is not None:
            try: self._listener.stop()
            except Exception: pass
        super().closeEvent(event)


class AppPickerDialog(QDialog):
    """任务管理器风格的应用选择器：从当前运行的进程里挑要绑定的程序。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('选择应用 · 运行中的应用'); self.resize(760, 520)
        self.selected = None   # 选中的 exe 路径
        self.selected_pid = None
        self._rows = []
        box = QVBoxLayout(self); box.setContentsMargins(18, 16, 18, 16); box.setSpacing(10)
        title = QLabel('选择正在运行的应用'); title.setObjectName('heading'); box.addWidget(title)
        hint = QLabel('只列出当前正在运行、有窗口的应用。按遥控器时直接切到这个已打开的窗口，不会另开一个。双击一行即可选择。')
        hint.setObjectName('muted'); hint.setWordWrap(True); box.addWidget(hint)
        toolbar = QHBoxLayout(); box.addLayout(toolbar)
        self.search = QLineEdit(); self.search.setPlaceholderText('搜索进程名、窗口标题或路径…')
        self.search.textChanged.connect(self._apply_filter); toolbar.addWidget(self.search, 1)
        refresh = QPushButton(' 刷新'); refresh.setIcon(make_icon('refresh', '#4A8C96', 15))
        refresh.setIconSize(QSize(15, 15)); refresh.clicked.connect(self.reload); toolbar.addWidget(refresh)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['应用', '窗口标题', 'PID', '路径'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setIconSize(QSize(24, 24))
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self._accept)
        box.addWidget(self.table, 1)
        self.count_label = QLabel(''); self.count_label.setObjectName('muted'); box.addWidget(self.count_label)
        buttons = QHBoxLayout(); box.addLayout(buttons); buttons.addStretch()
        cancel = QPushButton('取消'); cancel.clicked.connect(self.reject); buttons.addWidget(cancel)
        ok = QPushButton('选择'); ok.setObjectName('primary'); ok.clicked.connect(self._accept); buttons.addWidget(ok)
        self.reload()

    def reload(self):
        """重新读取系统进程（任务管理器数据源）。"""
        self._rows = running_processes()
        self._apply_filter()

    def _apply_filter(self, text=None):
        text = (self.search.text() if self.search is not None else '').strip().casefold()
        rows = [r for r in self._rows if not text or
                any(text in str(r.get(k, '')).casefold() for k in ('name', 'title', 'exe'))]
        self.table.setRowCount(0)
        for r in rows:
            row = self.table.rowCount(); self.table.insertRow(row)
            item = QTableWidgetItem(r['name'])
            item.setIcon(app_icon(r['exe']))
            item.setData(Qt.UserRole, r['exe'])
            item.setData(Qt.UserRole + 1, r['pid'])
            self.table.setItem(row, 0, item)
            self.table.setItem(row, 1, QTableWidgetItem(r['title']))
            self.table.setItem(row, 2, QTableWidgetItem(str(r['pid'])))
            self.table.setItem(row, 3, QTableWidgetItem(r['exe']))
        self.count_label.setText('共 %d 个正在运行的应用' % len(rows))

    def _accept(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, '选择应用', '请先在列表里选中一个进程。'); return
        item = self.table.item(row, 0)
        path = item.data(Qt.UserRole) if item else None
        if not path or not Path(path).is_file():
            QMessageBox.warning(self, '选择应用', '该进程没有可用的程序文件，请换一个。'); return
        self.selected = path
        self.selected_pid = item.data(Qt.UserRole + 1)
        self.accept()


class ContactMarquee(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.message='有使用问题以及功能建议请联系微信 liudali365'
        self.offset=0
        self.setMinimumWidth(120)
        self.setMinimumHeight(30)
        self.setToolTip(self.message)
        self.timer=QTimer(self);self.timer.timeout.connect(self.advance);self.timer.start(40)
    def advance(self):
        self.offset=(self.offset+1) % max(1, self.fontMetrics().horizontalAdvance(self.message)+max(160, self.width()//2))
        self.update()
    def paintEvent(self,event):
        painter=QPainter(self)
        gradient=QLinearGradient(0,0,max(1,self.width()),0)
        for position,color in ((0,'#ef6b73'),(.35,'#d08b35'),(.65,'#36a9a0'),(1,'#8b6dd5')):
            gradient.setColorAt(position,QColor(color))
        painter.setPen(QPen(gradient,1))
        text_width=self.fontMetrics().horizontalAdvance(self.message)
        step=text_width+max(160, self.width()//2)
        x=-self.offset
        baseline=(self.height()+self.fontMetrics().ascent()-self.fontMetrics().descent())//2
        while x < self.width():
            painter.drawText(x,baseline,self.message)
            x+=step

class Window(QMainWindow):
    def __init__(self, smoke=False):
        super().__init__(); self.setWindowTitle('Yaokong-Wanxiang · 遥控你的工作流'); self.resize(1350,850); self.setMinimumSize(1100,760)
        # 只保留最小化 / 关闭；最大化对遥控台没有意义，也容易被误触。
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.path=Path(__file__).with_name('config.json')
        self.log_path=Path(__file__).with_name('daly-connection.log')
        self._log_cache=''
        self.config_error=''
        try:
            self.config=load(self.path)
        except Exception as e:
            self.config=defaults()
            self.config_error=str(e)
        self.process=''; self.listener=None; self._voice_hold=None
        self._voice_pressed=False;self._voice_long=False
        self._voice_buffer_timer=QTimer(self);self._voice_buffer_timer.setSingleShot(True)
        self._voice_buffer_timer.timeout.connect(self._send_buffered_voice)
        self._voice_release_timer=QTimer(self);self._voice_release_timer.setSingleShot(True);self._voice_release_timer.setTimerType(Qt.TimerType.PreciseTimer);self._voice_release_timer.setInterval(300);self._voice_release_timer.timeout.connect(self._finish_voice_release)
        self._voice_timer=QTimer(self);self._voice_timer.setSingleShot(True);self._voice_timer.setInterval(1800);self._voice_timer.timeout.connect(self._voice_long_press)
        self.bridge=Bridge(); self.bridge.event.connect(self.dispatch); self.bridge.native_status.connect(self.native_status)
        self.bridge.voice_done.connect(lambda:setattr(self,'_voice_starting',False))
        self.bridge.macro_finished.connect(self._macro_finished)
        self._sequence_queue=None
        self._sequence_waiting=False
        self.bridge.voice_pressed.connect(self.voice_key_down)
        self.bridge.voice_released.connect(self.voice_key_up)
        self.bridge.voice_cancelled.connect(lambda:self.voice_key_up(cancel=True))
        from native_remote import Receiver
        self.bridge.key_pressed.connect(self.flash_remote)
        self.receiver=Receiver(self.bridge.event.emit,self.bridge.native_status.emit,
                               self._remote_key_press,self._remote_key_release,configured=self._gesture_configured)
        self.native_text='未连接遥控器'
        self.vibe=None
        self.voice_test=VoiceTest();self.recording=None; self.cancel_play=threading.Event(); self.playing=False
        shell=GlassCanvas(); self.setCentralWidget(shell);shell_layout=QHBoxLayout(shell);shell_layout.setContentsMargins(0,0,0,0);shell_layout.setSpacing(0)
        sidebar=QFrame();sidebar.setObjectName('sidebar');sidebar.setFixedWidth(88);nav=QVBoxLayout(sidebar);nav.setContentsMargins(8,24,8,20);nav.setSpacing(12)
        brand=QLabel();brand.setAlignment(Qt.AlignCenter);brand.setFixedSize(68,62);brand.setPixmap(make_icon('tray',size=48).pixmap(QSize(48,48)));brand.setToolTip('Yaokong-Wanxiang');nav.addWidget(brand,0,Qt.AlignHCenter)
        self.tabs=QTabWidget();self.tabs.tabBar().hide();shell_layout.addWidget(sidebar);shell_layout.addWidget(self.tabs,1)
        self.nav_buttons=[]
        for index,label in enumerate(['连接','按键','语音']):
            button=QToolButton();button.setText(label);button.setCheckable(True);button.setObjectName('navButton')
            button.setFixedSize(68,76);button.setAutoExclusive(True)
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon);button.setIconSize(QSize(24,24))
            button.clicked.connect(lambda checked=False,i=index:self.tabs.setCurrentIndex(i));nav.addWidget(button,0,Qt.AlignHCenter);self.nav_buttons.append(button)
        nav.addStretch();self.tabs.currentChanged.connect(self.page_changed)
        connect=QWidget();connect_box=QVBoxLayout(connect);connect_box.setContentsMargins(32,24,32,20);connect_box.setSpacing(14)
        mark=QLabel('Yaokong-Wanxiang');mark.setObjectName('brand');connect_box.addWidget(mark)
        title_row=QHBoxLayout();connect_box.addLayout(title_row)
        device_title=QLabel('连接');device_title.setObjectName('heading');title_row.addWidget(device_title)
        title_row.addStretch()
        hero=QFrame();hero.setObjectName('hero');hero_box=QHBoxLayout(hero);hero_box.setContentsMargins(28,22,28,22);hero_box.setSpacing(26);connect_box.addWidget(hero)
        hero_left=QVBoxLayout();hero_left.setSpacing(7);hero_box.addLayout(hero_left,1)
        hero_caption=QLabel('设备连接');hero_caption.setStyleSheet('color:#d4e6ff;font-size:12px;font-weight:600;');hero_left.addWidget(hero_caption)
        self.pair_status=QLabel('蓝牙状态：正在检查');self.pair_status.setStyleSheet('color:#ffffff;font-size:16px;font-weight:700;');self.pair_status.setWordWrap(True);hero_left.addWidget(self.pair_status)
        self.device_status=QLabel();self.device_status.hide()
        self.retry_status=QLabel('重连状态：待命');self.retry_status.setObjectName('heroSmall');self.retry_status.setWordWrap(True);hero_left.addWidget(self.retry_status)
        self.voice_status=QLabel('语音：未启动');self.voice_status.setObjectName('heroSmall');self.voice_status.setWordWrap(True);hero_left.addWidget(self.voice_status)
        hero_actions=QVBoxLayout();hero_actions.setSpacing(10);hero_box.addLayout(hero_actions)
        battery_row=QHBoxLayout();battery_row.setSpacing(10);hero_actions.addLayout(battery_row)
        self.battery_gauge=BatteryGauge();battery_row.addWidget(self.battery_gauge)
        battery_text=QVBoxLayout();battery_text.setSpacing(2);battery_row.addLayout(battery_text)
        battery_title=QLabel('遥控器电量');battery_title.setStyleSheet('color:#d4e6ff;font-size:11px;');battery_text.addWidget(battery_title)
        self.battery_label=QLabel('读取中');self.battery_label.setStyleSheet('color:#ffffff;font-size:16px;font-weight:700;');battery_text.addWidget(self.battery_label)
        self.service_button=QPushButton(' 启动服务');self.service_button.setMinimumWidth(155);self.service_button.setObjectName('primary');self.service_button.setIcon(make_icon('play','#ffffff',16));self.service_button.setIconSize(QSize(16,16));self.service_button.clicked.connect(self.toggle_service);hero_actions.addWidget(self.service_button)
        inject_title=QLabel('注入方法');inject_title.setObjectName('section');connect_box.addWidget(inject_title)
        inject_row=QHBoxLayout();inject_row.setSpacing(10);connect_box.addLayout(inject_row)
        self.inject_combo=QComboBox();self.inject_combo.addItem('SendInput（默认）','sendinput');self.inject_combo.addItem('WinUHid（虚拟键盘，可选）','winuhid')
        self.inject_combo.setCurrentIndex(max(0,self.inject_combo.findData(normalize_inject_mode(self.config.get('extensions',{}).get('inject_mode')))));inject_row.addWidget(self.inject_combo)
        self.inject_note=QLabel('SendInput 开箱即用；只有部分忽略合成按键的输入法才需要 WinUHid 可选驱动。');self.inject_note.setObjectName('muted');self.inject_note.setWordWrap(True);inject_row.addWidget(self.inject_note,1)
        self.inject_combo.currentIndexChanged.connect(self.change_inject_mode)
        drivers_title=QLabel('驱动与环境');drivers_title.setObjectName('section');connect_box.addWidget(drivers_title)
        drivers=QHBoxLayout();drivers.setSpacing(14);connect_box.addLayout(drivers)
        self.winuhid_card=QFrame();self.winuhid_card.setObjectName('surface');hid_outer=QHBoxLayout(self.winuhid_card);hid_outer.setContentsMargins(16,10,16,10);hid_col=QVBoxLayout();hid_col.setSpacing(3);hid_outer.addLayout(hid_col,1);drivers.addWidget(self.winuhid_card,1)
        hid_head=QLabel('WinUHid 虚拟键盘   ·   可选');hid_head.setObjectName('cardTitle');hid_col.addWidget(hid_head)
        self.winuhid_status=QLabel('检查中…');self.winuhid_status.setObjectName('driverStatus');self.winuhid_status.setWordWrap(True);hid_col.addWidget(self.winuhid_status)
        self.hid_hint=QLabel('当前用 SendInput，不装也能正常按键。');self.hid_hint.setObjectName('muted');self.hid_hint.setWordWrap(True);hid_col.addWidget(self.hid_hint)
        self.hid_button=QPushButton('一键安装');self.hid_button.setObjectName('primary');hid_outer.addWidget(self.hid_button,0,Qt.AlignVCenter)
        self.vb_card=QFrame();self.vb_card.setObjectName('surface');vb_outer=QHBoxLayout(self.vb_card);vb_outer.setContentsMargins(16,10,16,10);vb_col=QVBoxLayout();vb_col.setSpacing(3);vb_outer.addLayout(vb_col,1);drivers.addWidget(self.vb_card,1)
        vb_head=QLabel('语音驱动 · 可选');vb_head.setObjectName('cardTitle');vb_col.addWidget(vb_head)
        self.driver_choice=QComboBox()
        self.driver_choice.addItems(['VB-CABLE','VAC Lite（仅限家庭非营利用途）'])
        self.driver_choice.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.driver_choice.setMinimumWidth(155)
        self.driver_choice.setToolTip('选择要安装的驱动。安装后在语音页选择输出线路。')
        self.driver_choice.setCurrentIndex(int('virtual audio cable' in (self.config.get('extensions',{}).get('audio_output') or {}).get('name','').casefold()))
        vb_col.addWidget(self.driver_choice)
        self.audio_drivers={}
        self.driver_choice.currentIndexChanged.connect(self.show_audio_driver)
        self.vb_status=QLabel('检查中…');self.vb_status.setObjectName('driverStatus');vb_col.addWidget(self.vb_status)
        self.vb_button=QPushButton('一键安装');self.vb_button.setObjectName('primary');vb_outer.addWidget(self.vb_button,0,Qt.AlignVCenter)
        self.hid_button.clicked.connect(self.toggle_winuhid)
        self.vb_button.setEnabled(False)
        self.vb_button.clicked.connect(self.toggle_vb_cable)
        self.hid_installed=None; self.vb_installed=None
        log_title=QLabel('服务日志');log_title.setObjectName('section');connect_box.addWidget(log_title)
        log_card=QFrame();log_card.setObjectName('surface');log_col=QVBoxLayout(log_card);log_col.setContentsMargins(14,12,14,12);log_col.setSpacing(8);connect_box.addWidget(log_card,1)
        log_head=QHBoxLayout();log_col.addLayout(log_head)
        log_head.addWidget(QLabel('按键设置与执行 · 本次运行'));log_head.addStretch()
        log_refresh=QPushButton('清空');log_refresh.clicked.connect(lambda: self.log_view.clear());log_head.addWidget(log_refresh)
        self.log_view=QTextEdit();self.log_view.setReadOnly(True);self.log_view.setMinimumHeight(60);self.log_view.setPlaceholderText('按键设置和执行记录将显示在这里');self.log_view.document().setMaximumBlockCount(200);log_col.addWidget(self.log_view)
        footer=QHBoxLayout();connect_box.addLayout(footer)
        bluetooth=QPushButton('打开 Windows 蓝牙设置');bluetooth.clicked.connect(lambda:__import__('os').startfile('ms-settings:bluetooth'));footer.addWidget(bluetooth)
        export=QPushButton(' 导出配置');export.setIcon(make_icon('export','#4A8C96',15));export.setIconSize(QSize(15,15));export.clicked.connect(self.export_config);footer.addWidget(export);footer.addStretch()
        self.tabs.addTab(connect,'连接')
        self.bridge.pairing_status.connect(self.pair_status.setText)
        self.bridge.battery_status.connect(self.update_battery_display)
        self.bridge.config_status.connect(self.connection_status)
        QTimer.singleShot(0,self.refresh_pairing);QTimer.singleShot(0,self.refresh_drivers)
        root=QWidget(); self.tabs.addTab(root,'按键'); outer=QVBoxLayout(root); outer.setContentsMargins(24,24,24,18);outer.setSpacing(14)
        header=QHBoxLayout();outer.addLayout(header)
        title=QLabel('按键映射');title.setObjectName('heading');header.addWidget(title)
        subtitle=QLabel('测试模式：按遥控器按键会高亮，不执行已设置动作');subtitle.setObjectName('muted');header.addWidget(subtitle);header.addStretch()
        self.key_switch=QPushButton('开启 VibeMote 按键接收')
        header.addWidget(self.key_switch)
        header.addSpacing(40)
        self.profile=QComboBox();self.profile.addItems(self.config['profiles']);self.profile.hide()
        self.status=QLabel('● 待连接');self.status.setObjectName('statusChip');self.status.hide()
        self.key='ok'; self.gesture='single'; self.row_buttons={}; self.editor=None
        row=QHBoxLayout();row.setSpacing(12);outer.addLayout(row,1)
        left=QVBoxLayout();right=QVBoxLayout();left.setSpacing(6);right.setSpacing(6);row.addLayout(left,5)
        self.remote=RemoteView();row.addWidget(self.remote,0,Qt.AlignCenter);row.addLayout(right,6)
        self.remote.selected.connect(lambda k:self.open_editor(k,'single'))
        def add_row(parent,key):
            card=QFrame();card.setObjectName('mapping');layout=QHBoxLayout(card);layout.setContentsMargins(8,4,8,4);layout.setSpacing(5)
            labels={'up':'↑','down':'↓','left':'‹','right':'›','ok':'OK','back':'←',
                    'volume_up':'+','volume_down':'−','youtube':'YouTube','netflix':'NETFLIX'}
            icons={'home':'remote_home','voice':'remote_voice','mute':'remote_mute',
                   'power':'remote_power','input':'remote_input'}
            name=QPushButton(labels.get(key,''));name.setObjectName('keyname');name.setFixedWidth(58)
            name.setToolTip(LABELS[KEYS.index(key)])
            if key in icons:
                name.setIcon(make_icon(icons[key],'#344e73',22));name.setIconSize(QSize(22,22))
            name.clicked.connect(lambda:self.open_editor(key,'single'));layout.addWidget(name)
            entries=[('single','单击'),('long','长按')] if key=='voice' else list(zip(GESTURES,['单击','双击','长按']))
            for gesture,caption in entries:
                col=QVBoxLayout();col.setSpacing(3);head=QLabel(caption);head.setAlignment(Qt.AlignCenter);head.setObjectName('muted');col.addWidget(head)
                btn=MappingButton('未设置');btn.setObjectName('mappingAction');btn.clicked.connect(lambda checked=False,k=key,g=gesture:self.open_editor(k,g));col.addWidget(btn);layout.addLayout(col,1);self.row_buttons[(key,gesture)]=btn
            parent.addWidget(card)
        for key in ['up','down','left','right','ok','back','home','voice']:add_row(left,key)
        for key in ['mute','volume_up','volume_down','power','input','youtube','netflix']:add_row(right,key)
        right.addStretch()
        footer=QHBoxLayout();outer.addLayout(footer)
        guide=QPushButton('执行测试');guide.clicked.connect(self.test_binding_dialog);footer.addWidget(guide)
        advanced=QPushButton('高级配置');advanced.clicked.connect(self.edit_config);footer.addWidget(advanced)
        self.log=QTextEdit();self.log.setReadOnly(True);self.log.setMaximumHeight(52);self.log.setPlaceholderText('操作提示');footer.addWidget(self.log,1)
        self.setStyleSheet(APP_STYLE)
        self.setup_statusbar()
        self.setup_voice()
        self.minimize_button=QToolButton(self);self.minimize_button.setObjectName('windowMinimize');self.minimize_button.setText('−');self.minimize_button.setToolTip('最小化到托盘');self.minimize_button.setFixedSize(36,32);self.minimize_button.clicked.connect(self.showMinimized);self.minimize_button.raise_()
        self.tabs.setCurrentIndex(0);self.nav_buttons[0].setChecked(True)
        self.profile.currentTextChanged.connect(self.refresh);self.refresh()
        self.setWindowIcon(make_icon('tray',size=256));QApplication.instance().setWindowIcon(make_icon('tray',size=256))
        self.tray=QSystemTrayIcon(make_icon('tray',size=64),self)
        self.tray.setToolTip('Yaokong-Wanxiang · 点击恢复窗口')
        traymenu=QMenu()
        open_action=traymenu.addAction(' 打开主界面');open_action.setIcon(make_icon('link','#4A8C96',16));open_action.triggered.connect(self.restore_window)
        traymenu.addSeparator()
        quit_action=traymenu.addAction(' 退出');quit_action.setIcon(make_icon('stop','#637b9d',16));quit_action.triggered.connect(QApplication.quit)
        self.tray.setContextMenu(traymenu)
        self.tray.activated.connect(lambda reason:self.restore_window() if reason in (QSystemTrayIcon.Trigger,QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()
        self._refresh_inject_hint()
        self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(400)
        self.battery_timer=QTimer(self);self.battery_timer.timeout.connect(self.refresh_pairing);self.battery_timer.start(60000)
        if not smoke:
            # Three banks preserve upstream gesture detection, avoiding synthetic key-up ambiguity.
            mapping={'<f8>':lambda:self.bridge.event.emit('__stop__',''),'<f9>':lambda:self.bridge.event.emit('__cancel__','')}
            for i,k in enumerate(KEYS):
                for g,mods in zip(GESTURES,['<ctrl>+<alt>','<ctrl>+<alt>+<shift>','<ctrl>+<alt>+<cmd>']):
                    mapping[mods+'+<f'+str(i+1)+'>']=lambda k=k,g=g:self.bridge.event.emit(k,g)
            self.listener=GlobalHotKeys(mapping); self.listener.start()
        QApplication.instance().aboutToQuit.connect(self.cleanup)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        path=QPainterPath();path.addRoundedRect(QRectF(self.rect()),14,14)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        if hasattr(self,'minimize_button'):
            self.minimize_button.move(self.width()-48,12);self.minimize_button.raise_()
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton and event.position().y()<85:
            self._drag_offset=event.globalPosition().toPoint()-self.frameGeometry().topLeft()
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if event.buttons() & Qt.LeftButton and hasattr(self,'_drag_offset'):
            self.move(event.globalPosition().toPoint()-self._drag_offset)
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if hasattr(self,'_drag_offset'):del self._drag_offset
        super().mouseReleaseEvent(event)
    def cleanup(self):
        self._voice_buffer_timer.stop()
        self._voice_timer.stop()
        self._release_hold(self._voice_hold); self._voice_hold=None
        if self.recording and self.recording!='waiting': self.recording.stop()
        self.cancel_play.set(); self.receiver.stop()
        if self.vibe:self.vibe.stop()
        if self.listener: self.listener.stop()
        self.tray.hide()
    def closeEvent(self,e):
        if QSystemTrayIcon.isSystemTrayAvailable(): e.ignore(); self.hide()
        else: e.accept()
    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.WindowStateChange and self.isMinimized() and QSystemTrayIcon.isSystemTrayAvailable():
            # 最小化也走托盘，和关闭按钮行为保持一致。
            QTimer.singleShot(0,self._minimize_to_tray)
    def _minimize_to_tray(self):
        if self.isMinimized(): self.hide()
    def restore_window(self):
        self.showNormal();self.raise_();self.activateWindow()
        # 录制期间编辑器是最小化到任务栏的，恢复时要用 showNormal 把它还原，
        # 并且窗口保持显示，方便继续编辑刚录好的动作。
        editor=getattr(self,'editor',None)
        if editor and (self.recording or editor.isMinimized()):
            editor.showNormal();editor.raise_();editor.activateWindow()
    def _minimize_for_recording(self):
        """录制时把工具收起来，让出屏幕给被录制的目标应用。

        注意：编辑器是正在 exec() 的模态对话框，直接 hide() 会结束它的事件循环，
        导致编辑器关闭、录制被丢弃、按 F8 后窗口再也弹不出来。
        showMinimized() 只是最小化，不会终止 exec()，F8 时能原样恢复。
        """
        editor=getattr(self,'editor',None)
        if editor:editor.showMinimized()
        self.hide()
        try:
            self.tray.showMessage('Yaokong-Wanxiang · 等待录制',
                                  '先切换到目标应用，按 F8 开始录制，再按 F8 结束。',
                                  QSystemTrayIcon.Information,4000)
        except Exception:pass
        self.log.append('已最小化到托盘，按 F8 开始录制，再按 F8 结束')
    def setup_statusbar(self):
        bar=QStatusBar();self.setStatusBar(bar)
        bar.setContentsMargins(10,2,6,2)
        def add(text,tip):
            row=QWidget();layout=QHBoxLayout(row);layout.setContentsMargins(0,0,0,0);layout.setSpacing(5)
            dot=QLabel();dot.setFixedSize(14,14)
            label=QLabel(text);label.setToolTip(tip)
            layout.addWidget(dot);layout.addWidget(label);bar.addWidget(row)
            return dot,label
        self.sb_voice_icon,self.sb_voice_text=add('语音：未启动','VibeMote 语音状态')
        self.sb_endpoint_icon,self.sb_endpoint_text=add('端点：自动选择','当前语音写入端点')
        divider=QFrame();divider.setFrameShape(QFrame.VLine);bar.addWidget(divider)
        self.contact_marquee=ContactMarquee();bar.addWidget(self.contact_marquee,1)
        sep=QFrame();sep.setFrameShape(QFrame.VLine);bar.addPermanentWidget(sep)
        mark=QLabel(' Daly - 让遥控器不止 Vibe Coding ');mark.setObjectName('brand');bar.addPermanentWidget(mark)
        for dot,state in ((self.sb_voice_icon,'off'),(self.sb_endpoint_icon,'on')):
            dot.setProperty('state',state);dot.setPixmap(make_icon('dot_'+state,size=14).pixmap(QSize(14,14)))
    def _set_status(self,dot,label,text,state):
        if label.text()!=text: label.setText(text)
        if dot.property('state')!=state:
            dot.setProperty('state',state)
            dot.setPixmap(make_icon('dot_'+state,size=14).pixmap(QSize(14,14)))
    def poll(self):
        p=foreground()
        if p and p.lower() not in ('python.exe','pythonw.exe'): self.process=p
        name,_=resolve(self.config,self.process,'input','single')
        vibe_keys=bool(self.vibe and self.vibe.tap and self.vibe.tap.is_alive())
        keys_ready=bool(self.receiver.running or (vibe_keys and self.vibe.tap.ready))
        text=f'● {"服务就绪" if keys_ready else ("启动中" if vibe_keys else "待连接")}  ·  当前档案：{name}'
        if self.status.text()!=text: self.status.setText(text)
        self.status.setToolTip(self.native_text)
        state=self.receiver.runtime.read()
        observed=bool(vibe_keys and getattr(self.vibe.tap,'reports',0))
        receiver_alive=bool(self.receiver.thread and self.receiver.thread.is_alive())
        if observed:
            key_detail='已收到遥控器按键'
        elif keys_ready:
            key_detail='接收器已启动，请按键验证'
        elif vibe_keys or receiver_alive or state['state'] in ('retrying','connecting'):
            key_detail='正在连接或重试'
        elif state.get('reason') and state.get('reason') not in ('stopped', 'requested_stop'):
            key_detail='普通接收未就绪；系统原有按键仍可使用'
        else:
            key_detail='未启动，点击「启动服务」'
        key_text='按键：'+key_detail
        self.device_status.setText(key_text)
        voice_running=bool(self.vibe and self.vibe.voice and self.vibe.voice.is_alive())
        voice=bool(voice_running and self.vibe.voice.connected)
        if voice and not getattr(self, '_microphone_connected', False):
            try:
                import winsound
                sound = Path(__file__).with_name('assets') / 'microphone-connected.wav'
                winsound.PlaySound(str(sound), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except (OSError, RuntimeError):
                logging.getLogger('daly.vibe').warning('麦克风连接提示音播放失败')
        self._microphone_connected=voice
        starting=getattr(self,'_voice_starting',False)
        missing=bool(voice_running and self.vibe.voice.misses)
        voice_text='麦克风：'+('已连接，可到语音页录音测试' if voice else ('暂不可用，未读到语音服务' if missing else ('正在连接，可按一下遥控器唤醒' if voice_running or starting else '未连接')))
        self.voice_status.setText(voice_text)
        self.voice_status.setStyleSheet('color:#a1ffda;font-weight:700;' if voice else 'color:#ffdfa1;')
        hint=('按键可独立使用。语音正在自动重试；持续失败可停止后重新启动服务。' if missing else '')
        self.retry_status.setText(hint)
        self.retry_status.setVisible(bool(hint))
        active=voice_running or starting or vibe_keys or receiver_alive
        label=' 停止服务' if active else ' 启动服务'
        if self.service_button.text()!=label:
            self.service_button.setText(label)
            self.service_button.setIcon(make_icon('stop' if active else 'play','#ffffff',16))
            self.service_button.setObjectName('serviceStop' if active else 'primary')
            self.service_button.style().unpolish(self.service_button);self.service_button.style().polish(self.service_button)
        # 底部状态栏：按键 / 语音 / 端点 / 档案，一眼能看到链路状态。
        key_state='on' if keys_ready else ('wait' if vibe_keys or state['state'] in ('retrying','connecting') else ('fail' if state['state']=='failed' else 'off'))
        voice_state='on' if voice else ('wait' if voice_running or starting else 'off')
        self._set_status(self.sb_voice_icon,self.sb_voice_text,'麦克风已连接' if voice else ('麦克风连接中' if voice_state=='wait' else '麦克风未连接'),voice_state)
        self.sb_voice_text.setToolTip(voice_text)
        choice=self.config.get('extensions',{}).get('audio_output')
        endpoint_name=choice.get('name','自动选择') if isinstance(choice,dict) else '自动选择 VB-CABLE'
        endpoint=self.sb_endpoint_text.fontMetrics().elidedText(endpoint_name,Qt.ElideRight,260)
        self._set_status(self.sb_endpoint_icon,self.sb_endpoint_text,'写入端：'+endpoint,'on')
        self.sb_endpoint_text.setToolTip('当前语音写入端点：'+endpoint_name)
        self._poll_tick=getattr(self,'_poll_tick',0)+1
    def native_status(self,text):
        self.native_text=text; self.log.append(text)

    def _remote_key_press(self,key):
        self.bridge.key_pressed.emit(key)
        if key=='voice': self.bridge.voice_pressed.emit()
    def _remote_key_release(self,key):
        if key=='voice_cancel': self.bridge.voice_cancelled.emit()
        elif key=='voice': self.bridge.voice_released.emit()
    def inject_mode(self):
        return normalize_inject_mode(self.config.get('extensions',{}).get('inject_mode'))
    def _inject_hold(self,value):
        tokens=hotkey_tokens(value)
        if not tokens: return None
        if self.inject_mode()=='winuhid' and winuhid_ready(tokens):
            try:
                winuhid_send('key_down',tokens)
                return ('winuhid',tokens)
            except Exception as e:
                self.log.append('WinUHid 按住失败，已回退 SendInput：'+str(e))
        try:
            keys=HotKey.parse(value); controller=Controller()
            for key in keys: controller.press(key)
            return ('sendinput',keys)
        except Exception as e:
            self.log.append('按住输入法语音键失败：'+str(e));return None
    def _release_hold(self,handle):
        if not handle: return
        kind,keys=handle
        try:
            if kind=='winuhid': winuhid_send('key_up',keys)
            else:
                controller=Controller()
                for key in reversed(keys): controller.release(key)
        except Exception as e:
            self.log.append('释放输入法语音键失败：'+str(e))
    def _gesture_configured(self, key, gesture):
        _, aid = resolve(self.config, self.process, key, gesture)
        return self.config['actions'].get(aid, {}).get('type', 'none') != 'none'

    def in_key_test(self):
        if not self.isVisible() or self.isMinimized() or self.tabs.currentIndex()!=1:
            return False
        if sys.platform == 'win32':
            user = ctypes.windll.user32
            user.GetForegroundWindow.restype = ctypes.c_void_p
            hwnd = user.GetForegroundWindow()
            if not hwnd:
                return True
            target = QWidget.find(hwnd)
            return target is self or (target is not None and self.isAncestorOf(target))
        return self.isActiveWindow()

    def voice_key_down(self):
        """遥控器麦克风键默认走输入法语音：按下时按住输入法语音键。"""
        if self.isVisible() and self.isActiveWindow() and self.tabs.currentIndex()==2:
            if self.voice_test.recording:return
            self.voice_test.begin();self.voice_test_status.setText('正在录音，请说话…');self.voice_play.setEnabled(False);return
        if self._voice_release_timer.isActive(): self._voice_release_timer.stop();self._finish_voice_release()
        if self._voice_pressed or self._voice_hold or self.in_key_test(): return
        self._voice_pressed=True;self._voice_long=False;self._voice_timer.start()
    def _voice_long_press(self):
        if not self._voice_pressed:return
        self._voice_long=True
        _,aid=resolve(self.config,self.process,'voice','long')
        if self.config['actions'].get(aid,{}).get('type')!='remote_voice':
            self.execute(aid);return
        if self.config.get('extensions',{}).get('low_bandwidth'):
            self._voice_buffer_timer.start(25000)
            return
        self._start_ime_voice()
    def _send_buffered_voice(self):
        sink=getattr(getattr(self.vibe,'voice',None),'sink',None)
        if self._voice_pressed and sink and sink.alive and sink.buf:
            self._start_ime_voice()
    def _start_ime_voice(self):
        value=self.config.get('extensions',{}).get('ime_voice_hotkey') or DEFAULT_IME_VOICE_HOTKEY
        self._voice_hold=self._inject_hold(value)
        if self._voice_hold:
            sink=getattr(getattr(self.vibe,'voice',None),'sink',None)
            if sink: sink.begin_output()
            self.log.append('遥控器麦克风：已按住输入法语音键 '+value)
    def voice_key_up(self, cancel=False):
        if self._voice_buffer_timer.isActive():
            self._voice_buffer_timer.stop()
            if not cancel:self._send_buffered_voice()
        if self.voice_test.recording:
            size=self.voice_test.end();self.voice_test_status.setText('录到 %.1f 秒 · 实际采样率 %g kHz' % (size/192000, self.vibe.voice._sample_rate/1000) if size and self.vibe and self.vibe.voice else '没有收到声音，请检查语音连接和声卡');self.voice_play.setEnabled(bool(size))
        self._voice_timer.stop()
        if self._voice_pressed and not self._voice_long and not cancel:
            _,aid=resolve(self.config,self.process,'voice','single');self.execute(aid)
        self._voice_pressed=False;self._voice_long=False
        if not self._voice_hold: return
        if cancel:
            self._voice_release_timer.stop();self._finish_voice_release()
        else:
            sink=getattr(getattr(self.vibe,'voice',None),'sink',None)
            self._voice_release_timer.start(300 + (sink.remaining_ms() if sink else 0))
    def _finish_voice_release(self):
        if not self._voice_hold: return
        self._release_hold(self._voice_hold); self._voice_hold=None
        self.log.append('遥控器麦克风：已松开输入法语音键')
    def page_changed(self,index):
        for n,b in enumerate(self.nav_buttons):
            b.setChecked(n==index)
            b.setIcon(make_icon(NAV_ICONS[n],'#0065db' if n==index else '#536681',22))
        # 切到语音页时重新读一次真实端点，不需要用户手动点刷新。
        if index==2: QTimer.singleShot(0,lambda:getattr(self,'_load_endpoints',lambda:None)())
        if index!=2 and self.voice_test.recording:self.voice_key_up(cancel=True)
        if index==1: self.voice_key_up(cancel=True)
        # Cancel pending click timers whenever test mode changes.
        self.receiver.gestures.reset()
        if self.vibe:self.vibe.gesture.reset()
    def flash_remote(self,key):
        if not self.in_key_test() or key not in KEYS:return
        self.remote.current=key;self.remote.update()
        # 只高亮这只键当前映射的动作按钮，不闪右侧的单击/双击/长按三列。
        button=self.row_buttons.get((key,'single'))
        if button:button.setStyleSheet('background:#096ade;border:1px solid #096ade;color:#ffffff;font-weight:700;')
        self._flash_generation=getattr(self,'_flash_generation',0)+1; generation=self._flash_generation
        def restore():
            if generation!=self._flash_generation:return
            for (k,g),item in self.row_buttons.items():item.setStyleSheet('')
            self.remote.current=self.key;self.remote.update()
        QTimer.singleShot(650,restore)
    def change_inject_mode(self,index=None):
        mode=self.inject_combo.currentData() or DEFAULT_INJECT_MODE
        self.config.setdefault('extensions',{})['inject_mode']=mode
        try: save(self.path,self.config)
        except Exception as e: self.bridge.config_status.emit('注入方法保存失败：'+str(e))
        self._refresh_inject_hint()
        self.bridge.config_status.emit('注入方法已切换：'+('SendInput（默认）' if mode=='sendinput' else 'WinUHid（虚拟键盘，可选）'))
    def record_ime_hotkey(self):
        dialog=HotkeyDialog(self,self.config.get('extensions',{}).get('ime_voice_hotkey') or DEFAULT_IME_VOICE_HOTKEY)
        if dialog.exec()!=QDialog.Accepted or not dialog.value: return
        try: HotKey.parse(dialog.value)
        except Exception as e:
            QMessageBox.warning(self,'快捷键无效','无法识别这个组合键：'+str(e));return
        self.config.setdefault('extensions',{})['ime_voice_hotkey']=dialog.value
        try: save(self.path,self.config)
        except Exception as e:
            QMessageBox.warning(self,'保存失败',str(e));return
        self.ime_hotkey_label.setText(dialog.value)
        self.log.append('输入法语音键已录入：'+dialog.value)
        self.bridge.config_status.emit('输入法语音键已保存：'+dialog.value)
    def _refresh_inject_hint(self):
        if normalize_inject_mode(self.config.get('extensions',{}).get('inject_mode'))=='sendinput':
            self.inject_note.setText('SendInput 开箱即用；只有部分忽略合成按键的输入法才需要 WinUHid 可选驱动。')
            self.hid_hint.setText('当前用 SendInput，不装也能正常按键。')
        else:
            self.inject_note.setText('WinUHid 需要驱动和管理员授权的注入宿主；装好后按键不会被标成合成输入。')
            self.hid_hint.setText('当前注入方法为 WinUHid；驱动未就绪时会自动回退 SendInput。')
    def connection_status(self,text):
        if text.startswith('WINUHID|'):
            installed,detail=text.split('|',1)[1].split('::',1); self._set_driver(self.winuhid_status,self.hid_button,installed=='1',detail,self.toggle_winuhid);return
        if text.startswith('AUDIO|'):
            _,index,result=text.split('|',2)
            self.audio_drivers[int(index)]={'True':True,'False':False}.get(result)
            self.show_audio_driver()
            return
        if text.startswith('DRIVER|'):
            self.vb_status.setText(text.split('|',1)[1])
            return
        if text.startswith('DONE|'):
            self.driver_choice.setEnabled(True)
            self.show_audio_driver()
            QMessageBox.information(self,'语音驱动',text.split('|',1)[1])
            self.refresh_drivers()
            return
        self.log.append(text)
    def show_audio_driver(self):
        if not self.driver_choice.isEnabled():return
        index=self.driver_choice.currentIndex()
        installed=self.audio_drivers.get(index)
        self.vb_installed=installed
        self.vb_button.setEnabled(installed is not None and not (index and installed))
        self.vb_status.setText(('检查中…' if index not in self.audio_drivers else '检测失败') if installed is None else ('已安装' if installed else '未检测到完整声卡'))
        self.vb_button.setText(('已安装' if index else '卸载') if installed else '一键安装')
        self.vb_button.setObjectName('uninstall' if installed else 'primary')
        for widget in (self.vb_status,self.vb_button):
            widget.setProperty('installed','true' if installed else 'false')
            widget.style().unpolish(widget);widget.style().polish(widget)
    def _set_driver(self,label,button,installed,detail,callback):
        if button is self.hid_button: self.hid_installed=installed
        else: self.vb_installed=installed
        label.setText(('● 已安装' if installed else '○ 未安装')+('  ·  '+detail if detail else ''))
        label.setProperty('installed','true' if installed else 'false')
        label.style().unpolish(label);label.style().polish(label)
        button.setText('卸载' if installed else '一键安装')
        button.setObjectName('uninstall' if installed else 'primary')
        button.style().unpolish(button);button.style().polish(button)
        try: button.clicked.disconnect()
        except RuntimeError: pass
        button.clicked.connect(callback)
    def refresh_drivers(self):
        def run():
            try:
                import setup_services as ss
                for index,probe in enumerate((ss.vb_cable_state,ss.vac_state)):
                    self.bridge.config_status.emit(f'AUDIO|{index}|{probe()}')
                state=ss.winuhid_state()
                installed=state['installed']
                if installed is None: detail='状态读取失败'
                elif installed: detail='虚拟键盘驱动就绪'
                else: detail='内置驱动包就绪' if state['installer'] else '内置驱动包缺失'
                self.bridge.config_status.emit('WINUHID|'+('1' if installed else '0')+'::'+detail)
            except Exception as e:
                self.bridge.config_status.emit('驱动检查失败：'+str(e))
        threading.Thread(target=run,daemon=True).start()
    def toggle_winuhid(self):
        if self.hid_installed: self.uninstall_winuhid()
        else: self.install_winuhid()
    def toggle_vb_cable(self):
        if self.vb_installed: self.uninstall_vb_cable()
        else: self.install_vb_cable()
    def install_winuhid(self):
        def run():
            try:
                import setup_services as ss
                message=ss.winuhid_install(progress=self.bridge.config_status.emit)
            except Exception as e: message='WinUHid 安装未完成：'+str(e)
            self.bridge.config_status.emit(message);self.refresh_drivers()
        threading.Thread(target=run,daemon=True).start()
    def uninstall_winuhid(self):
        if QMessageBox.question(self,'卸载 WinUHid','将移除 WinUHid 虚拟键盘驱动，需要管理员授权。继续吗？')!=QMessageBox.Yes:return
        def run():
            try:
                import setup_services as ss
                message=ss.winuhid_uninstall(self.bridge.config_status.emit)
            except Exception as e: message='WinUHid 卸载未完成：'+str(e)
            self.bridge.config_status.emit(message);self.refresh_drivers()
        threading.Thread(target=run,daemon=True).start()
    def install_vb_cable(self):
        vac=bool(self.driver_choice.currentIndex())
        name='VAC Lite' if vac else 'VB-CABLE'
        note='VAC Lite 仅限家庭非营利用途。' if vac else ''
        if QMessageBox.question(self,'安装 '+name,note+'将下载并校验官方安装包，请按向导完成安装并重启。继续吗？')==QMessageBox.Yes:
            self.run_audio_installer(vac,False)
    def uninstall_vb_cable(self):
        if QMessageBox.question(self,'卸载 VB-CABLE','请在官方程序中点击 Remove Driver，完成后重启电脑。继续吗？')==QMessageBox.Yes:
            self.run_audio_installer(False,True)
    def run_audio_installer(self,vac,remove):
        self.driver_choice.setEnabled(False)
        self.vb_button.setEnabled(False)
        def run():
            try:
                import setup_services as ss
                progress=lambda msg:self.bridge.config_status.emit('DRIVER|'+msg)
                message=ss.vb_cable_uninstall(progress) if remove else ss.download_installer(progress,vac=vac)
            except Exception as e:
                message='驱动操作未完成：'+str(e)
            self.bridge.config_status.emit('DONE|'+message)
        threading.Thread(target=run,daemon=True).start()
    def export_config(self):
        path,_=QFileDialog.getSaveFileName(self,'导出配置','daly-deck-config.json','JSON 文件 (*.json)')
        if not path:return
        try:
            save(self.path,self.config)
            Path(path).write_text(json.dumps(self.config,ensure_ascii=False,indent=2),encoding='utf-8')
            self.log.append('配置已导出：'+path);self.bridge.config_status.emit('配置已导出：'+path)
        except Exception as e: QMessageBox.warning(self,'导出失败',str(e))
    def activity_log(self, text):
        if hasattr(self, 'log_view'):
            from datetime import datetime
            self.log_view.append(datetime.now().strftime('%H:%M:%S') + '  ' + text)

    def update_battery_display(self, text):
        self.battery_gauge.set_status(text)
        self.battery_label.setText(text.split('·', 1)[-1].strip())
        self.battery_label.setToolTip(text)

    def refresh_pairing(self):
        self.pair_status.setText('蓝牙状态：正在检查…')
        def run():
            try:
                from setup_services import paired_devices
                devices=asyncio.run(paired_devices())
                connected=[x[0] for x in devices if x[2]]
                message='蓝牙已连接：'+('、'.join(connected) if connected else '没有检测到已连接的蓝牙设备')
                try:
                    from setup_services import connected_remote_battery
                    battery=asyncio.run(connected_remote_battery(devices))
                except Exception:
                    logging.getLogger('daly.vibe').exception('读取系统电量失败')
                    self.bridge.battery_status.emit('遥控器电量  ·  读取失败，稍后重试')
                else:
                    self.bridge.battery_status.emit('遥控器电量  ·  '+(str(battery)+'%' if battery is not None else '暂未读到电量'))
            except Exception as e:
                message='蓝牙状态：读取失败（'+str(e)+'）'
                self.bridge.battery_status.emit('遥控器电量  ·  读取失败')
            self.bridge.pairing_status.emit(message)
        threading.Thread(target=run,daemon=True).start()
    def toggle_service(self):
        active=bool(getattr(self,"_voice_starting",False) or (self.vibe and self.vibe.voice and self.vibe.voice.is_alive())
                    or (self.vibe and self.vibe.tap and self.vibe.tap.is_alive())
                    or (self.receiver.thread and self.receiver.thread.is_alive()))
        if active:self.disconnect_remote()
        else:self.connect_remote()
    def connect_remote(self):
        if self.vibe and self.vibe.tap and self.vibe.tap.is_alive():
            self.ensure_voice();return
        if self.receiver.thread and self.receiver.thread.is_alive():
            self.ensure_voice();return
        try:
            if self.listener:self.listener.stop()
            self.listener=GlobalHotKeys({'<f8>':lambda:self.bridge.event.emit('__stop__',''),'<f9>':lambda:self.bridge.event.emit('__cancel__','')});self.listener.start()
            self.receiver.start()
            self.native_text='正在启动普通按键接收'
            self.ensure_voice()
        except Exception as e:
            logging.getLogger('daly.vibe').exception('接收器启动失败')
            self.native_text='按键接收启动失败：'+str(e);self.log.append(self.native_text)
    def ensure_voice(self):
        """启动服务后自动检查语音是否已启动，没有就拉起。语音失败不影响按键。"""
        if getattr(self,'_voice_starting',False):return
        from vibe_backend import Vibe
        if not self.vibe:self.vibe=Vibe(self.bridge.event.emit,self.bridge.native_status.emit,self._remote_key_press,self._remote_key_release,configured=self._gesture_configured)
        self._voice_starting=True
        target=self.vibe
        def run():
            try:
                from vibe_backend import Vibe
                if self.vibe and self.vibe.voice and self.vibe.voice.is_alive():
                    self.bridge.native_status.emit('VibeMote 语音已在运行');return
                from setup_services import paired_devices
                devices=asyncio.run(paired_devices())
                matches=[x for x in devices if any(n in x[0].casefold() for n in ('chromecast','google tv','g9n9n'))]
                matches.sort(key=lambda x:not x[2])
                if not matches:
                    self.bridge.native_status.emit('VibeMote 语音未启动：未找到已配对的 Chromecast Remote');return
                if self.vibe is not target or target is None:return
                address=matches[0][1]
                if not self.vibe:self.vibe=Vibe(self.bridge.event.emit,self.bridge.native_status.emit,self._remote_key_press,self._remote_key_release,configured=self._gesture_configured)
                self.vibe.test_audio_callback=self.voice_test.feed
                ext=self.config.get('extensions',{})
                self.vibe.start_voice(address,ext.get('audio_output'),ext.get('low_bandwidth',False),ext.get('voice_transport','bleak'))
                self.bridge.native_status.emit('VibeMote 语音启动中（遥控器 '+address+'）')
            except Exception as e:
                self.bridge.native_status.emit('VibeMote 语音启动失败：'+str(e)+'（按键接收不受影响）')
            finally:
                self.bridge.voice_done.emit()
        threading.Thread(target=run,daemon=True).start()
    def restart_voice(self):
        """切换音频端点后只重启语音线程，按键接收器不受影响。"""
        def run():
            try:
                vibe=self.vibe
                if vibe and vibe.voice:
                    old=vibe.voice
                    try: old.stop()
                    except Exception: pass
                    try: old.join(timeout=3)
                    except Exception: pass
                    vibe.voice=None
                self.bridge.native_status.emit('音频端点已更新，正在重启 VibeMote 语音…')
            except Exception as e:
                self.bridge.native_status.emit('重启语音准备失败：'+str(e))
            self.ensure_voice()
        threading.Thread(target=run,daemon=True).start()
    def disconnect_remote(self):
        self._switch_generation=getattr(self,"_switch_generation",0)+1
        self._vibe_switch.setEnabled(True)
        self.key_switch.setEnabled(True)
        self.voice_key_up(cancel=True)
        self.receiver.stop()
        self._voice_starting=False
        if self.vibe:self.vibe.stop();self.vibe=None
        self.native_text='正在停止按键服务'
    def setup_voice(self):
        d=QWidget(); self.voice_page=d
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(d);d.setAutoFillBackground(False);scroll.viewport().setAutoFillBackground(False);self.tabs.addTab(scroll,'语音')
        box=QVBoxLayout(d);box.setContentsMargins(32,28,32,28);box.setSpacing(16)
        brand=QLabel('Yaokong-Wanxiang');brand.setObjectName('brand');box.addWidget(brand)
        heading=QLabel('语音   音频通路与语音键');heading.setObjectName('heading');box.addWidget(heading)
        columns=QHBoxLayout();columns.setSpacing(16);box.addLayout(columns)
        audio_card=QFrame();audio_card.setObjectName('surface');audio=QVBoxLayout(audio_card);audio.setContentsMargins(18,18,18,18);audio.setSpacing(10);columns.addWidget(audio_card,1)
        audio_heading=QLabel('第一步 · 设置语音通道');audio_heading.setObjectName('cardTitle');audio.addWidget(audio_heading)
        remote_card=QFrame();remote_card.setObjectName('surface');remote_box=QVBoxLayout(remote_card);remote_box.setContentsMargins(18,18,18,18);remote_box.setSpacing(10);columns.addWidget(remote_card,1)
        remote_heading=QLabel('遥控器语音');remote_heading.setObjectName('cardTitle');remote_box.addWidget(remote_heading)
        transport_row=QHBoxLayout()
        transport_row.addWidget(QLabel('蓝牙语音接收'))
        transport=QComboBox()
        transport.addItem('Bleak（实验）','bleak')
        transport.addItem('WinRT（原模式）','winrt')
        transport.setCurrentIndex(1 if self.config.get('extensions',{}).get('voice_transport')=='winrt' else 0)
        transport_row.addWidget(transport,1)
        audio.addLayout(transport_row)
        def change_transport(index):
            ext=self.config.setdefault('extensions',{})
            previous=ext.get('voice_transport','bleak')
            ext['voice_transport']=transport.itemData(index)
            try:
                save(self.path,self.config)
            except Exception as error:
                ext['voice_transport']=previous
                transport.blockSignals(True);transport.setCurrentIndex(transport.findData(previous));transport.blockSignals(False)
                audio_feedback.setText('保存失败：'+str(error));return
            if self.vibe and self.vibe.voice and self.vibe.voice.is_alive():
                self.restart_voice()
        transport.currentIndexChanged.connect(change_transport)
        endpoint_row=QHBoxLayout();audio.addLayout(endpoint_row)
        endpoint_title=QLabel('语音写入端');endpoint_title.setObjectName('cardTitle')
        endpoint_row.addWidget(endpoint_title,1)
        refresh_audio=QPushButton('刷新设备');endpoint_row.addWidget(refresh_audio)
        endpoint=QComboBox()
        endpoint.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        endpoint.addItem('自动选择 VB-CABLE',None)
        audio.addWidget(endpoint)
        output_name=QLabel('正在检测写入端…')
        output_name.setWordWrap(True)
        output_name.setTextFormat(Qt.PlainText)
        output_name.setStyleSheet('color:#155799;font-size:14px;font-weight:600;')
        audio.addWidget(output_name)
        narrow=QCheckBox('低带宽模式（尝试 8 kHz，松手后连续输入）')
        narrow.setToolTip('长按说话，松手后请保持输入框焦点，等语音输入结束。超过约 27 秒会自动开始传送。')
        narrow.setStyleSheet('color:#203853;font-size:13px;')
        narrow.setChecked(bool(self.config.get('extensions',{}).get('low_bandwidth')))
        audio.addWidget(narrow)
        def change_bandwidth(enabled):
            ext=self.config.setdefault('extensions',{})
            ext['low_bandwidth']=enabled
            try:
                save(self.path,self.config)
            except Exception as error:
                ext['low_bandwidth']=not enabled
                narrow.blockSignals(True);narrow.setChecked(not enabled);narrow.blockSignals(False)
                audio_feedback.setText('保存失败：'+str(error));return
            if self.vibe and self.vibe.voice and self.vibe.voice.is_alive():
                self.restart_voice()
        narrow.toggled.connect(change_bandwidth)
        audio_note=QLabel()
        audio_note.setOpenExternalLinks(True)
        audio_note.setText('VB-CABLE：保持自动选择，输入法麦克风选 CABLE Output。<br><br>VAC：安装 <a href="https://vac.muzychenko.net/en/">Virtual Audio Cable</a> 后重启应用，在上方和输入法中选择同一条线路（如 Line 1）。')
        audio_note.setWordWrap(True);audio_note.setStyleSheet('font-size:14px; color:#34445d; ');audio.addWidget(audio_note)
        audio_feedback=QLabel('');audio_feedback.setWordWrap(True);audio_feedback.setObjectName('muted');audio.addWidget(audio_feedback)
        ep_summary=QLabel('正在读取系统音频端点…');ep_summary.setWordWrap(True);ep_summary.setStyleSheet('font-size:13px; color:#526781;');audio.addWidget(ep_summary)
        state=QLabel('语音服务随遥控器服务启动');state.setWordWrap(True);remote_box.addWidget(state)
        ime_title=QLabel('第二步 · 设置输入法快捷键');ime_title.setObjectName('section');remote_box.addWidget(ime_title)
        ime_row=QHBoxLayout();remote_box.addLayout(ime_row)
        self.ime_hotkey_label=QLabel(self.config.get('extensions',{}).get('ime_voice_hotkey') or DEFAULT_IME_VOICE_HOTKEY)
        self.ime_hotkey_label.setStyleSheet('font-weight:700;color:#096ade;');ime_row.addWidget(self.ime_hotkey_label,1)
        ime_button=QPushButton(' 录入快捷键');ime_button.setIcon(make_icon('mic','#4A8C96',15));ime_button.setIconSize(QSize(15,15))
        ime_button.clicked.connect(self.record_ime_hotkey);ime_row.addWidget(ime_button)
        ime_note=QLabel('先在输入法设置中找到“按住说话”快捷键，点击上方按钮录入同一组合键。长按遥控器语音键约 2 秒，等输入法出现语音输入提示后再说话；说完再松开。具体选项名称以输入法为准。');ime_note.setWordWrap(True);ime_note.setObjectName('muted');remote_box.addWidget(ime_note)
        def _vibe():
            from vibe_backend import Vibe
            if not self.vibe:self.vibe=Vibe(self.bridge.event.emit,self.bridge.native_status.emit,self._remote_key_press,self._remote_key_release,configured=self._gesture_configured)
            return self.vibe
        def check_cable():
            """直接把系统真实端点灌进下拉框，并标清 VB-CABLE 两端用途。"""
            try:
                rows,write_idx,read_idx=_vibe().system_endpoints()
                installed=write_idx is not None and read_idx is not None
                saved=self.config.get('extensions',{}).get('audio_output')
                endpoint.blockSignals(True);endpoint.clear();endpoint.addItem('自动选择 VB-CABLE',None)
                found=0
                for r in rows:
                    name=r['name']
                    vac='virtual audio cable' in name.casefold()
                    if not r['writable'] or not (vac or 'cable input' in name.casefold()):
                        continue
                    label=('VAC · '+name.split(' (')[0] if vac else 'VB-CABLE · CABLE Input')
                    endpoint.addItem(label+' · '+r['hostapi'],r)
                    endpoint.setItemData(endpoint.count()-1,name,Qt.ToolTipRole)
                    if saved and all(saved[k]==r[k] for k in ('name','hostapi')):
                        found=endpoint.count()-1
                if saved and not found:
                    endpoint.addItem('暂不可用 · '+saved['name'],saved)
                    found=endpoint.count()-1
                endpoint.setCurrentIndex(found)
                chosen=endpoint.currentData()
                resolved=chosen or next((r for r in rows if r['index']==write_idx),None)
                if resolved and resolved.get('writable'):
                    output_name.setText('写入端：'+resolved['name']+' · '+resolved['hostapi'])
                else:
                    output_name.setText('写入端暂不可用，请在上方选择线路')
                if chosen and not chosen.get('writable'):
                    summary='已选线路暂不可用，请检查驱动或选择其他线路。'
                elif chosen and 'virtual audio cable' in chosen['name'].casefold():
                    paired=any(r['readable'] and r['name']==chosen['name'] for r in rows)
                    summary=('输入法麦克风请选择 ' if paired else '请确认输入法能选择同名录音设备 ')+chosen['name']
                else:
                    summary='输入法麦克风请选择 CABLE Output' if installed else '未检测到完整的 VB-CABLE，可在「连接」页安装或选择已安装的 VAC。'
                ep_summary.setText(summary)
            except Exception as e:
                output_name.setText('未能读取写入端，请刷新设备')
                ep_summary.setText('端点读取失败：'+str(e))
            finally:
                endpoint.blockSignals(False)
        refresh_audio.clicked.connect(check_cable)
        self._load_endpoints=check_cable
        def save_endpoint(index):
            data=endpoint.itemData(index)
            ext=self.config.setdefault('extensions',{})
            previous=ext.get('audio_output')
            if data is None:
                ext['audio_output']=None
                note='已恢复自动选择 VB-CABLE；正在重启语音…'
            elif not isinstance(data,dict) or not data.get('writable'):
                audio_feedback.setText('这是输入法读取端，请在输入法麦克风里选它；软件写入端不变。');endpoint.blockSignals(True);check_cable();return
            else:
                ext['audio_output']={'name':data['name'],'hostapi':data['hostapi']}
                note='已选择 %s · %s；正在重启语音…' % (data['name'],data['hostapi'])
            try: save(self.path,self.config)
            except Exception as e:
                ext['audio_output']=previous
                check_cable()
                audio_feedback.setText('保存失败：'+str(e));return
            check_cable()
            audio_feedback.setText(note);self.restart_voice()
        endpoint.currentIndexChanged.connect(save_endpoint)
        QTimer.singleShot(0,check_cable)
        test_title=QLabel('录音测试');test_title.setObjectName('section');remote_box.addWidget(test_title)
        self.voice_test_status=QLabel('按住遥控器语音键说话，松开结束');self.voice_test_status.setWordWrap(True);remote_box.addWidget(self.voice_test_status)
        self.wave=QLabel('▁ ▁ ▁ ▁ ▁ ▁ ▁ ▁ ▁ ▁ ▁ ▁');self.wave.setStyleSheet('font-size:24px;color:#096ade;');self.wave.setAlignment(Qt.AlignCenter);remote_box.addWidget(self.wave)
        self.wave.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.voice_play=QPushButton('▶  回放录音');self.voice_play.setEnabled(False);remote_box.addWidget(self.voice_play)
        def play_test():
            try:self.voice_test.play(self.bridge.playback_error.emit);self.voice_test_status.setText('正在通过系统默认扬声器回放')
            except Exception as e:self.voice_test_status.setText('回放失败：'+str(e))
        self.voice_play.clicked.connect(play_test);self.bridge.playback_error.connect(lambda msg:self.voice_test_status.setText('回放失败：'+msg))
        wave_timer=QTimer(self);wave_timer.setInterval(90)
        def update_wave():
            level=self.voice_test.level if self.voice_test.recording else 0
            chars='▁▂▃▄▅▆▇█';n=min(7,int(level*8));self.wave.setText(' '.join(chars[max(0,n-abs(5-i)//2)] for i in range(12)))
        wave_timer.timeout.connect(update_wave);wave_timer.start();self._wave_timer=wave_timer
        keybutton=QPushButton('开启 VibeMote 按键接收');remote_box.addWidget(keybutton)
        self._vibe_switch=keybutton
        self.key_switch.clicked.connect(keybutton.click)
        def update_key_button():
            if not keybutton.isEnabled():return
            active=bool(self.vibe and self.vibe.tap and self.vibe.tap.is_alive())
            keybutton.setText('关闭 VibeMote 按键接收' if active else '开启 VibeMote 按键接收')
            self.key_switch.setText(keybutton.text())
            self.key_switch.setEnabled(True)
        def toggle_vibe_keys():
            if not keybutton.isEnabled():return
            active=bool(self.vibe and self.vibe.tap and self.vibe.tap.is_alive())
            generation=getattr(self,'_switch_generation',0)
            keybutton.setEnabled(False)
            self.key_switch.setEnabled(False)
            self.key_switch.setText('切换中…')
            self.log.setPlainText('正在切换按键接收方式…')
            if active:
                tap=self.vibe.tap
                self.vibe.gesture.reset();tap.stop()
                state.setText('正在关闭 VibeMote 按键接收…')
                def finish_stop():
                    if generation!=getattr(self,"_switch_generation",0):return
                    if tap.is_alive():QTimer.singleShot(100,finish_stop);return
                    if self.vibe and self.vibe.tap is tap:self.vibe.tap=None
                    self.receiver.start();state.setText('已切换到普通按键接收')
                    keybutton.setEnabled(True);update_key_button()
                finish_stop()
            else:
                self.receiver.stop()
                state.setText('正在停止普通按键接收…')
                def finish_start():
                    if generation!=getattr(self,"_switch_generation",0):return
                    if self.receiver.thread and self.receiver.thread.is_alive():QTimer.singleShot(100,finish_start);return
                    if self.receiver.client is not None:
                        self.log.setPlainText('普通接收尚未退出，请完全退出应用后重试')
                        keybutton.setEnabled(True);update_key_button();return
                    try:
                        from vibe_backend import Vibe
                        if not self.vibe:self.vibe=Vibe(self.bridge.event.emit,self.bridge.native_status.emit,self._remote_key_press,self._remote_key_release,configured=self._gesture_configured)
                        self.vibe.start_keys()
                        self.log.setPlainText('正在启动 VibeMote，请等待授权完成后按方向键测试')
                        state.setText('VibeMote 按键接收启动中')
                    except Exception as e:
                        state.setText('启动失败：'+str(e));self.log.setPlainText(state.text());self.receiver.start()
                    keybutton.setEnabled(True);update_key_button()
                finish_start()
        keybutton.clicked.connect(toggle_vibe_keys)
        button_timer=QTimer(self);button_timer.setInterval(1000);button_timer.timeout.connect(update_key_button);button_timer.start();self._vibe_button_timer=button_timer
        note=QLabel('录音仅保存在内存中，关闭程序后清除。回放使用 Windows 默认扬声器。');note.setWordWrap(True);remote_box.addWidget(note);remote_box.addStretch();audio.addStretch()
        box.addStretch()
    def select(self,k): self.key=k; self.refresh()
    def action_for(self,key,gesture):
        return binding_target(self.config,self.profile.currentText(),key,gesture)
    def refresh(self,*args):
        if self.profile.currentText() not in self.config['profiles']: return
        self.remote.current=self.key;self.remote.update()
        profile=self.profile.currentText()
        for (key,g),button in self.row_buttons.items():
            aid,inherited=binding_target(self.config,profile,key,g)
            label=display_label(self.config,aid)
            button.setText(('↳ ' if inherited and aid!='none' else '')+label)
            button.setToolTip(('继承全局 · ' if inherited else '')+label)
    def open_editor(self,key,gesture):
        """编辑一个键位：可添加多个动作，按遥控器时按顺序立即执行。"""
        self.key=key;self.gesture=gesture;self.refresh()
        d=QDialog(self);self.editor=d;d.setWindowTitle('编辑按键');d.resize(620,580)
        box=QVBoxLayout(d);box.setContentsMargins(24,22,24,20);box.setSpacing(10)
        title=QLabel('编辑：'+LABELS[KEYS.index(key)]);title.setObjectName('heading');box.addWidget(title)
        profile=self.profile.currentText()
        top=QHBoxLayout();box.addLayout(top)
        top.addWidget(QLabel('按键方式'))
        gesture_options=('single','long') if key=='voice' else GESTURES
        gestures=QComboBox();gestures.addItems([GESTURE_LABELS[g] for g in gesture_options]);gestures.setCurrentIndex(gesture_options.index(gesture));top.addWidget(gestures,1)

        # 旧配置也补齐系统控制动作，保证「添加 系统控制」随时可用。
        for aid,action in system_actions().items():
            self.config['actions'].setdefault(aid,action)
        def actions_for(target):
            aid,inherited=binding_target(self.config,profile,key,target)
            if inherited or not aid or aid=='none':return []
            a=self.config['actions'].get(aid,{})
            return list(a.get('actions',[])) if a.get('type')=='sequence' else [aid]
        def seq_aid_for(target):
            aid,inherited=binding_target(self.config,profile,key,target)
            if inherited or self.config['actions'].get(aid,{}).get('type')!='sequence':return None
            return aid

        editor_actions=actions_for(gesture)
        created=[]   # 本次新建、尚未保存的动作；取消时丢弃，不污染配置

        box.addWidget(QLabel('动作列表 · 按顺序执行，录制结束后继续下一步'))
        self.action_list=QListWidget();self.action_list.setMinimumHeight(160)
        self.action_list.setStyleSheet('''
            QListWidget { background: #ffffff; color: #202b40;
                          selection-background-color: #eaf0f9; selection-color: #202b40; }
            QListWidget::item { padding: 7px 8px; border-bottom: 1px solid #eef0ec; }
            QListWidget::item:selected { background: #eaf0f9; color: #202b40; }
            QListWidget::item:disabled { color: #78837c; }
            QListWidget::item:hover:!selected:!disabled { background: #f4f7fb; color: #202b40; }
        ''')
        box.addWidget(self.action_list,1)
        def redraw():
            self.action_list.clear()
            if not editor_actions:
                item=QListWidgetItem('（还没有动作，点下方按钮添加）');item.setFlags(Qt.NoItemFlags)
                self.action_list.addItem(item);return
            for i,aid in enumerate(editor_actions,1):
                self.action_list.addItem('%d.  %s'%(i,display_label(self.config,aid)))
        def add_action(aid):
            if aid and aid in self.config['actions']:
                editor_actions.append(aid);redraw()
        def move_selected(delta):
            row=self.action_list.currentRow();target=row+delta
            if row<0 or target<0 or target>=len(editor_actions):return
            editor_actions[row],editor_actions[target]=editor_actions[target],editor_actions[row]
            redraw();self.action_list.setCurrentRow(target)
        def remove_selected():
            row=self.action_list.currentRow()
            if 0<=row<len(editor_actions):editor_actions.pop(row);redraw()
        tools=QHBoxLayout();box.addLayout(tools)
        up=QPushButton('↑ 上移');up.clicked.connect(lambda checked=False:move_selected(-1));tools.addWidget(up)
        down=QPushButton('↓ 下移');down.clicked.connect(lambda checked=False:move_selected(1));tools.addWidget(down)
        remove=QPushButton('移除');remove.clicked.connect(remove_selected);tools.addWidget(remove)
        clear=QPushButton('清空');clear.clicked.connect(lambda checked=False:(editor_actions.clear(),redraw()));tools.addWidget(clear)
        tools.addStretch()

        add_row=QHBoxLayout();box.addLayout(add_row)
        add_app_btn=QPushButton('+ 添加 打开应用');add_app_btn.setObjectName('primary');add_row.addWidget(add_app_btn)
        add_sys_btn=QPushButton('+ 添加 系统控制');add_row.addWidget(add_sys_btn)
        add_rec_btn=QPushButton('+ 添加 录制鼠标和键盘');add_row.addWidget(add_rec_btn)

        def add_app_action():
            # 只做一件事：从运行中的应用里选一个，添加后按遥控器键直接切到它。
            # 不再分「第一步选应用 / 第二步选操作」，也不再带微信草稿等二级选项。
            picker=AppPickerDialog(d)
            if picker.exec()!=QDialog.Accepted or not picker.selected:return
            path=picker.selected
            if not Path(path).is_file():
                QMessageBox.warning(d,'选择应用','该进程没有可用的程序文件，请换一个。');return
            action={'type':'launch','label':'切换到 '+Path(path).stem,'value':path,
                    'pid':picker.selected_pid,'confirm':False}
            aid='custom_'+uuid.uuid4().hex;self.config['actions'][aid]=action;created.append(aid)
            add_action(aid)
        add_app_btn.clicked.connect(add_app_action)

        def add_system_action():
            dialog=QDialog(d);dialog.setWindowTitle('添加系统控制');dialog.resize(420,500)
            layout=QVBoxLayout(dialog);layout.setContentsMargins(18,16,18,16);layout.setSpacing(8)
            tip=QLabel('勾选要加入的系统控制动作，可一次选多个；鼠标悬停可看快捷键。');tip.setObjectName('muted');tip.setWordWrap(True);layout.addWidget(tip)
            lw=QListWidget();lw.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            lw.setStyleSheet('''
                QListWidget { background: #ffffff; color: #202b40;
                              selection-background-color: #eaf0f9; selection-color: #202b40; }
                QListWidget::item { padding: 6px 8px; border-bottom: 1px solid #eef0ec; }
                QListWidget::item:selected { background: #eaf0f9; color: #202b40; }
                QListWidget::item:hover:!selected { background: #f4f7fb; color: #202b40; }
            ''')
            controls = {aid: (label, value) for aid, label, value in SYSTEM_CONTROLS}
            for aid in SYSTEM_CONTROL_OPTIONS:
                label, value = controls[aid]
                item=QListWidgetItem(label);item.setToolTip('快捷键：'+value)
                item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked);item.setData(Qt.UserRole,aid);lw.addItem(item)
            layout.addWidget(lw,1)
            btns=QHBoxLayout();layout.addLayout(btns);btns.addStretch()
            cancel=QPushButton('取消');cancel.clicked.connect(dialog.reject);btns.addWidget(cancel)
            ok=QPushButton('添加');ok.setObjectName('primary');btns.addWidget(ok)
            def commit():
                picked=[lw.item(i).data(Qt.UserRole) for i in range(lw.count())
                        if lw.item(i).checkState()==Qt.Checked]
                if not picked:QMessageBox.information(dialog,'系统控制','请先勾选至少一个动作。');return
                for aid in picked:add_action(aid)
                dialog.accept()
            ok.clicked.connect(commit);dialog.exec()
        add_sys_btn.clicked.connect(add_system_action)

        def add_recording():
            self._record_add=add_action;self._record_created=created
            self.start_recording()
            # 点「添加录制」后立刻收进托盘，别挡住要录的目标窗口。
            if self.recording:
                self._minimize_for_recording()
        add_rec_btn.clicked.connect(add_recording)

        lib_row=QHBoxLayout();box.addLayout(lib_row)
        lib=QComboBox();lib.addItem('从动作库添加已有动作…',None)
        for aid,a in self.config['actions'].items():
            if a.get('type') in ('menu','sequence'):continue
            lib.addItem(display_label(self.config,aid),aid)
        lib_row.addWidget(lib,1)
        lib_add=QPushButton('添加');lib_add.clicked.connect(lambda checked=False:add_action(lib.currentData()));lib_row.addWidget(lib_add)

        hint=QLabel('场景未单独设置时自动继承全局；清空列表即可恢复继承。添加打开应用直接从运行中的应用里选一步完成；点「添加录制」后工具自动最小化到托盘，按 F8 开始，再按 F8 结束并自动恢复窗口；列表里的动作按顺序执行；录制回放结束后继续下一步。')
        hint.setObjectName('muted');hint.setWordWrap(True);box.addWidget(hint)
        buttons=QHBoxLayout();box.addLayout(buttons)
        cancel=QPushButton('取消');cancel.clicked.connect(d.reject);buttons.addWidget(cancel);buttons.addStretch()
        done=QPushButton('保存');done.setObjectName('primary');buttons.addWidget(done)
        def change_gesture(index):
            self.gesture=gesture_options[index];editor_actions[:]=actions_for(self.gesture);redraw()
        gestures.currentIndexChanged.connect(change_gesture)
        def apply():
            target=gesture_options[gestures.currentIndex()];old_seq=seq_aid_for(target)
            try:
                if not editor_actions:
                    set_binding(self.config,profile,key,target,None)
                elif len(editor_actions)==1:
                    set_binding(self.config,profile,key,target,editor_actions[0])
                else:
                    aid=old_seq or ('seq_'+uuid.uuid4().hex)
                    self.config['actions'][aid]={'type':'sequence','label':'组合动作',
                                                 'actions':list(editor_actions),'confirm':False}
                    set_binding(self.config,profile,key,target,aid)
                if old_seq and len(editor_actions)<2:
                    self.config['actions'].pop(old_seq,None)
                save(self.path,self.config)
            except Exception as e:
                QMessageBox.warning(d,'保存失败',str(e));return
            created.clear()
            key_label=LABELS[KEYS.index(key)] if key in KEYS else key
            action_labels=' → '.join(display_label(self.config, aid) for aid in editor_actions) or '恢复默认'
            self.activity_log('设置：%s · %s → %s' % (key_label, GESTURE_LABELS[target], action_labels))
            self.log.append('键位已保存（%d 个动作）'%len(editor_actions));self.refresh();d.accept()
        done.clicked.connect(apply);redraw();d.exec()
        self.editor=None;self._record_add=None;self._record_created=None
        # 没按 F8 就关掉编辑器：丢弃这次没结束的录制，避免之后意外写入绑定。
        if self.recording=='waiting':self.recording=None;self.record_app_path=None
        if self.recording and self.recording!='waiting':
            try:self.recording.stop()
            except Exception:pass
            self.recording=None;self.log.append('编辑器已关闭，未结束的录制已丢弃')
        for aid in created:self.config['actions'].pop(aid,None)
        self.refresh()
    def dispatch(self,key,g):
        if key=='__stop__': self.stop_recording(); return
        if key=='__cancel__': self.cancel_play.set(); self._sequence_queue=None; self._sequence_waiting=False; self.log.append('已停止后续动作'); return
        if self.recording or self.playing or self._sequence_queue is not None: return
        if self.in_key_test():
            self.log.append('测试按键：'+LABELS[KEYS.index(key)] if key in KEYS else '测试按键：'+key);return
        self.log.append(f'收到：{key} / {g}')
        current=foreground()
        if current and current.casefold() not in ('python.exe','pythonw.exe'):
            self.process=current
        _,action=resolve(self.config,self.process,key,g)
        key_label=LABELS[KEYS.index(key)] if key in KEYS else key
        self.activity_log('按键：%s · %s → %s' % (key_label, GESTURE_LABELS.get(g, g), display_label(self.config, action)))
        self.execute(action)
    def _macro_finished(self,error):
        self.playing=False
        if error:
            self._sequence_queue=None;self.log.append('回放失败，已停止后续动作：'+error);return
        if self.cancel_play.is_set():self._sequence_queue=None;return
        if self._sequence_queue is not None:self._sequence_next()
    def _sequence_next(self):
        if self._sequence_queue is None:return
        if self.cancel_play.is_set() or not self._sequence_queue:
            self._sequence_queue=None;return
        aid=self._sequence_queue.pop(0)
        action=self.config['actions'].get(aid,{})
        self.log.append('正在执行：'+display_label(self.config,aid))
        self.execute(aid)
        if action.get('type')=='macro' and self.playing:return
        if action.get('type')=='launch':
            import time
            deadline=time.monotonic()+15
            target=Path(action.get('value','')).name.casefold()
            def wait_window():
                if self._sequence_queue is None:return
                if self.cancel_play.is_set():self._sequence_queue=None;return
                if foreground().casefold()==target:
                    self._sequence_next();return
                if time.monotonic()>=deadline:
                    self.log.append('未能切换到目标应用，已停止后续动作');self._sequence_queue=None;return
                QTimer.singleShot(200,wait_window)
            wait_window();return
        if self._sequence_queue and aid=='sys_screenshot':
            import time
            deadline=time.monotonic()+120
            def wait_snip():
                if self._sequence_queue is None:return
                if self.cancel_play.is_set():self._sequence_queue=None;return
                process=foreground().casefold()
                if process in ('screenclippinghost.exe','snippingtool.exe'):
                    if time.monotonic()>=deadline:
                        self.log.append('截图等待超时，已停止后续动作');self._sequence_queue=None;return
                    QTimer.singleShot(300,wait_snip);return
                self._sequence_next()
            self.log.append('请完成或取消系统截图，再继续后续动作')
            QTimer.singleShot(1000,wait_snip);return
        if self._sequence_queue:
            QTimer.singleShot(700,self._sequence_next)
        else:self._sequence_next()
    def execute(self,aid):
        a=self.config['actions'].get(aid)
        if not a:return
        typ=a['type']
        if typ=='sequence':
            if self._sequence_queue is not None:return
            self.cancel_play.clear();self._sequence_queue=list(a.get('actions',[]));self._sequence_next()
            return
        if typ in ('remote_voice','none'): return
        self.activity_log('执行：' + display_label(self.config, aid))
        try:
            if typ=='macro':
                if self.playing: return
                app_path=a.get('app_path')
                if app_path:
                    try:open_process_app(app_path,a.get('pid'))
                    except Exception as e:QMessageBox.warning(self,'打开应用失败',str(e));return
                self.cancel_play.clear(); self.playing=True; self.log.append('正在立即回放，F9 可停止')
                def run():
                    error=''
                    try:replay(a['events'],self.cancel_play)
                    except Exception as e:error=str(e)
                    self.bridge.macro_finished.emit(error)
                threading.Thread(target=run,daemon=True).start(); return
            if typ=='menu': self.showNormal(); self.raise_(); self.activateWindow()
            elif typ=='draft': self.draft()
            elif typ=='wechat_draft':
                open_process_app(a['value'],a.get('pid'))
                self.draft(a['contact'],a['message'])
            elif typ=='url': webbrowser.open(a['value'])
            elif typ=='launch':
                if a.get('args') and not process_running(a['value'],a.get('pid')):
                    subprocess.Popen([a['value'],*a['args']],shell=False)
                else:
                    result=open_process_app(a['value'],a.get('pid'))
                    if result=='activated': self.log.append('已切到已打开的应用窗口：'+Path(a['value']).name)
                    elif result=='running_no_window': self.log.append('应用在运行但没有可激活窗口，请手动切到它')
                    else: self.log.append('应用未运行，已启动：'+Path(a['value']).name)
            elif typ=='hotkey': self.send_keys(a['value'])
        except Exception as e: QMessageBox.warning(self,'动作失败',str(e))
    def ensure_record_hotkeys(self):
        """录制不依赖服务是否启动：F8 结束、F9 中止回放必须始终可用。"""
        if self.listener is not None:return
        try:
            self.listener=GlobalHotKeys({'<f8>':lambda:self.bridge.event.emit('__stop__',''),
                                        '<f9>':lambda:self.bridge.event.emit('__cancel__','')})
            self.listener.start()
        except Exception as e:self.log.append('F8/F9 热键注册失败：'+str(e))
    def start_recording(self):
        if self.recording or self.playing: return
        if getattr(self,'record_app_path',None):
            try:open_process_app(self.record_app_path,getattr(self,'record_app_pid',None))
            except Exception as e:
                self.record_app_path=None;QMessageBox.warning(self,'打开应用失败',str(e));return
        key=self.key; gesture=self.gesture; profile=self.profile.currentText()
        self.record_target=(profile,key,gesture)
        self.ensure_record_hotkeys()
        self.recording='waiting'
        self.log.append('等待录制：切换到目标应用后按 F8 开始，再按 F8 结束')
    def begin_recording(self):
        """F8 开始录制，之后再次按 F8 结束。"""
        if self.recording=='waiting':
            self.recording=Recorder(); self.recording.start(); self.log.append('正在录制，再按 F8 结束')
            try:self.tray.showMessage('正在录制','录制已开始，再按 F8 结束。',QSystemTrayIcon.Information,2000)
            except Exception:pass
    def stop_recording(self):
        if not self.recording: return
        if self.recording=='waiting':self.begin_recording();return
        # 先停止监听，避免将恢复窗口的操作录入。
        # 再恢复编辑器以显示命名框。
        rec=self.recording; self.recording=None; events=rec.stop()
        self.restore_window()
        app_path=getattr(self,'record_app_path',None);self.record_app_path=None
        if not events: self.log.append('没有录到操作'); return
        parent=self.editor or self
        name,ok=QInputDialog.getText(parent,'保存录制',f'录制了 {len(events)} 个事件。请为动作命名：',QLineEdit.Normal,'录制动作')
        if not ok or not name.strip(): self.log.append('已放弃录制'); return
        aid='macro_'+uuid.uuid4().hex
        self.config['actions'][aid]={'type':'macro','label':name.strip(),'events':events,'confirm':False}
        if app_path:self.config['actions'][aid]['app_path']=app_path
        callback=getattr(self,'_record_add',None)
        if callback:
            # 从编辑器发起：追加到动作列表，等点「保存」一起写盘，不直接绑定、不关闭编辑器。
            callback(aid)
            created=getattr(self,'_record_created',None)
            if created is not None:created.append(aid)
            self._record_add=None;self._record_created=None
            self.refresh();self.log.append('已把录制动作加入列表：'+name.strip());return
        profile,key,gesture=self.record_target; set_binding(self.config,profile,key,gesture,aid)
        try: save(self.path,self.config)
        except Exception as e:
            QMessageBox.warning(self,'保存失败',str(e));return
        self.refresh(); self.log.append('已保存并绑定录制动作：'+name.strip())
    def send_keys(self,value):
        tokens=hotkey_tokens(value)
        if self.inject_mode()=='winuhid' and winuhid_ready(tokens):
            try:
                winuhid_send('key_tap',tokens);self.log.append('已通过 WinUHid 注入：'+value);return
            except Exception as e:
                self.log.append('WinUHid 注入失败，已回退 SendInput：'+str(e))
        try:
            keys=HotKey.parse(value); c=Controller()
            for k in keys:c.press(k)
            for k in reversed(keys):c.release(k)
        except Exception as e:self.log.append(str(e))
    def test_binding_dialog(self):
        """选择遥控器按键和手势，在目标应用中执行其真实动作。"""
        if self.recording or self.playing or self._sequence_queue is not None:
            QMessageBox.information(self,'暂时不能测试','请先结束录制或正在执行的动作。');return
        d=QDialog(self);d.setWindowTitle('执行测试');d.resize(480,300)
        box=QVBoxLayout(d);box.setContentsMargins(24,24,24,24);box.setSpacing(12)
        title=QLabel('选择要测试的按键');title.setObjectName('heading');box.addWidget(title)
        hint=QLabel('无需连接遥控器。点击后立即按顺序执行，窗口保持打开；截图需手动选择区域，F9 可停止后续动作。');hint.setWordWrap(True);box.addWidget(hint)
        row=QHBoxLayout();box.addLayout(row)
        keys=QComboBox();keys.setObjectName('testKey')
        for key,label in zip(KEYS,LABELS):keys.addItem(label,key)
        keys.setCurrentIndex(max(0,keys.findData(self.key)));row.addWidget(keys)
        gestures=QComboBox();gestures.setObjectName('testGesture')
        for gesture in GESTURES:gestures.addItem(GESTURE_LABELS[gesture],gesture)
        row.addWidget(gestures)
        preview=QLabel();preview.setWordWrap(True);box.addWidget(preview)
        def update_preview(*_):
            process=self.process or ''
            profile,aid=resolve(self.config,process,keys.currentData(),gestures.currentData())
            preview.setText('当前测试：'+profile+' · '+display_label(self.config,aid)+'\n按最近使用的应用匹配场景。')
        keys.currentIndexChanged.connect(update_preview);gestures.currentIndexChanged.connect(update_preview);update_preview()
        box.addStretch();buttons=QHBoxLayout();box.addLayout(buttons)
        cancel=QPushButton('取消');cancel.clicked.connect(d.reject);buttons.addWidget(cancel)
        run=QPushButton('执行测试');run.setObjectName('primary');buttons.addWidget(run)
        def start():
            key=keys.currentData();gesture=gestures.currentData()
            profile,aid=resolve(self.config,self.process,key,gesture)
            action=self.config['actions'].get(aid,{})
            if aid=='none' or action.get('type')=='none':
                QMessageBox.information(d,'未设置动作',f'{profile}场景下该按键没有设置动作。');return
            if action.get('type')=='remote_voice':
                QMessageBox.information(d,'语音键测试','语音键需要遥控器的按下和松开信号，请在语音页进行录音测试。');return
            if self.recording or self.playing or self._sequence_queue is not None:
                QMessageBox.information(d,'暂时不能测试','请先等待当前动作完成，或按 F9 停止。');return
            self.ensure_record_hotkeys();self.cancel_play.clear()
            self.log.append('执行测试：'+profile+' · '+display_label(self.config,aid))
            self.execute(aid)
        run.clicked.connect(start);d.exec()
    def guide(self):
        QMessageBox.information(self,'使用指南','① 在 Windows 蓝牙设置配对 Chromecast Remote；连接页确认注入方法为 SendInput（默认，WinUHid 可选）。\n\n② 在「连接」页装 VB-CABLE、语音页录入和输入法一致的语音键；点“启动服务”后按遥控器麦克风键即可用遥控器麦克风说话。\n\n③ 到按键页点击动作格编辑，一个键可添加多个动作（打开应用 / 系统控制 / 录制鼠标键盘），按遥控器时按顺序立即执行。添加打开应用直接从运行中的应用里选一步完成；点「添加 录制鼠标和键盘」后工具自动最小化到托盘，按 F8 开始，再按 F8 结束、命名保存并自动恢复窗口；回放按 F9 可停止。\n\n按键捕获依赖蓝牙 ETW 设置，失败时运行 fix_capture.py。')
    def draft(self,contact_value=None,message_value=None):
        d=QDialog(self); d.setWindowTitle('微信联系人与草稿预览'); box=QVBoxLayout(d)
        contact=QComboBox(); contact.setEditable(True); contact.addItems(self.config['contacts']);
        if contact_value is not None:contact.setEditText(contact_value)
        box.addWidget(contact)
        text=QTextEdit(); text.setPlaceholderText('输入草稿；可在此使用 Win+H 或遥控器语音输入');
        if message_value is not None:text.setPlainText(message_value)
        box.addWidget(text)
        box.addWidget(QLabel('不会读取微信通讯录或自动发送。核对后复制，去微信搜索联系人并粘贴，最后手动发送。'))
        def copy():
            if text.toPlainText().strip() and QMessageBox.question(d,'核对联系人与正文',contact.currentText()+'\n\n'+text.toPlainText())==QMessageBox.Yes:
                QApplication.clipboard().setText(text.toPlainText()); d.accept()
        b=QPushButton('确认草稿并复制'); b.clicked.connect(copy); box.addWidget(b); d.resize(520,380); d.exec()
    def edit_config(self):
        d=QDialog(self); d.setWindowTitle('高级配置 · 动作库 / 场景 / 联系人'); box=QVBoxLayout(d)
        hint=QLabel('保存前会完整校验；配置会自动备份为 config.json.bak。');hint.setObjectName('muted');box.addWidget(hint)
        editor=QTextEdit(); editor.setPlainText(json.dumps(self.config,ensure_ascii=False,indent=2)); box.addWidget(editor)
        def commit():
            try:
                c=migrate(validate(json.loads(editor.toPlainText())))
                save(self.path,c); self.config=c
                self.profile.clear(); self.profile.addItems(c['profiles'])
                self.refresh(); d.accept()
            except Exception as e: QMessageBox.warning(d,'配置错误',str(e))
        b=QPushButton('验证并保存');b.setObjectName('primary'); b.clicked.connect(commit); box.addWidget(b); d.resize(680,560); d.exec()

if __name__=='__main__':
    handler=logging.FileHandler(Path(__file__).with_name('daly-connection.log'),mode='w',encoding='utf-8');handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    for name in ('daly.remote','daly.supervisor','daly.vibe'):
        logger=logging.getLogger(name);logger.setLevel(logging.INFO);logger.addHandler(handler)
    app=QApplication(sys.argv); app.setStyle('Fusion'); smoke='--smoke' in sys.argv
    w=Window(smoke); w.show()
    if not smoke:
        logging.getLogger('daly.vibe').info('程序启动：已安排自动启动按键接收')
        QTimer.singleShot(1000,w.connect_remote)
    if w.config_error and not smoke:
        QMessageBox.warning(w,'配置读取失败','已临时使用默认配置，原文件未被覆盖。请检查 config.json 或在“高级配置”中修正：\n\n'+w.config_error[:300])
    if smoke: QTimer.singleShot(800,app.quit)
    sys.exit(app.exec())
