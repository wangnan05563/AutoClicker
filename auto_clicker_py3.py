# -*- coding: utf-8 -*-
"""
桌面自动点击工具 - Python 3.14 兼容版
支持 Windows、银河麒麟等多操作系统
支持系统托盘最小化运行
"""

import sys
import os
import atexit
import signal
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import queue
import time
import random
import json
from datetime import datetime, timedelta

# NFR-09 引擎层（纯逻辑、无 tkinter）：本文件保留 UI/平台编排，纯计算下沉到 auto_clicker_layers.engine
from auto_clicker_layers.engine import (
    target_window_matches,
    PauseGate as _engine_PauseGate,
    effective_interval_seconds as _engine_effective_interval_seconds,
    jittered_wait as _engine_jittered_wait,
    validate_interval as _engine_validate_interval,
    INTERVAL_UNITS as _engine_INTERVAL_UNITS,
    validate_interval_for_unit as _engine_validate_interval_for_unit,
    validate_cps_range as _engine_validate_cps_range,
    validate_duty as _engine_validate_duty,
    validate_double_gap as _engine_validate_double_gap,
    cps_interval_seconds as _engine_cps_interval_seconds,
    duty_hold_ms as _engine_duty_hold_ms,
    validate_countdown as _engine_validate_countdown,
    validate_click_limit as _engine_validate_click_limit,
    validate_duration_limit as _engine_validate_duration_limit,
    validate_jitter as _engine_validate_jitter,
    validate_hold_ms as _engine_validate_hold_ms,
    parse_schedule_start as _engine_parse_schedule_start,
    weekdays_to_label as _engine_weekdays_to_label,
    label_to_weekdays as _engine_label_to_weekdays,
    schedule_occurrence as _engine_schedule_occurrence,
    schedule_grace_end as _engine_schedule_grace_end,
    schedule_next_text as _engine_schedule_next_text,
    normalize_schedule_periods as _engine_normalize_periods,
    validate_schedule_no_overlap as _engine_validate_schedule_no_overlap,
    periods_from_text as _engine_periods_from_text,
    periods_to_text as _engine_periods_to_text,
    schedule_latest_period as _engine_schedule_latest_period,
    schedule_next_period_text as _engine_schedule_next_period_text,
)
from auto_clicker_layers.theme import (
    THEMES as _THEME_PALETTES,
    SYSTEM_THEME_NAME as _THEME_SYSTEM_NAME,
    load_user_themes as _theme_load_user_themes,
    shade_color as _theme_shade,
    system_is_dark as _theme_system_is_dark,
    resolve_palette as _theme_resolve_palette,
    theme_display_map as _theme_display_map,
    validate_theme_pack as _theme_validate_pack,
)
from auto_clicker_layers.version import APP_VERSION, BUILD_ID
from auto_clicker_layers import design_tokens as _design_tokens
from auto_clicker_layers import accent as _accent
from auto_clicker_layers.config import (
    clone_defaults as _config_clone_defaults,
    read_config as _config_read,
    normalize_config as _config_normalize,
    config_version as _config_version,
    backup_config as _config_backup,
    write_config as _config_write,
)
from auto_clicker_layers import onboarding as _onboarding
from auto_clicker_layers import run_report as _run_report
from auto_clicker_layers import diagnostics as _diagnostics
from auto_clicker_layers import dashboard as _dashboard
from auto_clicker_layers import macro as _macro
from auto_clicker_layers import history as _history
from auto_clicker_layers import multi_point as _multi_point
from auto_clicker_layers import icon_ui as _icon_ui
from auto_clicker_layers.hotkey import (
    parse_hotkey as _hotkey_parse,
    probe_windows_hotkey as _hotkey_probe,
)

# 点击抖动使用系统安全随机源，避免可预测的伪随机序列
_RANDOM = random.SystemRandom()

# ==================== 平台层（auto_clicker_layers.platform_io）====================
# NFR-09：平台探测、系统设置恢复、鼠标输入后端（Win32/X11/ydotool/pyautogui）已下沉到
# auto_clicker_layers/platform_io.py；本文件只保留 UI 编排与热键注册。
from auto_clicker_layers import platform_io as _platform
from auto_clicker_layers.platform_io import (
    PLATFORM, IS_WINDOWS, IS_LINUX, IS_MACOS,
    HAS_WIN32GUI, HAS_WIN32API, HAS_X11, HAS_PYSTRAY, HAS_PIL,
    get_foreground_window_info,
    restore_system_settings,
    install_setting_restore_guards,
    release_mouse_buttons,
    detect_input_backend,
    _is_wayland_session,
    _ydotool_run,
    _ydotool_move,
    _ydotool_click,
    _get_pyautogui,
    _pyautogui_click,
    windows_move_mouse,
    windows_click,
    linux_move_mouse,
    linux_click,
    linux_get_cursor_pos,
    get_cursor_pos,
    move_mouse,
    click_mouse,
)

# 平台层内部已做可用性探测；UI 层托盘/单实例仍需直接引用这些模块名，这里按同一条件导入。
import ctypes
if HAS_WIN32GUI:
    import win32gui
    import win32con
    import win32api
    import win32event
    import win32security
    import pywintypes

# ==================== 防锁屏保活参数 ====================
# 后台保活线程每隔该秒数重新断言“系统/显示器保持唤醒”并做一次 1px 微抖动，
# 远小于常见 1~3 分钟的系统空闲锁屏/屏保阈值，从而独立于“点击运行”持续保活。
KEEPALIVE_INTERVAL = 30

# 复用文案与文件类型（S1192：避免同一字面量重复定义）
MSG_SAVE_CONFIG_FAILED = "保存配置失败: "
JSON_FILE_PATTERN = "*.json"
JSON_EXTENSION = ".json"
CSV_FILE_PATTERN = "*.csv"
AUTO_CLICKER_LOG_DIR = "~/.auto_clicker_logs"
AUTO_CLICKER_DIAGNOSTICS_DIR = "~/.auto_clicker_diagnostics"
EVENT_RETURN = "<Return>"
EVENT_CONFIGURE = "<Configure>"
EVENT_ESCAPE = "<Escape>"
EVENT_COMBOBOX_SELECTED = "<<ComboboxSelected>>"
MSG_CLICK_THREAD_RUNNING = "点击线程仍在继续，可按 F8/Esc 停止"
MSG_VIEW_DIAGNOSTICS = "请查看诊断"
MSG_INPUT_BACKEND_UNAVAILABLE = "输入后端不可用"
MSG_TOTAL_STATUS = "总体状态：%s"
MSG_EXPORT_RUN_STATS = "导出运行统计"
MSG_JSON_FILE = "JSON 文件"
MSG_IMPORT_MULTI_POINT = "导入多点配置"
MSG_INLINE_DIAGNOSTIC = "行内诊断：%s；可点“诊断”查看环境检查。"
MSG_PLAYBACK_STOPPED = "回放已停止"
GEOMETRY_OFFSET = "+%d+%d"
GEOMETRY_SIZE = "%dx%d"


# ==================== P2 矢量图标绘制（UI-02） ====================
def _draw_icon_play(d, size, color):
    d.polygon([(size * 0.30, size * 0.20), (size * 0.30, size * 0.80),
               (size * 0.80, size * 0.50)], fill=color)


def _draw_icon_stop(d, size, color):
    d.rectangle([size * 0.28, size * 0.28, size * 0.72, size * 0.72], fill=color)


def _draw_icon_target(d, size, color):
    d.ellipse([size * 0.18, size * 0.18, size * 0.82, size * 0.82], outline=color, width=2)
    d.line([(size * 0.5, size * 0.10), (size * 0.5, size * 0.90)], fill=color, width=2)
    d.line([(size * 0.10, size * 0.5), (size * 0.90, size * 0.5)], fill=color, width=2)


def _draw_icon_gear(d, size, color):
    import math
    d.ellipse([size * 0.30, size * 0.30, size * 0.70, size * 0.70], outline=color, width=2)
    for angle in range(0, 360, 45):
        radians = math.radians(angle)
        d.line([
            (size * 0.5 + 0.30 * size * math.cos(radians),
             size * 0.5 + 0.30 * size * math.sin(radians)),
            (size * 0.5 + 0.42 * size * math.cos(radians),
             size * 0.5 + 0.42 * size * math.sin(radians)),
        ], fill=color, width=2)


def _draw_icon_clipboard(d, size, color):
    d.rectangle([size * 0.30, size * 0.22, size * 0.70, size * 0.80], outline=color, width=2)
    d.rectangle([size * 0.40, size * 0.14, size * 0.60, size * 0.26], outline=color, width=2)


def _draw_icon_broom(d, size, color):
    d.line([(size * 0.25, size * 0.65), (size * 0.70, size * 0.25)], fill=color, width=3)
    d.line([(size * 0.30, size * 0.78), (size * 0.72, size * 0.40)], fill=color, width=3)


def _draw_icon_funnel(d, size, color):
    d.line([(size * 0.20, size * 0.25), (size * 0.80, size * 0.25),
            (size * 0.55, size * 0.55), (size * 0.55, size * 0.80),
            (size * 0.45, size * 0.80), (size * 0.45, size * 0.55)],
           fill=color, width=2, closed=True)


def _draw_icon_folder(d, size, color):
    d.rectangle([size * 0.20, size * 0.35, size * 0.80, size * 0.75], outline=color, width=2)
    d.line([(size * 0.20, size * 0.35), (size * 0.35, size * 0.25),
            (size * 0.55, size * 0.25), (size * 0.55, size * 0.35)], fill=color, width=2)


def _draw_icon_shield(d, size, color):
    d.polygon([(size * 0.5, size * 0.15), (size * 0.82, size * 0.28),
               (size * 0.82, size * 0.55), (size * 0.5, size * 0.85),
               (size * 0.18, size * 0.55), (size * 0.18, size * 0.28)],
              outline=color, width=2)


def _draw_icon_clock(d, size, color):
    d.ellipse([size * 0.18, size * 0.18, size * 0.82, size * 0.82], outline=color, width=2)
    d.line([(size * 0.5, size * 0.5), (size * 0.5, size * 0.30)], fill=color, width=2)
    d.line([(size * 0.5, size * 0.5), (size * 0.68, size * 0.5)], fill=color, width=2)


def _draw_icon_check(d, size, color):
    d.line([(size * 0.18, size * 0.52), (size * 0.42, size * 0.76),
            (size * 0.84, size * 0.28)], fill=color, width=2)


def _draw_icon_repeat(d, size, color):
    d.arc([size * 0.18, size * 0.22, size * 0.82, size * 0.78], 200, 340,
          fill=color, width=2)
    d.arc([size * 0.18, size * 0.22, size * 0.82, size * 0.78], 20, 160,
          fill=color, width=2)
    d.line([(size * 0.18, size * 0.50), (size * 0.30, size * 0.38),
            (size * 0.22, size * 0.28)], fill=color, width=2)


def _draw_icon_laptop(d, size, color):
    d.rectangle([size * 0.22, size * 0.24, size * 0.78, size * 0.66], outline=color, width=2)
    d.line([(size * 0.14, size * 0.78), (size * 0.86, size * 0.78)], fill=color, width=2)


_ICON_DRAWERS = {
    'play': _draw_icon_play,
    'stop': _draw_icon_stop,
    'target': _draw_icon_target,
    'gear': _draw_icon_gear,
    'clipboard': _draw_icon_clipboard,
    'broom': _draw_icon_broom,
    'funnel': _draw_icon_funnel,
    'folder': _draw_icon_folder,
    'shield': _draw_icon_shield,
    'clock': _draw_icon_clock,
    'check': _draw_icon_check,
    'repeat': _draw_icon_repeat,
    'laptop': _draw_icon_laptop,
}

# PhotoImage 缓存上限：图标组合通常只有个位数，设置上限只用于兜底用户
# 反复导入大量自定义主题/颜色时的长期内存增长。
_ICON_CACHE_LIMIT = 64

# ==================== 崩溃诊断（独立于 UI/日志初始化）====================
# 目标：即使 UI 尚未建立、Tk 回调抛异常、后台线程崩溃或进程收到致命信号，
# 也能把现场写入磁盘，避免窗口版 exe 的 stderr 丢失后只剩“无提示退出”。
CRASH_LOG_PATH = os.path.expanduser("~/.auto_clicker_logs/crash.log")
_CRASH_STREAM = None


def _write_crash_log(kind, detail):
    """追加一条崩溃/生命周期记录；失败时静默，绝不影响主流程。"""
    try:
        os.makedirs(os.path.dirname(CRASH_LOG_PATH), exist_ok=True)
        with open(CRASH_LOG_PATH, "a", encoding="utf-8", buffering=1) as fh:
            fh.write("\n[%s] %s\n%s\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"), kind, detail))
    except Exception:
        pass


def _install_crash_logging():
    """安装 faulthandler、sys/threading excepthook，尽早捕获致命错误。"""
    global _CRASH_STREAM
    try:
        os.makedirs(os.path.dirname(CRASH_LOG_PATH), exist_ok=True)
        if _CRASH_STREAM is None:
            _CRASH_STREAM = open(CRASH_LOG_PATH, "a", encoding="utf-8", buffering=1)
        import faulthandler
        faulthandler.enable(file=_CRASH_STREAM, all_threads=True)
    except Exception:
        pass

    import traceback

    def _excepthook(exc_type, exc_value, exc_tb):
        _write_crash_log("UNCAUGHT", "".join(
            traceback.format_exception(exc_type, exc_value, exc_tb)))
        try:
            sys.__excepthook__(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    def _thread_excepthook(args):
        _write_crash_log("THREAD_UNCAUGHT", "".join(
            traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook


def _tk_callback_exception(exc_type, exc_value, exc_tb):
    """Tk 回调异常：窗口版 exe 没有 stderr，必须落盘。"""
    import traceback
    _write_crash_log("TK_CALLBACK", "".join(
        traceback.format_exception(exc_type, exc_value, exc_tb)))
    try:
        sys.__excepthook__(exc_type, exc_value, exc_tb)
    except Exception:
        pass


# ==================== 热键（keyboard，延迟导入）====================
keyboard = None
_KEYBOARD_LOADED = False


def _get_keyboard():
    """延迟导入 keyboard：冷启动时省掉约 1.3 秒全局钩子初始化，窗口显示后再注册。"""
    global keyboard, _KEYBOARD_LOADED
    if not _KEYBOARD_LOADED:
        _KEYBOARD_LOADED = True
        try:
            import keyboard as _kb
            keyboard = _kb
        except ImportError:
            keyboard = None
            print("keyboard模块未安装，快捷键功能将不可用")
    return keyboard


def normalize_region(x1, y1, x2, y2):
    """把拖拽起止点归一化为闭区间区域；单击（几乎无位移）按 1×1 点处理。"""
    left = min(int(x1), int(x2))
    top = min(int(y1), int(y2))
    width = abs(int(x2) - int(x1))
    height = abs(int(y2) - int(y1))
    if width < 2 and height < 2:
        return {'x': left, 'y': top, 'width': 1, 'height': 1, 'point': True}
    return {'x': left, 'y': top, 'width': max(1, width + 1), 'height': max(1, height + 1)}


# ==================== UI 组件层（auto_clicker_layers.ui）====================
# NFR-09：全屏区域选择遮罩与顶部错误横幅已下沉到 auto_clicker_layers/ui.py，
# 主文件保留主窗口（AutoClicker）作为组合根。
from auto_clicker_layers.ui import RegionSelector, NoticeBar, prewarm_region_selector

# ERROR_ALREADY_EXISTS常量（在pywin32中可能未定义）
ERROR_ALREADY_EXISTS = 183

SINGLE_INSTANCE_MUTEX_NAME = os.environ.get(
    "AUTOCLICKER_MUTEX_NAME", "AutoClicker_SingleInstance_Mutex")
SINGLE_INSTANCE_LOCK_FILE = os.path.expanduser("~/.autoclicker.lock")
WINDOW_TITLE = os.environ.get(
    "AUTOCLICKER_WINDOW_TITLE",
    "桌面自动点击工具 v%s (Build %s)" % (APP_VERSION, BUILD_ID))
IS_SINGLE_INSTANCE = True
EXISTING_WINDOW_HWND = None
SINGLE_INSTANCE_LOCK_FD = None

# Windows 单实例检查
if IS_WINDOWS and HAS_WIN32GUI:
    try:
        import win32event
        import win32security
        import pywintypes
        
        try:
            EXISTING_WINDOW_HWND = win32gui.FindWindow(None, WINDOW_TITLE)
        except Exception:
            EXISTING_WINDOW_HWND = None
            
        if EXISTING_WINDOW_HWND:
            IS_SINGLE_INSTANCE = False
        else:
            sa = win32security.SECURITY_ATTRIBUTES()
            sa.bInheritHandle = False
            
            try:
                mutex = win32event.CreateMutex(sa, False, SINGLE_INSTANCE_MUTEX_NAME)
                if win32api.GetLastError() == ERROR_ALREADY_EXISTS:
                    IS_SINGLE_INSTANCE = False
                    try:
                        EXISTING_WINDOW_HWND = win32gui.FindWindow(None, WINDOW_TITLE)
                    except Exception:
                        EXISTING_WINDOW_HWND = None
            except pywintypes.error:
                IS_SINGLE_INSTANCE = False
            
    except ImportError:
        pass

# Linux 单实例检查（使用文件锁）
elif IS_LINUX:
    try:
        import fcntl
        
        # 检查锁文件是否存在且被占用
        if os.path.exists(SINGLE_INSTANCE_LOCK_FILE):
            try:
                with open(SINGLE_INSTANCE_LOCK_FILE, 'r') as f:
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        # 可以获取锁，说明没有其他进程在运行
                        fcntl.flock(f, fcntl.LOCK_UN)
                    except IOError:
                        # 无法获取锁，说明有其他进程在运行
                        IS_SINGLE_INSTANCE = False
            except OSError:
                pass
        
        # 创建锁文件
        if IS_SINGLE_INSTANCE:
            SINGLE_INSTANCE_LOCK_FD = open(SINGLE_INSTANCE_LOCK_FILE, 'w')
            try:
                fcntl.flock(SINGLE_INSTANCE_LOCK_FD, fcntl.LOCK_EX | fcntl.LOCK_NB)
                SINGLE_INSTANCE_LOCK_FD.write(str(os.getpid()))
                SINGLE_INSTANCE_LOCK_FD.flush()
            except OSError:
                IS_SINGLE_INSTANCE = False
                
    except ImportError:
        print("fcntl模块未安装，Linux单实例检查功能将不可用")
    except Exception as e:
        print(f"Linux单实例检查失败: {e}")


def _wizard_sync_scrollbar(host, canvas, vbar):
    """向导正文超出可视区时显示纵向滚动条，否则隐藏。"""
    try:
        need = host.winfo_reqheight() > canvas.winfo_height() + 1
        if need:
            if not vbar.winfo_ismapped():
                vbar.grid()
        elif vbar.winfo_ismapped():
            vbar.grid_remove()
    except Exception:
        pass


def _wizard_wheel_direction(event):
    """把滚轮事件转换为滚动方向：负值向上，正值向下。"""
    try:
        num = getattr(event, 'num', None)
        if num == 4:
            return -1
        if num == 5:
            return 1
        return -1 if getattr(event, 'delta', 0) > 0 else 1
    except Exception:
        return 0


class AutoClicker:
    def __init__(self, root):
        self.root = root
        self.root.title(WINDOW_TITLE)
        self._init_dpi_awareness()

        # 窗口尺寸按 DPI 缩放（F-10 / CX-05 / T08731）：660x480 是 96dpi 基准。
        # T08731 后续：面积约为旧 1000x720 的一半，输入框按内容定宽；
        # 页面统一放进可滚动画布，小窗口下规则/设置页滚动查看，底部操作条固定可见。
        dpi_ratio = max(1.0, min(getattr(self, '_dpi_scale', 1.3333) / 1.3333, 2.0))
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        win_w = min(int(660 * dpi_ratio), int(screen_w * 0.9))
        win_h = min(int(480 * dpi_ratio), int(screen_h * 0.9))
        self._window_w = win_w
        self._window_h = win_h
        self._ui_dpi_ratio = dpi_ratio
        self.root.geometry(GEOMETRY_SIZE % (win_w, win_h))
        self._min_w = min(int(600 * dpi_ratio), win_w)
        self._min_h = min(int(440 * dpi_ratio), win_h)
        self.root.minsize(self._min_w, self._min_h)
        
        self.is_running = False
        self.click_thread = None
        # H3：每次运行一个递增令牌；旧线程即使把 is_running 再读成 True 也不能继续点击。
        self._run_id = 0
        self._click_run_local = threading.local()
        self._click_cancel_event = None
        self._region_selector = None
        self._region_starting = False
        self.config_file = os.path.expanduser("~/.auto_clicker_config_py3.json")
        self.log_dir = os.path.expanduser(AUTO_CLICKER_LOG_DIR)
        self.diagnostics_dir = os.path.expanduser(AUTO_CLICKER_DIAGNOSTICS_DIR)
        # 首启检测（6.9.1 引导与预设配置）：配置不存在即视为首次运行
        self.first_run = not os.path.exists(self.config_file)
        # FR-L01：会话输入能力探测（Wayland 降级，须早于 setup_ui 建按钮）
        self.input_ok, self.input_session, self.input_reason = detect_input_backend()

        # P0 安全/体验状态默认值（CX-01 / CX-02 / CX-04）
        self.countdown_cancelled = False
        self.startup_countdown = 3
        self.click_limit = 0
        self.duration_limit = 0
        self.failsafe_enabled = False
        self.target_window_cache = ''
        self._window_mismatch_active = False
        self.start_time = time.time()

        # P1 功能扩展状态默认值（FN-01 / FN-02 / CX-07 / FN-03）
        self.click_button = 'left'
        self.hold_ms = 10
        self.interval_unit = 's'
        self._interval_change_event = threading.Event()
        self._interval_hot_after_id = None
        self.jitter_pct = 0
        self.use_multi_points = False
        self.multi_points = []
        # T06150：运行中暂停/继续闸门；暂停不计点击、不重置计数
        self.is_paused = False
        self._pause_gate = _engine_PauseGate()
        # T06153：会话保持状态（生效/拦截/未启用）与拦截原因
        self.session_keep_state = '未启用'
        self.session_keep_reason = ''
        # T06152：托盘 Tooltip 上次文本，避免每秒无意义刷新
        self._tray_tip_text = ''
        # FR-D01 定时计划状态：Tk after 每秒检查；休眠唤醒后按单调时钟间隔补算
        self._schedule_last_occurrence = None
        self._schedule_active_occurrence = None
        self._schedule_last_tick = time.monotonic()

        # P2 状态可视化默认值（UI-03）
        self.success_count = 0
        self.fail_count = 0
        self.exception_count = 0
        self._pending_end_summary = False
        self._suppress_end_summary = False
        self._start_confirm_window = None
        self._end_summary_window = None
        # FR-03：热键注册结果与诊断报告由设置页诊断中心读取
        self._hotkey_state = {
            'available': True, 'registered': False, 'keys': [],
            'start': 'f6', 'emergency': 'f8', 'error': '',
        }
        self._diagnostics_report = None
        self._diagnostics_window = None
        self._runtime_after_id = None
        self._log_buffer = []  # [(text, level)] 全量日志缓冲（UI-04 过滤用）
        self._pending_logs = []  # 磁盘日志尚未初始化时的待落盘消息
        self._file_logger = None
        self._log_filter = ''
        self._log_collapsed = False
        # Tk 只能在主线程访问：后台线程通过该队列把 UI 回调交回主线程执行。
        # 原实现 _ui() 直接 root.after(...)，主线程 join 点击线程时会互相等待，
        # 导致急停后点击线程卡死（T05212/T05215/T05229 实测）。
        self._ui_queue = queue.Queue()
        # REQ-004 运行统计：最近一次会话快照（供导出）
        self.last_run_stats = {
            'timestamp': '', 'click_count': 0, 'success_count': 0,
            'fail_count': 0, 'exception_count': 0, 'runtime_seconds': 0.0,
            'interval_seconds': 0.0, 'mode': '', 'button': '',
            'stop_reason': '',
        }
        # FR-26：今日统计跨运行保留；只存聚合计数，不含点击坐标/窗口标题。
        self.daily_stats_file = os.path.expanduser("~/.auto_clicker_daily_stats.json")
        self.daily_stats = _dashboard.load(self.daily_stats_file)
        # T06155：最近 30 次运行摘要、成功率/时长趋势与 CSV 导出。
        self.run_history_file = os.path.expanduser("~/.auto_clicker_run_history.json")
        self.run_history = _history.load(self.run_history_file)
        self._daily_run_recorded = False
        self._consecutive_click_failures = 0
        self._last_abnormal_reason = ''
        self._ring_state = 'stopped'
        self._ring_progress = 0.0
        self._ring_headline = '已停止'
        self._ring_subtext = '等待开始'

        # FR-13：宏文件与录制/回放运行态。录制只保存离散点击/按键/延时，
        # 不记录鼠标连续轨迹；文件放用户目录，避免安装目录只读。
        self.macro_dir = os.path.expanduser(
            os.environ.get('AUTOCLICKER_MACRO_DIR') or '~/.auto_clicker_macros')
        self._macro_entries = []
        self._macro_recorder = None
        self._macro_capture = None
        self._macro_recording = False
        self._macro_record_after_id = None
        self._macro_record_countdown_active = False
        self._macro_record_countdown_left = 0
        self._macro_record_started_at = 0.0
        self._macro_record_tick_id = None
        self._macro_player = None
        self._macro_play_thread = None
        self._macro_playing = False
        self._macro_play_after_id = None
        self._macro_play_countdown_active = False
        self._macro_play_countdown_left = 0
        self._macro_play_token = 0
        self._macro_play_bounds = None
        self._macro_play_started_at = 0.0
        self._macro_play_total_steps = 0
        self._macro_play_loop = 1
        self._macro_record_tray_active = False
        self._macro_key_lock = threading.Lock()
        # M7：按键归属按回放 token 分组，旧 worker 只释放自己的键
        self._macro_pressed_keys = {}
        self._macro_play_local = threading.local()
        self._macro_last_macro = None
        self._macro_last_path = ''
        self._macro_record_name = ''
        self._macro_pending_play = None
        self._macro_status_kind = 'muted'
        # T06149：宏库热键绑定与最近使用。绑定值保存在 config['macro_hotkeys']，
        # 键为宏文件的绝对路径，值为 keyboard 可解析的按键串。
        self._macro_hotkey_bindings = dict(
            (getattr(self, 'config', {}) or {}).get('macro_hotkeys') or {})
        self._macro_recent = list(
            (getattr(self, 'config', {}) or {}).get('macro_recent') or [])

        self.load_config()
        # FR-26：运行台“会话保持”开关与规则页共用同一个变量，必须先于 setup_ui 创建
        self.prevent_sleep_var = tk.BooleanVar(
            value=bool(self.config.get('prevent_sleep', False)))
        self._init_theme()
        self._init_ui_fonts()
        self.setup_ui()
        self._setup_keyboard_nav()
        # FR-27/T06154：取点遮罩预热延后到首屏可见后，避免全屏 Toplevel/Canvas
        # 在窗口映射前阻塞冷启动；首次取点前仍会完成一次控件树预热。
        self.root.after(5000, lambda: prewarm_region_selector(self.root))
        self.root.after(30, self._poll_ui_queue)
        # FR-D01 定时计划：Tk 主线程每秒检查一次（休眠期间 after 暂停，唤醒后补算）
        self.root.after(1000, self._schedule_tick)
        # 磁盘日志延后到窗口可见后：logging.handlers 会拉入 shutil/socket/pickle，
        # 冷启动不必为首屏承担该导入成本；此前日志先入 _pending_logs，初始化后补写。
        self.root.after(1200, self.setup_logging)
        # 补记 DPI 诊断（此时日志/UI 设施已就绪）
        self.log_message("DPI 适配：系统缩放 %.2f，UI 字体基准 %dpt（不做二次放大）" % (
            getattr(self, '_dpi_scale', 1.0), getattr(self, 'ui_font_size', 9)))
        self._apply_theme()
        # FR-L01：无可用输入后端时禁用启动（按钮 + 热键通道由 start_clicking 统一守卫兜底）
        if not self.input_ok:
            try:
                self.start_btn.config(state=tk.DISABLED)
            except Exception:
                pass
            self.log_message("Wayland 降级：启动已禁用（会话=%s）" % self.input_session)
        # FR-03：安装包缺关键依赖时启动即提示，不静默到点击失败
        if IS_WINDOWS and (not HAS_WIN32GUI or not HAS_WIN32API):
            self.show_operation_message(
                "安装包缺少 pywin32 运行依赖，鼠标点击/托盘可能不可用；"
                "请重新安装完整包，详见设置页“诊断中心”。", level='operation')
        # 热键/托盘初始化延迟到主窗口首次显示后：keyboard 全局钩子导入约 1.3 秒，
        # 不应阻塞 NFR-05 的启动时间；窗口先可见，再在空闲回调里注册。
        self._hotkey_queue = queue.Queue()
        self.root.after(2000, self.setup_hotkeys)
        self.root.after(2000, self._poll_hotkey_queue)
        self.root.after(3000, self.setup_tray_icon)
        # 图标绘制在 setup_ui 末尾随控件树完成；不再延迟二次覆盖，
        # 避免旧 make_icon 管线与 ButtonIconController 抢夺 image。
        # 先完成首屏布局与映射，再让日志/热键/托盘等冷启动重活进入事件队列，
        # 避免窗口在“未响应”状态下被阻塞十几秒（007 启动回退实测）。
        self.root.update_idletasks()
        if self.theme_mode == 'system':
            self._schedule_system_theme_poll()
        
        # 6.9.1 引导与预设配置：首次运行写入推荐安全预设并弹出引导
        if self.first_run:
            self._apply_first_run_preset()
            self.root.after(800, self._show_first_run_guidance)
        
        # 关闭按钮直接退出程序
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        # 防锁屏保活：初始化状态，并根据默认/已保存配置自动启动（独立于点击运行）
        self.keepalive_running = threading.Event()
        self.keepalive_stop_event = threading.Event()
        self.keepalive_thread = None
        if self.prevent_sleep_var.get():
            self.start_keepalive()
        
    def setup_logging(self):
        """CX-10：初始化磁盘日志（RotatingFileHandler，单文件 5MB × 5 备份）"""
        try:
            import logging
            from logging.handlers import RotatingFileHandler
            self.log_dir = os.path.expanduser(AUTO_CLICKER_LOG_DIR)
            os.makedirs(self.log_dir, exist_ok=True)
            log_file = os.path.join(self.log_dir, "autoclicker.log")
            self._file_logger = logging.getLogger("autoclicker")
            self._file_logger.setLevel(logging.INFO)
            # 避免重复添加 handler（多次调用时）
            if not self._file_logger.handlers:
                fh = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024,
                                         backupCount=5, encoding='utf-8')
                fh.setFormatter(logging.Formatter(
                    "%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
                self._file_logger.addHandler(fh)
            # 兼容旧控制台提示
            self._file_logger.info("自动点击工具启动 (Python 3.14)")
            pending = getattr(self, '_pending_logs', [])
            for msg in pending:
                self._file_logger.info(msg)
            pending.clear()
        except Exception as e:
            # 日志初始化失败不应阻断程序启动
            self._file_logger = None
            print("初始化日志失败: " + str(e))

    def flush_logging(self):
        """退出前强制刷盘：避免 os._exit/快速退出丢最后几行日志。"""
        try:
            if self._file_logger:
                for handler in self._file_logger.handlers:
                    handler.flush()
        except Exception:
            pass
        try:
            if _CRASH_STREAM:
                _CRASH_STREAM.flush()
        except Exception:
            pass

    def _backup_config_before_migration(self):
        """CX-09：迁移/降级前备份原配置，避免旧配置丢失（PRD FR-G02）。"""
        backup = _config_backup(self.config_file)
        if backup:
            self._migration_backup_path = backup
            print("配置迁移前已备份: " + backup)
        return backup

    def load_config(self):
        default_config = _config_clone_defaults()
        try:
            loaded = _config_read(self.config_file)
            if loaded is None:
                self.config = default_config
            else:
                self.config = loaded
                if _config_version(self.config) < 2:
                    self._backup_config_before_migration()
        except Exception as e:
            print("加载配置失败: " + str(e))
            self._backup_config_before_migration()
            self.config = default_config
        # 配置迁移（CX-09）：补齐 schema 版本、配置方案容器与 schedule 子字段
        try:
            _config_normalize(self.config)
        except Exception:
            pass
        # T06149：配置加载后同步宏热键与最近使用（__init__ 早于此执行）
        self._macro_hotkey_bindings = dict(self.config.get('macro_hotkeys') or {})
        self._macro_recent = list(self.config.get('macro_recent') or [])

    # ==================== 6.11.2 DPI 适配 / UI 字体基准 ====================
    def _init_dpi_awareness(self):
        """进程级 DPI 感知已在 main() 中、创建 Tk 根窗口之前设置（保证点击坐标与
        物理像素一致）。此处只记录 tk 渲染比例供诊断/日志使用，不再据此放大字体。

        注意：Windows 上 `tk scaling` 是「每点像素数」（96dpi 默认 1.333、200% 缩放为 2.0），
        Tk 的 point-size 字体本就会随它渲染。若再按 scale 手工放大字号，等于二次放大。
        """
        try:
            try:
                scale = float(self.root.tk.call('tk', 'scaling'))
            except Exception:
                scale = 1.0
            self._dpi_scale = scale
            # 此处日志设施尚未初始化（setup_logging/setup_ui 在后），仅控制台留痕；
            # UI/磁盘日志在 __init__ 中 setup_ui() 之后补记
            print("[DPI] 系统缩放 %.2f（字体基准由 _init_ui_fonts 统一设置）" % scale)
        except Exception:
            self._dpi_scale = 1.0

    def _init_ui_fonts(self):
        """统一 tk/ttk 控件与 Combobox 弹层的字体基准；须在 _init_theme() 之后调用。

        旧实现用 `option_add('*Font', '微软雅黑 %d' % (10 * scale))` 把全局默认字体
        放大到 16pt，而该 option 只命中「未显式指定 font」的控件（ttk 按钮、Combobox
        输入区与下拉 Listbox、Entry），源码里显式 9~11pt 的 Label 不受影响，于是出现
        「标签小、下拉/按钮巨大」的字号割裂，并撑爆按钮导致文字裁切。
        """
        from tkinter import font as tkfont
        family, size = '微软雅黑', _design_tokens.BASE_FONT_PT
        try:
            family = _design_tokens.resolve_font_family(tkfont.families(self.root)) or family
        except Exception:
            pass
        self.ui_font_size = size
        self.ui_font = (family, size)
        font_str = '%s %d' % (family, size)
        try:
            # 1) named fonts：ttk 默认样式、菜单、Combobox 弹层 Listbox 均引用它们
            for name in ('TkDefaultFont', 'TkTextFont', 'TkMenuFont', 'TkHeadingFont'):
                try:
                    tkfont.nametofont(name).configure(family=family, size=size)
                except Exception:
                    pass
            # 2) option database：未显式指定 font 的 tk 控件 + 下拉弹层
            self.root.option_add('*Font', font_str)
            self.root.option_add('*Listbox.font', font_str)
            self.root.option_add('*TCombobox*Listbox.font', font_str)
            self.root.option_add('*Menu.font', font_str)
        except Exception:
            pass
        self._apply_ttk_fonts()

    def _apply_ttk_fonts(self):
        """按统一基准覆盖 ttk 样式字体；主题切换后须重调（theme_use 会重置样式）。"""
        from tkinter import ttk
        family, size = getattr(self, 'ui_font', None) or ('微软雅黑', 9)
        try:
            style = ttk.Style()
            for name in ('TButton', 'TCombobox', 'TEntry', 'TLabel', 'TCheckbutton',
                         'TRadiobutton', 'TNotebook.Tab', 'TLabelframe.Label',
                         'Treeview', 'TSpinbox'):
                try:
                    style.configure(name, font=(family, size))
                except Exception:
                    pass
            try:
                style.configure('Treeview.Heading', font=(family, size, 'bold'))
            except Exception:
                pass
        except Exception:
            pass

    # ==================== P2 矢量图标工厂（UI-02，无 PIL 时降级为文本） ====================
    def _icon_factory(self):
        """T08731：Material Icons 字体渲染器（懒加载，随包携带字体文件）。"""
        factory = getattr(self, '_material_icon_factory', None)
        if factory is None:
            factory = _icon_ui.IconFactory()
            self._material_icon_factory = factory
        return factory

    def make_icon(self, name, size=16, color='#333333', glyph_ratio=1.0):
        """生成单色图标的 tk.PhotoImage；无 PIL 时返回 None（调用方降级为文本）

        T08731 起优先使用开源图标库 Material Icons（Apache-2.0）字体渲染，
        与手工矢量图标共用同一 (name, size, color, glyph_ratio) 缓存；
        字体缺失时回退到旧版手绘图标，再不行返回 None 由调用方保留文字。
        """
        icon = self._icon_factory().image(name, size, color, glyph_ratio)
        if icon is not None:
            return icon
        if abs(glyph_ratio - 1.0) > 1e-9:
            # 只有字体渲染才支持字形缩放；手绘图标没有对应变体。
            return None
        drawer = _ICON_DRAWERS.get(name)
        if drawer is None:
            return None
        cache = getattr(self, '_icon_cache', None)
        if cache is None:
            cache = {}
            self._icon_cache = cache
        key = (str(name), int(size), str(color))
        cached = cache.get(key)
        if cached is not None:
            return cached
        try:
            from PIL import Image, ImageDraw, ImageTk
            img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
            drawer(ImageDraw.Draw(img), size, color)
            icon = ImageTk.PhotoImage(img)
            if len(cache) >= _ICON_CACHE_LIMIT:
                # 只移除缓存引用；若旧图仍被按钮或 self._icon_* 持有，
                # PhotoImage 本身不会被释放，不会重现本次致命异常。
                cache.pop(next(iter(cache)))
            cache[key] = icon
            return icon
        except Exception:
            return None

    # ==================== P2 主题系统（TH-01 / TH-02 / TH-03） ====================
    def _init_theme(self):
        """初始化主题：5 套内置主题 + 用户 JSON 主题包。

        AC-10：不再接入 ttkbootstrap。ttkbootstrap 构造 Style 会改变当前
        ttk 主题，且每次 theme_use 都会在可见窗口重建原生元素；本应用已
        使用手工语义色，保留 ttkbootstrap 只会破坏 clam 固定策略。
        """
        self.user_theme_dir = os.path.expanduser('~/.auto_clicker/themes')
        self._user_themes, self._theme_load_errors = _theme_load_user_themes(self.user_theme_dir)
        # TH-02：语义化变量集中在 theme 层，避免散落十六进制
        self.THEMES = dict(_THEME_PALETTES)
        self.THEMES.update(self._user_themes)
        self._theme_name_map = _theme_display_map(self.THEMES)
        requested = self.config.get('theme_pack') or self.config.get('theme_mode', 'light')
        if requested != 'system' and requested not in self.THEMES:
            requested = 'light'
        self.theme_mode = requested
        # 保留属性名供旧代码/诊断读取，但永不实例化 ttkbootstrap。
        self._ttkb_style = None
        # AC-10：Tk 的 ttk theme_use 在窗口可见后会重建原生元素，实测耗时 13-16s。
        # 因此在窗口映射前一次性固定 clam 作为唯一基底主题，运行时只改颜色，不再切主题。
        self._ttk_base_theme = None
        self._pin_ttk_base_theme()
        self._current_palette = self._resolve_palette()
        # system 主题轮询基线：只在系统深浅色真实变化时才重建整套主题。
        self._last_system_dark = bool(self._system_is_dark())

    def _pin_ttk_base_theme(self):
        """AC-10：只允许在窗口映射前固定一次 ttk 基底主题。

        运行中调用 `ttk.Style.theme_use` 会重建原生 ttk 元素，可见窗口下实测
        13.6-15.9s，无法满足 1s 切换。clam 支持完整的颜色配置，固定后由
        `_apply_ttk_theme_styles` 逐主题覆盖颜色即可。
        """
        try:
            style = ttk.Style(self.root)
            if self._ttk_base_theme and style.theme_use() == self._ttk_base_theme:
                return
            available = set(style.theme_names())
            if 'clam' not in available:
                raise RuntimeError('clam 主题不可用')
            style.theme_use('clam')
            self._ttk_base_theme = 'clam'
        except Exception as e:
            # 初始化阶段无法获得 clam 时保持 None，由诊断显示；运行时绝不
            # 再尝试 theme_use，避免错误路径把主题切换拖成秒级。
            self._ttk_base_theme = None
            print("固定 ttk 基底主题失败: %s" % e)

    def _color(self, key):
        return self._current_palette.get(key, '#000000')

    @staticmethod
    def _compact_path(value, limit=44):
        """1024×768 紧凑布局下压缩长路径，保留头尾便于识别。"""
        text = str(value)
        if len(text) <= limit:
            return text
        limit = max(5, int(limit))
        head = (limit - 3) // 2
        tail = limit - 3 - head
        return text[:head] + '...' + text[-tail:]

    def _on_color(self, key):
        """语义色背景上的文字色：浅色主题白字、深色主题深字，保证 ≥4.5:1。"""
        return self._current_palette.get('on_' + key, '#ffffff')

    def _shade(self, hex_color, factor=0.85):
        """按比例调暗十六进制色，用于 activebackground（TH-02）"""
        return _theme_shade(hex_color, factor)

    def _system_is_dark(self):
        """检测系统是否深色模式（Windows 注册表；其他平台默认浅色）"""
        return _theme_system_is_dark()

    def _resolve_palette(self):
        pal = dict(_theme_resolve_palette(getattr(self, 'theme_mode', 'light'), self.THEMES,
                                         self._system_is_dark))
        accent = str((getattr(self, 'config', {}) or {}).get('accent_color') or '').strip()
        if accent:
            try:
                pal = _accent.apply_to_palette(pal, accent)
            except ValueError:
                pass
        return pal

    def _current_theme_display_name(self):
        if self.theme_mode == 'system':
            return _THEME_SYSTEM_NAME
        pal = self.THEMES.get(self.theme_mode, self.THEMES['light'])
        return pal.get('name') or self.theme_mode

    def _refresh_theme_selector(self):
        """刷新主题下拉框：系统 + 5 套内置 + 用户主题。"""
        try:
            self._theme_name_map = _theme_display_map(self.THEMES)
            names = list(self._theme_name_map.keys())
            if getattr(self, 'theme_var', None) is not None:
                self.theme_var.set(self._current_theme_display_name())
            if getattr(self, 'theme_combo', None) is not None:
                self.theme_combo['values'] = names
        except Exception:
            pass

    def reload_user_themes(self):
        """重新扫描用户主题目录，保留当前主题选择。"""
        try:
            self._user_themes, self._theme_load_errors = _theme_load_user_themes(self.user_theme_dir)
            self.THEMES = dict(_THEME_PALETTES)
            self.THEMES.update(self._user_themes)
            if self.theme_mode != 'system' and self.theme_mode not in self.THEMES:
                self.theme_mode = 'light'
            self._refresh_theme_selector()
        except Exception:
            pass

    def import_user_theme(self):
        """FR-35：导入 JSON 主题包，校验后复制到 ~/.auto_clicker/themes/。"""
        from tkinter import filedialog
        try:
            path = filedialog.askopenfilename(
                title="导入主题包", filetypes=[("JSON 主题包", JSON_FILE_PATTERN)])
            if not path:
                return
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            pal, errors = _theme_validate_pack(
                data, existing_ids=set(_THEME_PALETTES) | set(self._user_themes))
            if errors or not pal:
                messagebox.showerror("主题包无效", "\n".join(errors or ['未知错误']))
                return
            # L6：显示名也必须唯一，否则下拉框会覆盖已有主题
            used_names = {str(item.get('name') or tid)
                          for tid, item in {**_THEME_PALETTES, **self._user_themes}.items()}
            if str(pal.get('name') or pal['id']) in used_names:
                messagebox.showerror(
                    "主题包无效", "主题显示名与已有主题冲突：%s" % (
                        pal.get('name') or pal['id']))
                return
            os.makedirs(self.user_theme_dir, exist_ok=True)
            dest = os.path.join(self.user_theme_dir, pal['id'] + JSON_EXTENSION)
            with open(dest, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.reload_user_themes()
            self.on_theme_change(pal['id'])
            messagebox.showinfo("主题已导入", "已导入主题：%s" % (pal.get('name') or pal['id']))
        except Exception as e:
            messagebox.showerror("导入失败", str(e))

    def _theme_button_error(self, attr, exc):
        """记录一次按钮重着色错误；同一次运行去重，避免轮询重试刷屏。"""
        errors = getattr(self, '_theme_button_errors', None)
        if errors is None:
            errors = set()
            self._theme_button_errors = errors
        if attr in errors:
            return
        errors.add(attr)
        try:
            self.log_message("按钮 %s 重着色失败: %s: %s" % (
                attr, type(exc).__name__, exc))
        except Exception:
            pass

    def _recolor_action_buttons(self, pal):
        """按语义色重着色操作按钮（TH-02）。"""
        button_colors = (
            ('start_btn', 'success'),
            ('stop_btn', 'danger'),
            ('pause_btn', 'warning'),
            ('test_btn', 'primary'),
            ('set_area_btn', 'muted'),
        )
        for attr, key in button_colors:
            btn = getattr(self, attr, None)
            if not btn:
                continue
            try:
                on_key = pal.get('on_' + key, '#ffffff')
                btn.configure(bg=pal[key], activebackground=self._shade(pal[key]),
                              fg=on_key, activeforeground=on_key)
                controller = getattr(self, '_icon_ui', None)
                if controller is not None and controller.describe(btn) is not None:
                    # 软禁用按钮：缓存「启用态」配色，再按当前禁用状态恢复灰底灰图标。
                    controller.set_soft_base_colors(
                        btn, bg=pal[key], active_bg=self._shade(pal[key]), fg=on_key)
            except Exception as exc:
                self._theme_button_error(attr, exc)
                continue
        # 图标统一由 ButtonIconController 负责：此处只更新按钮语义色，
        # 不再设置 image，避免旧 make_icon 管线与 controller 双写同一按钮。

    # ==================== T08731 按钮图标化（图标 + Tooltip + 点击动画） ====================
    def _install_icon_ui(self):
        """把主窗口内的按钮统一换成图标：去文字、加悬浮提示、加点击缩放反馈。

        只改呈现层：按钮 `text` 仍保留（测试/无障碍/动态状态判断依赖它），
        通过 `compound='none'` 让 Tk 仅绘制图标。PIL 或字体缺失时自动跳过并保留文字。
        """
        try:
            controller = _icon_ui.ButtonIconController(
                self.root,
                self._color,
                self.make_icon,
                dpi_ratio=self._icon_dpi_ratio(),
                tooltip_width=280,
                logger=self.log_message,
            )
            self._icon_ui = controller
            controller.bind_lifecycle()
            controller.iconize_tree(self.root)
            # T08731：底部主操作按钮禁用时不再用 Tk 点阵（暂停/停止图标会糊成网格），
            # 改为灰底灰图标；点击由 controller 拦截，逻辑仍是禁用。
            for attr in ('start_btn', 'pause_btn', 'stop_btn'):
                button = getattr(self, attr, None)
                if button is not None:
                    controller.enable_soft_disable(button)
            self.button_icon_stats = controller.stats()
            self._apply_main_action_sizes()
            self._bind_icon_tooltips()
        except Exception as exc:
            self._icon_ui = None
            self.button_icon_stats = {'iconized': 0, 'unmapped': [], 'failed': []}
            try:
                self.log_message("按钮图标化失败: %s: %s" % (type(exc).__name__, exc))
            except Exception:
                pass

    def _icon_dpi_ratio(self):
        """图标 DPI 比例：按 Tk 实际缩放（96dpi=1.0），与字体 pt→px 的口径一致。"""
        try:
            ratio = float(self.root.winfo_fpixels('1i')) / 96.0
        except Exception:
            ratio = float(getattr(self, '_ui_dpi_ratio', 1.0) or 1.0)
        return max(1.0, min(ratio, 2.0))

    def _ui_px(self, base):
        """把 96dpi 基准的逻辑像素换算为当前 DPI 物理像素。"""
        try:
            return max(1, int(round(float(base) * self._icon_dpi_ratio())))
        except Exception:
            return max(1, int(base))

    def _apply_main_action_sizes(self):
        """图标化后给底部主操作按钮定尺寸（带 image 时 width/height 为像素）。"""
        controller = getattr(self, '_icon_ui', None)
        if controller is None:
            return
        dpi = self._icon_dpi_ratio()
        specs = (('start_btn', 56), ('pause_btn', 52),
                 ('stop_btn', 52), ('test_btn', 52))
        for attr, base_w in specs:
            button = getattr(self, attr, None)
            if button is None or controller.describe(button) is None:
                continue
            try:
                button.configure(width=int(round(base_w * dpi)),
                                 height=int(round(40 * dpi)))
            except Exception:
                pass
        # 规则页「设置区域」是行内次操作，图标化后仅剩 18px 图标，
        # 固定为 34×30 保证可点击面积（T08731 视觉复核）。
        area_btn = getattr(self, 'set_area_btn', None)
        if area_btn is not None and controller.describe(area_btn) is not None:
            try:
                area_btn.configure(width=int(round(34 * dpi)),
                                   height=int(round(30 * dpi)))
            except Exception:
                pass

    def _bind_icon_tooltips(self):
        """导航标题与快捷键提示也支持悬浮说明（非按钮，不参与图标化）。"""
        controller = getattr(self, '_icon_ui', None)
        if controller is None:
            return
        pairs = (
            (getattr(self, '_nav_title_label', None), 'AutoClicker',
             '桌面自动点击工具；左侧图标依次为运行台、规则、记录、设置'),
            (getattr(self, '_nav_hint_label', None), '快捷键',
             'F6 启动/停止 · F8 或 Esc 紧急停止'),
        )
        for widget, title, description in pairs:
            if widget is None:
                continue
            try:
                controller.bind_tooltip(widget, title, description)
            except Exception:
                pass

    def _iconize_toplevel(self, top):
        """为指定弹窗内的按钮补图标并刷新覆盖率统计。"""
        controller = getattr(self, '_icon_ui', None)
        if controller is None:
            return
        try:
            if not top.winfo_exists():
                return
            controller.iconize_tree(top)
            self.button_icon_stats = controller.stats()
        except Exception:
            pass

    def _icon_button_size(self, button, fallback):
        """取按钮已登记的图标像素尺寸，保证主题重着色不改变图标大小。"""
        controller = getattr(self, '_icon_ui', None)
        if controller is not None:
            info = controller.describe(button)
            if info:
                return info['size']
        return fallback

    def _recolor_button_icons(self, widgets=None):
        """主题/强调色/导航选中态变化后按最新语义色重渲染图标。"""
        controller = getattr(self, '_icon_ui', None)
        if controller is None:
            return
        try:
            controller.recolor(widgets)
        except Exception as exc:
            try:
                self.log_message("按钮图标重着色失败: %s: %s" % (
                    type(exc).__name__, exc))
            except Exception:
                pass

    def _setup_keyboard_nav(self):
        """T06161：主操作按钮纳入 Tab 序，Enter 激活当前焦点按钮。"""
        for attr in ('start_btn', 'pause_btn', 'stop_btn', 'test_btn', 'set_area_btn'):
            widget = getattr(self, attr, None)
            if widget is None:
                continue
            try:
                widget.configure(takefocus=True)
            except Exception:
                pass
        try:
            self.root.bind(EVENT_RETURN, self._on_keyboard_activate, add='+')
        except Exception:
            pass

    def _on_keyboard_activate(self, event=None):
        """焦点在按钮上时 Enter=点击；输入框/下拉框中不拦截 Enter。"""
        try:
            focus = self.root.focus_get()
            if focus is None:
                return None
            if isinstance(focus, (tk.Entry, tk.Text, ttk.Entry, ttk.Combobox)):
                return None
            controller = getattr(self, '_icon_ui', None)
            if controller is not None and hasattr(controller, 'is_soft_disabled'):
                if controller.is_soft_disabled(focus):
                    return None
            state = str(focus.cget('state')) if 'state' in focus.keys() else ''
            if state == 'disabled':
                return None
            invoke = getattr(focus, 'invoke', None)
            if callable(invoke):
                invoke()
                return 'break'
        except Exception:
            pass
        return None

    def _apply_ttk_theme_styles(self, pal):
        """TH-01/TH-02：把语义调色板落到 ttk 全局样式，深色主题不能只改变量。

        基底固定为 clam（窗口映射前一次性设置），因为它支持 ttk 颜色选项；
        Windows vista 主题会忽略多数颜色，且运行时切 theme_use 会造成秒级卡顿。
        """
        try:
            style = ttk.Style(self.root)
            # AC-10：基底主题只在窗口映射前固定一次；运行时不再切 theme_use。
            self._pin_ttk_base_theme()
            common = {
                'TFrame': {'background': pal['bg']},
                'TLabelframe': {'background': pal['bg'], 'foreground': pal['fg'],
                                'bordercolor': pal['border']},
                'TLabelframe.Label': {'background': pal['bg'], 'foreground': pal['fg']},
                'TLabel': {'background': pal['bg'], 'foreground': pal['fg']},
                'TButton': {'background': pal['surface'], 'foreground': pal['fg'],
                            'bordercolor': pal['border']},
                'TEntry': {'fieldbackground': pal['surface'], 'foreground': pal['fg'],
                           'insertcolor': pal['fg'], 'bordercolor': pal['border']},
                'TCombobox': {'fieldbackground': pal['surface'], 'foreground': pal['fg'],
                              'background': pal['surface'], 'arrowcolor': pal['fg'],
                              'bordercolor': pal['border'],
                              'selectbackground': pal['primary'],
                              'selectforeground': pal['on_primary']},
                'TCheckbutton': {'background': pal['bg'], 'foreground': pal['fg'],
                                 'indicatorbackground': pal['surface'],
                                 'indicatorforeground': pal['fg'],
                                 'bordercolor': pal['border']},
                'TRadiobutton': {'background': pal['bg'], 'foreground': pal['fg'],
                                 'indicatorbackground': pal['surface'],
                                 'bordercolor': pal['border']},
                'TScale': {'background': pal['bg'], 'troughcolor': pal['surface'],
                           'bordercolor': pal['border']},
                'TProgressbar': {'background': pal['primary'], 'troughcolor': pal['surface'],
                                 'bordercolor': pal['border']},
                'TScrollbar': {'background': pal['surface'], 'troughcolor': pal['bg'],
                               'arrowcolor': pal['fg'], 'bordercolor': pal['border'],
                               'darkcolor': pal['surface'], 'lightcolor': pal['bg']},
                'Vertical.TScrollbar': {'background': pal['surface'], 'troughcolor': pal['bg'],
                                        'arrowcolor': pal['fg'], 'bordercolor': pal['border'],
                                        'darkcolor': pal['surface'], 'lightcolor': pal['bg']},
                'Horizontal.TScrollbar': {'background': pal['surface'], 'troughcolor': pal['bg'],
                                          'arrowcolor': pal['fg'], 'bordercolor': pal['border'],
                                          'darkcolor': pal['surface'], 'lightcolor': pal['bg']},
                'Treeview': {'background': pal['surface'], 'fieldbackground': pal['surface'],
                             'foreground': pal['fg'], 'bordercolor': pal['border']},
                'Treeview.Heading': {'background': pal['bg'], 'foreground': pal['fg']},
            }
            for name, opts in common.items():
                try:
                    style.configure(name, **opts)
                except Exception:
                    pass
            try:
                style.configure('Error.TEntry', fieldbackground=pal['surface_alt'],
                                foreground=pal['danger'], bordercolor=pal['danger'],
                                insertcolor=pal['danger'])
            except Exception:
                pass
            for name, opts in (
                ('TCombobox', {'fieldbackground': [('readonly', pal['surface'])],
                               'foreground': [('readonly', pal['fg'])],
                               'background': [('readonly', pal['surface'])],
                               'arrowcolor': [('readonly', pal['fg'])]}),
                ('TEntry', {'bordercolor': [('focus', pal['focus'])],
                            'fieldbackground': [('disabled', pal['surface'])]}),
                ('TCheckbutton', {'background': [('active', pal['bg'])],
                                  'foreground': [('active', pal['fg'])]}),
                ('TButton', {'background': [('active', pal['bg'])],
                             'foreground': [('active', pal['fg'])],
                             'bordercolor': [('focus', pal['focus']),
                                             ('active', pal['focus'])]}),
            ):
                try:
                    style.map(name, **opts)
                except Exception:
                    pass
        except Exception:
            pass

    def _recolor_semantic_labels(self, pal):
        """TH-02：主题切换后同步语义色标签/画布，避免残留上一主题的硬编码色。"""
        try:
            status_key = 'success' if getattr(self, 'is_running', False) else 'muted'
            pairs = (
                ('status_text_label', status_key),
                ('sb_status_label', status_key),
                ('sb_success_label', 'success'),
                ('sb_fail_label', 'danger'),
                ('sb_runtime_label', 'primary'),
                ('sb_countdown_label', 'muted'),
                ('area_label', 'primary'),
                ('next_click_label', 'primary'),
                ('click_count_label', 'success'),
                ('mouse_speed_label', 'primary'),
                ('today_clicks_label', 'text'),
                ('today_rate_label', 'success'),
                ('today_runs_label', 'primary'),
                ('run_last_label', 'muted'),
                ('run_summary_label', 'muted'),
                ('run_next_label', 'primary'),
                ('run_error_label', 'danger'),
                ('run_state_label', self._ring_color_key()),
                ('run_state_detail_label', self._ring_color_key()),
            )
            for attr, key in pairs:
                widget = getattr(self, attr, None)
                if widget is not None:
                    try:
                        widget.configure(foreground=pal[key])
                    except Exception:
                        pass
            canvas = getattr(self, 'main_canvas', None)
            if canvas is not None:
                canvas.configure(bg=pal['bg'], highlightbackground=pal['bg'])
            for page_canvas in getattr(self, '_page_canvases', {}).values():
                try:
                    page_canvas.configure(bg=pal['bg'], highlightbackground=pal['bg'])
                except Exception:
                    pass
            indicator = getattr(self, 'status_indicator', None)
            if indicator is not None:
                indicator.configure(bg=pal['bg'])
        except Exception:
            pass

    def _on_main_mousewheel(self, event):
        """主内容区滚轮滚动（720p/高 DPI 下底部控件依赖滚动到达）。

        边界：指针不在主画布内、或事件来自日志框时不接管，避免抢走日志/输入框自身滚动。
        """
        try:
            c = getattr(self, 'main_canvas', None)
            if c is None or not c.winfo_ismapped():
                return
            widget = getattr(event, 'widget', None)
            log = getattr(self, 'log_text', None)
            if log is not None and widget is not None and str(widget).startswith(str(log)):
                return
            px, py = self.root.winfo_pointerxy()
            cx, cy = c.winfo_rootx(), c.winfo_rooty()
            cw, ch = c.winfo_width(), c.winfo_height()
            if not (cx <= px <= cx + cw and cy <= py <= cy + ch):
                return
            num = getattr(event, 'num', None)
            if num == 4:
                direction = -1
            elif num == 5:
                direction = 1
            else:
                direction = -1 if getattr(event, 'delta', 0) > 0 else 1
            c.yview_scroll(direction * 3, 'units')
        except Exception:
            pass

    def _bind_main_mousewheel(self):
        for seq in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            try:
                self.root.bind_all(seq, self._on_main_mousewheel, add='+')
            except Exception:
                pass

    def _create_page(self, host, key, padding=14):
        """创建可切换页面容器（FR-24）：独立滚动，切换只 tkraise。"""
        holder = ttk.Frame(host)
        holder.grid(row=0, column=0, sticky='nsew')
        canvas = tk.Canvas(holder, highlightthickness=0)
        scrollbar = ttk.Scrollbar(holder, orient='vertical', command=canvas.yview)
        body = ttk.Frame(canvas, padding=padding)
        window = canvas.create_window((0, 0), window=body, anchor='nw')
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        body.bind(EVENT_CONFIGURE, lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind(EVENT_CONFIGURE, lambda e: canvas.itemconfig(window, width=e.width))
        canvas.bind('<Enter>', lambda e, c=canvas: setattr(self, 'main_canvas', c))
        self._page_holders[key] = holder
        self._page_canvases[key] = canvas
        self._page_frames[key] = body
        return body

    def _show_page(self, key):
        """切换左侧导航页面；控件实例与配置状态保持不变。"""
        holder = getattr(self, '_page_holders', {}).get(key)
        if holder is None:
            return
        try:
            holder.tkraise()
            self._active_page = key
            self.main_canvas = self._page_canvases.get(key, self.main_canvas)
            self.main_canvas.yview_moveto(0)
            self._refresh_nav_styles()
            if key == 'run' and hasattr(self, 'run_summary_label'):
                self.run_summary_label.config(text=self._run_summary_text())
                self.refresh_run_dashboard()
            if key == 'settings' and not getattr(self, '_diagnostics_report', None):
                self.root.after(100, self.refresh_diagnostics)
        except Exception:
            pass

    def _refresh_nav_styles(self):
        """按当前主题高亮导航项。"""
        try:
            pal = self._resolve_palette()
            active = getattr(self, '_active_page', 'run')
            for key, btn in getattr(self, 'nav_buttons', {}).items():
                selected = key == active
                btn.configure(
                    bg=pal['primary'] if selected else pal['surface'],
                    fg=pal['on_primary'] if selected else pal['text'],
                    activebackground=pal['primary_hover'] if selected else pal['surface_alt'],
                    activeforeground=pal['on_primary'] if selected else pal['text'],
                )
            # 图标颜色跟随导航 fg（选中态反白），避免选中项图标仍是深色。
            self._recolor_button_icons(list(getattr(self, 'nav_buttons', {}).values()))
        except Exception:
            pass

    def on_ui_mode_change(self):
        """FR-25：切换简单/高级模式，立即持久化，不触碰任何参数。"""
        mode = self.ui_mode_var.get()
        if mode not in ('simple', 'advanced'):
            mode = 'simple'
        self.config['ui_mode'] = mode
        self._apply_ui_mode()
        try:
            self.save_config()
        except Exception as e:
            print(MSG_SAVE_CONFIG_FAILED + str(e))
        try:
            self.log_message("界面模式：%s" % ("高级" if mode == 'advanced' else "简单"))
        except Exception:
            pass

    def _compute_compact_layout(self):
        """按「逻辑像素高度」判定紧凑布局，而不是物理像素。

        660×480 是 96dpi 基准；125%~200% 下物理高度变为 600~960，但逻辑高度
        仍是 480。旧实现直接比较物理高度，会在 175%/200% 误判为非紧凑，
        设置页 2×2 被裁切且不再回退。
        """
        try:
            height = int(self.root.winfo_height())
        except Exception:
            height = 0
        if height <= 1:
            height = int(getattr(self, '_window_h', 720) or 720)
        try:
            ratio = max(1.0, min(float(getattr(self, '_ui_dpi_ratio', 1.0)), 2.0))
        except (TypeError, ValueError):
            ratio = 1.0
        return (height / ratio) <= 760

    def _on_root_configure(self, event=None):
        """主窗口尺寸变化后防抖重算紧凑布局；忽略子控件的 Configure。"""
        if event is not None and getattr(event, 'widget', None) is not self.root:
            return
        after_id = getattr(self, '_compact_layout_after_id', None)
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        try:
            self._compact_layout_after_id = self.root.after(80, self._recompute_compact_layout)
        except Exception:
            self._compact_layout_after_id = None

    def _recompute_compact_layout(self):
        self._compact_layout_after_id = None
        self._apply_compact_layout()

    def _apply_compact_layout(self, force=False):
        """按当前紧凑状态重排设置卡片、运行台规则入口、宏目录与日志。"""
        compact = self._compute_compact_layout()
        if not force and compact == getattr(self, '_compact_layout', None):
            return
        self._compact_layout = compact
        self._layout_settings_cards(compact)
        self._layout_compact_rules_button(compact)
        self._layout_compact_macro_dir(compact)
        self._restore_auto_collapsed_log(compact)

    def _layout_compact_rules_button(self, compact):
        rules_btn = getattr(self, 'run_rules_btn', None)
        if rules_btn is None:
            return
        try:
            if compact:
                rules_btn.pack_forget()
            elif not rules_btn.winfo_ismapped():
                kwargs = {'side': tk.LEFT}
                diag_btn = getattr(self, 'run_diag_btn', None)
                if diag_btn is not None and diag_btn.winfo_manager() == 'pack':
                    kwargs['before'] = diag_btn
                rules_btn.pack(**kwargs)
        except Exception:
            pass

    def _layout_compact_macro_dir(self, compact):
        macro_dir = getattr(self, 'macro_dir_label', None)
        if macro_dir is None:
            return
        try:
            if compact:
                macro_dir.pack_forget()
            elif not macro_dir.winfo_ismapped():
                macro_dir.pack(side=tk.LEFT)
        except Exception:
            pass

    def _restore_auto_collapsed_log(self, compact):
        # 只展开由紧凑布局自动折叠的日志；用户手动收起的不强行展开。
        if (not compact and getattr(self, '_log_collapsed', False)
                and getattr(self, '_log_auto_collapsed', False)):
            try:
                self.toggle_log_collapse(auto=True)
            except Exception:
                pass

    def _layout_settings_cards(self, compact):
        """设置页四卡：紧凑单列，非紧凑恢复 2×2（可随窗口最大化实时切换）。"""
        cards = getattr(self, '_settings_cards', None)
        if not cards or not hasattr(self, 'settings_grid'):
            return
        try:
            if compact:
                for idx, card in enumerate(cards):
                    card.grid_configure(row=idx, column=0, sticky='ew',
                                        padx=0, pady=(0, 4))
                self.settings_grid.grid_columnconfigure(0, weight=1, uniform='')
                self.settings_grid.grid_columnconfigure(1, weight=0, uniform='')
            else:
                positions = ((0, 0), (0, 1), (1, 0), (1, 1))
                pads = (((0, 4), (0, 4)), (0, (0, 4)), ((0, 4), 0), (0, 0))
                for card, (row, col), pad in zip(cards, positions, pads):
                    px, py = pad if isinstance(pad, tuple) else (pad, 0)
                    card.grid_configure(row=row, column=col, sticky='nsew',
                                        padx=px, pady=py)
                self.settings_grid.grid_columnconfigure(0, weight=1, uniform='settings')
                self.settings_grid.grid_columnconfigure(1, weight=1, uniform='settings')
        except Exception:
            pass

    def _apply_ui_mode(self):
        """Simple 只露出新手必需项；Advanced 恢复全部控件。"""
        mode = self.config.get('ui_mode', 'simple')
        advanced = mode == 'advanced'
        try:
            self.ui_mode_var.set(mode)
            if advanced:
                self.p1_card.pack(fill=tk.X, pady=(0, 15), after=self.safety_card)
                self.p1b_card.pack(fill=tk.X, pady=(0, 15), after=self.p1_card)
                self.target_container.pack(fill=tk.X, pady=(0, 8),
                                           after=self.countdown_container)
                self.motion_frame.pack(fill=tk.X, after=self.prevent_sleep_check)
                self.failsafe_check.pack(anchor=tk.W, after=self.duration_container)
                self.close_tray_check.pack(anchor=tk.W, pady=(4, 0),
                                           after=self.failsafe_check)
            else:
                self.p1_card.pack_forget()
                self.p1b_card.pack_forget()
                self.target_container.pack_forget()
                self.motion_frame.pack_forget()
                self.failsafe_check.pack_forget()
                self.close_tray_check.pack_forget()
            records_btn = getattr(self, 'nav_buttons', {}).get('records')
            settings_btn = getattr(self, 'nav_buttons', {}).get('settings')
            if records_btn is not None:
                if advanced:
                    if settings_btn is not None:
                        records_btn.pack(fill=tk.X, pady=2, before=settings_btn)
                    else:
                        records_btn.pack(fill=tk.X, pady=2)
                else:
                    records_btn.pack_forget()
                    if getattr(self, '_active_page', 'run') == 'records':
                        self._show_page('run')
            self._refresh_nav_styles()
        except Exception as e:
            print("应用界面模式失败: %s" % e)

    def _on_records_resize(self, event=None):
        """T06164：记录页宽度变化后防抖重排，避免 Configure 风暴。"""
        after_id = getattr(self, '_records_layout_after_id', None)
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        try:
            self._records_layout_after_id = self.root.after(
                50, self._layout_records_page)
        except Exception:
            self._records_layout_after_id = None

    def _layout_records_page(self):
        """记录页响应式布局：内容宽足够才两栏，否则上下堆叠。

        两栏的实际请求宽由历史卡与宏卡共同决定。默认 1000/921 窗口下
        历史摘要和宏按钮曾把请求宽撑到 1217px，导致宏控件被裁掉；这里
        以实测请求宽 + 安全余量作为断点，而不是用固定窗口宽猜测。
        """
        self._records_layout_after_id = None
        if not all(hasattr(self, name) for name in (
                'records_top', 'history_holder', 'macro_holder',
                'history_card', 'macro_card')):
            return
        try:
            width = int(self.records_top.winfo_width())
        except Exception:
            return
        if width <= 1:
            return
        required = (self.history_card.winfo_reqwidth()
                    + self.macro_card.winfo_reqwidth() + 18)
        # 330（历史卡最小宽）+ 约 680（宏卡请求宽）+ 间距的保守下限；
        # 请求宽更大时自动抬高断点，避免宽屏边界上再次挤压宏卡。
        two_col_min = max(1040, required)
        mode = 'two_col' if width >= two_col_min else 'stack'
        if mode == self._records_layout_mode:
            return
        if mode == 'two_col':
            self.records_top.grid_columnconfigure(0, weight=0, minsize=330)
            self.records_top.grid_columnconfigure(1, weight=1)
            self.records_top.grid_rowconfigure(0, weight=1)
            self.records_top.grid_rowconfigure(1, weight=0)
            self.history_holder.grid(
                row=0, column=0, sticky='nsew', padx=(0, 10), pady=0)
            self.macro_holder.grid(
                row=0, column=1, sticky='nsew', padx=0, pady=0)
        else:
            self.records_top.grid_columnconfigure(0, weight=1, minsize=0)
            self.records_top.grid_columnconfigure(1, weight=0)
            self.records_top.grid_rowconfigure(0, weight=0)
            self.records_top.grid_rowconfigure(1, weight=0)
            self.history_holder.grid(
                row=0, column=0, sticky='ew', padx=0, pady=0)
            self.macro_holder.grid(
                row=1, column=0, sticky='ew', padx=0, pady=(10, 0))
        self._records_layout_mode = mode

    def _run_summary_text(self):
        """运行台配置摘要（只读，避免与规则页控件状态不同步）。"""
        try:
            mode_key = self.config.get('click_mode', 'random')
            mode = getattr(self, 'mode_map', {}).get(mode_key, mode_key)
            unit = self.config.get('interval_unit', 's')
            interval = self.config.get('interval_seconds', 10)
            limit = self.config.get('click_limit', 0) or '无限'
            duration = self.config.get('duration_limit', 0) or '无限'
            sleep = '开' if self.config.get('prevent_sleep', False) else '关'
            return ("间隔：%s %s    模式：%s    次数上限：%s    时长上限：%s 分钟\n"
                    "会话保持：%s    多点位：%s" % (
                        interval, unit, mode, limit, duration, sleep,
                        '开' if self.config.get('use_multi_points', False) else '关'))
        except Exception:
            return "当前配置读取失败，请到「规则」页检查。"

    def _run_metric(self, parent, row, column, title, value_var, color):
        box = ttk.Frame(parent)
        box.grid(row=row, column=column, sticky=tk.EW, padx=(0, 8), pady=(0, 8))
        ttk.Label(box, text=title, font=('微软雅黑', 8),
                  foreground=self._color('muted')).pack(anchor=tk.W)
        label = ttk.Label(box, textvariable=value_var,
                          font=('微软雅黑', 15, 'bold'), foreground=color)
        label.pack(anchor=tk.W, pady=(2, 0))
        return label

    def _ring_color_key(self):
        return {
            'running': 'success',
            'countdown': 'primary',
            'abnormal': 'danger',
            'paused': 'warning',
        }.get(getattr(self, '_ring_state', 'stopped'), 'muted')

    def _draw_run_ring(self):
        """绘制状态环：倒计时按剩余比例收缩，运行中满环，停止为中性灰。"""
        canvas = getattr(self, 'run_ring_canvas', None)
        if canvas is None:
            return
        try:
            pal = self._current_palette
            color = pal.get(self._ring_color_key(), pal['muted'])
            canvas.configure(bg=pal['surface'])
            frame = getattr(self, 'run_ring_frame', None)
            if frame is not None:
                frame.configure(bg=pal['surface'])
            canvas.delete('all')
            canvas.create_oval(10, 10, 166, 166, outline=pal['surface_alt'], width=10)
            progress = max(0.0, min(1.0, float(getattr(self, '_ring_progress', 0.0))))
            if progress >= 0.999:
                canvas.create_oval(10, 10, 166, 166, outline=color, width=10)
            elif progress > 0:
                canvas.create_arc(10, 10, 166, 166, start=90,
                                  extent=-360.0 * progress, style='arc',
                                  outline=color, width=10)
            canvas.create_text(88, 63, text=str(self._ring_headline),
                               font=('微软雅黑', 15, 'bold'), fill=pal['text'])
            canvas.create_text(88, 102, text=str(self._ring_subtext),
                               font=('微软雅黑', 12, 'bold'), fill=color)
            canvas.create_text(88, 139, text="F6 启停 · F8/Esc 急停",
                               font=('微软雅黑', 8), fill=pal['muted'])
        except Exception:
            pass

    def _show_run_error(self, reason=''):
        label = getattr(self, 'run_error_label', None)
        if label is None:
            return
        reason = str(reason or '').strip()
        if reason:
            self.run_error_var.set("原因：" + reason)
            try:
                label.pack(anchor=tk.W, pady=(4, 0), before=self.run_actions)
            except Exception:
                pass
        else:
            try:
                label.pack_forget()
            except Exception:
                pass
        try:
            if reason:
                self.run_diag_btn.pack(side=tk.LEFT, padx=(8, 0))
            else:
                self.run_diag_btn.pack_forget()
        except Exception:
            pass

    def _set_run_ring(self, state, headline=None, subtext=None, progress=None,
                      detail=None, reason=''):
        """统一刷新状态环、状态大字、原因和诊断入口。"""
        if not hasattr(self, 'run_ring_canvas'):
            return
        self._ring_state = state
        if headline is not None:
            self._ring_headline = str(headline)
        if subtext is not None:
            self._ring_subtext = str(subtext)
        if progress is not None:
            self._ring_progress = max(0.0, min(1.0, float(progress)))
        elif state in ('running', 'abnormal', 'paused'):
            self._ring_progress = 1.0
        elif state == 'stopped':
            self._ring_progress = 0.0
        if detail is not None:
            self.run_state_detail_var.set(str(detail))
        color_key = self._ring_color_key()
        try:
            self.run_state_label.config(
                text=str(self._ring_headline), foreground=self._color(color_key))
            self.run_state_detail_label.config(
                foreground=self._color('muted' if state == 'stopped' else color_key))
        except Exception:
            pass
        self._show_run_error(reason if state == 'abnormal' else '')
        if state == 'abnormal':
            self._last_abnormal_reason = str(reason or '')
        self._draw_run_ring()
        self._refresh_run_metrics()

    def _update_run_detail(self):
        if not hasattr(self, 'run_state_detail_var'):
            return
        state = getattr(self, '_ring_state', 'stopped')
        if state == 'running':
            elapsed = max(0, int(time.time() - getattr(self, 'start_time', time.time())))
            mm, ss = elapsed // 60, elapsed % 60
            self._ring_subtext = "%02d:%02d" % (mm, ss)
            self.run_state_detail_var.set(
                "已运行 %02d:%02d · 本次点击 %d 次" % (
                    mm, ss, getattr(self, 'click_count', 0)))
            self._draw_run_ring()
        elif state == 'abnormal':
            self.run_state_detail_var.set(
                MSG_CLICK_THREAD_RUNNING if self.is_running else MSG_VIEW_DIAGNOSTICS)
        elif state == 'paused':
            self.run_state_detail_var.set(
                "已暂停 · 计数保留 %d 次；继续后从下一周期执行" % getattr(self, 'click_count', 0))
        elif state == 'countdown':
            # 倒计时由 _set_run_countdown 逐 100ms 刷新，避免这里覆盖小数秒
            pass
        else:
            self.run_state_detail_var.set("等待开始")

    def _ring_countdown(self, text):
        self._ring_state = 'countdown'
        self._ring_headline = '倒计时'
        self._ring_subtext = text.replace('后启动', '')
        try:
            self.run_state_detail_var.set("准备启动")
        except Exception:
            pass

    def _ring_running(self):
        self._ring_state = 'running'
        self._ring_headline = '运行中'
        self._ring_progress = 1.0
        self._last_abnormal_reason = ''
        try:
            self.sb_countdown_label.config(text="--")
        except Exception:
            pass
        self._update_run_detail()

    def _ring_abnormal(self):
        self._ring_state = 'abnormal'
        self._ring_headline = '异常'
        self._ring_subtext = '查看诊断'
        self._ring_progress = 1.0
        try:
            self.sb_countdown_label.config(text="--")
            self.countdown_bar['value'] = 0
        except Exception:
            pass
        try:
            self.run_state_detail_var.set(
                MSG_CLICK_THREAD_RUNNING
                if self.is_running else MSG_VIEW_DIAGNOSTICS)
        except Exception:
            pass

    def _ring_paused(self):
        self._ring_state = 'paused'
        self._ring_headline = '已暂停'
        self._ring_subtext = '计数保留'
        self._ring_progress = 1.0
        try:
            self.run_state_detail_var.set("继续后从下一周期执行")
        except Exception:
            pass

    def _ring_stopped(self):
        if not getattr(self, 'input_ok', True):
            self._ring_state = 'abnormal'
            self._ring_headline = '异常'
            self._ring_subtext = '输入不可用'
            self._last_abnormal_reason = getattr(
                self, 'input_reason', MSG_INPUT_BACKEND_UNAVAILABLE)
            try:
                self.run_state_detail_var.set("输入不可用，启动已禁用")
            except Exception:
                pass
            return
        self._ring_state = 'stopped'
        self._ring_headline = '已停止'
        self._ring_subtext = '等待开始'
        self._ring_progress = 0.0
        self._last_abnormal_reason = ''
        try:
            self.run_state_detail_var.set("等待开始")
        except Exception:
            pass

    def _sync_run_ring_from_status(self, text):
        text = str(text or '').strip()
        if not hasattr(self, 'run_ring_canvas'):
            return
        if '秒后启动' in text:
            self._ring_countdown(text)
        elif text == '运行中':
            self._ring_running()
        elif text.startswith('异常'):
            self._ring_abnormal()
        elif text == '已暂停':
            self._ring_paused()
        elif text == '已停止':
            self._ring_stopped()
        else:
            self._ring_state = 'running'
            self._ring_headline = text or '运行中'
        try:
            self.run_state_detail_label.config(
                foreground=self._color('muted' if self._ring_state == 'stopped'
                                       else self._ring_color_key()))
        except Exception:
            pass
        self._show_run_error(
            self._last_abnormal_reason if self._ring_state == 'abnormal' else '')
        self._draw_run_ring()
        self._refresh_run_metrics()

    def _set_run_countdown(self, remaining, total):
        """倒计时 100ms 刷新；剩余时间用单调时钟计算，显示误差 <200ms。"""
        if not hasattr(self, 'run_ring_canvas') or not getattr(self, 'is_running', False):
            return
        total = max(0.001, float(total))
        remaining = max(0.0, float(remaining))
        fraction = max(0.0, min(1.0, remaining / total))
        self._ring_state = 'countdown'
        self._ring_headline = '倒计时'
        self._ring_subtext = "%.1fs" % remaining
        self._ring_progress = fraction
        self.run_state_detail_var.set("剩余 %.1f 秒后开始" % remaining)
        try:
            self.run_state_label.config(text="倒计时", foreground=self._color('primary'))
            self.run_state_detail_label.config(foreground=self._color('primary'))
        except Exception:
            pass
        try:
            self.countdown_bar['value'] = int((1.0 - fraction) * 100)
            self.sb_countdown_label.config(text="%.1fs" % remaining)
        except Exception:
            pass
        self._show_run_error('')
        self._draw_run_ring()

    def _refresh_next_plan(self):
        label = getattr(self, 'run_next_label', None)
        if label is None:
            return
        try:
            enabled = self._schedule_settings()[0]
            if enabled:
                label.config(text="下次计划：%s" % self._schedule_next_text())
            else:
                label.config(text="下次计划：未启用（按 F6 手动启动）")
        except Exception:
            label.config(text="下次计划：读取失败")

    def _refresh_run_metrics(self):
        """今日统计由已落盘基线加正在运行的当前会话组成（不提前写盘）。"""
        if not hasattr(self, 'today_clicks_var'):
            return
        try:
            runtime = 0.0
            if self.is_running:
                runtime = max(0.0, time.time() - getattr(self, 'start_time', time.time()))
            view = _dashboard.merge_session(
                self.daily_stats,
                click_count=getattr(self, 'click_count', 0),
                success_count=getattr(self, 'success_count', 0),
                fail_count=getattr(self, 'fail_count', 0),
                exception_count=getattr(self, 'exception_count', 0),
                runtime_seconds=runtime,
                running=bool(self.is_running),
            )
            self.daily_stats = _dashboard.normalize(self.daily_stats)
            self.today_clicks_var.set(str(view['click_count']))
            self.today_rate_var.set(_dashboard.success_rate_text(view))
            self.today_runs_var.set(str(view['run_count']))
            self.run_summary_label.config(text=self._run_summary_text())
            last = self.last_run_stats if self.last_run_stats.get('timestamp') else {}
            self.run_last_label.config(text=_dashboard.last_run_text(last))
            enabled = bool(getattr(self, 'prevent_sleep_var', None) and
                           self.prevent_sleep_var.get())
            if hasattr(self, 'run_session_check'):
                self.run_session_check.config(text="开" if enabled else "关")
            self._refresh_next_plan()
        except Exception:
            pass

    def refresh_run_dashboard(self):
        """供页面切换/主题刷新/冒烟测试调用的统一刷新入口。"""
        if not hasattr(self, 'run_ring_canvas'):
            return
        if self.is_running:
            if self._ring_state == 'countdown':
                self._refresh_run_metrics()
                return
            if self._last_abnormal_reason:
                self._set_run_ring('abnormal', '异常', '查看诊断',
                                   detail=MSG_VIEW_DIAGNOSTICS,
                                   reason=self._last_abnormal_reason)
            else:
                self._set_run_ring('running', '运行中', '00:00',
                                   progress=1.0)
                self._update_run_detail()
        elif not getattr(self, 'input_ok', True):
            self._set_run_ring('abnormal', '异常', '输入不可用',
                               detail=getattr(self, 'input_reason', MSG_INPUT_BACKEND_UNAVAILABLE),
                               reason=getattr(self, 'input_reason', MSG_INPUT_BACKEND_UNAVAILABLE))
        else:
            self._set_run_ring('stopped', '已停止', '等待开始', progress=0.0,
                               detail="等待开始")
        self._refresh_run_metrics()

    def _open_run_diagnostics(self):
        try:
            self.show_diagnostics_window()
        except Exception as e:
            self.log_message("打开诊断中心失败: " + str(e))

    def _record_daily_run(self, run=None):
        """一次运行结束后累加今日统计；失败只记日志，不影响停止流程。"""
        if self._daily_run_recorded:
            return
        self._daily_run_recorded = True
        try:
            self.daily_stats = _dashboard.record_run(
                self.daily_stats, run or self.last_run_stats)
            self.daily_stats = _dashboard.save(self.daily_stats_file, self.daily_stats)
            # M6：后台点击线程只落盘，Tk 刷新统一回到主线程队列
            self._ui(self._refresh_run_metrics)
        except Exception as e:
            try:
                self.log_message("保存今日统计失败: " + str(e))
            except Exception:
                pass
        try:
            self.run_history = _history.append_run(
                self.run_history, run or self.last_run_stats)
            self.run_history = _history.save(self.run_history_file, self.run_history)
            self._ui(self.refresh_run_history)
        except Exception as e:
            try:
                self.log_message("保存运行历史失败: " + str(e))
            except Exception:
                pass

    def refresh_run_history(self):
        """T06155：刷新历史摘要与双趋势线（成功率/时长）。"""
        try:
            self.run_history = _history.normalize(self.run_history)
            text = _history.summary_text(self.run_history)
            if getattr(self, 'history_summary_var', None) is not None:
                self.history_summary_var.set(text)
            points = _history.trend_points(self.run_history)
            self._draw_history_trend(points)
            if getattr(self, 'history_empty_label', None) is not None:
                if points:
                    self.history_empty_label.pack_forget()
                else:
                    self.history_empty_label.pack(anchor=tk.W)
        except Exception as exc:
            try:
                self.log_message("刷新运行历史失败：" + str(exc))
            except Exception:
                pass

    def _on_history_canvas_resize(self, event=None):
        """M10：窗口缩放后防抖重绘趋势图。"""
        if event is not None and getattr(event, 'width', 1) <= 1:
            return
        after_id = getattr(self, '_history_draw_after_id', None)
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        try:
            self._history_draw_after_id = self.root.after(
                80, self._redraw_history_trend)
        except Exception:
            self._history_draw_after_id = None

    def _redraw_history_trend(self):
        self._history_draw_after_id = None
        try:
            self._draw_history_trend(_history.trend_points(self.run_history))
        except Exception:
            pass

    def _on_mp_canvas_resize(self, event=None):
        """M10：多点路径画布缩放后防抖重绘。"""
        if event is not None and getattr(event, 'width', 1) <= 1:
            return
        after_id = getattr(self, '_mp_draw_after_id', None)
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        try:
            self._mp_draw_after_id = self.root.after(
                80, self._redraw_mp_preview)
        except Exception:
            self._mp_draw_after_id = None

    def _redraw_mp_preview(self):
        self._mp_draw_after_id = None
        try:
            self._draw_multi_point_preview()
        except Exception:
            pass

    def _draw_history_trend(self, points):
        canvas = getattr(self, 'history_canvas', None)
        if canvas is None:
            return
        try:
            canvas.delete('all')
            width = int(canvas.winfo_width())
            height = int(canvas.winfo_height())
            if width <= 1:
                width = 720
            if height <= 1:
                height = 96
            width = max(240, width)
            height = max(60, height)
            pad_l, pad_r, pad_t, pad_b = 34, 12, 10, 18
            graph_w = max(1, width - pad_l - pad_r)
            graph_h = max(1, height - pad_t - pad_b)
            pal = self._current_palette
            canvas.configure(bg=pal['surface'])
            canvas.create_line(pad_l, pad_t, pad_l, pad_t + graph_h,
                               fill=pal['muted'], width=1)
            canvas.create_line(pad_l, pad_t + graph_h, pad_l + graph_w, pad_t + graph_h,
                               fill=pal['muted'], width=1)
            # 两条线各自按本序列最大值归一；图例在顶部，不画额外交互。
            max_runtime = max([p['runtime'] for p in points] or [1.0]) or 1.0
            if len(points) <= 1:
                xs = [pad_l + graph_w / 2]
            else:
                xs = [pad_l + i * graph_w / (len(points) - 1) for i in range(len(points))]
            rate_coords, runtime_coords = [], []
            for x, point in zip(xs, points):
                y_rate = pad_t + graph_h - (point['rate'] / 100.0) * graph_h
                y_time = pad_t + graph_h - (point['runtime'] / max_runtime) * graph_h
                rate_coords.extend([x, y_rate])
                runtime_coords.extend([x, y_time])
            if len(xs) >= 2:
                canvas.create_line(rate_coords, fill=pal['success'], width=2, smooth=False)
                canvas.create_line(runtime_coords, fill=pal['primary'], width=2, smooth=False)
            for x, point in zip(xs, points):
                y_rate = pad_t + graph_h - (point['rate'] / 100.0) * graph_h
                color = pal['danger'] if point['abnormal'] else pal['success']
                canvas.create_oval(x - 2, y_rate - 2, x + 2, y_rate + 2,
                                   fill=color, outline=color)
            canvas.create_text(pad_l, pad_t, anchor='sw', text='100%',
                               fill=pal['muted'], font=('微软雅黑', 8))
            canvas.create_text(pad_l, pad_t + graph_h, anchor='sw', text='0',
                               fill=pal['muted'], font=('微软雅黑', 8))
            canvas.create_text(pad_l + graph_w, pad_t, anchor='se',
                               text='成功率', fill=pal['success'], font=('微软雅黑', 8))
            canvas.create_text(pad_l + graph_w, pad_t + 14, anchor='se',
                               text='时长', fill=pal['primary'], font=('微软雅黑', 8))
        except Exception:
            pass

    def export_run_history(self):
        """T06155：导出最近 30 条为 UTF-8 BOM CSV。"""
        try:
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                title="导出运行历史",
                defaultextension='.csv',
                initialfile=_history.default_csv_name(),
                filetypes=[("CSV 文件", CSV_FILE_PATTERN), ("所有文件", "*.*")])
            if not path:
                return
            _history.write_csv(path, self.run_history)
            self.log_message("运行历史已导出：%s" % path)
            self.show_operation_message("已导出运行历史：%s" % path, level='success')
        except Exception as exc:
            messagebox.showerror("导出运行历史", "导出失败：" + str(exc))

    def _mark_run_abnormal(self, reason):
        reason = str(reason or '运行异常').strip()
        self._last_abnormal_reason = reason
        # 顶栏、窗口标题与运行台同步进入异常态，避免只红一个局部
        try:
            self._do_set_status("异常", self._color('danger'))
        except Exception:
            pass
        self._ring_state = 'abnormal'
        self._ring_headline = '异常'
        self._ring_subtext = '查看诊断'
        self._ring_progress = 1.0
        try:
            self.run_state_detail_var.set(
                MSG_CLICK_THREAD_RUNNING if self.is_running else MSG_VIEW_DIAGNOSTICS)
            self.run_state_detail_label.config(foreground=self._color('danger'))
            self.countdown_bar['value'] = 0
        except Exception:
            pass
        self._show_run_error(reason)
        self._draw_run_ring()

    def _apply_theme_core(self, pal):
        self._apply_ttk_theme_styles(pal)
        # theme_use 会重置 ttk 样式字体，切换后需按统一基准重新覆盖
        self._apply_ttk_fonts()
        # 语义化重着色已知 tk/ttk 控件（TH-02）
        self._recolor_action_buttons(pal)
        self._recolor_semantic_labels(pal)
        self._refresh_nav_styles()
        # T08731：图标按新主题语义色重渲染（导航选中态已在 _refresh_nav_styles 内更新）
        self._recolor_button_icons()
        # 托盘图标跟随浅/深主题刷新（T05257）
        self._refresh_tray_icon()
        self._restyle_tray_menu()

    def _apply_theme_text_widgets(self, pal):
        if getattr(self, 'log_text', None):
            try:
                self.log_text.configure(bg=pal['surface'], fg=pal['fg'])
            except Exception:
                pass
        # FR-13：宏预览与状态色随主题刷新
        if getattr(self, 'macro_preview', None):
            try:
                self.macro_preview.configure(bg=pal['surface'], fg=pal['fg'])
            except Exception:
                pass
        if getattr(self, 'macro_status_label', None):
            try:
                self._macro_set_status(
                    self.macro_status_var.get(),
                    getattr(self, '_macro_status_kind', 'muted'))
            except Exception:
                pass
        # FR-03：诊断卡片状态色与详情窗口随主题刷新
        if getattr(self, '_diagnostics_report', None):
            try:
                self._set_diag_card(self._diagnostics_report)
            except Exception:
                pass
        if getattr(self, '_diag_text', None):
            try:
                self._diag_text.configure(bg=pal['surface'], fg=pal['text'])
                self._diag_text.tag_config(
                    _diagnostics.STATUS_OK, foreground=pal['success'])
                self._diag_text.tag_config(
                    _diagnostics.STATUS_WARN, foreground=pal['warning'])
                self._diag_text.tag_config(
                    _diagnostics.STATUS_FAIL, foreground=pal['danger'])
            except Exception:
                pass

    def _apply_theme_canvases(self):
        # FR-26：状态环与统计卡随主题重着色
        if hasattr(self, 'run_ring_canvas'):
            try:
                self._draw_run_ring()
                self._refresh_run_metrics()
            except Exception:
                pass
        # T06155/T06159：趋势图与多点路径预览随主题重绘
        if getattr(self, 'history_canvas', None) is not None:
            try:
                self.refresh_run_history()
            except Exception:
                pass
        if getattr(self, 'mp_preview_canvas', None) is not None:
            try:
                self._draw_multi_point_preview()
            except Exception:
                pass

    def _apply_theme(self):
        """运行时应用主题：切换 ttk 主题 + 重着色语义化控件（TH-01/TH-02）

        返回 True 表示完整应用成功；False 表示已记录错误但界面可能只有部分
        控件更新。_poll_system_theme 依赖该返回值决定是否提交系统主题基线，
        避免一次失败后永久不再重试。
        """
        try:
            pal = self._resolve_palette()
            self._current_palette = pal
            self._apply_theme_core(pal)
            self._apply_theme_text_widgets(pal)
            self._apply_theme_canvases()
            try:
                self.root.configure(bg=pal['bg'])
            except Exception:
                pass
            return True
        except Exception as exc:
            # L11：主题失败要可见，不能让窗口停在半套配色
            try:
                self.log_message("应用主题失败: %s: %s" % (type(exc).__name__, exc))
            except Exception:
                pass
            return False

    def on_theme_change(self, mode):
        """切换主题并持久化（FR-33/34/35）。"""
        try:
            valid = set(self.THEMES.keys()) | {'system'}
            if mode not in valid:
                return
            self.theme_mode = mode
            self.config['theme_pack'] = mode
            # 兼容旧字段：保留 light/dark/system 口径
            if mode in ('light', 'dark', 'system'):
                self.config['theme_mode'] = mode
            else:
                self.config['theme_mode'] = 'dark' if self._resolve_palette().get('is_dark') else 'light'
            self.save_config()
            self._refresh_theme_selector()
            self._apply_theme()
            # 跟随系统模式：启动轮询，随系统深浅色变化
            if mode == 'system':
                self._poll_system_theme()
        except Exception as exc:
            try:
                self.log_message("切换主题失败: %s: %s" % (type(exc).__name__, exc))
            except Exception:
                pass
            try:
                self.show_operation_message("切换主题失败：%s" % exc, level='error')
            except Exception:
                pass

    def on_theme_change_ui(self, event=None):
        mode = getattr(self, '_theme_name_map', {}).get(self.theme_var.get(), 'light')
        self.on_theme_change(mode)

    def on_accent_apply(self):
        """T06162：强调色写入；低对比度自动调深，仍不达标则拒绝。"""
        raw = (self.accent_var.get() or '').strip()
        if not raw:
            self.on_accent_reset()
            return
        try:
            base = _theme_resolve_palette(self.theme_mode, self.THEMES, self._system_is_dark)
            pal = _accent.apply_to_palette(base, raw)
        except ValueError as exc:
            self.accent_hint_var.set('输入无效：%s' % exc)
            return
        self.config['accent_color'] = pal['primary']
        self.save_config()
        self._apply_theme()
        if pal.get('accent_adjusted'):
            self.accent_hint_var.set(
                "低对比度已自动调深为 %s（对比度 %.2f:1）" % (
                    pal['primary'], pal.get('accent_ratio', 0)))
        else:
            self.accent_hint_var.set("已应用强调色 %s（对比度 %.2f:1）" % (
                pal['primary'], pal.get('accent_ratio', 0)))

    def on_accent_reset(self):
        self.config['accent_color'] = ''
        self.accent_var.set('')
        self.accent_hint_var.set("已恢复当前主题的强调色")
        self.save_config()
        self._apply_theme()

    def _schedule_system_theme_poll(self):
        """安排下一次系统主题检测；同一时刻只保留一个 after 回调。"""
        if self.theme_mode != 'system':
            return
        if getattr(self, '_system_theme_after_id', None) is not None:
            return
        try:
            self._system_theme_after_id = self.root.after(
                5000, self._poll_system_theme)
        except Exception:
            self._system_theme_after_id = None

    def _poll_system_theme(self):
        """system 模式下每 5s 检测系统深浅色变化并应用（TH-03）。

        旧实现只要 theme_mode=system 就每 5s 无条件 _apply_theme()，会反复
        重建按钮 PhotoImage 和托盘图标，放大 Tk 图像释放竞态；现在只有系统
        深浅色真实变化才重建主题。回调放到 finally 中重新排期，避免单次
        异常后轮询永久停止。
        """
        pending = getattr(self, '_system_theme_after_id', None)
        if pending is not None:
            try:
                self.root.after_cancel(pending)
            except Exception:
                pass
            self._system_theme_after_id = None
        try:
            if self.theme_mode == 'system':
                dark = bool(self._system_is_dark())
                last = getattr(self, '_last_system_dark', None)
                if last is None or (dark != last and self._apply_theme()):
                    self._last_system_dark = dark
        except Exception:
            pass
        finally:
            self._schedule_system_theme_poll()

    def save_config(self):
        try:
            _config_write(self.config_file, self.config)
            self._config_save_error_notified = False
        except Exception as e:
            print(MSG_SAVE_CONFIG_FAILED + str(e))
            if not getattr(self, '_config_save_error_notified', False):
                self._config_save_error_notified = True
                try:
                    self.log_message("保存配置失败: " + str(e))
                    self.show_operation_message(
                        "保存配置失败：%s\n请在设置页“诊断中心”检查文件权限。"
                        % e, level='operation')
                except Exception:
                    pass
    
    def _save_basic_config(self):
        self.config['interval_seconds'] = int(self.interval_var.get())
        self.config['prevent_sleep'] = self.prevent_sleep_var.get()
        self.config['mouse_follow_enabled'] = self.mouse_follow_var.get()
        self.config['mouse_move_speed'] = float(self.mouse_speed_var.get())
        self.config['mouse_move_only'] = self.mouse_move_only_var.get()

    def _save_safety_config(self):
        # P0 安全与体验参数持久化（CX-02 / CX-04 / CX-06）
        if not hasattr(self, 'countdown_var'):
            return
        self.config['startup_countdown'] = int(self.countdown_var.get() or 0)
        self.config['click_limit'] = int(self.click_limit_var.get() or 0)
        self.config['duration_limit'] = int(self.duration_limit_var.get() or 0)
        self.config['failsafe_enabled'] = self.failsafe_var.get()
        self.config['target_window_keyword'] = self.target_window_var.get().strip()
        self.config['close_to_tray'] = self.close_to_tray_var.get()

    def _save_rhythm_config(self):
        if not hasattr(self, 'use_cps_var'):
            return
        self.config['rhythm_mode'] = 'cps' if self.use_cps_var.get() else 'interval'
        for key, var in (('cps_min', self.cps_min_var), ('cps_max', self.cps_max_var),
                         ('duty_pct', self.duty_pct_var),
                         ('double_click_gap_ms', self.double_gap_var)):
            try:
                self.config[key] = int(var.get() or 0)
            except (ValueError, tk.TclError):
                pass

    def _save_schedule_config(self):
        # FR-D01：定时计划输入一并持久化（非法值保留上一次有效配置）
        if not hasattr(self, 'schedule_start_var'):
            return
        sched = dict(self.config.get('schedule') or {})
        sched['enabled'] = self.schedule_enabled_var.get()
        sched['start_at'] = self.schedule_start_var.get().strip()
        try:
            sched['stop_after_min'] = max(0, int(self.schedule_stop_var.get() or 0))
        except ValueError:
            pass
        sched['weekdays'] = self._label_to_weekdays(self.schedule_days_var.get())
        period_text = getattr(self, 'schedule_periods_var', None)
        if period_text is not None:
            try:
                sched['periods'] = _engine_periods_from_text(
                    period_text.get(), sched['weekdays'])
            except ValueError:
                pass
        self.config['schedule'] = sched

    def save_config_if_running(self):
        """保存配置，如果程序正在运行则保存当前配置"""
        if getattr(self, '_config_ui_syncing', False):
            return
        try:
            self._save_basic_config()
            self._save_safety_config()
            self._save_rhythm_config()
            self._save_schedule_config()
            self.save_config()
        except Exception as e:
            print(MSG_SAVE_CONFIG_FAILED + str(e))

    # ==================== FR-D01 定时计划 ====================
    @staticmethod
    def _weekdays_to_label(weekdays):
        return _engine_weekdays_to_label(weekdays)

    @staticmethod
    def _label_to_weekdays(label):
        return _engine_label_to_weekdays(label)

    @staticmethod
    def _parse_schedule_start(value):
        return _engine_parse_schedule_start(value)

    def _schedule_settings(self):
        sched = self.config.get('schedule')
        if not isinstance(sched, dict):
            sched = {}
        try:
            start = self._parse_schedule_start(sched.get('start_at', '09:00'))
        except (TypeError, ValueError):
            start = (9, 0)
        try:
            stop_min = max(0, int(sched.get('stop_after_min', 0) or 0))
        except (TypeError, ValueError):
            stop_min = 0
        days = sched.get('weekdays', [1, 2, 3, 4, 5])
        try:
            days = [int(d) for d in days if 1 <= int(d) <= 7]
        except (TypeError, ValueError):
            days = [1, 2, 3, 4, 5]
        return bool(sched.get('enabled', False)), start, stop_min, days

    def _schedule_occurrence(self, now, start, days):
        """返回 <= now 的最近一次生效计划（含跨零点前一天）。"""
        return _engine_schedule_occurrence(now, start, days)

    def _schedule_periods(self):
        """T06157：多时段优先；无 periods 时把单时段字段视为唯一时段。"""
        sched = self.config.get('schedule')
        if not isinstance(sched, dict):
            sched = {}
        _, start, stop_min, days = self._schedule_settings()
        fallback = {'start': start, 'stop_after_min': stop_min, 'weekdays': days}
        raw_periods = sched.get('periods')
        if raw_periods:
            try:
                return _engine_normalize_periods(raw_periods, fallback=fallback)
            except ValueError:
                pass
        return _engine_normalize_periods([], fallback=fallback)

    def _schedule_next_text(self, now=None):
        now = now or datetime.now()
        return _engine_schedule_next_period_text(now, self._schedule_periods())

    def _schedule_retry_blocked(self, key, now):
        # M5：失败后 30 秒内不再重试，避免每秒弹错误框；成功才提交 last_occurrence。
        retry_key = getattr(self, '_schedule_retry_key', None)
        retry_after = getattr(self, '_schedule_retry_after', None)
        return retry_key == key and retry_after is not None and now < retry_after

    def _schedule_trigger(self, occ, stop_min, key, now):
        self.start_clicking(source='schedule')
        if not self.is_running:
            self._schedule_active_occurrence = None
            self._schedule_active_end = None
            self._schedule_retry_key = key
            self._schedule_retry_after = now + timedelta(seconds=30)
            self.log_message("定时计划触发失败：启动参数校验未通过，30 秒后重试")
            self._schedule_noop_reason = 'schedule_start_failed'
            return False
        self._schedule_last_occurrence = key
        self._schedule_active_occurrence = key
        self._schedule_active_end = (
            (occ + timedelta(minutes=stop_min)) if stop_min > 0 else None)
        self._schedule_retry_key = None
        self._schedule_retry_after = None
        self.log_message("定时计划触发：%s 启动" % occ.strftime('%m-%d %H:%M'))
        return True

    def _schedule_stop_if_due(self, key, stop_min, now):
        if self._schedule_active_occurrence != key:
            return False
        active_end = getattr(self, '_schedule_active_end', None)
        if active_end is None or now < active_end:
            return False
        self._schedule_active_occurrence = None
        self._schedule_active_end = None
        self.stop_clicking(reason="定时计划运行 %d 分钟结束" % stop_min)
        return True

    def _schedule_check(self, now=None, running=None):
        """执行一次定时判断。返回 started/stopped/noop，供探针断言。"""
        enabled = self._schedule_settings()[0]
        if not enabled:
            self._schedule_active_occurrence = None
            return 'noop'
        now = now or datetime.now()
        running = self.is_running if running is None else running
        latest = _engine_schedule_latest_period(now, self._schedule_periods())
        if latest is None:
            return 'noop'
        occ = latest['occurrence']
        stop_min = latest['stop_after_min']
        key = occ.isoformat(timespec='minutes')
        grace_end = _engine_schedule_grace_end(occ, stop_min)
        result = 'noop'
        if (not running and now <= grace_end
                and key != self._schedule_last_occurrence):
            if self._schedule_retry_blocked(key, now):
                return result
            if self._schedule_trigger(occ, stop_min, key, now):
                result = 'started'
        if running and self._schedule_stop_if_due(key, stop_min, now):
            result = 'stopped'
        return result

    def _schedule_tick(self):
        """每秒检查；Tk after 在系统休眠时暂停，唤醒后用单调时钟差值识别并补算。"""
        try:
            mono = time.monotonic()
            gap = mono - self._schedule_last_tick
            self._schedule_last_tick = mono
            if gap > 90 and self.config.get('schedule', {}).get('enabled'):
                self.log_message("检测到系统休眠/卡顿 %.0f 秒，补算定时计划" % gap)
            self._refresh_next_plan()
            self._schedule_check()
        except Exception as e:
            print("定时计划检查失败: " + str(e))
        finally:
            try:
                self.root.after(1000, self._schedule_tick)
            except Exception:
                pass

    def _read_schedule_form(self):
        start = self._parse_schedule_start(self.schedule_start_var.get())
        stop_min = int(self.schedule_stop_var.get() or 0)
        if stop_min < 0 or stop_min > 1440:
            raise ValueError('运行时长需为 0–1440 分钟')
        days = self._label_to_weekdays(self.schedule_days_var.get())
        period_text = ''
        if getattr(self, 'schedule_periods_var', None) is not None:
            period_text = self.schedule_periods_var.get().strip()
        periods = _engine_periods_from_text(period_text, days) if period_text else []
        if periods:
            periods = _engine_validate_schedule_no_overlap(periods)
            # M9：单时段也要同步 legacy 字段，避免 UI 与实际调度不一致
            start = periods[0]['start']
            stop_min = periods[0]['stop_after_min']
        return {
            'enabled': bool(self.schedule_enabled_var.get()),
            'start_at': '%02d:%02d' % start,
            'stop_after_min': stop_min,
            'weekdays': days,
            'periods': periods,
        }

    def _schedule_hint_text(self, sched):
        if not sched['enabled']:
            return "定时计划已关闭"
        periods = sched['periods']
        if periods:
            plan_text = '；'.join('%02d:%02d-%s' % (
                item['start'][0], item['start'][1],
                item['stop_after_min'] if item['stop_after_min'] else '不限')
                for item in periods)
            return "定时计划已启用：多时段 %s，%s；下次 %s" % (
                plan_text, self.schedule_days_var.get(), self._schedule_next_text())
        return "定时计划已启用：%s 启动，运行 %s 分钟，%s；下次 %s" % (
            sched['start_at'], sched['stop_after_min'] if sched['stop_after_min'] else '不限',
            self.schedule_days_var.get(), self._schedule_next_text())

    def on_schedule_apply(self):
        entries = [entry for entry in (
            getattr(self, 'schedule_start_entry', None),
            getattr(self, 'schedule_stop_entry', None),
            getattr(self, 'schedule_periods_entry', None)) if entry is not None]
        for entry in entries:
            try:
                entry.configure(style='TEntry')
            except Exception:
                pass
        self.clear_field_error()
        try:
            sched = self._read_schedule_form()
            self.config['schedule'] = sched
            self._schedule_last_occurrence = None
            self._schedule_active_occurrence = None
            self.save_config()
            text = self._schedule_hint_text(sched)
            self.schedule_hint_label.config(text=text)
            self.log_message(text)
        except Exception as e:
            for entry in entries:
                try:
                    entry.configure(style='Error.TEntry')
                except Exception:
                    pass
            self.show_field_error("定时计划参数无效：" + str(e))
            self.schedule_hint_label.config(text="定时计划未应用，请修正标红字段")
    
    def on_prevent_sleep_changed(self):
        """防止系统锁屏选项改变时的回调（即时启停后台保活）"""
        try:
            self.config['prevent_sleep'] = self.prevent_sleep_var.get()
            self.save_config()
            if self.prevent_sleep_var.get():
                self.start_keepalive()
                self.log_message("已启用防止系统锁屏")
            else:
                self.stop_keepalive()
                self.allow_system_sleep()
                self.log_message("已禁用防止系统锁屏")
            self._refresh_session_keep()
        except Exception as e:
            print(MSG_SAVE_CONFIG_FAILED + str(e))
        try:
            self._refresh_run_metrics()
        except Exception:
            pass

    def on_mouse_follow_changed(self):
        """鼠标跟随选项改变时的回调"""
        try:
            self.config['mouse_follow_enabled'] = self.mouse_follow_var.get()
            self.save_config()
            if self.mouse_follow_var.get():
                self.log_message("已启用鼠标跟随移动")
            else:
                self.log_message("已禁用鼠标跟随移动")
        except Exception as e:
            print(MSG_SAVE_CONFIG_FAILED + str(e))
            
    def _refresh_failsafe_check(self):
        """只移动不点击模式没有点击动作，failsafe 不适用：禁用勾选并自动取消。

        返回 True 表示本次调用把已勾选的 failsafe 自动取消了。
        """
        move_only = bool(self.mouse_move_only_var.get())
        changed = False
        if move_only and self.failsafe_var.get():
            self.failsafe_var.set(False)
            changed = True
        if move_only:
            self.config['failsafe_enabled'] = False
        try:
            self.failsafe_check.config(state=(tk.DISABLED if move_only else tk.NORMAL))
        except Exception:
            pass
        return changed

    def on_mouse_move_only_changed(self):
        """只移动不点击选项改变时的回调"""
        try:
            move_only = bool(self.mouse_move_only_var.get())
            self.config['mouse_move_only'] = move_only
            if move_only:
                # 自动启用鼠标跟随
                self.mouse_follow_var.set(True)
                self.config['mouse_follow_enabled'] = True
                self.log_message("已启用只移动不点击模式（鼠标跟随已自动启用）")
                if self._refresh_failsafe_check():
                    self.log_message(
                        "只移动不点击模式不使用鼠标位移急停，已自动关闭 failsafe（仍可用 F8/Esc 停止）")
            else:
                self.log_message("已禁用只移动不点击模式")
                self._refresh_failsafe_check()
            self.save_config()
        except Exception as e:
            print(MSG_SAVE_CONFIG_FAILED + str(e))

    def on_close_behavior_changed(self):
        """关闭行为选项改变时的回调（CX-06）"""
        try:
            self.config['close_to_tray'] = self.close_to_tray_var.get()
            self.save_config()
            self.log_message("关闭行为已设为：" + ("最小化到托盘" if self.close_to_tray_var.get() else "直接退出"))
        except Exception as e:
            print("保存关闭行为失败: " + str(e))

    # ==================== P1 辅助方法 ====================
    def _refresh_multi_point_listbox(self, selected=None):
        try:
            points = _multi_point.normalize_points(self.config.get('multi_points', []))
            self.config['multi_points'] = points
            self.multi_point_listbox.delete(0, tk.END)
            for index, p in enumerate(points):
                self.multi_point_listbox.insert(
                    tk.END, "%02d. (%d, %d)" % (index + 1, p['x'], p['y']))
            if points:
                index = min(max(0, int(selected if selected is not None else 0)),
                            len(points) - 1)
                self.multi_point_listbox.selection_clear(0, tk.END)
                self.multi_point_listbox.selection_set(index)
                self.multi_point_listbox.activate(index)
            self._draw_multi_point_preview(points)
        except Exception:
            pass

    def _draw_multi_point_preview(self, points=None):
        canvas = getattr(self, 'mp_preview_canvas', None)
        if canvas is None:
            return
        try:
            points = _multi_point.normalize_points(
                self.config.get('multi_points', []) if points is None else points)
            canvas.delete('all')
            width = int(canvas.winfo_width())
            height = int(canvas.winfo_height())
            if width <= 1:
                width = 720
            if height <= 1:
                height = 84
            width = max(240, width)
            height = max(60, height)
            pal = self._current_palette
            canvas.configure(bg=pal['surface'])
            canvas.create_rectangle(8, 8, width - 8, height - 8,
                                    outline=pal['muted'], width=1)
            if not points:
                canvas.create_text(width / 2, height / 2,
                                   text="点位路径预览：暂无点位",
                                   fill=pal['muted'], font=('微软雅黑', 8))
                return
            bounds = self._macro_screen_bounds()
            positions = _multi_point.preview_positions(
                points, bounds, width=width, height=height, padding=14)
            coords = []
            for x, y, index in positions:
                coords.extend([x, y])
            if len(positions) >= 2:
                canvas.create_line(coords, fill=pal['primary'], width=2,
                                   arrow=tk.LAST, smooth=False)
            for x, y, index in positions:
                canvas.create_oval(x - 4, y - 4, x + 4, y + 4,
                                   fill=pal['success'], outline=pal['success'])
                canvas.create_text(x + 7, y - 7, text=str(index + 1),
                                   fill=pal['fg'], font=('微软雅黑', 8))
            palette = " → ".join("%d:(%d,%d)" % (i + 1, p['x'], p['y'])
                                 for i, p in enumerate(points[:6]))
            if len(points) > 6:
                palette += " → …"
            canvas.create_text(10, height - 9, anchor='sw', text=palette,
                               fill=pal['muted'], font=('微软雅黑', 8))
        except Exception:
            pass

    def _mp_drag_start(self, event):
        try:
            self._mp_drag_index = self.multi_point_listbox.nearest(event.y)
        except Exception:
            self._mp_drag_index = None

    def _mp_drag_motion(self, event):
        try:
            source = getattr(self, '_mp_drag_index', None)
            if source is None:
                return
            target = self.multi_point_listbox.nearest(event.y)
            if target == source:
                return
            points = _multi_point.move_point(
                self.config.get('multi_points', []), source, target)
            self.config['multi_points'] = points
            self._mp_drag_index = target
            self._refresh_multi_point_listbox(selected=target)
            self.log_message("多点位顺序已调整：%d → %d" % (source + 1, target + 1))
        except Exception as exc:
            self.log_message("调整多点位顺序失败：" + str(exc))

    def _mp_drag_drop(self, event):
        try:
            if getattr(self, '_mp_drag_index', None) is not None:
                self.save_config()
            self._mp_drag_index = None
        except Exception:
            pass

    def nudge_multi_point(self, delta):
        try:
            sel = self.multi_point_listbox.curselection()
            if not sel:
                return
            source = int(sel[0])
            target = min(max(0, source + int(delta)),
                         len(self.config.get('multi_points', [])) - 1)
            if source == target:
                return
            self.config['multi_points'] = _multi_point.move_point(
                self.config.get('multi_points', []), source, target)
            self.save_config()
            self._refresh_multi_point_listbox(selected=target)
        except Exception as exc:
            self.log_message("移动多点位失败：" + str(exc))

    def export_multi_points(self):
        try:
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                title="导出多点配置", defaultextension=JSON_EXTENSION,
                initialfile='AutoClicker-points.json',
                filetypes=[(MSG_JSON_FILE, JSON_FILE_PATTERN), ("所有文件", "*.*")])
            if not path:
                return
            _multi_point.export_file(path, self.config.get('multi_points', []))
            self.log_message("多点配置已导出：%s" % path)
            self.show_operation_message("多点配置已导出：%s" % path, level='success')
        except Exception as exc:
            messagebox.showerror("导出多点配置", "导出失败：" + str(exc))

    def import_multi_points(self):
        try:
            from tkinter import filedialog
            path = filedialog.askopenfilename(
                title=MSG_IMPORT_MULTI_POINT,
                filetypes=[(MSG_JSON_FILE, JSON_FILE_PATTERN), ("所有文件", "*.*")])
            if not path:
                return
            points = _multi_point.import_file(path)
            if self.config.get('multi_points') and not messagebox.askyesno(
                    MSG_IMPORT_MULTI_POINT, "导入将替换当前 %d 个点位，是否继续？"
                    % len(self.config.get('multi_points', []))):
                return
            self.config['multi_points'] = points
            self.config['use_multi_points'] = bool(points)
            try:
                self.use_multi_points_var.set(bool(points))
            except Exception:
                pass
            self.save_config()
            self._refresh_multi_point_listbox()
            self.log_message("已导入多点配置：%d 个点位（%s）" % (len(points), path))
        except Exception as exc:
            messagebox.showerror(MSG_IMPORT_MULTI_POINT, "导入失败：" + str(exc))

    def _add_point(self, x, y):
        try:
            points = _multi_point.normalize_points(self.config.get('multi_points', []))
            points.append(_multi_point.normalize_points([{'x': x, 'y': y}])[0])
            self.config['multi_points'] = _multi_point.normalize_points(points)
            self.save_config()
            self._refresh_multi_point_listbox(selected=len(points) - 1)
            self.log_message(f"已添加多点位：({int(x)}, {int(y)})")
        except Exception as e:
            self.log_message("添加多点位失败: " + str(e))

    def pick_coordinate(self):
        """FN-04：3 秒后拾取当前光标坐标"""
        try:
            self.log_message("3 秒后拾取当前光标坐标…（请勿移动鼠标）")
            def _pick():
                time.sleep(3)
                try:
                    x, y = get_cursor_pos()
                    self.root.after(0, lambda: self._add_point(x, y))
                except Exception as e:
                    self.root.after(0, lambda: self.log_message("拾取失败: " + str(e)))
            threading.Thread(target=_pick, daemon=True).start()
        except Exception as e:
            self.log_message("拾取失败: " + str(e))

    def add_manual_point(self):
        try:
            x = int(self.mp_x_var.get())
            y = int(self.mp_y_var.get())
            self._add_point(x, y)
        except ValueError:
            messagebox.showerror("错误", "请输入有效的整数坐标")

    def remove_point(self):
        try:
            sel = self.multi_point_listbox.curselection()
            if not sel:
                return
            idx = sel[0]
            pts = self.config.get('multi_points', [])
            if 0 <= idx < len(pts):
                pts.pop(idx)
                self.save_config()
                self._refresh_multi_point_listbox()
        except Exception as e:
            self.log_message("删除多点位失败: " + str(e))

    def clear_points(self):
        self.config['multi_points'] = []
        self.save_config()
        self._refresh_multi_point_listbox()
        self.log_message("已清空多点位列表")

    def restore_default_hotkeys(self):
        """T06151：恢复默认 F6/F8，重新走冲突探测后注册。"""
        try:
            self.hotkey_start_var.set('f6')
            self.hotkey_emergency_var.set('f8')
            self.on_hotkey_apply()
        except Exception as exc:
            messagebox.showerror("恢复默认热键", str(exc))

    def on_hotkey_apply(self):
        """CX-08：校验冲突并重新注册热键"""
        try:
            start_k = self.hotkey_start_var.get().strip().lower()
            emer_k = self.hotkey_emergency_var.get().strip().lower()
            if not start_k or not emer_k:
                messagebox.showerror("错误", "热键不能为空")
                return
            if start_k == emer_k:
                messagebox.showerror("冲突", "启动键与紧急停止键不能相同")
                return
            if start_k == 'esc' or emer_k == 'esc':
                messagebox.showerror("冲突", "Esc 为保留紧急停止键，不可用作启动/停止键")
                return
            # T06151：系统占用探测；冲突时保留原值、不写配置
            for label, key in (("启动/停止键", start_k), ("紧急停止键", emer_k)):
                _, _, _, parse_error = _hotkey_parse(key)
                if parse_error:
                    messagebox.showerror("热键无效", "%s：%s" % (label, parse_error))
                    return
                occupied, reason = _hotkey_probe(key)
                if occupied:
                    messagebox.showerror(
                        "热键冲突",
                        "%s %s 已被其他程序占用。\n%s\n\n已保留原热键；可换一个组合或恢复默认 F6/F8。"
                        % (label, key, reason))
                    self.log_message("热键冲突：%s %s（%s）" % (label, key, reason))
                    self.refresh_diagnostics()
                    return
            self.config['hotkey_start'] = start_k
            self.config['hotkey_emergency'] = emer_k
            self.save_config()
            self._register_hotkeys()
            if self._hotkey_state.get('error'):
                messagebox.showerror(
                    "热键注册失败",
                    "启动/停止键未能注册：%s\n\n可在设置页“诊断中心”查看修复步骤。"
                    % self._hotkey_state.get('error'))
                self.refresh_diagnostics()
                return
            self.log_message(f"热键已应用：启动={start_k}，紧急停止={emer_k}（Esc 始终为紧急停止）")
            self.refresh_diagnostics()
        except Exception as e:
            messagebox.showerror("错误", "应用热键失败: " + str(e))

    def on_autostart_changed(self):
        """CX-11：开机自启开关"""
        self.set_autostart(self.autostart_var.get())

    def on_confirm_start_changed(self):
        """FR-02：启动前确认开关，立即落盘供下次启动使用。"""
        try:
            enabled = bool(self.confirm_start_var.get())
            self.config['start_confirm_enabled'] = enabled
            self.save_config()
            self.log_message("启动前确认已%s" % ("开启" if enabled else "关闭"))
        except Exception as e:
            self.log_message("保存启动前确认设置失败: " + str(e))

    @staticmethod
    def _autostart_executable():
        """返回开机自启应指向的可执行路径（打包后为 exe，源码运行为 python）。"""
        if getattr(sys, 'frozen', False):
            return os.path.abspath(sys.argv[0])
        return os.path.abspath(sys.executable)

    @classmethod
    def _autostart_command(cls):
        """L8：源码运行时必须带上脚本路径，不能只注册 python.exe。"""
        if getattr(sys, 'frozen', False):
            return '"%s"' % cls._autostart_executable()
        executable = os.path.abspath(sys.executable)
        # Windows 源码模式优先 pythonw.exe，避免开机时弹控制台窗口
        if IS_WINDOWS:
            pythonw = os.path.join(os.path.dirname(executable), 'pythonw.exe')
            if os.path.exists(pythonw):
                executable = pythonw
        return '"%s" "%s"' % (executable, os.path.abspath(__file__))

    def _set_autostart_windows(self, enable):
        """写入/删除 Windows 注册表 Run 项。"""
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run",
                             0, winreg.KEY_SET_VALUE)
        try:
            if enable:
                winreg.SetValueEx(key, "AutoClicker", 0, winreg.REG_SZ,
                                  self._autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, "AutoClicker")
                except FileNotFoundError:
                    pass
        finally:
            winreg.CloseKey(key)

    def _set_autostart_linux(self, enable):
        """写入/删除 Linux autostart desktop 文件。"""
        adir = os.path.expanduser("~/.config/autostart")
        os.makedirs(adir, exist_ok=True)
        desk = os.path.join(adir, "autoclicker.desktop")
        if enable:
            with open(desk, 'w', encoding='utf-8') as f:
                f.write("[Desktop Entry]\nType=Application\nName=AutoClicker\n"
                        "Exec=%s\nHidden=false\nX-GNOME-Autostart-enabled=true\n"
                        % self._autostart_command())
        elif os.path.exists(desk):
            os.remove(desk)

    @staticmethod
    def _autostart_status_payload(enabled, registered, path, error=''):
        return {
            'supported': True, 'enabled': enabled,
            'registered': registered, 'path': path,
            'path_exists': (os.path.exists(path) if path else None),
            'error': error,
        }

    @staticmethod
    def _autostart_path_from_command(command):
        command = str(command or '').strip()
        if command.startswith('"'):
            return command[1:].split('"', 1)[0]
        return command.split(' ', 1)[0].strip('"')

    def _autostart_status_windows(self, enabled):
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0, winreg.KEY_READ | winreg.KEY_SET_VALUE)
            try:
                raw, _ = winreg.QueryValueEx(key, "AutoClicker")
                registered = True
            except FileNotFoundError:
                raw, registered = '', False
            finally:
                winreg.CloseKey(key)
            path = self._autostart_path_from_command(raw)
            return self._autostart_status_payload(enabled, registered, path)
        except Exception as e:
            return self._autostart_status_payload(enabled, False, '', str(e))

    def _autostart_status_linux(self, enabled):
        desk = os.path.expanduser("~/.config/autostart/autoclicker.desktop")
        registered = os.path.isfile(desk)
        path = ''
        if registered:
            try:
                with open(desk, 'r', encoding='utf-8', errors='replace') as fh:
                    for line in fh:
                        if line.startswith('Exec='):
                            path = self._autostart_path_from_command(
                                line.split('=', 1)[1].strip())
                            break
            except OSError:
                pass
        return self._autostart_status_payload(enabled, registered, path)

    def get_autostart_status(self):
        """FR-03：读取系统自启项真实状态，供诊断中心判定。"""
        enabled = bool(self.config.get('autostart', False))
        if IS_WINDOWS:
            return self._autostart_status_windows(enabled)
        if IS_LINUX:
            return self._autostart_status_linux(enabled)
        return {
            'supported': False, 'enabled': enabled,
            'registered': False, 'path': '', 'path_exists': None, 'error': '',
        }

    def set_autostart(self, enable):
        """L8：失败时回滚配置与复选框，避免 UI 显示已开启但注册表未写入。"""
        previous = bool(self.config.get('autostart', False))
        try:
            if IS_WINDOWS:
                self._set_autostart_windows(enable)
            elif IS_LINUX:
                self._set_autostart_linux(enable)
            else:
                messagebox.showinfo("提示", "当前平台不支持开机自启")
                return False
            self.config['autostart'] = enable
            self.save_config()
            self.log_message("开机自启已" + ("开启" if enable else "关闭"))
            self.refresh_diagnostics()
            return True
        except Exception as e:
            self.config['autostart'] = previous
            var = getattr(self, 'autostart_var', None)
            if var is not None:
                try:
                    var.set(previous)
                except Exception:
                    pass
            self.log_message("设置开机自启失败: " + str(e))
            messagebox.showerror("错误", "设置开机自启失败: " + str(e))
            self.refresh_diagnostics()
            return False

    def open_config_dir(self):
        """FR-04：打开配置文件所在目录。"""
        try:
            d = os.path.dirname(self.config_file) or os.path.expanduser('~')
            if IS_WINDOWS:
                os.startfile(d)
            elif IS_LINUX:
                import subprocess
                subprocess.Popen(['xdg-open', d])
            else:
                messagebox.showinfo("配置目录", d)
        except Exception as e:
            self.log_message("打开配置目录失败: " + str(e))

    def copy_version_info(self):
        """FR-04：复制版本与路径信息，便于反馈问题。"""
        text = "\n".join((
            "AutoClicker %s" % get_version_text(),
            "Python %d.%d.%d" % sys.version_info[:3],
            "配置: " + self.config_file,
            "日志: " + getattr(self, 'log_dir', os.path.expanduser(AUTO_CLICKER_LOG_DIR)),
        ))
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.show_operation_message("版本信息已复制", level='operation')
        except Exception as e:
            messagebox.showinfo("版本信息", text + "\n\n复制失败: " + str(e))

    def open_project_home(self):
        """FR-04：打开项目主页（只读外链，不在应用内联网）。"""
        try:
            import webbrowser
            webbrowser.open("https://github.com/wangnan05563/AutoClicker")
        except Exception as e:
            messagebox.showinfo("项目主页", "https://github.com/wangnan05563/AutoClicker\n" + str(e))

    # ==================== FR-03 诊断中心 ====================
    def build_diagnostics_context(self):
        """从 UI/平台层采集诊断事实；不在报告里放大段原始配置。"""
        home = os.path.expanduser("~")
        username = os.path.basename(os.path.normpath(home))
        log_dir = getattr(self, 'log_dir', os.path.expanduser(AUTO_CLICKER_LOG_DIR))
        diag_dir = getattr(self, 'diagnostics_dir',
                           os.path.expanduser(AUTO_CLICKER_DIAGNOSTICS_DIR))
        frozen = bool(getattr(sys, 'frozen', False))
        icon_path = None
        try:
            icon_path = self._get_icon_path()
        except Exception:
            icon_path = None
        missing = []
        if IS_WINDOWS:
            if not HAS_WIN32GUI:
                missing.append('pywin32 (win32gui)')
            if not HAS_WIN32API:
                missing.append('pywin32 (win32api)')
        hotkey = dict(getattr(self, '_hotkey_state', {}) or {})
        hotkey['start'] = str(self.config.get('hotkey_start', hotkey.get('start', 'f6')))
        hotkey['emergency'] = str(self.config.get(
            'hotkey_emergency', hotkey.get('emergency', 'f8')))
        try:
            screen = GEOMETRY_SIZE % (self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        except Exception:
            screen = ''
        return {
            'home': home,
            'username': username,
            'app_version': APP_VERSION,
            'build_id': BUILD_ID,
            'python': "%d.%d.%d" % sys.version_info[:3],
            'platform': PLATFORM,
            'frozen': frozen,
            'executable': self._autostart_executable(),
            'input_ok': bool(getattr(self, 'input_ok', True)),
            'input_session': getattr(self, 'input_session', 'unknown'),
            'input_backend': getattr(self, 'input_session', PLATFORM),
            'input_reason': getattr(self, 'input_reason', ''),
            'hotkeys': hotkey,
            'autostart': self.get_autostart_status(),
            'config_writable': _diagnostics.directory_writable(
                os.path.dirname(self.config_file)),
            'log_writable': _diagnostics.directory_writable(log_dir),
            'diag_writable': _diagnostics.directory_writable(diag_dir),
            'config_dir': os.path.dirname(self.config_file),
            'missing_resources': missing,
            'icon_missing': bool(frozen and not icon_path),
            'crash_log': CRASH_LOG_PATH,
            'dpi_scale': float(getattr(self, '_dpi_scale', 1.0)),
            'screen': screen,
            'config': dict(self.config or {}),
        }

    def _set_diag_card(self, report):
        overall = report.get('overall', _diagnostics.STATUS_WARN)
        self.diag_status_var.set(MSG_TOTAL_STATUS % report.get('overall_label', '需关注'))
        color_key = {
            _diagnostics.STATUS_OK: 'success',
            _diagnostics.STATUS_WARN: 'warning',
            _diagnostics.STATUS_FAIL: 'danger',
        }.get(overall, 'muted')
        try:
            self.diag_status_label.config(foreground=self._color(color_key))
        except Exception:
            pass
        issues = [c for c in report.get('checks', [])
                  if c.get('status') != _diagnostics.STATUS_OK]
        if not issues:
            self.diag_issue_var.set(
                "8 项检查全部通过：输入后端、热键、自启、权限、打包资源、"
                "崩溃记录、会话/DPI、关键配置。")
            return
        lines = []
        for item in issues[:3]:
            lines.append("[%s] %s：%s" % (
                _diagnostics.status_label(item.get('status')),
                item.get('label', ''), item.get('detail', '')))
        if len(issues) > 3:
            lines.append("其余 %d 项请在“查看详情”中查看。" % (len(issues) - 3))
        self.diag_issue_var.set("\n".join(lines))

    def refresh_diagnostics(self):
        """重新采集并刷新卡片；返回报告供窗口/诊断包复用。"""
        try:
            report = _diagnostics.build_report(self.build_diagnostics_context())
            self._diagnostics_report = report
            self._set_diag_card(report)
            if getattr(self, '_diagnostics_window', None):
                self._render_diagnostics_window(report)
            self.log_message("诊断中心：总体=%s，异常项=%d" % (
                report.get('overall_label'),
                sum(1 for c in report.get('checks', [])
                    if c.get('status') != _diagnostics.STATUS_OK)))
            return report
        except Exception as e:
            self.log_message("诊断中心刷新失败: " + str(e))
            self.diag_status_var.set("总体状态：需处理")
            self.diag_issue_var.set("诊断采集失败：%s" % e)
            return None

    def _render_diagnostics_window(self, report):
        text = getattr(self, '_diag_text', None)
        if not text:
            return
        try:
            text.configure(state=tk.NORMAL)
            text.delete('1.0', tk.END)
            text.insert(tk.END, "总体状态：%s\n生成时间：%s\n\n" % (
                report.get('overall_label', ''), report.get('generated_at', '')))
            for item in report.get('checks', []):
                text.insert(tk.END, "[%s] %s\n" % (
                    _diagnostics.status_label(item.get('status')),
                    item.get('label', '')), (item.get('status'),))
                text.insert(tk.END, "  %s\n" % item.get('detail', ''))
                if item.get('fix'):
                    text.insert(tk.END, "  修复：%s\n" % item['fix'])
                text.insert(tk.END, "\n")
            notes = report.get('notes')
            if notes:
                text.insert(tk.END, notes + "\n")
            text.configure(state=tk.DISABLED)
            self._diag_window_status_var.set(MSG_TOTAL_STATUS % report.get('overall_label', ''))
        except Exception as e:
            self.log_message("渲染诊断窗口失败: " + str(e))

    def show_diagnostics_window(self):
        """展示完整检查项与修复步骤。"""
        try:
            pal = self._resolve_palette()
        except Exception:
            pal = _theme_resolve_palette('light')
        report = self.refresh_diagnostics()
        if getattr(self, '_diagnostics_window', None):
            try:
                self._diagnostics_window.deiconify()
                self._diagnostics_window.lift()
                return
            except Exception:
                self._diagnostics_window = None
        win = tk.Toplevel(self.root)
        self._diagnostics_window = win
        win.title("诊断中心 · AutoClicker")
        win.geometry(GEOMETRY_SIZE % (self._ui_px(780), self._ui_px(560)))
        win.minsize(self._ui_px(680), self._ui_px(480))
        win.configure(bg=pal['bg'])
        if self.root.winfo_viewable():
            win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", self._close_diagnostics_window)
        tk.Label(win, text="诊断中心", bg=pal['bg'], fg=pal['text'],
                 font=('微软雅黑', 14, 'bold')).pack(anchor=tk.W, padx=18, pady=(14, 2))
        self._diag_window_status_var = tk.StringVar(
            value=MSG_TOTAL_STATUS % ((report or {}).get('overall_label', '')))
        tk.Label(win, textvariable=self._diag_window_status_var,
                 bg=pal['bg'], fg=pal['text'],
                 font=('微软雅黑', 10, 'bold')).pack(anchor=tk.W, padx=18)
        body = tk.Frame(win, bg=pal['bg'])
        body.pack(fill=tk.BOTH, expand=True, padx=18, pady=10)
        self._diag_text = tk.Text(
            body, wrap=tk.WORD, font=('微软雅黑', 9), bg=pal['surface'],
            fg=pal['text'], relief=tk.FLAT, padx=10, pady=10, state=tk.DISABLED)
        self._diag_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self._diag_text.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._diag_text['yscrollcommand'] = scroll.set
        self._diag_text.tag_config(_diagnostics.STATUS_OK, foreground=pal['success'])
        self._diag_text.tag_config(_diagnostics.STATUS_WARN, foreground=pal['warning'])
        self._diag_text.tag_config(_diagnostics.STATUS_FAIL, foreground=pal['danger'])
        btns = tk.Frame(win, bg=pal['bg'])
        btns.pack(fill=tk.X, padx=18, pady=(0, 14))
        ttk.Button(btns, text="刷新诊断", command=self.refresh_diagnostics).pack(
            side=tk.LEFT, padx=(0, 6))
        ttk.Button(btns, text="一键复制诊断包",
                   command=self.copy_diagnostic_package).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btns, text="打开诊断目录",
                   command=self.open_diagnostics_dir).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btns, text="关闭", command=self._close_diagnostics_window).pack(
            side=tk.RIGHT)
        win.bind(EVENT_ESCAPE, lambda e: self._close_diagnostics_window())
        # T08731：诊断窗口按钮同样图标化（含 关闭/刷新/复制/目录）
        self._iconize_toplevel(win)
        if report:
            self._render_diagnostics_window(report)

    def _close_diagnostics_window(self):
        win = getattr(self, '_diagnostics_window', None)
        self._diagnostics_window = None
        self._diag_text = None
        if win:
            try:
                win.destroy()
            except Exception:
                pass

    def create_diagnostic_package(self):
        """生成脱敏 zip 并返回绝对路径；供按钮与测试复用。"""
        report = self.refresh_diagnostics()
        if not report:
            raise RuntimeError("诊断采集失败，未生成诊断包")
        diag_dir = getattr(self, 'diagnostics_dir',
                           os.path.expanduser(AUTO_CLICKER_DIAGNOSTICS_DIR))
        path = _diagnostics.package_path(diag_dir)
        log_dir = getattr(self, 'log_dir', os.path.expanduser(AUTO_CLICKER_LOG_DIR))
        home = os.path.expanduser("~")
        username = os.path.basename(os.path.normpath(home))
        tails = {
            'app.log': _diagnostics.read_tail(
                os.path.join(log_dir, 'autoclicker.log'), 60,
                home=home, username=username),
            'crash.log': _diagnostics.read_tail(
                CRASH_LOG_PATH, 60, home=home, username=username),
        }
        _diagnostics.write_package(path, report, tails, self.config)
        self.log_message("诊断包已生成：" + path)
        return path

    def copy_diagnostic_package(self):
        """一键生成诊断包并把路径复制到剪贴板。"""
        try:
            path = self.create_diagnostic_package()
            copied = True
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(path)
                self.root.update_idletasks()
            except Exception:
                copied = False
            self.log_message("诊断包路径已%s：%s" % ("复制" if copied else "生成", path))
            self.show_operation_message(
                "诊断包已生成%s：%s" % ("并复制路径" if copied else "", path),
                level='operation')
            if not copied:
                messagebox.showinfo("诊断包", "已生成诊断包：\n%s" % path)
            return path
        except Exception as e:
            self.log_message("生成诊断包失败: " + str(e))
            messagebox.showerror("诊断包", "生成诊断包失败: " + str(e))
            return None

    def open_diagnostics_dir(self):
        try:
            d = getattr(self, 'diagnostics_dir',
                        os.path.expanduser(AUTO_CLICKER_DIAGNOSTICS_DIR))
            os.makedirs(d, exist_ok=True)
            if IS_WINDOWS:
                os.startfile(d)
            elif IS_LINUX:
                import subprocess
                subprocess.Popen(['xdg-open', d])
            else:
                messagebox.showinfo("诊断目录", d)
        except Exception as e:
            self.log_message("打开诊断目录失败: " + str(e))

    def open_log_dir(self):
        """CX-10：打开日志目录"""
        try:
            d = getattr(self, 'log_dir', os.path.expanduser(AUTO_CLICKER_LOG_DIR))
            if not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
            if IS_WINDOWS:
                os.startfile(d)
            elif IS_LINUX:
                import subprocess
                subprocess.Popen(['xdg-open', d])
            else:
                messagebox.showinfo("日志目录", d)
        except Exception as e:
            self.log_message("打开日志目录失败: " + str(e))

    # ==================== FR-01 首启 3 步向导 ====================
    def _onboarding_point_area(self):
        """向导默认目标：当前光标点；不可读时退回主屏中心，避免默认全屏随机点击。"""
        try:
            x, y = get_cursor_pos()
            return _onboarding.point_area(x, y)
        except Exception:
            pass
        try:
            return _onboarding.point_area(self.root.winfo_screenwidth() // 2,
                                          self.root.winfo_screenheight() // 2)
        except Exception:
            return {'x': 0, 'y': 0, 'width': 1, 'height': 1}

    def _apply_first_run_preset(self):
        """首次运行：先把当前配置收敛到「推荐安全」，再启动 3 步向导。"""
        try:
            area = self._onboarding_point_area()
            safe_cfg = _onboarding.safe_config(self.config, click_area=area)
            self.config = _onboarding.apply_template(
                self.config, _onboarding.SAFE_ID, click_area=area, mark_done=False)
            self.config.setdefault('profiles', {})['推荐安全'] = {
                k: safe_cfg.get(k) for k in (
                    'interval_seconds', 'click_mode', 'prevent_sleep',
                    'mouse_follow_enabled', 'mouse_move_speed', 'mouse_move_only',
                    'startup_countdown', 'click_limit', 'duration_limit',
                    'failsafe_enabled', 'target_window_keyword', 'click_button',
                    'hold_ms', 'interval_unit', 'jitter_pct', 'use_multi_points',
                    'rhythm_mode', 'cps_min', 'cps_max', 'duty_pct',
                    'double_click_gap_ms',
                    'multi_points', 'click_area', 'hotkey_start',
                    'hotkey_emergency', 'autostart', 'close_to_tray')
            }
            self.save_config()
            self.log_message("首次运行：已写入推荐安全配置与「推荐安全」方案，进入 3 步向导")
        except Exception:
            pass

    def _show_first_run_guidance(self):
        self.show_onboarding_wizard(force=False)

    def _wizard_target_text(self):
        area = getattr(self, '_wizard_click_area', None) or self.config.get('click_area')
        try:
            if int(area.get('width', 1)) <= 1 and int(area.get('height', 1)) <= 1:
                return "当前目标：点 (%d, %d)" % (int(area['x']), int(area['y']))
            return "当前目标：区域 %dx%d @ (%d, %d)" % (
                int(area['width']), int(area['height']),
                int(area['x']), int(area['y']))
        except Exception:
            return "当前目标：未设置"

    def _wizard_refresh_preview(self, event=None):
        try:
            template_id = self._wizard_template_var.get()
            lines = _onboarding.summary_lines(
                template_id, self.config, getattr(self, '_wizard_click_area', None))
            self._wizard_preview_var.set("\n".join(lines))
        except Exception:
            pass
        try:
            self._wizard_target_var.set(self._wizard_target_text())
        except Exception:
            pass

    def _wizard_set_step(self, step):
        self._wizard_step = max(1, min(3, int(step)))
        for idx, frame in enumerate(self._wizard_step_frames, start=1):
            if idx == self._wizard_step:
                frame.pack(fill=tk.BOTH, expand=True, padx=18, pady=14)
            else:
                frame.pack_forget()
        self._wizard_step_var.set("步骤 %d / 3" % self._wizard_step)
        canvas = getattr(self, '_wizard_canvas', None)
        if canvas is not None:
            try:
                canvas.yview_moveto(0)
            except Exception:
                pass
        try:
            self._wizard_back_btn.configure(
                state='normal' if self._wizard_step > 1 else 'disabled')
            self._wizard_next_btn.configure(
                text='完成并进入运行台' if self._wizard_step == 3 else '下一步')
            self._wizard_error_var.set('')
        except Exception:
            pass
        self._wizard_refresh_preview()

    def _wizard_next(self):
        if self._wizard_step < 3:
            self._wizard_set_step(self._wizard_step + 1)
        else:
            self._finish_onboarding(self._wizard_template_var.get())

    def _wizard_back(self):
        if self._wizard_step > 1:
            self._wizard_set_step(self._wizard_step - 1)

    def _wizard_pick_region(self):
        try:
            self._wizard_window.withdraw()
            try:
                self._wizard_window.grab_release()
            except Exception:
                pass
            if getattr(self, '_region_selector', None) is None:
                self.root.after(0, self._open_wizard_region_selector)
        except Exception:
            self._wizard_error_var.set("打开取点遮罩失败，请稍后重试")

    def _open_wizard_region_selector(self):
        try:
            self._region_selector = RegionSelector(self.root, self._on_wizard_region_selected)
        except Exception as e:
            self._region_selector = None
            try:
                self._wizard_error_var.set("打开取点遮罩失败: %s" % e)
                self._restore_wizard_window()
            except Exception:
                pass

    def _on_wizard_region_selected(self, region):
        self._region_selector = None
        try:
            if region:
                if region.get('point'):
                    self._wizard_click_area = _onboarding.point_area(region['x'], region['y'])
                else:
                    self._wizard_click_area = {
                        'x': int(region['x']), 'y': int(region['y']),
                        'width': int(region['width']), 'height': int(region['height']),
                    }
                self._wizard_area_selected = True
        except Exception:
            pass
        self._restore_wizard_window()

    def _restore_wizard_window(self):
        try:
            self._wizard_window.deiconify()
            self._wizard_window.lift()
            if self.root.winfo_viewable():
                self._wizard_window.grab_set()
            self._wizard_refresh_preview()
        except Exception:
            pass

    def _wizard_use_cursor(self):
        self._wizard_click_area = self._onboarding_point_area()
        self._wizard_area_selected = True
        self._wizard_refresh_preview()

    def _wizard_save_safe_profile(self, cfg):
        try:
            self.config.setdefault('profiles', {})[_onboarding.SAFE_TEMPLATE['name']] = {
                k: cfg.get(k) for k in (
                    'interval_seconds', 'click_mode', 'prevent_sleep',
                    'mouse_follow_enabled', 'mouse_move_speed', 'mouse_move_only',
                    'startup_countdown', 'click_limit', 'duration_limit',
                    'failsafe_enabled', 'target_window_keyword', 'click_button',
                    'hold_ms', 'interval_unit', 'jitter_pct', 'use_multi_points',
                    'rhythm_mode', 'cps_min', 'cps_max', 'duty_pct',
                    'double_click_gap_ms',
                    'multi_points', 'click_area', 'hotkey_start',
                    'hotkey_emergency', 'autostart', 'close_to_tray')
            }
        except Exception:
            pass

    def _finish_onboarding(self, template_id, skipped=False):
        """应用模板并关闭向导；强制重开时“跳过”不覆盖当前参数。"""
        force = bool(getattr(self, '_wizard_force', False))
        try:
            start = self._wizard_hotkey_start_var.get().strip().lower()
            emergency = self._wizard_hotkey_emergency_var.get().strip().lower()
            explicit_area = getattr(self, '_wizard_click_area', None)
            if (not skipped
                    and _onboarding.template_requires_explicit_target(template_id)
                    and not getattr(self, '_wizard_area_selected', False)):
                raise ValueError('该模板会真实点击，请先在“目标区域”步骤选择目标')
            area = explicit_area or self._onboarding_point_area()
            if skipped:
                safe_cfg = _onboarding.safe_config(
                    self.config, click_area=area,
                    hotkey_start=start, hotkey_emergency=emergency)
                self._wizard_save_safe_profile(safe_cfg)
                if not force:
                    self.config = safe_cfg
                else:
                    self.config['onboarding_done'] = True
                    self.config['onboarding_template'] = _onboarding.SAFE_ID
            else:
                self.config = _onboarding.apply_template(
                    self.config, template_id, click_area=area,
                    hotkey_start=start, hotkey_emergency=emergency,
                    mark_done=True)
            self.first_run = False
            self.save_config()
            self.apply_config_to_ui()
            self._apply_ui_mode()
            self._show_page('run')
            self._close_wizard()
            self.log_message("首启向导：%s，目标 %s" % (
                '已跳过并使用安全试运行（只移动不点击）' if skipped else
                ('模板 ' + str(_onboarding.get_template(template_id)['name'])),
                self._wizard_target_text()))
        except Exception as e:
            try:
                self._wizard_error_var.set("应用失败: %s" % e)
            except Exception:
                pass

    def _close_wizard(self):
        try:
            window = getattr(self, '_wizard_window', None)
            if window is not None:
                try:
                    window.grab_release()
                except Exception:
                    pass
                window.destroy()
        finally:
            self._wizard_window = None
            self._wizard_step_frames = []

    def _onboarding_skip(self):
        self._finish_onboarding(_onboarding.SAFE_ID, skipped=True)

    def _focus_wizard_window(self):
        try:
            self._wizard_window.lift()
            self._wizard_window.focus_force()
        except Exception:
            pass

    def _resolve_wizard_palette(self):
        try:
            return self._resolve_palette()
        except Exception:
            return _theme_resolve_palette('light')

    def _wizard_size(self):
        _sw, _sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        wiz_w = min(self._ui_px(820), max(self._ui_px(640), _sw - self._ui_px(80)))
        wiz_h = min(self._ui_px(680), max(self._ui_px(500), _sh - self._ui_px(120)))
        return wiz_w, wiz_h

    def _init_wizard_state(self, force):
        self._wizard_force = bool(force)
        self._wizard_step = 1
        self._wizard_click_area = dict(self.config.get('click_area') or {})
        self._wizard_area_selected = False
        self._wizard_template_var = tk.StringVar(value='keep_online')
        self._wizard_target_var = tk.StringVar(value=self._wizard_target_text())
        self._wizard_preview_var = tk.StringVar()
        self._wizard_step_var = tk.StringVar(value='步骤 1 / 3')
        self._wizard_error_var = tk.StringVar()
        self._wizard_hotkey_start_var = tk.StringVar(
            value=str(self.config.get('hotkey_start', 'f6')).upper())
        self._wizard_hotkey_emergency_var = tk.StringVar(
            value=str(self.config.get('hotkey_emergency', 'f8')).upper())

    def _bind_wizard_scroll(self, win, canvas, host, host_id, vbar):
        """向导正文滚动区：同步滚动条并拦截滚轮，避免滚到主页面。"""
        def _on_host_configure(_event=None):
            canvas.configure(scrollregion=canvas.bbox('all'))
            _wizard_sync_scrollbar(host, canvas, vbar)

        def _on_canvas_configure(event):
            canvas.itemconfigure(host_id, width=event.width)
            _wizard_sync_scrollbar(host, canvas, vbar)

        def _on_wheel(event):
            # 向导打开时主页面仍在其下方；root.bind_all 的滚轮会滚错画布。
            # 在 Toplevel 层拦截并 return break，让滚轮只作用于向导正文。
            try:
                canvas.yview_scroll(_wizard_wheel_direction(event) * 3, 'units')
            except Exception:
                pass
            return 'break'

        host.bind(EVENT_CONFIGURE, _on_host_configure)
        canvas.bind(EVENT_CONFIGURE, _on_canvas_configure)
        for _seq in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            try:
                win.bind(_seq, _on_wheel, add='+')
            except Exception:
                pass

    def _show_wizard_window(self, win):
        try:
            win.update_idletasks()
            if self.root.winfo_viewable():
                w = win.winfo_width()
                h = win.winfo_height()
                x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w) // 2)
                y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h) // 2)
                # 不越出屏幕（1280x720 下窗口中心可能把标题栏顶到屏幕外）
                x = max(8, min(x, self.root.winfo_screenwidth() - w - 8))
                y = max(8, min(y, self.root.winfo_screenheight() - h - 48))
                win.geometry(GEOMETRY_OFFSET % (x, y))
                win.grab_set()
            win.focus_force()
        except Exception:
            pass

    def show_onboarding_wizard(self, force=False):
        """FR-01：选场景 → 取目标 → 确认热键；可跳过，设置页可重开。"""
        if getattr(self, '_wizard_window', None) is not None:
            self._focus_wizard_window()
            return
        if not force and not getattr(self, 'first_run', False):
            return
        pal = self._resolve_wizard_palette()
        self._init_wizard_state(force)

        win = tk.Toplevel(self.root)
        self._wizard_window = win
        win.title("首启向导 · AutoClicker")
        # T08731：向导高度按屏幕收敛（1280x720 下 680 高会把底部按钮裁掉），
        # 内容区改为可滚动，底部「上一步/下一步/跳过」始终可见。
        _wiz_w, _wiz_h = self._wizard_size()
        win.geometry(GEOMETRY_SIZE % (_wiz_w, _wiz_h))
        win.minsize(min(self._ui_px(760), _wiz_w), min(self._ui_px(520), _wiz_h))
        win.configure(bg=pal['bg'])
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", self._onboarding_skip)

        header = tk.Frame(win, bg=pal['primary'], padx=22, pady=14)
        header.grid(row=0, column=0, sticky='ew')
        win.grid_rowconfigure(1, weight=1)
        win.grid_columnconfigure(0, weight=1)
        tk.Label(header, text="欢迎使用 AutoClicker", bg=pal['primary'],
                 fg=pal['on_primary'], font=('微软雅黑', 18, 'bold')).pack(anchor=tk.W)
        tk.Label(header, text="3 步完成首次配置；不设置也能跳过，用推荐安全参数。",
                 bg=pal['primary'], fg=pal['on_primary'],
                 font=('微软雅黑', 10)).pack(anchor=tk.W, pady=(4, 0))
        tk.Label(header, textvariable=self._wizard_step_var, bg=pal['primary'],
                 fg=pal['on_primary'], font=('微软雅黑', 9, 'bold')).pack(anchor=tk.E)

        # 内容区可滚动：窗口高度不足时只滚正文，底部按钮固定可见（T08731）。
        body = tk.Frame(win, bg=pal['bg'])
        body.grid(row=1, column=0, sticky='nsew')
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        canvas = tk.Canvas(body, bg=pal['bg'], highlightthickness=0, bd=0)
        vbar = ttk.Scrollbar(body, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=vbar.set)
        canvas.grid(row=0, column=0, sticky='nsew')
        vbar.grid(row=0, column=1, sticky='ns')
        vbar.grid_remove()
        host = tk.Frame(canvas, bg=pal['bg'])
        host_id = canvas.create_window((0, 0), window=host, anchor='nw')
        self._bind_wizard_scroll(win, canvas, host, host_id, vbar)

        self._wizard_canvas = canvas
        self._wizard_step_frames = []

        # 第 1 步：场景
        step1 = tk.Frame(host, bg=pal['bg'])
        tk.Label(step1, text="第 1 步：选择使用场景", bg=pal['bg'], fg=pal['text'],
                 font=('微软雅黑', 13, 'bold')).pack(anchor=tk.W)
        tk.Label(step1, text="场景只影响间隔、停止条件和防锁屏；随时可在规则页修改。",
                 bg=pal['bg'], fg=pal['muted'], font=('微软雅黑', 9)).pack(anchor=tk.W, pady=(2, 8))
        for tpl in _onboarding.TEMPLATES:
            row = tk.Frame(step1, bg=pal['surface'], highlightthickness=1,
                           highlightbackground=pal['border'], padx=10, pady=6)
            row.pack(fill=tk.X, pady=3)
            tk.Radiobutton(row, text=tpl['name'], variable=self._wizard_template_var,
                           value=tpl['id'], command=self._wizard_refresh_preview,
                           bg=pal['surface'], fg=pal['text'], selectcolor=pal['surface'],
                           activebackground=pal['surface'], activeforeground=pal['text'],
                           font=('微软雅黑', 10, 'bold'), anchor=tk.W).pack(anchor=tk.W)
            tk.Label(row, text=tpl['description'], bg=pal['surface'], fg=pal['muted'],
                     font=('微软雅黑', 9), justify=tk.LEFT,
                     wraplength=self._ui_px(680)).pack(anchor=tk.W, padx=(24, 0))
        preview = tk.LabelFrame(step1, text="模板摘要", bg=pal['surface'], fg=pal['text'],
                                font=('微软雅黑', 9, 'bold'), padx=10, pady=6)
        preview.pack(fill=tk.X, pady=(8, 0))
        tk.Label(preview, textvariable=self._wizard_preview_var, bg=pal['surface'],
                 fg=pal['text'], justify=tk.LEFT, anchor=tk.W,
                 font=('微软雅黑', 9)).pack(anchor=tk.W)
        self._wizard_step_frames.append(step1)

        # 第 2 步：目标
        step2 = tk.Frame(host, bg=pal['bg'])
        tk.Label(step2, text="第 2 步：选择点击目标", bg=pal['bg'], fg=pal['text'],
                 font=('微软雅黑', 13, 'bold')).pack(anchor=tk.W)
        tk.Label(step2, text="拖拽框选区域，或单击取一个点；也可以直接使用当前鼠标位置。",
                 bg=pal['bg'], fg=pal['muted'], font=('微软雅黑', 9),
                 wraplength=self._ui_px(690)).pack(anchor=tk.W, pady=(2, 8))
        target_box = tk.Frame(step2, bg=pal['surface'], highlightthickness=1,
                              highlightbackground=pal['border'], padx=14, pady=14)
        target_box.pack(fill=tk.X)
        tk.Label(target_box, textvariable=self._wizard_target_var, bg=pal['surface'],
                 fg=pal['primary'], font=('微软雅黑', 12, 'bold')).pack(anchor=tk.W)
        btn_row = tk.Frame(target_box, bg=pal['surface'])
        btn_row.pack(anchor=tk.W, pady=(10, 0))
        ttk.Button(btn_row, text="框选区域", command=self._wizard_pick_region).pack(
            side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_row, text="使用当前鼠标位置",
                   command=self._wizard_use_cursor).pack(side=tk.LEFT)
        tk.Label(step2, text="提示：选“保持在线”时只会移动鼠标，不会点击；选签到/连点才会执行点击。",
                 bg=pal['bg'], fg=pal['muted'], font=('微软雅黑', 9),
                 wraplength=self._ui_px(690)).pack(anchor=tk.W, pady=(10, 0))
        self._wizard_step_frames.append(step2)

        # 第 3 步：热键
        step3 = tk.Frame(host, bg=pal['bg'])
        tk.Label(step3, text="第 3 步：确认快捷键", bg=pal['bg'], fg=pal['text'],
                 font=('微软雅黑', 13, 'bold')).pack(anchor=tk.W)
        tk.Label(step3, text="默认 F6 开始/停止，F8 或 Esc 随时急停。",
                 bg=pal['bg'], fg=pal['muted'], font=('微软雅黑', 9)).pack(anchor=tk.W, pady=(2, 12))
        hotkey_box = tk.Frame(step3, bg=pal['surface'], highlightthickness=1,
                              highlightbackground=pal['border'], padx=16, pady=16)
        hotkey_box.pack(fill=tk.X)
        row1 = tk.Frame(hotkey_box, bg=pal['surface'])
        row1.pack(fill=tk.X, pady=3)
        tk.Label(row1, text="开始 / 停止：", bg=pal['surface'], fg=pal['text'],
                 font=('微软雅黑', 10, 'bold'), width=14, anchor=tk.W).pack(side=tk.LEFT)
        ttk.Combobox(row1, textvariable=self._wizard_hotkey_start_var,
                     values=('F6', 'F7', 'F9', 'F10', 'F11', 'F12'),
                     state='readonly', width=10).pack(side=tk.LEFT)
        row2 = tk.Frame(hotkey_box, bg=pal['surface'])
        row2.pack(fill=tk.X, pady=3)
        tk.Label(row2, text="紧急停止：", bg=pal['surface'], fg=pal['text'],
                 font=('微软雅黑', 10, 'bold'), width=14, anchor=tk.W).pack(side=tk.LEFT)
        ttk.Combobox(row2, textvariable=self._wizard_hotkey_emergency_var,
                     values=('F8', 'F9', 'F10', 'ESC'),
                     state='readonly', width=10).pack(side=tk.LEFT)
        tk.Label(hotkey_box, text="Esc 始终保留为系统级急停；两个快捷键不能相同。",
                 bg=pal['surface'], fg=pal['muted'], font=('微软雅黑', 9)).pack(
                     anchor=tk.W, pady=(10, 0))
        tk.Label(step3, text="完成后点「完成并进入运行台」，再按 F6 或点底部「启动」开始。",
                 bg=pal['bg'], fg=pal['muted'], font=('微软雅黑', 9),
                 wraplength=self._ui_px(690)).pack(anchor=tk.W, pady=(12, 0))
        self._wizard_step_frames.append(step3)

        footer = tk.Frame(win, bg=pal['bg'], padx=18, pady=12)
        footer.grid(row=2, column=0, sticky='ew')
        ttk.Button(footer, text="跳过（推荐安全）",
                   command=self._onboarding_skip).pack(side=tk.LEFT)
        self._wizard_next_btn = ttk.Button(footer, text="下一步", command=self._wizard_next)
        self._wizard_next_btn.pack(side=tk.RIGHT)
        self._wizard_back_btn = ttk.Button(footer, text="上一步", command=self._wizard_back)
        self._wizard_back_btn.pack(side=tk.RIGHT, padx=(0, 8))
        tk.Label(win, textvariable=self._wizard_error_var, bg=pal['bg'],
                 fg=pal['danger'], font=('微软雅黑', 9)).grid(
                     row=3, column=0, sticky='ew', padx=18)

        # T08731：底部导航/跳转按钮图标化（下一步的文案由 _wizard_set_step 动态切换）
        self._iconize_toplevel(win)
        self._wizard_set_step(1)
        self._show_wizard_window(win)


    # ==================== FR-02 启动确认 + 结束摘要 ====================
    def _confirmation_snapshot(self, interval, countdown, click_limit,
                               duration_limit, jitter, hold_ms,
                               rhythm_mode='interval', cps_range=(None, None),
                               duty_pct=0, double_gap_ms=30):
        """用当前控件值拼出确认快照，确保确认框与实际启动参数一致。"""
        snapshot = dict(self.config or {})
        snapshot.update({
            'interval_seconds': interval,
            'interval_unit': self.interval_unit_var.get(),
            'rhythm_mode': rhythm_mode,
            'cps_min': cps_range[0] if cps_range else None,
            'cps_max': cps_range[1] if cps_range else None,
            'duty_pct': duty_pct,
            'double_click_gap_ms': double_gap_ms,
            'click_mode': self.mode_var.get(),
            'click_button': self.click_button_var.get(),
            'hold_ms': hold_ms,
            'jitter_pct': jitter,
            'click_limit': click_limit,
            'duration_limit': duration_limit,
            'startup_countdown': countdown,
            'prevent_sleep': self.prevent_sleep_var.get(),
            'failsafe_enabled': self.failsafe_var.get(),
            'mouse_move_only': self.mouse_move_only_var.get(),
            'use_multi_points': self.use_multi_points_var.get(),
            'multi_points': self.config.get('multi_points', []),
            'target_window_keyword': self.target_window_var.get().strip(),
            'hotkey_start': self.config.get('hotkey_start', 'f6'),
            'hotkey_emergency': self.config.get('hotkey_emergency', 'f8'),
            'start_confirm_enabled': self.config.get('start_confirm_enabled', True),
        })
        return snapshot

    def _confirm_start(self, snapshot, source='manual'):
        """按设置决定是否弹确认；定时任务跳过，避免无人值守卡在弹窗。"""
        if not _run_report.should_confirm_start(snapshot, source):
            if source == 'schedule':
                self.log_message("定时任务启动：跳过启动前确认")
            return True
        confirmed = self.show_start_confirmation(_run_report.build_start_lines(snapshot))
        if confirmed:
            self.log_message("启动前确认已通过")
        return confirmed

    def show_start_confirmation(self, lines):
        """展示启动参数确认框，返回用户是否继续；勾选可记住关闭后续确认。"""
        try:
            pal = self._resolve_palette()
        except Exception:
            pal = _theme_resolve_palette('light')
        win = tk.Toplevel(self.root)
        self._start_confirm_window = win
        self._start_confirm_result = False
        win.title("启动前确认 · AutoClicker")
        win.configure(bg=pal['bg'])
        win.resizable(False, False)
        if self.root.winfo_viewable():
            win.transient(self.root)

        tk.Label(win, text="即将开始自动点击", bg=pal['bg'], fg=pal['text'],
                 font=('微软雅黑', 16, 'bold')).pack(anchor=tk.W, padx=22, pady=(18, 4))
        tk.Label(win, text="请确认以下参数；取消不会启动。", bg=pal['bg'],
                 fg=pal['muted'], font=('微软雅黑', 9)).pack(anchor=tk.W, padx=22)

        card = tk.Frame(win, bg=pal['surface'], highlightthickness=1,
                        highlightbackground=pal['border'], padx=14, pady=10)
        card.pack(fill=tk.X, padx=22, pady=(12, 8))
        for line in lines:
            tk.Label(card, text=str(line), bg=pal['surface'], fg=pal['text'],
                     font=('微软雅黑', 10), justify=tk.LEFT, anchor=tk.W,
                     wraplength=self._ui_px(470)).pack(anchor=tk.W, pady=2)

        self._start_confirm_remember_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(win, text="以后不再显示此确认（可在设置中重新开启）",
                        variable=self._start_confirm_remember_var).pack(
                            anchor=tk.W, padx=22, pady=(2, 4))

        btns = ttk.Frame(win)
        btns.pack(fill=tk.X, padx=22, pady=(8, 18))
        ttk.Button(btns, text="取消",
                   command=lambda: self._finish_start_confirmation(False)).pack(
                       side=tk.RIGHT, padx=(8, 0))
        ttk.Button(btns, text="继续并启动",
                   command=lambda: self._finish_start_confirmation(True)).pack(
                       side=tk.RIGHT)

        win.protocol("WM_DELETE_WINDOW",
                     lambda: self._finish_start_confirmation(False))
        win.bind(EVENT_ESCAPE, lambda _e: self._finish_start_confirmation(False))
        win.bind(EVENT_RETURN, lambda _e: self._finish_start_confirmation(True))
        # T08731：确认框按钮图标化
        self._iconize_toplevel(win)
        win.update_idletasks()
        if self.root.winfo_viewable():
            x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - win.winfo_width()) // 2)
            y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - win.winfo_height()) // 2)
            win.geometry(GEOMETRY_OFFSET % (x, y))
            win.grab_set()
        else:
            win.geometry(GEOMETRY_OFFSET % (
                max(0, (win.winfo_screenwidth() - win.winfo_width()) // 2),
                max(0, (win.winfo_screenheight() - win.winfo_height()) // 3)))
        win.lift()
        win.focus_force()
        self.root.wait_window(win)
        return bool(self._start_confirm_result)

    def _finish_start_confirmation(self, confirmed):
        """关闭启动确认框；仅在“继续”时应用“不再提示”。"""
        win = getattr(self, '_start_confirm_window', None)
        if win is None:
            return
        try:
            if confirmed and self._start_confirm_remember_var.get():
                self.config['start_confirm_enabled'] = False
                self.save_config()
                try:
                    self.confirm_start_var.set(False)
                except Exception:
                    pass
                self.log_message("启动前确认已关闭（用户勾选不再提示）")
            self._start_confirm_result = bool(confirmed)
            try:
                win.grab_release()
            except Exception:
                pass
            win.destroy()
        finally:
            self._start_confirm_window = None

    def show_end_summary(self, stats=None):
        """停止后展示本次运行摘要，并提供 JSON/CSV 导出。"""
        stats = stats or getattr(self, 'last_run_stats', None) or {}
        try:
            pal = self._resolve_palette()
        except Exception:
            pal = _theme_resolve_palette('light')
        self._close_end_summary()
        win = tk.Toplevel(self.root)
        self._end_summary_window = win
        win.title("运行结束 · 摘要")
        win.configure(bg=pal['bg'])
        win.resizable(False, False)
        if self.root.winfo_viewable():
            win.transient(self.root)

        tk.Label(win, text="本次运行已停止", bg=pal['bg'], fg=pal['text'],
                 font=('微软雅黑', 16, 'bold')).pack(anchor=tk.W, padx=22, pady=(18, 4))
        tk.Label(win, text="统计来自运行快照，与日志中的运行摘要一致。",
                 bg=pal['bg'], fg=pal['muted'],
                 font=('微软雅黑', 9)).pack(anchor=tk.W, padx=22)
        card = tk.Frame(win, bg=pal['surface'], highlightthickness=1,
                        highlightbackground=pal['border'], padx=14, pady=10)
        card.pack(fill=tk.X, padx=22, pady=(12, 6))
        for line in _run_report.build_end_lines(stats):
            tk.Label(card, text=str(line), bg=pal['surface'], fg=pal['text'],
                     font=('微软雅黑', 10), justify=tk.LEFT, anchor=tk.W,
                     wraplength=self._ui_px(470)).pack(anchor=tk.W, pady=2)

        btns = ttk.Frame(win)
        btns.pack(fill=tk.X, padx=22, pady=(8, 18))
        ttk.Button(btns, text="导出 JSON",
                   command=lambda: self._export_last_run_stats('json')).pack(
                       side=tk.LEFT)
        ttk.Button(btns, text="导出 CSV",
                   command=lambda: self._export_last_run_stats('csv')).pack(
                       side=tk.LEFT, padx=(8, 0))
        ttk.Button(btns, text="关闭", command=self._close_end_summary).pack(
            side=tk.RIGHT)
        win.protocol("WM_DELETE_WINDOW", self._close_end_summary)
        win.bind(EVENT_ESCAPE, lambda _e: self._close_end_summary())
        # T08731：结束摘要按钮图标化
        self._iconize_toplevel(win)
        win.update_idletasks()
        if self.root.winfo_viewable():
            x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - win.winfo_width()) // 2)
            y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - win.winfo_height()) // 2)
            win.geometry(GEOMETRY_OFFSET % (x, y))
            win.grab_set()
        else:
            win.geometry(GEOMETRY_OFFSET % (
                max(0, (win.winfo_screenwidth() - win.winfo_width()) // 2),
                max(0, (win.winfo_screenheight() - win.winfo_height()) // 3)))
        win.lift()
        win.focus_force()

    def _close_end_summary(self):
        win = getattr(self, '_end_summary_window', None)
        if win is None:
            return
        try:
            try:
                win.grab_release()
            except Exception:
                pass
            win.destroy()
        finally:
            self._end_summary_window = None

    def _export_last_run_stats(self, fmt=None):
        """导出最近一次运行统计；fmt 为空时按文件扩展名判断。"""
        from tkinter import filedialog
        stats = getattr(self, 'last_run_stats', None)
        if not stats or not stats.get('timestamp'):
            messagebox.showinfo("提示", "暂无可导出的运行统计（请先完成一次运行）")
            return
        try:
            stamp = str(stats.get('timestamp', '')).replace(':', '-').replace('T', '-')
            if fmt in ('json', 'csv'):
                types = [("JSON", JSON_FILE_PATTERN)] if fmt == 'json' else [("CSV", CSV_FILE_PATTERN)]
                path = filedialog.asksaveasfilename(
                    defaultextension='.' + fmt, filetypes=types,
                    initialfile='AutoClicker-run-%s.%s' % (stamp, fmt),
                    title=MSG_EXPORT_RUN_STATS)
            else:
                path = filedialog.asksaveasfilename(
                    defaultextension=JSON_EXTENSION,
                    filetypes=[("JSON", JSON_FILE_PATTERN), ("CSV", CSV_FILE_PATTERN)],
                    initialfile='AutoClicker-run-%s.json' % stamp,
                    title=MSG_EXPORT_RUN_STATS)
            if not path:
                return
            out_fmt = fmt or ('csv' if path.lower().endswith('.csv') else 'json')
            _run_report.write_stats(path, stats, out_fmt)
            self.log_message("运行统计已导出(%s)：%s" % (out_fmt, path))
            messagebox.showinfo(
                "导出成功", "运行统计已导出：\n" + path,
                parent=getattr(self, '_end_summary_window', None) or self.root)
        except Exception as e:
            messagebox.showerror(
                "错误", "导出失败: " + str(e),
                parent=getattr(self, '_end_summary_window', None) or self.root)

    def export_run_stats(self):
        """将最近一次运行统计导出为 JSON / CSV（REQ-004）"""
        self._export_last_run_stats()

    # ==================== FR-L01 Wayland 降级指引 ====================
    def show_input_diag(self):
        """展示会话输入能力诊断与可执行的修复指引（不静默失败）"""
        try:
            self.log_message("会话输入能力诊断：%s / 可用=%s"
                             % (self.input_session, self.input_ok))
        except Exception:
            pass
        fix = ""
        try:
            report = self.refresh_diagnostics()
            for item in (report or {}).get('checks', []):
                if item.get('id') == 'input' and item.get('fix'):
                    fix = item['fix']
                    break
        except Exception:
            pass
        messagebox.showwarning(
            "当前会话不支持模拟输入",
            "会话类型：%s\n\n%s\n\n启动按钮、启动热键与测试点击均已禁用。"
            "%s\n\n设置页 → 诊断中心可复制脱敏诊断包。"
            % (self.input_session, self.input_reason,
               ("\n\n修复建议：\n" + fix) if fix else ""))

    # ==================== 8.3 错误提示分级组件 ====================
    def clear_field_error(self):
        """清除字段级行内红字。"""
        try:
            self.field_error_label.config(text='')
        except Exception:
            pass

    def show_field_error(self, message):
        """字段级：行内红字，不弹窗。"""
        try:
            self.field_error_label.config(text=message)
        except Exception:
            pass

    def show_operation_message(self, message, level='operation', timeout=0):
        """操作级：顶部可关闭横幅；fatal 级额外记录日志并弹模态框。"""
        if threading.current_thread() is not threading.main_thread():
            try:
                self._ui(self.show_operation_message, message, level, timeout)
            except Exception:
                pass
            return
        if level == 'fatal':
            try:
                self.log_message("致命错误：" + message)
            except Exception:
                pass
            messagebox.showerror("错误", message)
            return
        try:
            self._notice_bar.show(message, level='operation', timeout=timeout,
                                  before=getattr(self, 'header_frame', None))
        except Exception:
            pass
        try:
            self.log_message("操作提示：" + message)
        except Exception:
            pass

    def show_fatal_error(self, message, title="错误"):
        """致命级：模态对话框 + 日志（供启动/配置类不可恢复错误复用）。"""
        if threading.current_thread() is not threading.main_thread():
            try:
                self._ui(self.show_fatal_error, message, title)
            except Exception:
                pass
            return
        try:
            self.log_message("致命错误：" + message)
        except Exception:
            pass
        messagebox.showerror(title, message)

    def _refresh_profile_combo(self):
        try:
            names = list(self.config.get('profiles', {}).keys())
            self.profile_combo['values'] = names
            cur = self.config.get('current_profile')
            if cur and cur in names:
                self.profile_var.set(cur)
            elif names:
                self.profile_var.set(names[0])
            else:
                self.profile_var.set('')
        except Exception:
            pass

    def profile_save(self):
        """CX-09：将当前参数保存为命名方案"""
        from tkinter import simpledialog
        name = simpledialog.askstring("保存方案", "请输入方案名称：")
        if not name:
            return
        name = name.strip()
        keys = ['interval_seconds', 'click_mode', 'prevent_sleep', 'mouse_follow_enabled',
                'mouse_move_speed', 'mouse_move_only', 'startup_countdown', 'click_limit',
                'duration_limit', 'failsafe_enabled', 'target_window_keyword',
                'click_button', 'hold_ms',
                'interval_unit', 'jitter_pct', 'use_multi_points', 'multi_points', 'click_area',
                'rhythm_mode', 'cps_min', 'cps_max', 'duty_pct', 'double_click_gap_ms',
                'hotkey_start', 'hotkey_emergency', 'autostart', 'close_to_tray']
        snap = {k: self.config.get(k) for k in keys}
        self.config.setdefault('profiles', {})[name] = snap
        self.config['current_profile'] = name
        self.save_config()
        self._refresh_profile_combo()
        self.log_message("已保存配置方案：" + name)

    def profile_switch(self):
        name = self.profile_var.get()
        if not name or name not in self.config.get('profiles', {}):
            messagebox.showerror("错误", "请先选择有效方案")
            return
        snap = self.config['profiles'][name]
        for k, v in snap.items():
            self.config[k] = v
        self.config['current_profile'] = name
        self.save_config()
        self.apply_config_to_ui()
        self.log_message("已切换到配置方案：" + name)

    def profile_delete(self):
        name = self.profile_var.get()
        if not name or name not in self.config.get('profiles', {}):
            return
        del self.config['profiles'][name]
        if self.config.get('current_profile') == name:
            self.config['current_profile'] = None
        self.save_config()
        self._refresh_profile_combo()
        self.log_message("已删除配置方案：" + name)

    def profile_export(self):
        try:
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(defaultextension=JSON_EXTENSION,
                                               filetypes=[("JSON", JSON_FILE_PATTERN)],
                                               title="导出配置方案")
            if not path:
                return
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(self.config.get('profiles', {}), f, ensure_ascii=False, indent=2)
            self.log_message("配置方案已导出：" + path)
        except Exception as e:
            messagebox.showerror("错误", "导出失败: " + str(e))

    def profile_import(self):
        try:
            from tkinter import filedialog
            path = filedialog.askopenfilename(filetypes=[("JSON", JSON_FILE_PATTERN)], title="导入配置方案")
            if not path:
                return
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.config.setdefault('profiles', {}).update(data)
                self.save_config()
                self._refresh_profile_combo()
                self.log_message("配置方案已导入：" + str(len(data)) + " 个")
        except Exception as e:
            messagebox.showerror("错误", "导入失败: " + str(e))

    def apply_config_to_ui(self):
        """将 config 参数回填到所有 UI 控件（方案切换 / 迁移后调用）

        回填期间挂起输入变量 trace，避免 interval 先写入触发 save_config，
        把尚未回填的 click_limit/duration_limit 用旧值覆盖掉配置。
        """
        self._config_ui_syncing = True
        try:
            self.interval_var.set(str(self.config.get('interval_seconds', 10)))
            self.mode_var.set(self.config.get('click_mode', 'random'))
            self.prevent_sleep_var.set(self.config.get('prevent_sleep', True))
            self.mouse_follow_var.set(self.config.get('mouse_follow_enabled', True))
            self.mouse_speed_var.set(str(self.config.get('mouse_move_speed', 0.1)))
            self.mouse_move_only_var.set(self.config.get('mouse_move_only', False))
            self.countdown_var.set(str(self.config.get('startup_countdown', 3)))
            self.click_limit_var.set(str(self.config.get('click_limit', 0)))
            self.duration_limit_var.set(str(self.config.get('duration_limit', 0)))
            self.failsafe_var.set(self.config.get('failsafe_enabled', False))
            # 旧配置/旧方案可能同时开了「只移动不点击 + failsafe」，回填时统一收敛
            self._refresh_failsafe_check()
            self.target_window_var.set(str(self.config.get('target_window_keyword', '')))
            self.close_to_tray_var.set(self.config.get('close_to_tray', True))
            self.click_button_var.set(self.config.get('click_button', 'left'))
            self.hold_ms_var.set(str(self.config.get('hold_ms', 10)))
            self.interval_unit_var.set(self.config.get('interval_unit', 's'))
            self.jitter_var.set(str(self.config.get('jitter_pct', 0)))
            self.use_cps_var.set(self.config.get('rhythm_mode', 'interval') == 'cps')
            self.cps_min_var.set(str(self.config.get('cps_min', 10)))
            self.cps_max_var.set(str(self.config.get('cps_max', 50)))
            self.duty_pct_var.set(str(self.config.get('duty_pct', 0)))
            self.double_gap_var.set(str(self.config.get('double_click_gap_ms', 30)))
            self.use_multi_points_var.set(self.config.get('use_multi_points', False))
            self.autostart_var.set(self.config.get('autostart', False))
            if getattr(self, 'confirm_start_var', None) is not None:
                self.confirm_start_var.set(bool(self.config.get('start_confirm_enabled', True)))
            self.hotkey_start_var.set(self.config.get('hotkey_start', 'f6'))
            self.hotkey_emergency_var.set(self.config.get('hotkey_emergency', 'f8'))
            sched = self.config.get('schedule') or {}
            self.schedule_enabled_var.set(bool(sched.get('enabled', False)))
            self.schedule_start_var.set(str(sched.get('start_at', '09:00')))
            self.schedule_stop_var.set(str(sched.get('stop_after_min', 0)))
            self.schedule_days_var.set(self._weekdays_to_label(sched.get('weekdays', [1, 2, 3, 4, 5])))
            if getattr(self, 'schedule_periods_var', None) is not None:
                self.schedule_periods_var.set(_engine_periods_to_text(sched.get('periods') or []))
            self._refresh_multi_point_listbox()
        except Exception as e:
            print("回填 UI 失败: " + str(e))
        finally:
            self._config_ui_syncing = False

    def on_mouse_speed_changed(self, value):
        """鼠标移动速度改变时的回调"""
        try:
            speed = float(value)
            self.config['mouse_move_speed'] = speed
            self.save_config()
            self.mouse_speed_label.config(text=f"{speed:.2f}")
        except Exception as e:
            print(MSG_SAVE_CONFIG_FAILED + str(e))
                
    def setup_ui(self):
        """信息架构：顶部状态条 + 左侧 4 导航 + 底部固定操作条（FR-24）。"""
        # AC-05：窗口高度按逻辑像素判定，DPI 放大后仍能得到与 96dpi 一致的紧凑程度。
        self._compact_layout = self._compute_compact_layout()
        self.root.minsize(getattr(self, '_min_w', 600), getattr(self, '_min_h', 420))

        main_container = ttk.Frame(self.root)
        main_container.pack(fill=tk.BOTH, expand=True)

        topbar = ttk.Frame(main_container, padding=(12, 8, 12, 4))
        topbar.pack(side=tk.TOP, fill=tk.X)
        bottom_bar = ttk.Frame(main_container, padding=(12, 6, 12, 8))
        bottom_bar.pack(side=tk.BOTTOM, fill=tk.X)
        body = ttk.Frame(main_container)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        nav_panel = ttk.Frame(body, padding=(6, 8, 4, 8))
        nav_panel.pack(side=tk.LEFT, fill=tk.Y)
        nav_panel.pack_propagate(False)
        # T08731：导航改为纯图标（60px 逻辑宽），正文视口比旧 156px 文本导航更宽。
        self._nav_width = self._ui_px(60)
        nav_panel.configure(width=self._nav_width)
        content_host = ttk.Frame(body)
        content_host.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        content_host.grid_rowconfigure(0, weight=1)
        content_host.grid_columnconfigure(0, weight=1)

        self._page_holders = {}
        self._page_canvases = {}
        self._page_frames = {}
        self.main_canvas = None
        self.run_page = self._create_page(content_host, 'run', padding=10)
        self.rules_page = self._create_page(content_host, 'rules', padding=14)
        # 记录/设置页内部已有卡片间距，横向再留 14px 会把 660 默认窗口的
        # 请求宽顶到 607/591（画布仅 585），在兼容性检查里表现为横向溢出。
        # 只收横向 padding，纵向留白保持不变。
        self.records_page = self._create_page(
            content_host, 'records', padding=(0, 14, 0, 14))
        self.settings_page = self._create_page(
            content_host, 'settings', padding=(2, 14, 2, 14))
        self.main_frame = self.run_page
        self._bind_main_mousewheel()

        # 左侧导航不超过 4 项；T08731 起图标化，文字只通过 Tooltip 传达。
        self._nav_title_label = ttk.Label(
            nav_panel, text="AC", font=('微软雅黑', 12, 'bold'))
        self._nav_title_label.pack(anchor=tk.CENTER, pady=(4, 10))
        self.nav_buttons = {}
        for key, label in (('run', '运行台'), ('rules', '规则'),
                           ('records', '记录'), ('settings', '设置')):
            btn = tk.Button(nav_panel, text=label, anchor=tk.CENTER,
                            command=lambda k=key: self._show_page(k),
                            font=('微软雅黑', 10, 'bold'), padx=0, pady=6,
                            relief=tk.FLAT, bd=0, cursor='hand2',
                            takefocus=True)
            btn.pack(fill=tk.X, pady=2)
            self.nav_buttons[key] = btn
        self._nav_hint_label = ttk.Label(
            nav_panel, text="F6\nF8/ESC", font=('微软雅黑', 7),
            foreground=self._color('muted'), justify=tk.CENTER,
            anchor=tk.CENTER)
        self._nav_hint_label.pack(side=tk.BOTTOM, pady=8)

        # ==================== 顶部状态条 ====================
        header_frame = ttk.Frame(topbar)
        header_frame.pack(fill=tk.X)
        self.header_frame = header_frame
        # 8.3 操作级提示：顶部可关闭横幅（按需 pack，位于 header 之前）
        self._notice_bar = NoticeBar(topbar, self._color)

        title_container = ttk.Frame(header_frame)
        title_container.pack(fill=tk.X)
        title_label = ttk.Label(title_container, text="桌面自动点击工具",
                               font=('微软雅黑', 16, 'bold'))
        title_label.pack(side=tk.LEFT)
        self.title_version_label = ttk.Label(
            title_container, text=get_version_text(),
            font=('微软雅黑', 8), foreground=self._color('muted'))
        self.title_version_label.pack(side=tk.LEFT, padx=(10, 0))

        # FR-25：简单 / 高级双模式，记住选择，切换不重置参数
        mode_frame = ttk.Frame(title_container)
        mode_frame.pack(side=tk.LEFT, padx=(14, 0))
        ttk.Label(mode_frame, text="模式", font=('微软雅黑', 8),
                  foreground=self._color('muted')).pack(side=tk.LEFT, padx=(0, 3))
        self.ui_mode_var = tk.StringVar(value=self.config.get('ui_mode', 'simple'))
        for text, value in (("简单", "simple"), ("高级", "advanced")):
            ttk.Radiobutton(mode_frame, text=text, value=value,
                            variable=self.ui_mode_var,
                            command=self.on_ui_mode_change).pack(side=tk.LEFT, padx=2)

        self.status_indicator = tk.Canvas(title_container, width=12, height=12,
                                         highlightthickness=0, bg='white')
        self.status_indicator.pack(side=tk.RIGHT, padx=5)
        self.status_circle = self.status_indicator.create_oval(2, 2, 10, 10, fill=self._color('muted'), outline='')
        self.status_text_label = ttk.Label(title_container, text="已停止",
                                          font=('微软雅黑', 11, 'bold'),
                                          foreground=self._color('muted'))
        self.status_text_label.pack(side=tk.RIGHT, padx=5)

        # 顶部固定状态条：状态/倒计时/计数/运行时长
        status_strip = ttk.Frame(topbar)
        status_strip.pack(fill=tk.X, pady=(5, 0))
        self.status_bar = status_strip
        self.sb_status_label = ttk.Label(status_strip, text="● 已停止",
                                         font=('微软雅黑', 9, 'bold'),
                                         foreground=self._color('muted'))
        self.sb_status_label.pack(side=tk.LEFT)
        ttk.Label(status_strip, text="倒计时", font=('微软雅黑', 8)).pack(
            side=tk.LEFT, padx=(10, 3))
        self.countdown_bar = ttk.Progressbar(status_strip, orient='horizontal',
                                             length=110, mode='determinate', maximum=100)
        self.countdown_bar.pack(side=tk.LEFT, padx=(0, 4))
        self.countdown_bar['value'] = 0
        self.sb_countdown_label = ttk.Label(status_strip, text="--",
                                            font=('微软雅黑', 8),
                                            foreground=self._color('muted'))
        self.sb_countdown_label.pack(side=tk.LEFT, padx=(0, 12))
        self.sb_count_label = ttk.Label(status_strip, text="总点击: 0", font=('微软雅黑', 9))
        self.sb_count_label.pack(side=tk.LEFT, padx=(0, 12))
        self.sb_success_label = ttk.Label(status_strip, text="成功: 0",
                                          font=('微软雅黑', 9),
                                          foreground=self._color('success'))
        self.sb_success_label.pack(side=tk.LEFT, padx=(0, 10))
        self.sb_fail_label = ttk.Label(status_strip, text="失败: 0",
                                       font=('微软雅黑', 9),
                                       foreground=self._color('danger'))
        self.sb_fail_label.pack(side=tk.LEFT, padx=(0, 10))
        self.sb_runtime_label = ttk.Label(status_strip, text="运行时长: 00:00",
                                          font=('微软雅黑', 9),
                                          foreground=self._color('primary'))
        self.sb_runtime_label.pack(side=tk.LEFT)
        self.sb_session_label = ttk.Label(status_strip, text="会话保持: 未启用",
                                          font=('微软雅黑', 8),
                                          foreground=self._color('muted'))
        self.sb_session_label.pack(side=tk.RIGHT, padx=(8, 0))

        # FR-L01 / 6.12.1：Wayland 降级横幅（可关闭；纯文本，保持 UI-02 零 emoji）
        if not self.input_ok:
            warn_bar = tk.Frame(topbar, bg=self._color('warning'))
            warn_bar.pack(fill=tk.X, pady=(6, 0))
            tk.Label(warn_bar,
                     text="注意：Wayland 会话不支持模拟输入，启动已禁用",
                     bg=self._color('warning'), fg=self._color('on_warning'),
                     font=('微软雅黑', 9, 'bold'), wraplength=self._ui_px(500),
                     justify=tk.LEFT, anchor=tk.W).pack(
                         side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 6), pady=5)
            tk.Button(warn_bar, text="详情", command=self.show_input_diag,
                      relief=tk.FLAT, bd=0, bg=self._color('warning'), fg=self._color('on_warning'),
                      activebackground=self._shade(self._color('warning')),
                      activeforeground=self._color('on_warning'),
                      font=('微软雅黑', 9, 'underline'), cursor='hand2').pack(
                          side=tk.RIGHT, padx=(0, 6))
            tk.Button(warn_bar, text="×", command=warn_bar.destroy,
                      relief=tk.FLAT, bd=0, bg=self._color('warning'), fg=self._color('on_warning'),
                      activebackground=self._shade(self._color('warning')),
                      activeforeground=self._color('on_warning'),
                      font=('微软雅黑', 11, 'bold'), cursor='hand2').pack(
                          side=tk.RIGHT, padx=(0, 4))
            self._input_banner = warn_bar

        # ==================== 运行台（FR-26） ====================
        run_card = ttk.LabelFrame(self.run_page, text="运行台", padding="10")
        run_card.pack(fill=tk.X, pady=(0, 14))
        self.run_card = run_card

        dashboard = ttk.Frame(run_card)
        dashboard.pack(fill=tk.X)
        ring_frame = tk.Frame(dashboard, bg=self._color('surface'))
        ring_frame.pack(side=tk.LEFT, padx=(0, 18), anchor=tk.N)
        self.run_ring_frame = ring_frame
        self.run_ring_canvas = tk.Canvas(
            ring_frame, width=176, height=176, highlightthickness=0,
            bg=self._color('surface'))
        self.run_ring_canvas.pack()
        self._draw_run_ring()

        dashboard_right = ttk.Frame(dashboard)
        dashboard_right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.run_state_label = ttk.Label(
            dashboard_right, text="已停止", font=('微软雅黑', 20, 'bold'),
            foreground=self._color('muted'))
        # 状态大字由状态环承担，右侧只保留更具体的运行详情，避免同一状态重复出现。
        self.run_state_detail_var = tk.StringVar(value="等待开始")
        self.run_state_detail_label = ttk.Label(
            dashboard_right, textvariable=self.run_state_detail_var,
            font=('微软雅黑', 16, 'bold'), foreground=self._color('muted'))
        self.run_state_detail_label.pack(anchor=tk.W, pady=(0, 6))

        metrics = ttk.Frame(dashboard_right)
        metrics.pack(fill=tk.X, pady=(0, 2))
        for column in range(2):
            metrics.columnconfigure(column, weight=1)
        self.today_clicks_var = tk.StringVar(value="0")
        self.today_rate_var = tk.StringVar(value="--")
        self.today_runs_var = tk.StringVar(value="0")
        self.today_clicks_label = self._run_metric(
            metrics, 0, 0, "今日点击", self.today_clicks_var, self._color('text'))
        self.today_rate_label = self._run_metric(
            metrics, 0, 1, "今日成功率", self.today_rate_var, self._color('success'))
        self.today_runs_label = self._run_metric(
            metrics, 1, 0, "今日运行", self.today_runs_var, self._color('primary'))
        session_box = ttk.Frame(metrics)
        session_box.grid(row=1, column=1, sticky=tk.EW, padx=(8, 0), pady=(0, 8))
        ttk.Label(session_box, text="会话保持", font=('微软雅黑', 8),
                  foreground=self._color('muted')).pack(anchor=tk.W)
        self.run_session_check = ttk.Checkbutton(
            session_box, text="关", variable=self.prevent_sleep_var,
            command=self.on_prevent_sleep_changed)
        self.run_session_check.pack(anchor=tk.W, pady=(2, 0))
        self.run_session_state_var = tk.StringVar(value="未启用")
        self.run_session_state_label = ttk.Label(
            session_box, textvariable=self.run_session_state_var,
            font=('微软雅黑', 8), foreground=self._color('muted'))
        self.run_session_state_label.pack(anchor=tk.W)

        ttk.Separator(dashboard_right, orient='horizontal').pack(fill=tk.X, pady=(2, 4))
        self.run_last_label = ttk.Label(
            dashboard_right, text="上次运行：暂无", font=('微软雅黑', 9),
            foreground=self._color('muted'))
        self.run_last_label.pack(anchor=tk.W)
        self.run_summary_label = ttk.Label(
            dashboard_right, text=self._run_summary_text(),
            font=('微软雅黑', 9), justify=tk.LEFT,
            wraplength=self._ui_px(360),
            foreground=self._color('muted'))
        self.run_summary_label.pack(anchor=tk.W, pady=(4, 0))
        self.run_next_label = ttk.Label(
            dashboard_right, text="下次计划：未启用（按 F6 手动启动）",
            font=('微软雅黑', 9), foreground=self._color('primary'))
        self.run_next_label.pack(anchor=tk.W, pady=(4, 0))

        self.run_error_var = tk.StringVar(value="")
        self.run_error_label = ttk.Label(
            dashboard_right, textvariable=self.run_error_var,
            font=('微软雅黑', 9), foreground=self._color('danger'),
            wraplength=self._ui_px(360), justify=tk.LEFT)
        # 仅在异常/输入不可用时 pack，不占用正常布局高度

        run_actions = ttk.Frame(dashboard_right)
        run_actions.pack(anchor=tk.W, pady=(8, 0))
        self.run_actions = run_actions
        self.run_rules_btn = ttk.Button(
            run_actions, text="调整点击规则",
            command=lambda: self._show_page('rules'))
        self.run_rules_btn.pack(side=tk.LEFT)
        if getattr(self, '_compact_layout', False):
            # 紧凑窗口下左侧导航已有「规则」，隐藏重复入口，避免首屏多出一行滚动。
            self.run_rules_btn.pack_forget()
        self.run_diag_btn = ttk.Button(
            run_actions, text="查看诊断", command=self._open_run_diagnostics)
        self.run_diag_btn.pack(side=tk.LEFT, padx=(8, 0))
        self.run_diag_btn.pack_forget()

        # ==================== 底部固定操作条 ====================
        ttk.Separator(bottom_bar, orient='horizontal').pack(fill=tk.X, pady=(0, 6))
        bottom_row = ttk.Frame(bottom_bar)
        bottom_row.pack(fill=tk.X)
        main_control_frame = ttk.Frame(bottom_row)
        main_control_frame.pack(side=tk.LEFT)

        # T08731：主控制按钮改为固定尺寸图标按钮（tk.Button 带 image 时 width/height 为像素），
        # 不再横向拉满，避免「整条彩色空槽 + 小图标」的割裂感。
        self.start_btn = tk.Button(main_control_frame, text=" 启动自动点击",
                                  command=self.start_clicking,
                                  font=('微软雅黑', 12, 'bold'),
                                  bg=self._color('success'), fg=self._color('on_success'),
                                  activebackground=self._shade(self._color('success')),
                                  activeforeground=self._color('on_success'),
                                  padx=12, pady=7, cursor='hand2',
                                  relief=tk.FLAT, bd=0)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 8))

        # T06150：暂停/继续（暂停保留计数，继续后从下一周期开始）
        self.pause_btn = tk.Button(main_control_frame, text=" 暂停",
                                   command=self.toggle_pause,
                                   font=('微软雅黑', 12, 'bold'),
                                   bg=self._color('warning'), fg=self._color('on_warning'),
                                   activebackground=self._shade(self._color('warning')),
                                   activeforeground=self._color('on_warning'),
                                   padx=12, pady=7, cursor='hand2',
                                   relief=tk.FLAT, bd=0, state=tk.DISABLED,
                                   takefocus=True)
        self.pause_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.stop_btn = tk.Button(main_control_frame, text=" 停止",
                                 command=self.stop_clicking,
                                 font=('微软雅黑', 12, 'bold'),
                                 bg=self._color('danger'), fg=self._color('on_danger'),
                                 activebackground=self._shade(self._color('danger')),
                                 activeforeground=self._color('on_danger'),
                                 padx=12, pady=7, cursor='hand2',
                                 relief=tk.FLAT, bd=0, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.test_btn = tk.Button(main_control_frame, text=" 测试点击",
                                 command=self.test_click,
                                 font=('微软雅黑', 10),
                                 bg=self._color('primary'), fg=self._color('on_primary'),
                                 activebackground=self._shade(self._color('primary')),
                                 activeforeground=self._color('on_primary'),
                                 padx=12, pady=7, cursor='hand2',
                                 relief=tk.FLAT, bd=0)
        self.test_btn.pack(side=tk.LEFT)

        shortcut_frame = ttk.Frame(bottom_row)
        shortcut_frame.pack(side=tk.RIGHT, padx=(12, 0))
        ttk.Label(shortcut_frame, text="F6 启停 · F8/Esc 急停",
                  font=('微软雅黑', 8), foreground=self._color('muted')).pack(anchor=tk.E)
        self.footer_version_label = ttk.Label(
            shortcut_frame, text=get_version_text(),
            font=('微软雅黑', 8), foreground=self._color('muted'))
        self.footer_version_label.pack(anchor=tk.E)

        # 默认选中运行台
        self._active_page = 'run'
        self._show_page('run')
        self.root.after(50, self.refresh_run_dashboard)

        # ==================== 配置区域 - 两列布局 ====================
        config_container = ttk.Frame(self.rules_page)
        config_container.pack(fill=tk.X, pady=(0, 15))
        
        # 左列 - 基本配置
        self.left_card = ttk.LabelFrame(config_container, text="目标", padding="15")
        self.left_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        left_card = self.left_card
        
        # 点击间隔配置
        interval_container = ttk.Frame(left_card)
        interval_container.pack(fill=tk.X, pady=(0, 12))
        
        ttk.Label(interval_container, text="点击间隔", 
                 font=('微软雅黑', 10, 'bold')).pack(anchor=tk.W)
        
        interval_input_frame = ttk.Frame(interval_container)
        interval_input_frame.pack(fill=tk.X, pady=(5, 0))
        
        self.interval_var = tk.StringVar(value=str(self.config['interval_seconds']))
        self.interval_entry = ttk.Entry(interval_input_frame, textvariable=self.interval_var, 
                                       font=('微软雅黑', 11), width=6, justify='center')
        self.interval_entry.pack(side=tk.LEFT, padx=(0, 5))
        
        # 添加trace，当间隔改变时自动保存配置
        self.interval_var.trace_add('write', lambda *args: self.save_config_if_running())
        self.interval_var.trace_add('write', self._on_interval_hot_update)
        
        ttk.Label(interval_input_frame, text="秒 (1-3600)", 
                 font=('微软雅黑', 9), foreground='gray').pack(side=tk.LEFT)
        
        # 点击模式配置
        mode_container = ttk.Frame(left_card)
        mode_container.pack(fill=tk.X, pady=(0, 12))
        
        ttk.Label(mode_container, text="点击模式", 
                 font=('微软雅黑', 10, 'bold')).pack(anchor=tk.W)
        
        # 模式映射
        self.mode_map = {
            'random': '随机位置',
            'center': '中心点',
            'custom': '自定义区域'
        }
        self.reverse_mode_map = {v: k for k, v in self.mode_map.items()}
        self.mode_var = tk.StringVar(value=self.config['click_mode'])
        
        display_values = list(self.mode_map.values())
        self.mode_combo = ttk.Combobox(mode_container, values=display_values, 
                                      font=('微软雅黑', 10), state='readonly', width=10)
        self.mode_combo.pack(anchor=tk.W, pady=(5, 0))
        
        # 设置初始值
        current_mode = self.config.get('click_mode', 'random')
        display_value = self.mode_map.get(current_mode, '随机位置')
        self.mode_combo.set(display_value)
        self.mode_var.set(current_mode)
        
        self.mode_combo.bind(EVENT_COMBOBOX_SELECTED, self.on_mode_change)
        
        # 点击区域配置
        area_container = ttk.Frame(left_card)
        area_container.pack(fill=tk.X)
        
        ttk.Label(area_container, text="点击区域", 
                 font=('微软雅黑', 10, 'bold')).pack(anchor=tk.W)
        
        area_input_frame = ttk.Frame(area_container)
        area_input_frame.pack(fill=tk.X, pady=(5, 0))
        
        self.area_label = ttk.Label(area_input_frame, 
                                   text=str(self.config['click_area']['width']) + "x" + str(self.config['click_area']['height']),
                                   font=('微软雅黑', 10), foreground=self._color('primary'))
        self.area_label.pack(side=tk.LEFT, padx=(0, 10))
        
        self.set_area_btn = tk.Button(area_input_frame, text="设置区域", 
                                     command=self.set_click_area,
                                     font=('微软雅黑', 9),
                                     bg=self._color('muted'), fg=self._color('on_muted'),
                                     activebackground=self._shade(self._color('muted')),
                                     activeforeground=self._color('on_muted'),
                                     cursor='hand2', relief=tk.FLAT, bd=0)
        self.set_area_btn.pack(side=tk.LEFT)

        # 8.3 字段级提示：行内红字，不弹窗
        self.field_error_label = tk.Label(
            left_card, text='', anchor=tk.W, justify=tk.LEFT,
            fg=self._color('danger'), bg=self._color('bg'),
            font=('微软雅黑', 9))
        self.field_error_label.pack(fill=tk.X, pady=(4, 0))
        
        # 右列 - 高级选项和状态
        self.right_card = ttk.LabelFrame(config_container, text="状态监控", padding="15")
        self.right_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        right_card = self.right_card
        
        # 状态信息
        status_info_frame = ttk.Frame(right_card)
        status_info_frame.pack(fill=tk.X, pady=(0, 10))
        
        # 下次点击时间
        next_click_container = ttk.Frame(status_info_frame)
        next_click_container.pack(fill=tk.X, pady=(0, 8))
        
        ttk.Label(next_click_container, text="下次点击:", 
                 font=('微软雅黑', 9)).pack(side=tk.LEFT)
        self.next_click_label = ttk.Label(next_click_container, text="--", 
                                         font=('微软雅黑', 10, 'bold'), foreground=self._color('primary'))
        self.next_click_label.pack(side=tk.LEFT, padx=(5, 0))
        
        # 点击次数
        count_container = ttk.Frame(status_info_frame)
        count_container.pack(fill=tk.X)
        
        ttk.Label(count_container, text="点击次数:", 
                 font=('微软雅黑', 9)).pack(side=tk.LEFT)
        self.click_count_label = ttk.Label(count_container, text="0", 
                                          font=('微软雅黑', 14, 'bold'), foreground=self._color('success'))
        self.click_count_label.pack(side=tk.LEFT, padx=(5, 0))
        
        self.click_count = 0
        
        # 高级选项
        options_frame = ttk.LabelFrame(right_card, text="选项", padding="10")
        options_frame.pack(fill=tk.X, pady=(10, 0))
        
        self.prevent_sleep_check = ttk.Checkbutton(options_frame, text="防止系统锁屏",
                                             variable=self.prevent_sleep_var,
                                             command=self.on_prevent_sleep_changed)
        self.prevent_sleep_check.pack(anchor=tk.W, pady=3)

        # 鼠标跟随设置（高级模式可见）
        self.motion_frame = ttk.Frame(options_frame)
        self.motion_frame.pack(fill=tk.X)
        self.mouse_follow_var = tk.BooleanVar(value=self.config['mouse_follow_enabled'])
        mouse_follow_check = ttk.Checkbutton(self.motion_frame, text="鼠标跟随移动",
                                             variable=self.mouse_follow_var,
                                             command=self.on_mouse_follow_changed)
        mouse_follow_check.pack(anchor=tk.W, pady=3)
        
        self.mouse_move_only_var = tk.BooleanVar(value=self.config['mouse_move_only'])
        mouse_move_only_check = ttk.Checkbutton(self.motion_frame, text="   只移动不点击",
                                                variable=self.mouse_move_only_var,
                                                command=self.on_mouse_move_only_changed)
        mouse_move_only_check.pack(anchor=tk.W, pady=3)
        
        # 鼠标移动速度调节
        speed_container = ttk.Frame(self.motion_frame)
        speed_container.pack(fill=tk.X, pady=(5, 0))
        
        ttk.Label(speed_container, text="移动速度:", 
                 font=('微软雅黑', 9)).pack(side=tk.LEFT, padx=(0, 10))
        
        self.mouse_speed_var = tk.StringVar(value=str(self.config['mouse_move_speed']))
        self.mouse_speed_scale = ttk.Scale(speed_container, from_=0.0, to=1.0, 
                                         orient=tk.HORIZONTAL, length=150, 
                                         variable=self.mouse_speed_var, 
                                         command=self.on_mouse_speed_changed)
        self.mouse_speed_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        
        self.mouse_speed_label = ttk.Label(speed_container, 
                                          text=f"{float(self.mouse_speed_var.get()):.2f}",
                                          font=('微软雅黑', 9), width=5)
        self.mouse_speed_label.pack(side=tk.LEFT)
        
        # ==================== 安全与终点控制（P0 止血） ====================
        self.safety_card = ttk.LabelFrame(self.rules_page, text="安全", padding="15")
        self.safety_card.pack(fill=tk.X, pady=(0, 15))
        safety_card = self.safety_card

        # 启动倒计时（CX-04）
        self.countdown_container = ttk.Frame(safety_card)
        self.countdown_container.pack(fill=tk.X, pady=(0, 8))
        countdown_container = self.countdown_container
        ttk.Label(countdown_container, text="启动倒计时(秒, 0-5)",
                 font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.countdown_var = tk.StringVar(value=str(self.config.get('startup_countdown', 3)))
        self.countdown_entry = ttk.Entry(
            countdown_container, textvariable=self.countdown_var,
            font=('微软雅黑', 11), width=4, justify='center')
        self.countdown_entry.pack(side=tk.LEFT, padx=(5, 0))

        # FR-E03：前台目标窗口校验（标题/进程名关键字，留空不校验）
        self.target_container = ttk.Frame(safety_card)
        self.target_container.pack(fill=tk.X, pady=(0, 8))
        target_container = self.target_container
        ttk.Label(target_container, text="目标窗口(标题/进程/类名, |分隔)",
                 font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.target_window_var = tk.StringVar(value=str(self.config.get('target_window_keyword', '')))
        self.target_window_entry = ttk.Entry(
            target_container, textvariable=self.target_window_var,
            font=('微软雅黑', 11), width=18)
        self.target_window_entry.pack(side=tk.LEFT, padx=(5, 0))

        # 点击次数上限（CX-02）
        self.limit_container = ttk.Frame(safety_card)
        self.limit_container.pack(fill=tk.X, pady=(0, 8))
        limit_container = self.limit_container
        ttk.Label(limit_container, text="点击次数上限(0=无限)",
                 font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.click_limit_var = tk.StringVar(value=str(self.config.get('click_limit', 0)))
        self.click_limit_entry = ttk.Entry(
            limit_container, textvariable=self.click_limit_var,
            font=('微软雅黑', 11), width=7, justify='center')
        self.click_limit_entry.pack(side=tk.LEFT, padx=(5, 0))

        # 运行时长上限（CX-02）
        self.duration_container = ttk.Frame(safety_card)
        self.duration_container.pack(fill=tk.X, pady=(0, 8))
        duration_container = self.duration_container
        ttk.Label(duration_container, text="运行时长上限(分钟, 0=无限)",
                 font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.duration_limit_var = tk.StringVar(value=str(self.config.get('duration_limit', 0)))
        self.duration_entry = ttk.Entry(
            duration_container, textvariable=self.duration_limit_var,
            font=('微软雅黑', 11), width=6, justify='center')
        self.duration_entry.pack(side=tk.LEFT, padx=(5, 0))

        # 鼠标位移 failsafe（CX-01）：仅在会真实点击的模式下生效
        self.failsafe_var = tk.BooleanVar(value=self.config.get('failsafe_enabled', False))
        self.failsafe_check = ttk.Checkbutton(
            safety_card, text="鼠标移动即停 (failsafe，点击模式下移动>20px自动急停)",
            variable=self.failsafe_var)
        self.failsafe_check.pack(anchor=tk.W)
        self._refresh_failsafe_check()

        # 关闭行为（CX-06）
        self.close_to_tray_var = tk.BooleanVar(value=self.config.get('close_to_tray', True))
        self.close_tray_check = ttk.Checkbutton(
            safety_card, text="关闭窗口时最小化到托盘（否则直接退出）",
            variable=self.close_to_tray_var,
            command=self.on_close_behavior_changed)
        self.close_tray_check.pack(anchor=tk.W, pady=(4, 0))

        # ==================== P1 功能扩展：点击 / 节奏 / 多点位 ====================
        self.p1_card = ttk.LabelFrame(self.rules_page, text="节奏与点击 (高级)", padding="15")
        self.p1_card.pack(fill=tk.X, pady=(0, 15))
        p1_card = self.p1_card

        row1 = ttk.Frame(p1_card)
        row1.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(row1, text="鼠标按键", font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.click_button_var = tk.StringVar(value=self.config.get('click_button', 'left'))
        ttk.Combobox(row1, textvariable=self.click_button_var, width=10,
                     values=['left', 'right', 'middle', 'double'], state='readonly').pack(side=tk.LEFT, padx=(5, 15))
        ttk.Label(row1, text="按住时长(ms, ≤5000)", font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.hold_ms_var = tk.StringVar(value=str(self.config.get('hold_ms', 10)))
        ttk.Entry(row1, textvariable=self.hold_ms_var, width=8, justify='center').pack(side=tk.LEFT, padx=(5, 0))

        row2 = ttk.Frame(p1_card)
        row2.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(row2, text="间隔单位", font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.interval_unit_var = tk.StringVar(value=self.config.get('interval_unit', 's'))
        self.interval_unit_var.trace_add('write', self._on_interval_hot_update)
        ttk.Combobox(row2, textvariable=self.interval_unit_var, width=8,
                     values=['ms', 's', 'min', 'h'], state='readonly').pack(side=tk.LEFT, padx=(5, 15))
        ttk.Label(row2, text="随机抖动(%)", font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.jitter_var = tk.StringVar(value=str(self.config.get('jitter_pct', 0)))
        ttk.Entry(row2, textvariable=self.jitter_var, width=8, justify='center').pack(side=tk.LEFT, padx=(5, 0))

        # FR-15：随机 CPS / 占空比 / 双击间隔（高级）
        row2b = ttk.Frame(p1_card)
        row2b.pack(fill=tk.X, pady=(0, 6))
        self.use_cps_var = tk.BooleanVar(value=self.config.get('rhythm_mode', 'interval') == 'cps')
        ttk.Checkbutton(row2b, text="随机 CPS", variable=self.use_cps_var).pack(side=tk.LEFT)
        ttk.Label(row2b, text="最小", font=('微软雅黑', 9)).pack(side=tk.LEFT, padx=(8, 0))
        self.cps_min_var = tk.StringVar(value=str(self.config.get('cps_min', 10)))
        ttk.Entry(row2b, textvariable=self.cps_min_var, width=6, justify='center').pack(side=tk.LEFT, padx=(3, 8))
        ttk.Label(row2b, text="最大", font=('微软雅黑', 9)).pack(side=tk.LEFT)
        self.cps_max_var = tk.StringVar(value=str(self.config.get('cps_max', 50)))
        ttk.Entry(row2b, textvariable=self.cps_max_var, width=6, justify='center').pack(side=tk.LEFT, padx=(3, 10))
        ttk.Label(row2b, text="占空比(%)", font=('微软雅黑', 9)).pack(side=tk.LEFT)
        self.duty_pct_var = tk.StringVar(value=str(self.config.get('duty_pct', 0)))
        ttk.Entry(row2b, textvariable=self.duty_pct_var, width=6, justify='center').pack(side=tk.LEFT, padx=(3, 8))
        ttk.Label(row2b, text="双击间隔(ms)", font=('微软雅黑', 9)).pack(side=tk.LEFT)
        self.double_gap_var = tk.StringVar(value=str(self.config.get('double_click_gap_ms', 30)))
        ttk.Entry(row2b, textvariable=self.double_gap_var, width=6, justify='center').pack(side=tk.LEFT, padx=(3, 0))


        mp_frame = ttk.Frame(p1_card)
        mp_frame.pack(fill=tk.X, pady=(4, 0))
        self.use_multi_points_var = tk.BooleanVar(value=self.config.get('use_multi_points', False))
        ttk.Checkbutton(mp_frame, text="使用多点位序列点击（按列表循环）",
                        variable=self.use_multi_points_var).pack(anchor=tk.W)
        self.multi_point_listbox = tk.Listbox(p1_card, height=4)
        self.multi_point_listbox.pack(fill=tk.X, pady=(4, 4))
        self.multi_point_listbox.bind('<Button-1>', self._mp_drag_start)
        self.multi_point_listbox.bind('<B1-Motion>', self._mp_drag_motion)
        self.multi_point_listbox.bind('<ButtonRelease-1>', self._mp_drag_drop)
        self._refresh_multi_point_listbox()
        self.mp_preview_canvas = tk.Canvas(
            p1_card, height=84, bg=self._color('surface'),
            highlightthickness=0, relief=tk.FLAT)
        self.mp_preview_canvas.pack(fill=tk.X, pady=(0, 4))
        self.mp_preview_canvas.bind(EVENT_CONFIGURE, self._on_mp_canvas_resize)
        self.root.after(50, self._draw_multi_point_preview)
        mp_btn = ttk.Frame(p1_card)
        mp_btn.pack(fill=tk.X)
        ttk.Button(mp_btn, text="拾取当前光标", command=self.pick_coordinate).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(mp_btn, text="添加(手动)", command=self.add_manual_point).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(mp_btn, text="删除选中", command=self.remove_point).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(mp_btn, text="清空", command=self.clear_points).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(mp_btn, text="导入配置", command=self.import_multi_points).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(mp_btn, text="导出配置", command=self.export_multi_points).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(mp_btn, text="上移", command=lambda: self.nudge_multi_point(-1)).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(mp_btn, text="下移", command=lambda: self.nudge_multi_point(1)).pack(side=tk.LEFT)
        mp_entry = ttk.Frame(p1_card)
        mp_entry.pack(fill=tk.X, pady=(4, 0))
        ttk.Label(mp_entry, text="X").pack(side=tk.LEFT)
        self.mp_x_var = tk.StringVar()
        ttk.Entry(mp_entry, textvariable=self.mp_x_var, width=8).pack(side=tk.LEFT, padx=(2, 8))
        ttk.Label(mp_entry, text="Y").pack(side=tk.LEFT)
        self.mp_y_var = tk.StringVar()
        ttk.Entry(mp_entry, textvariable=self.mp_y_var, width=8).pack(side=tk.LEFT)

        # ==================== P1 功能扩展：热键 / 配置方案 / 系统 ====================
        self.p1b_card = ttk.LabelFrame(self.rules_page, text="高级", padding="15")
        self.p1b_card.pack(fill=tk.X, pady=(0, 15))
        p1b_card = self.p1b_card

        hk_row = ttk.Frame(p1b_card)
        hk_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(hk_row, text="启动/停止键", font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.hotkey_start_var = tk.StringVar(value=self.config.get('hotkey_start', 'f6'))
        ttk.Entry(hk_row, textvariable=self.hotkey_start_var, width=8).pack(side=tk.LEFT, padx=(5, 15))
        ttk.Label(hk_row, text="紧急停止键", font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.hotkey_emergency_var = tk.StringVar(value=self.config.get('hotkey_emergency', 'f8'))
        ttk.Entry(hk_row, textvariable=self.hotkey_emergency_var, width=8).pack(side=tk.LEFT, padx=(5, 10))
        ttk.Button(hk_row, text="应用热键", command=self.on_hotkey_apply).pack(side=tk.LEFT)
        ttk.Button(hk_row, text="恢复默认", width=8,
                   command=self.restore_default_hotkeys).pack(side=tk.LEFT, padx=(4, 0))

        # FR-D01 定时计划（每日 HH:MM 启动 / 运行 N 分钟后停止 / 工作日）
        sched_cfg = self.config.get('schedule') or {}
        sched_row = ttk.Frame(p1b_card)
        sched_row.pack(fill=tk.X, pady=(0, 6))
        self.schedule_enabled_var = tk.BooleanVar(value=bool(sched_cfg.get('enabled', False)))
        ttk.Checkbutton(sched_row, text="定时计划", variable=self.schedule_enabled_var).pack(side=tk.LEFT)
        ttk.Label(sched_row, text="启动 HH:MM").pack(side=tk.LEFT, padx=(6, 2))
        self.schedule_start_var = tk.StringVar(value=str(sched_cfg.get('start_at', '09:00')))
        self.schedule_start_entry = ttk.Entry(sched_row, textvariable=self.schedule_start_var, width=7,
                  justify='center')
        self.schedule_start_entry.pack(side=tk.LEFT)
        ttk.Label(sched_row, text="运行(分)").pack(side=tk.LEFT, padx=(8, 2))
        self.schedule_stop_var = tk.StringVar(value=str(sched_cfg.get('stop_after_min', 0)))
        self.schedule_stop_entry = ttk.Entry(sched_row, textvariable=self.schedule_stop_var, width=5,
                  justify='center')
        self.schedule_stop_entry.pack(side=tk.LEFT)
        self.schedule_days_var = tk.StringVar(
            value=self._weekdays_to_label(sched_cfg.get('weekdays', [1, 2, 3, 4, 5])))
        ttk.Combobox(sched_row, textvariable=self.schedule_days_var, width=7,
                     values=['每天', '工作日', '周末'], state='readonly').pack(side=tk.LEFT, padx=(8, 2))
        ttk.Button(sched_row, text="应用计划", command=self.on_schedule_apply).pack(side=tk.LEFT)
        # T06157：周计划多时段（分号分隔，格式 HH:MM-运行分钟；留空则用上面的单时段）
        periods_row = ttk.Frame(p1b_card)
        periods_row.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(periods_row, text="多时段").pack(side=tk.LEFT)
        self.schedule_periods_var = tk.StringVar(
            value=_engine_periods_to_text(sched_cfg.get('periods') or []))
        self.schedule_periods_entry = ttk.Entry(
            periods_row, textvariable=self.schedule_periods_var, width=28)
        self.schedule_periods_entry.pack(side=tk.LEFT, padx=(6, 4))
        ttk.Label(periods_row, text="例 09:00-30;13:00-30;18:00-0",
                  foreground=self._color('muted')).pack(side=tk.LEFT)
        self.schedule_hint_label = ttk.Label(p1b_card, text="", font=('微软雅黑', 9))
        self.schedule_hint_label.pack(anchor=tk.W)

        prof_row = ttk.Frame(p1b_card)
        prof_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(prof_row, text="配置方案", font=('微软雅黑', 10, 'bold')).pack(side=tk.LEFT)
        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(prof_row, textvariable=self.profile_var, width=11, state='readonly')
        self.profile_combo.pack(side=tk.LEFT, padx=(5, 5))
        self._refresh_profile_combo()
        ttk.Button(prof_row, text="保存当前", command=self.profile_save).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(prof_row, text="切换", command=self.profile_switch).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(prof_row, text="删除", command=self.profile_delete).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(prof_row, text="导出", command=self.profile_export).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(prof_row, text="导入", command=self.profile_import).pack(side=tk.LEFT)

        sys_row = ttk.Frame(p1b_card)
        sys_row.pack(fill=tk.X, pady=(0, 6))
        self.autostart_var = tk.BooleanVar(value=self.config.get('autostart', False))
        ttk.Checkbutton(sys_row, text="开机自动启动", variable=self.autostart_var,
                        command=self.on_autostart_changed).pack(side=tk.LEFT)
        ttk.Button(sys_row, text="打开日志目录", command=self.open_log_dir).pack(side=tk.LEFT, padx=(10, 0))
        ttk.Button(sys_row, text=MSG_EXPORT_RUN_STATS, command=self.export_run_stats).pack(side=tk.LEFT, padx=(10, 0))

        # ==================== 记录：最近运行历史（T06155） ====================
        self.records_top = ttk.Frame(self.records_page)
        self.records_top.pack(fill=tk.X)
        # 窄屏默认上下堆叠：两栏所需请求宽约 1050px，默认 1000/921 窗口放不下。
        self._records_layout_mode = 'stack'
        self.records_top.grid_columnconfigure(0, weight=1)
        self.records_top.grid_rowconfigure(0, weight=0)
        self.records_top.grid_rowconfigure(1, weight=0)
        self.history_holder = ttk.Frame(self.records_top)
        self.history_holder.grid(row=0, column=0, sticky='ew')
        self.macro_holder = ttk.Frame(self.records_top)
        self.macro_holder.grid(row=1, column=0, sticky='ew', pady=(10, 0))
        self.history_card = ttk.LabelFrame(
            self.history_holder, text="运行历史（最近 30 次）", padding="10")
        self.history_card.pack(fill=tk.BOTH, expand=True)
        history_head = ttk.Frame(self.history_card)
        history_head.pack(fill=tk.X)
        self.history_summary_var = tk.StringVar(value=_history.summary_text(self.run_history))
        self.history_summary_label = ttk.Label(
            history_head, textvariable=self.history_summary_var,
            font=('微软雅黑', 9, 'bold'), wraplength=self._ui_px(280), justify=tk.LEFT)
        self.history_summary_label.pack(anchor=tk.W, fill=tk.X)
        history_actions = ttk.Frame(self.history_card)
        history_actions.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(history_actions, text="导出 CSV", command=self.export_run_history,
                   width=9).pack(side=tk.LEFT)
        ttk.Button(history_actions, text="刷新", command=self.refresh_run_history,
                   width=6).pack(side=tk.LEFT, padx=(4, 0))
        self.history_canvas = tk.Canvas(
            self.history_card, height=96, bg=self._color('surface'),
            highlightthickness=0, relief=tk.FLAT)
        self.history_canvas.pack(fill=tk.X, pady=(6, 0))
        self.history_canvas.bind(EVENT_CONFIGURE, self._on_history_canvas_resize)
        self.history_empty_label = ttk.Label(
            self.history_card, text="完成一次运行后，这里显示成功率与时长趋势。",
            font=('微软雅黑', 8), foreground=self._color('muted'),
            wraplength=self._ui_px(280), justify=tk.LEFT)
        self.history_empty_label.pack(anchor=tk.W)
        self.root.after(50, self.refresh_run_history)

        # ==================== 记录：录制与回放（FR-13） ====================
        self.macro_card = ttk.LabelFrame(
            self.macro_holder, text="录制与回放（FR-13）", padding="10")
        self.macro_card.pack(fill=tk.BOTH, expand=True)
        ttk.Label(
            self.macro_card,
            text="只记录点击、按键与延时，不记录鼠标连续轨迹；录制/回放期间请先停止自动点击。"
                 "Esc / F8 可随时急停，录制结束自动保存为可读 JSON。",
            font=('微软雅黑', 8), foreground=self._color('muted'),
            wraplength=self._ui_px(460), justify=tk.LEFT).pack(anchor=tk.W, fill=tk.X)

        macro_record_row = ttk.Frame(self.macro_card)
        macro_record_row.pack(fill=tk.X, pady=(8, 3))
        ttk.Label(macro_record_row, text="宏名称").pack(side=tk.LEFT)
        self.macro_name_var = tk.StringVar(
            value=_macro.sanitize_macro_name(
                'macro-' + datetime.now().strftime('%Y%m%d-%H%M%S')))
        self.macro_name_entry = ttk.Entry(
            macro_record_row, textvariable=self.macro_name_var, width=22)
        self.macro_name_entry.pack(side=tk.LEFT, padx=(4, 8))
        self.macro_record_btn = ttk.Button(
            macro_record_row, text="开始录制", width=8,
            command=self.start_macro_recording)
        self.macro_record_btn.pack(side=tk.LEFT, padx=(0, 4))
        self.macro_record_pause_btn = ttk.Button(
            macro_record_row, text="暂停", width=5,
            command=self.toggle_macro_recording_pause, state=tk.DISABLED)
        self.macro_record_pause_btn.pack(side=tk.LEFT, padx=(0, 4))
        self.macro_record_stop_btn = ttk.Button(
            macro_record_row, text="停止", width=5,
            command=lambda: self.stop_macro_recording(
                save=True, reason='手动停止录制'),
            state=tk.DISABLED)
        self.macro_record_stop_btn.pack(side=tk.LEFT, padx=(0, 8))

        macro_play_row = ttk.Frame(self.macro_card)
        macro_play_row.pack(fill=tk.X, pady=(3, 3))
        ttk.Label(macro_play_row, text="宏文件").pack(side=tk.LEFT)
        self.macro_combo = ttk.Combobox(
            macro_play_row, state='readonly', width=18, values=[])
        self.macro_combo.pack(side=tk.LEFT, padx=(4, 4))
        self.macro_combo.bind(EVENT_COMBOBOX_SELECTED,
                              lambda event: self.on_macro_selected())
        ttk.Button(macro_play_row, text="刷新", width=5,
                   command=self.refresh_macro_list).pack(side=tk.LEFT, padx=(0, 6))
        self.macro_play_btn = ttk.Button(
            macro_play_row, text="回放（3 秒）", width=12,
            command=self.start_macro_playback)
        self.macro_play_btn.pack(side=tk.LEFT, padx=(0, 4))
        self.macro_play_pause_btn = ttk.Button(
            macro_play_row, text="暂停回放", width=8,
            command=self.toggle_macro_playback_pause, state=tk.DISABLED)
        self.macro_play_pause_btn.pack(side=tk.LEFT, padx=(0, 4))
        self.macro_play_stop_btn = ttk.Button(
            macro_play_row, text="停止回放", width=8,
            command=lambda: self.stop_macro_playback(
                reason='手动停止回放'), state=tk.DISABLED)
        self.macro_play_stop_btn.pack(side=tk.LEFT)

        macro_option_row = ttk.Frame(self.macro_card)
        macro_option_row.pack(fill=tk.X, pady=(3, 5))
        ttk.Label(macro_option_row, text="速度").pack(side=tk.LEFT)
        self.macro_speed_var = tk.StringVar(value='1.0')
        self.macro_speed_spin = ttk.Spinbox(
            macro_option_row, from_=0.5, to=2.0, increment=0.5,
            width=5, textvariable=self.macro_speed_var)
        self.macro_speed_spin.pack(side=tk.LEFT, padx=(4, 2))
        ttk.Label(macro_option_row, text="x（0.5–2.0）").pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(macro_option_row, text="循环").pack(side=tk.LEFT)
        self.macro_loop_var = tk.StringVar(value='1')
        self.macro_loop_spin = ttk.Spinbox(
            macro_option_row, from_=1, to=99, increment=1,
            width=4, textvariable=self.macro_loop_var)
        self.macro_loop_spin.pack(side=tk.LEFT, padx=(4, 2))
        ttk.Label(macro_option_row, text="次").pack(side=tk.LEFT, padx=(0, 12))
        self.macro_dir_label = ttk.Label(
            macro_option_row, text="宏目录：" + self.macro_dir,
            font=('微软雅黑', 8), foreground=self._color('muted'))
        self.macro_dir_label.pack(side=tk.LEFT)
        if getattr(self, '_compact_layout', False):
            # 紧凑窗口下宏目录路径会把「速度/循环」行撑出卡片，路径可在工具提示/设置页查看。
            self.macro_dir_label.pack_forget()

        macro_lib_row = ttk.Frame(self.macro_card)
        self.macro_lib_row = macro_lib_row
        macro_lib_row.pack(fill=tk.X, pady=(3, 3))
        ttk.Button(macro_lib_row, text="重命名", width=7,
                   command=self.rename_macro).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(macro_lib_row, text="删除", width=6,
                   command=self.delete_macro).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(macro_lib_row, text="导出", width=6,
                   command=self.export_macro).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(macro_lib_row, text="导入", width=6,
                   command=self.import_macro).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(macro_lib_row, text="宏热键").pack(side=tk.LEFT)
        self.macro_hotkey_var = tk.StringVar()
        self.macro_hotkey_entry = ttk.Entry(
            macro_lib_row, textvariable=self.macro_hotkey_var, width=10)
        self.macro_hotkey_entry.pack(side=tk.LEFT, padx=(4, 3))
        ttk.Button(macro_lib_row, text="绑定", width=6,
                   command=self.apply_macro_hotkey).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(macro_lib_row, text="解除", width=6,
                   command=self.clear_macro_hotkey).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(macro_lib_row, text="宏目录", width=7,
                   command=self.open_macro_dir).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(macro_lib_row, text="诊断", width=5,
                   command=self.show_diagnostics_window).pack(side=tk.LEFT)
        self.macro_recent_var = tk.StringVar(
            value=_macro.recent_label(self._macro_recent, self.macro_dir))
        ttk.Label(self.macro_card, textvariable=self.macro_recent_var,
                  font=('微软雅黑', 8), foreground=self._color('muted')).pack(
                      anchor=tk.W)

        self.macro_status_var = tk.StringVar(value="尚未录制或选择宏文件")
        self.macro_status_label = ttk.Label(
            self.macro_card, textvariable=self.macro_status_var,
            font=('微软雅黑', 9, 'bold'), foreground=self._color('muted'))
        self.macro_status_label.pack(anchor=tk.W, pady=(2, 1))
        self.macro_detail_var = tk.StringVar(value="")
        self.macro_detail_label = ttk.Label(
            self.macro_card, textvariable=self.macro_detail_var,
            font=('微软雅黑', 8), foreground=self._color('muted'),
            wraplength=self._ui_px(560), justify=tk.LEFT)
        self.macro_detail_label.pack(anchor=tk.W, fill=tk.X, pady=(0, 4))

        self.macro_preview = tk.Text(
            self.macro_card, height=5, width=1, state=tk.DISABLED,
            font=('Consolas', 8), bg=self._color('surface'), fg=self._color('fg'),
            relief=tk.FLAT, padx=5, pady=3, highlightthickness=0)
        self.macro_preview.pack(fill=tk.X)

        # T06164：记录页按实际内容宽响应式布局；窗口缩放后防抖重排。
        self.records_top.bind(EVENT_CONFIGURE, self._on_records_resize)
        self.root.after(0, self._layout_records_page)

        # ==================== 日志区域 ====================
        self.log_card = ttk.LabelFrame(self.records_page, text="运行日志", padding="10")
        self.log_card.pack(fill=tk.BOTH, expand=True, pady=(10, 0))
        log_card = self.log_card

        # 日志工具栏（UI-04：过滤 / 复制 / 清空；UI-01：可折叠）
        log_toolbar = ttk.Frame(log_card)
        log_toolbar.pack(fill=tk.X, pady=(0, 5))

        ttk.Label(log_toolbar, text="过滤:", font=('微软雅黑', 9)).pack(side=tk.LEFT)
        self.log_filter_var = tk.StringVar()
        self.log_filter_entry = ttk.Entry(log_toolbar, textvariable=self.log_filter_var,
                                         width=16, font=('微软雅黑', 9))
        self.log_filter_entry.pack(side=tk.LEFT, padx=(2, 4))
        self.log_filter_entry.bind(EVENT_RETURN, lambda e: self.filter_log())
        ttk.Button(log_toolbar, text="过滤", command=self.filter_log, width=6).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(log_toolbar, text="复制", command=self.copy_log, width=6).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(log_toolbar, text="清空", command=self.clear_log, width=6).pack(side=tk.LEFT)
        self.log_toggle_btn = ttk.Button(log_toolbar, text="收起", command=self.toggle_log_collapse, width=6)
        self.log_toggle_btn.pack(side=tk.RIGHT)

        # 可折叠日志内容（UI-01）
        self.log_inner = ttk.Frame(log_card)
        self.log_inner.pack(fill=tk.BOTH, expand=True)
        self.log_text = tk.Text(self.log_inner, height=10, state=tk.DISABLED,
                               font=('Consolas', 9), bg=self._color('surface'),
                               relief=tk.FLAT, padx=5, pady=5)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(self.log_inner, orient=tk.VERTICAL, command=self.log_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text['yscrollcommand'] = scrollbar.set
        # 日志分级着色标签（UI-04）
        self.log_text.tag_config('lvl_err', foreground=self._color('danger'))
        self.log_text.tag_config('lvl_warn', foreground=self._color('warning'))
        
        # ==================== 设置：2×2 网格（1024×768 免滚动） ====================
        self.settings_grid = ttk.Frame(self.settings_page)
        self.settings_grid.pack(fill=tk.X)
        self.settings_grid.grid_columnconfigure(0, weight=1, uniform='settings')
        self.settings_grid.grid_columnconfigure(1, weight=1, uniform='settings')

        theme_card = ttk.LabelFrame(self.settings_grid, text="外观", padding="8")
        theme_card.grid(row=0, column=0, sticky='nsew', padx=(0, 4), pady=(0, 4))
        ttk.Label(theme_card, text="主题", font=('微软雅黑', 10, 'bold')).pack(anchor=tk.W)
        theme_row = ttk.Frame(theme_card)
        theme_row.pack(fill=tk.X, pady=(6, 0))
        self.theme_var = tk.StringVar(value=self._current_theme_display_name())
        self.theme_combo = ttk.Combobox(theme_row, textvariable=self.theme_var,
                                        values=list(self._theme_name_map.keys()),
                                        state='readonly', width=12)
        self.theme_combo.pack(side=tk.LEFT, padx=(0, 6))
        self.theme_combo.bind(EVENT_COMBOBOX_SELECTED, self.on_theme_change_ui)
        ttk.Button(theme_row, text="导入主题", command=self.import_user_theme,
                   width=9).pack(side=tk.LEFT)
        accent_row = ttk.Frame(theme_card)
        accent_row.pack(fill=tk.X, pady=(8, 0))
        ttk.Label(accent_row, text="强调色").pack(side=tk.LEFT)
        self.accent_var = tk.StringVar(value=str(self.config.get('accent_color', '')))
        ttk.Entry(accent_row, textvariable=self.accent_var, width=8).pack(
            side=tk.LEFT, padx=(8, 4))
        ttk.Button(accent_row, text="应用", width=6,
                   command=self.on_accent_apply).pack(side=tk.LEFT)
        ttk.Button(accent_row, text="恢复主题色", width=10,
                   command=self.on_accent_reset).pack(side=tk.LEFT, padx=(4, 0))
        self.accent_hint_var = tk.StringVar(value="")
        ttk.Label(theme_card, textvariable=self.accent_hint_var,
                  foreground=self._color('muted')).pack(anchor=tk.W, pady=(4, 0))
        ttk.Label(theme_card, text="主题包仅包含 JSON 颜色令牌，不执行脚本。",
                  font=('微软雅黑', 8), foreground=self._color('muted')).pack(
                      anchor=tk.W, pady=(6, 0))

        # ==================== 设置：启动安全（FR-02） ====================
        safety_card = ttk.LabelFrame(self.settings_grid, text="启动安全", padding="8")
        safety_card.grid(row=0, column=1, sticky='nsew', pady=(0, 4))
        self.confirm_start_var = tk.BooleanVar(
            value=bool(self.config.get('start_confirm_enabled', True)))
        ttk.Checkbutton(safety_card, text="启动前显示参数确认摘要",
                        variable=self.confirm_start_var,
                        command=self.on_confirm_start_changed).pack(anchor=tk.W)
        ttk.Label(safety_card,
                  text="确认框展示间隔、目标、停止条件与热键；取消不会启动。"
                       "每次停止后展示运行摘要，可导出 JSON/CSV。",
                  font=('微软雅黑', 8), foreground=self._color('muted')).pack(
                      anchor=tk.W, pady=(6, 0))

        # ==================== 设置：诊断中心（FR-03） ====================
        diag_card = ttk.LabelFrame(self.settings_grid, text="诊断中心", padding="8")
        diag_card.grid(row=1, column=0, sticky='nsew', padx=(0, 4))
        self.diag_card = diag_card
        self.diag_status_var = tk.StringVar(value="尚未检查")
        self.diag_status_label = ttk.Label(
            diag_card, textvariable=self.diag_status_var,
            font=('微软雅黑', 10, 'bold'), foreground=self._color('muted'))
        self.diag_status_label.pack(anchor=tk.W)
        self.diag_issue_var = tk.StringVar(
            value="检查输入后端、热键、自启、权限、打包资源、崩溃记录、会话与 DPI。")
        self.diag_issue_label = ttk.Label(
            diag_card, textvariable=self.diag_issue_var,
            font=('微软雅黑', 9), wraplength=self._ui_px(430), justify=tk.LEFT)
        self.diag_issue_label.pack(anchor=tk.W, fill=tk.X, pady=(6, 8))
        diag_btns = ttk.Frame(diag_card)
        diag_btns.pack(fill=tk.X)
        ttk.Button(diag_btns, text="刷新诊断", width=9,
                   command=self.refresh_diagnostics).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(diag_btns, text="查看详情", width=9,
                   command=self.show_diagnostics_window).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(diag_btns, text="一键复制诊断包", width=15,
                   command=self.copy_diagnostic_package).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(diag_btns, text="打开诊断目录", width=12,
                   command=self.open_diagnostics_dir).pack(side=tk.LEFT)
        ttk.Label(
            diag_card,
            text="诊断包仅含白名单环境字段、脱敏日志尾部与安全配置摘要；"
                 "不含点击坐标、窗口标题、完整配置或完整日志。",
            font=('微软雅黑', 8), foreground=self._color('muted')).pack(
                anchor=tk.W, pady=(8, 0))

        # ==================== 设置：关于（FR-04） ====================
        about_card = ttk.LabelFrame(self.settings_grid, text="关于", padding="8")
        about_card.grid(row=1, column=1, sticky='nsew')
        about_grid = ttk.Frame(about_card)
        about_grid.pack(fill=tk.X)
        rows = (
            ("产品版本", "v%s" % APP_VERSION),
            ("构建号", BUILD_ID),
            ("Python", "%d.%d.%d" % sys.version_info[:3]),
            ("配置文件", self._compact_path(self.config_file)),
            ("日志目录", self._compact_path(
                getattr(self, 'log_dir', os.path.expanduser(AUTO_CLICKER_LOG_DIR)))),
            ("许可证", "MIT License"),
        )
        for idx, (name, value) in enumerate(rows):
            ttk.Label(about_grid, text=name + "：", font=('微软雅黑', 9, 'bold')).grid(
                row=idx, column=0, sticky='w', padx=(0, 8), pady=2)
            ttk.Label(about_grid, text=str(value), font=('微软雅黑', 9)).grid(
                row=idx, column=1, sticky='w', pady=2)
        about_btns = ttk.Frame(about_card)
        about_btns.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(about_btns, text="配置目录", command=self.open_config_dir).pack(
            side=tk.LEFT, padx=(0, 6))
        ttk.Button(about_btns, text="日志目录", command=self.open_log_dir).pack(
            side=tk.LEFT, padx=(0, 6))
        ttk.Button(about_btns, text="复制版本", command=self.copy_version_info).pack(
            side=tk.LEFT, padx=(0, 6))
        ttk.Button(about_btns, text="首启向导",
                   command=lambda: self.show_onboarding_wizard(force=True)).pack(
                       side=tk.LEFT, padx=(0, 6))
        ttk.Button(about_btns, text="项目主页", command=self.open_project_home).pack(
            side=tk.LEFT)
        ttk.Label(about_card, text="快捷键: F6 启动/停止 · F8/Esc 紧急停止",
                  font=('微软雅黑', 8), foreground=self._color('muted')).pack(
                      anchor=tk.W, pady=(8, 0))
        ttk.Label(about_card, text="v%s (Build %s)" % (APP_VERSION, BUILD_ID),
                  font=('微软雅黑', 7), foreground=self._color('muted')).pack(anchor=tk.W)

        # T08731 后续：660x480 紧凑窗口下设置页改单列，避免 2×2 卡片把按钮挤到裁切。
        self._settings_cards = (theme_card, safety_card, diag_card, about_card)
        self._layout_settings_cards(self._compact_layout)

        # 更新状态标签引用
        self.status_label = self.status_text_label
        self._macro_update_controls()
        # AC-05：紧凑窗口默认折叠日志正文，仅保留工具栏，避免记录页纵向滚动。
        # 记录折叠来源，窗口恢复非紧凑时才自动展开；用户手动收起的不会被覆盖。
        self._log_auto_collapsed = False
        if getattr(self, '_compact_layout', False) and not getattr(self, '_log_collapsed', False):
            self.toggle_log_collapse(auto=True)
        self.refresh_macro_list()
        self._apply_ui_mode()
        self._apply_compact_layout(force=True)
        try:
            self.root.bind('<Configure>', self._on_root_configure, add='+')
        except Exception:
            pass
        self._install_icon_ui()
        self._show_page('run')
        
    def on_mode_change(self, event):
        """模式变更事件处理"""
        try:
            display_value = self.mode_combo.get()
            actual_value = self.reverse_mode_map.get(display_value, 'random')
            self.mode_var.set(actual_value)
            self.config['click_mode'] = actual_value
            self.save_config()
            print(f"模式已切换为: {actual_value}")
        except Exception as e:
            print(f"模式切换错误: {e}")
    
    def setup_hotkeys(self):
        self._register_hotkeys()

    @staticmethod
    def _remove_hotkeys(kb, keys):
        for key in keys:
            try:
                kb.remove_hotkey(key)
            except Exception:
                pass

    def _macro_hotkey_config(self):
        # M11：宏热键配置损坏时只跳过宏，不能拖垮 Esc/F6/F8 的注册。
        raw = self.config.get('macro_hotkeys')
        if isinstance(raw, dict):
            return raw, []
        return {}, ['macro_hotkeys 配置损坏（应为对象）']

    def _register_core_hotkeys(self, kb, start_k, emer_k):
        # AC-03：失败信息必须带上是哪个键，诊断中心才能指出冲突键
        def bind(key, action, label):
            try:
                kb.add_hotkey(key, action)
            except Exception as exc:
                raise RuntimeError(
                    "%s %s 注册失败：%s" % (label, key, exc)) from exc
            self._hk_keys.append(key)

        start_len = len(self._hk_keys)
        try:
            bind(start_k, lambda: self._hotkey_queue.put('toggle'), '启动键')
            bind(emer_k, lambda: self._hotkey_queue.put('emergency'), '紧急停止键')
            # M12：emer_k 本身就是 esc 时不再重复注册固定 Esc
            if emer_k.lower() != 'esc':
                bind('esc', lambda: self._hotkey_queue.put('emergency'), '紧急停止键')
        except Exception:
            # 函数自身也要保证原子性：第二个键失败时不能留下半注册的 F6。
            for key in self._hk_keys[start_len:]:
                try:
                    kb.remove_hotkey(key)
                except Exception:
                    pass
            del self._hk_keys[start_len:]
            raise
        return {start_k.lower(), emer_k.lower(), 'esc'}

    def _register_macro_hotkeys(self, kb, raw_macro_hotkeys, reserved):
        macro_keys = []
        macro_errors = []
        for path, key in raw_macro_hotkeys.items():
            try:
                normalized = str(key or '').strip().lower()
                if not normalized:
                    continue
                if normalized in reserved:
                    macro_errors.append("%s 与启动/急停热键冲突" % normalized)
                    continue
                if not os.path.isfile(path):
                    macro_errors.append("宏文件不存在：%s" % os.path.basename(path))
                    continue
                kb.add_hotkey(
                    normalized,
                    lambda p=path: self._hotkey_queue.put(('macro', p)))
                self._hk_keys.append(normalized)
                macro_keys.append(normalized)
            except Exception as exc:
                macro_errors.append("%s：%s" % (str(key), exc))
        return macro_keys, macro_errors

    def _register_hotkeys(self):
        """CX-08：按配置注册热键，支持自定义与冲突规避（Esc 始终为紧急停止）

        keyboard 的全局钩子回调在独立监听线程执行；Tk 控件（interval_var 等）
        只能在主线程访问，否则会抛「main thread is not in main loop」，
        表现为物理 F6/F8/Esc 按了没反应。这里统一投递到主线程队列。
        """
        start_k = str(self.config.get('hotkey_start', 'f6'))
        emer_k = str(self.config.get('hotkey_emergency', 'f8'))
        kb = _get_keyboard()
        if not kb:
            self._hotkey_state = {
                'available': False, 'registered': False, 'keys': [],
                'start': start_k, 'emergency': emer_k,
                'error': 'keyboard 模块不可用',
            }
            print("注册快捷键失败: keyboard 模块不可用")
            return
        if not hasattr(self, '_hotkey_queue'):
            self._hotkey_queue = queue.Queue()
        # 清除旧热键，避免重复注册
        self._remove_hotkeys(kb, getattr(self, '_hk_keys', []))
        self._hk_keys = []
        raw_macro_hotkeys, macro_errors = self._macro_hotkey_config()
        try:
            reserved = self._register_core_hotkeys(kb, start_k, emer_k)
            macro_keys, macro_errors = self._register_macro_hotkeys(
                kb, raw_macro_hotkeys, reserved)
            self._hotkey_state = {
                'available': True, 'registered': True,
                'keys': [start_k, emer_k] + (
                    ['esc'] if emer_k.lower() != 'esc' else []) + macro_keys,
                'start': start_k, 'emergency': emer_k, 'error': '',
                'macro_keys': macro_keys, 'macro_errors': macro_errors,
            }
            print("快捷键已注册：启动=" + start_k + "，紧急停止=" + emer_k +
                  "，Esc" + ("" if emer_k.lower() == 'esc' else "（固定）") +
                  "，宏热键=" + str(len(macro_keys)))
            if macro_errors:
                print("部分宏热键未注册：" + "；".join(macro_errors))
        except Exception as e:
            # 部分注册成功时必须回收，避免半注册状态让 F6 或 F8 失效
            self._remove_hotkeys(kb, self._hk_keys)
            self._hk_keys = []
            self._hotkey_state = {
                'available': True, 'registered': False, 'keys': [],
                'start': start_k, 'emergency': emer_k, 'error': str(e),
                'macro_keys': [], 'macro_errors': macro_errors,
            }
            print("注册快捷键失败: " + str(e))

    def _poll_hotkey_queue(self):
        """主线程消费热键队列，确保 Tk 只在主线程被访问（CX-08 修复）。"""
        try:
            while True:
                action = self._hotkey_queue.get_nowait()
                if isinstance(action, tuple) and action and action[0] == 'macro':
                    self._start_macro_by_path(action[1])
                elif action == 'toggle':
                    self.toggle_clicking()
                elif action == 'emergency':
                    self.emergency_stop()
        except queue.Empty:
            pass
        except Exception as e:
            print("处理热键动作失败: " + str(e))
        try:
            self.root.after(50, self._poll_hotkey_queue)
        except Exception:
            pass
                    
    def set_click_area(self):
        """FR-C01/8.1：全屏遮罩 + 十字线 + 拖拽框选，实时显示尺寸并回填区域。

        遮罩构建放到 event loop 的下一次空闲回调，避免按钮点击路径同步阻塞主线程。
        """
        try:
            if getattr(self, '_region_selector', None) is not None:
                return
            if getattr(self, '_region_starting', False):
                return
            self._region_starting = True
            self.log_message("取区域：拖拽框选 · 单击取点 · Esc 取消")
            self.root.after(0, self._open_region_selector)
        except Exception as e:
            self._region_starting = False
            self._region_selector = None
            error_msg = f"打开取区域遮罩失败: {e}"
            self.log_message(error_msg)
            self.show_operation_message(error_msg, level='fatal')

    def _open_region_selector(self):
        self._region_starting = False
        try:
            self._region_selector = RegionSelector(self.root, self._on_region_selected)
        except Exception as e:
            self._region_selector = None
            error_msg = f"打开取区域遮罩失败: {e}"
            self.log_message(error_msg)
            self.show_operation_message(error_msg, level='fatal')

    def _on_region_selected(self, region):
        """区域选择回调：None 表示取消（原配置不变）；否则回填并持久化。"""
        self._region_selector = None
        if region is None:
            self.log_message("取区域：已取消，原区域保持不变")
            return
        try:
            if region.get('point'):
                self.config['click_area'] = {
                    'x': int(region['x']), 'y': int(region['y']),
                    'width': 1, 'height': 1,
                }
                self.log_message("已取点：(%d, %d)" % (region['x'], region['y']))
            else:
                self.config['click_area'] = {
                    'x': int(region['x']), 'y': int(region['y']),
                    'width': int(region['width']), 'height': int(region['height']),
                }
                self.log_message("点击区域已设置: %s" % self.config['click_area'])
            self.area_label.config(
                text="%dx%d (%d,%d)" % (
                    self.config['click_area']['width'],
                    self.config['click_area']['height'],
                    self.config['click_area']['x'],
                    self.config['click_area']['y']))
            self.save_config()
        except Exception as e:
            self.log_message("回填点击区域失败: " + str(e))
            self.show_operation_message("回填点击区域失败: " + str(e), level='fatal')
            
    def get_click_position(self):
        mode = getattr(self, 'click_mode_cache', None) or self.mode_var.get()
        area = self.config['click_area']
        if mode == 'center':
            x = area['x'] + area['width'] // 2
            y = area['y'] + area['height'] // 2
        else:
            # FR-C02：闭区间 [x, x+w-1] / [y, y+h-1]，不得越过区域右下边界
            x = _RANDOM.randint(area['x'], area['x'] + max(0, area['width'] - 1))
            y = _RANDOM.randint(area['y'], area['y'] + max(0, area['height'] - 1))
        return x, y
    
    def smooth_move_to(self, x, y, duration=0.5):
        """平滑移动鼠标到指定位置（带视觉动画效果，跨平台）

        Args:
            x: 目标X坐标
            y: 目标Y坐标
            duration: 移动持续时间（秒）
        """
        try:
            current_x, current_y = get_cursor_pos()
            distance = ((x - current_x) ** 2 + (y - current_y) ** 2) ** 0.5

            if distance < 2:
                move_mouse(x, y)
                return

            steps = max(10, int(distance / 5))
            step_time = duration / steps
            
            self.log_message(f"[平滑移动] 起点=({current_x}, {current_y}), 终点=({x}, {y}), 距离={distance:.1f}像素，步数={steps}")

            for i in range(steps):
                t = (i + 1) / steps
                eased_t = t * t * (3 - 2 * t)
                target_x = int(current_x + (x - current_x) * eased_t)
                target_y = int(current_y + (y - current_y) * eased_t)
                move_mouse(target_x, target_y)
                time.sleep(step_time)

            move_mouse(x, y)
            self.log_message("[平滑移动] 完成")
        except Exception as e:
            self.log_message(f"鼠标移动失败: {e}")
        
    def prevent_system_sleep(self):
        """跨平台防止系统休眠"""
        # 高频点击时每次循环都调用 SetThreadExecutionState 会引入额外开销，
        # 把重复调用节流到 1 秒一次，既保持防休眠效果又不拖慢毫秒级间隔。
        now = time.monotonic()
        last = getattr(self, '_prevent_sleep_last_at', 0)
        if now - last < 1.0:
            return
        self._prevent_sleep_last_at = now
        ok = False
        reason = ''
        try:
            if IS_WINDOWS:
                import ctypes
                ES_CONTINUOUS = 0x80000000
                ES_SYSTEM_REQUIRED = 0x00000001
                ES_DISPLAY_REQUIRED = 0x00000002
                ok = bool(ctypes.windll.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
                ))
                if not ok:
                    reason = 'Windows 拒绝会话保持请求（可能被组策略拦截）'
                print("已设置Windows防休眠")
            elif IS_LINUX:
                try:
                    import subprocess
                    subprocess.Popen(['xdg-screensaver', 'suspend'], 
                                   stdout=subprocess.PIPE, 
                                   stderr=subprocess.PIPE)
                    ok = True
                except Exception:
                    try:
                        import subprocess
                        subprocess.Popen(['xset', 's', 'off'], 
                                       stdout=subprocess.PIPE, 
                                       stderr=subprocess.PIPE)
                        subprocess.Popen(['xset', '-dpms'], 
                                       stdout=subprocess.PIPE, 
                                       stderr=subprocess.PIPE)
                        ok = True
                    except Exception as exc:
                        reason = 'X11 会话保持命令不可用：%s' % exc
                print("已设置Linux防休眠")
            elif IS_MACOS:
                import subprocess
                subprocess.run(["caffeinate", "-u", "-t", "1"], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                ok = True
                print("已设置macOS防休眠")
        except Exception as e:
            reason = str(e)
            print(f"防止系统休眠失败: {e}")
        self._set_session_keep_state(ok, reason)

    def _set_session_keep_state(self, ok, reason=''):
        """记录会话保持结果；后台线程结果经 UI 队列回主线程展示。"""
        self.session_keep_state = '生效' if ok else '拦截'
        self.session_keep_reason = str(reason or '')
        if threading.current_thread() is not threading.main_thread():
            try:
                self._ui(self._refresh_session_keep)
            except Exception:
                pass
            return
        self._refresh_session_keep()

    def _refresh_session_keep(self):
        """T06153：状态条展示会话保持生效/拦截/未启用与拦截原因。"""
        if not hasattr(self, 'sb_session_label'):
            return
        if not self.prevent_sleep_var.get():
            state, color, text = '未启用', self._color('muted'), '会话保持: 未启用'
        elif self.session_keep_state == '拦截':
            short = self.session_keep_reason[:28]
            state, color = '拦截', self._color('danger')
            text = '会话保持: 拦截' + (('（%s）' % short) if short else '')
        else:
            state, color, text = '生效', self._color('success'), '会话保持: 生效'
        try:
            self.sb_session_label.config(text=text, foreground=color)
            self.run_session_state_var.set(state)
            self.run_session_state_label.config(foreground=color)
        except Exception:
            pass

    # ==================== 后台防锁屏保活（独立于点击运行） ====================
    def start_keepalive(self):
        """启动后台防锁屏保活线程。

        只要“防止系统锁屏”开启即持续生效，不再依赖点击是否在运行：
        周期性断言 SetThreadExecutionState 并做一次 1px 微抖动鼠标，
        以击败“策略型锁屏/屏保”（也兼顾用户期望的“鼠标自动移动”诉求）。
        """
        if getattr(self, 'keepalive_running', None) is None:
            self.keepalive_running = threading.Event()
            self.keepalive_thread = None
        if getattr(self, 'keepalive_stop_event', None) is None:
            self.keepalive_stop_event = threading.Event()
        if self.keepalive_running.is_set():
            return
        self.keepalive_stop_event.clear()
        self.keepalive_running.set()
        self.keepalive_thread = threading.Thread(target=self._keepalive_loop, daemon=True)
        self.keepalive_thread.start()
        self.session_keep_state = '生效'
        self.session_keep_reason = ''
        try:
            self._refresh_session_keep()
        except Exception:
            pass
        self.log_message("已启动后台防锁屏保活（每 %d 秒保活一次）" % KEEPALIVE_INTERVAL)

    def stop_keepalive(self):
        """停止后台防锁屏保活线程（不在此清除系统唤醒状态，交由 allow_system_sleep 统一处理）。"""
        if not getattr(self, 'keepalive_running', None) or not self.keepalive_running.is_set():
            return
        self.keepalive_running.clear()
        if getattr(self, 'keepalive_stop_event', None) is not None:
            self.keepalive_stop_event.set()
        self.log_message("已停止后台防锁屏保活")

    def _keepalive_loop(self):
        """保活循环：断言系统/显示器唤醒 + 1px 微抖动，直到被停止。"""
        try:
            self.prevent_system_sleep()
        except Exception:
            pass
        while self.keepalive_running.is_set():
            # 等待一个间隔；stop_keepalive 通过独立停止事件立即唤醒退出。
            # 注意不能等待 keepalive_running 本身：Event 已 set 时 wait 会立即返回，形成忙循环。
            if self.keepalive_stop_event.wait(KEEPALIVE_INTERVAL):
                break
            if not self.keepalive_running.is_set():
                break
            try:
                self.prevent_system_sleep()
            except Exception:
                pass
            # 1px 微抖动：先右移/下移 1 像素再回原位，几乎无感但足以重置空闲计时
            try:
                cx, cy = get_cursor_pos()
                move_mouse(cx + 1, cy + 1)
                move_mouse(cx, cy)
            except Exception:
                pass

    def allow_system_sleep(self):
        """跨平台恢复系统休眠设置。

        若后台保活仍在运行（防止系统锁屏开启），则不清除唤醒状态，
        避免 stop_clicking 误清导致保活中断（由 keep-alive 继续持有状态）。
        """
        if getattr(self, 'keepalive_running', None) and self.keepalive_running.is_set():
            return
        restore_system_settings()
        self.session_keep_state = '未启用'
        self.session_keep_reason = ''
        if threading.current_thread() is threading.main_thread():
            self._refresh_session_keep()
        else:
            self._ui(self._refresh_session_keep)

    # ==================== 线程安全的 UI 更新辅助方法 ====================
    def _ui(self, fn, *args, **kwargs):
        """后台线程安全地请求主线程执行 UI 回调（T05212/T05215/T05229）。"""
        try:
            if not hasattr(self, '_ui_queue'):
                self._ui_queue = queue.Queue()
            self._ui_queue.put((fn, args, kwargs))
        except Exception:
            pass

    def _poll_ui_queue(self):
        """主线程消费 UI 回调队列，避免后台线程直接调用 Tk 造成死锁。"""
        try:
            while True:
                fn, args, kwargs = self._ui_queue.get_nowait()
                try:
                    fn(*args, **kwargs)
                except Exception:
                    pass
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            self.root.after(30, self._poll_ui_queue)
        except Exception:
            pass

    def _do_set_status(self, text, color):
        try:
            self.status_indicator.itemconfig(self.status_circle, fill=color)
            self.status_label.config(text=text, foreground=color)
            if getattr(self, 'sb_status_label', None) is not None:
                self.sb_status_label.config(text="● " + text, foreground=color)
            if getattr(self, 'run_state_label', None) is not None:
                self.run_state_label.config(text=text, foreground=color)
            # REQ-005：窗口标题随运行状态联动（停止时恢复基础标题）
            base_title = WINDOW_TITLE
            if text and text != "已停止":
                self.root.title(base_title + " - " + text)
            else:
                self.root.title(base_title)
            # FR-26：状态环、原因与今日统计同步刷新
            self._sync_run_ring_from_status(text)
        except Exception:
            pass

    # ==================== P2 状态条辅助（UI-03） ====================
    def _set_sb_counts(self):
        try:
            self.sb_count_label.config(text="总点击: " + str(self.click_count))
            self.sb_success_label.config(text="成功: " + str(self.success_count))
            self.sb_fail_label.config(text="失败: " + str(self.fail_count))
        except Exception:
            pass
        try:
            self._refresh_run_metrics()
        except Exception:
            pass

    def _start_runtime_tick(self):
        try:
            self._stop_runtime_tick()
            def _tick():
                if not self.is_running:
                    return
                try:
                    elapsed = int(time.time() - self.start_time)
                    mm = elapsed // 60
                    ss = elapsed % 60
                    self.sb_runtime_label.config(text="运行时长: %02d:%02d" % (mm, ss))
                    self._update_run_detail()
                    self._update_tray_tooltip()
                except Exception:
                    pass
                self._runtime_after_id = self.root.after(1000, _tick)
            self._runtime_after_id = self.root.after(1000, _tick)
        except Exception:
            pass

    def _stop_runtime_tick(self):
        try:
            if self._runtime_after_id is not None:
                self.root.after_cancel(self._runtime_after_id)
                self._runtime_after_id = None
        except Exception:
            pass

    def _set_status(self, text, color):
        self._ui(self._do_set_status, text, color)

    def _set_next(self, text):
        self._ui(self.next_click_label.config, text=text)

    def run_clicking(self, run_id=None, cancel_event=None):
        """点击主流程（后台线程）：先启动倒计时，再进入点击循环（CX-04）"""
        if run_id is None:
            run_id = self._run_id
        self._click_run_local.run_id = run_id
        # H4：每个运行实例独立取消事件，旧线程不会误用新运行的取消状态。
        if cancel_event is not None:
            self._click_run_local.cancel_event = cancel_event
        self.start_time = time.time()
        self.success_count = 0
        self.fail_count = 0
        self.exception_count = 0
        self._ui(self._set_sb_counts)
        countdown = self.startup_countdown
        if countdown > 0:
            deadline = time.monotonic() + countdown
            last_second = None
            while self._run_active():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                # 10Hz 刷新状态环；状态条文字只在整秒变化时更新，避免无谓重绘
                self._ui(self._set_run_countdown, remaining, countdown)
                second = max(1, int(remaining + 0.999))
                if second != last_second:
                    self._set_status("%d 秒后启动" % second, 'orange')
                    self._set_next("启动倒计时 %.1fs" % remaining)
                    last_second = second
                time.sleep(min(0.1, max(0.01, remaining)))
            if not self._run_active():
                return
            self._ui(self._set_run_countdown, 0.0, countdown)
        self._ui(self.countdown_bar.config, value=100)
        self._set_status("运行中", 'green')
        self._set_next("--")
        self._ui(self._start_runtime_tick)
        self.click_loop(run_id)
        self._ui(self._stop_runtime_tick)
        self._ui(self.countdown_bar.config, value=0)

    def _effective_interval_seconds(self):
        """按间隔单位换算为秒（CX-07）：优先用启动时缓存，避免后台线程读 Tk 变量"""
        val = getattr(self, 'interval_seconds_cache', None)
        if val is None:
            try:
                val = self.interval_var.get()
            except Exception:
                val = 1.0
        return _engine_effective_interval_seconds(val, self.interval_unit)

    def _on_interval_hot_update(self, *args):
        """FR-A03：运行中修改间隔后防抖 120ms 生效，避免逐字符改缓存。"""
        if not getattr(self, 'is_running', False):
            return
        try:
            if self._interval_hot_after_id is not None:
                self.root.after_cancel(self._interval_hot_after_id)
            self._interval_hot_after_id = self.root.after(120, self._apply_interval_hot_update)
        except Exception:
            pass

    def _apply_interval_hot_update(self):
        self._interval_hot_after_id = None
        if not getattr(self, 'is_running', False):
            return
        try:
            value = int(self.interval_var.get().strip())
            unit = self.interval_unit_var.get()
            if value < 0 or unit not in _engine_INTERVAL_UNITS:
                return
            self.interval_unit = unit
            self.interval_seconds_cache = _engine_effective_interval_seconds(value, unit)
            self.config['interval_seconds'] = value
            self.config['interval_unit'] = unit
            self._interval_change_event.set()
            unit_text = {'ms': '毫秒', 's': '秒', 'min': '分钟', 'h': '小时'}.get(unit, unit)
            self.log_message("运行参数热更新：间隔=" + str(value) + unit_text)
        except (ValueError, tk.TclError):
            pass

    def _jittered_wait(self, base_seconds):
        """返回叠加 jitter 后的等待秒数。"""
        return _engine_jittered_wait(base_seconds, self.jitter_pct, _RANDOM)

    def _run_active(self):
        """H3：当前线程是否仍属于最新一次运行（旧线程停止后不得复活）。"""
        local = getattr(self, '_click_run_local', None)
        run_id = getattr(self, '_run_id', None)
        local_id = getattr(local, 'run_id', None)
        # 测试或旧调用路径没有令牌时退回 is_running，不改变原有直接调用语义。
        if run_id is None or local_id is None:
            return bool(self.is_running)
        return bool(self.is_running) and local_id == run_id

    def _wait_interval(self, base_seconds):
        """按 jitter 随机化后分段等待，期间可响应停止、failsafe 与参数热更新"""
        wait = self._jittered_wait(base_seconds)
        if wait <= 0:
            return self._run_active()
        show_countdown = base_seconds >= 1.0 and self.interval_unit == 's'
        step = 0.05
        remaining = wait
        while remaining > 0 and self._run_active():
            if self._interval_change_event.is_set():
                self._interval_change_event.clear()
                base_seconds = self._effective_interval_seconds()
                wait = self._jittered_wait(base_seconds)
                show_countdown = base_seconds >= 1.0 and self.interval_unit == 's'
                remaining = wait
                continue
            if show_countdown:
                self._set_next(f"{max(0, int(remaining))}秒")
            chunk = min(step, remaining)
            time.sleep(chunk)
            remaining -= chunk
        if not show_countdown and self._run_active():
            self._set_next("ms 模式")
        return self._run_active()

    def _failsafe_triggered(self, base_pos):
        """鼠标相对基线位移超过 20px 时视为触发 failsafe。"""
        if not base_pos:
            return False
        cur = get_cursor_pos()
        dx = cur[0] - base_pos[0]
        dy = cur[1] - base_pos[1]
        return (dx * dx + dy * dy) ** 0.5 > 20

    def _next_click_point(self, points, point_idx):
        """按多点位序列或当前点击模式取下一个坐标。"""
        if points:
            pt = points[point_idx % len(points)]
            return int(pt['x']), int(pt['y']), point_idx + 1
        x, y = self.get_click_position()
        return x, y, point_idx

    def _move_before_click(self, x, y):
        """鼠标跟随开启时平滑移动到目标点。"""
        if not getattr(self, 'mouse_follow_cache', True):
            return
        try:
            speed = getattr(self, 'mouse_speed_cache', 0.1)
            duration = max(0.1, 1.0 - speed)
            self.smooth_move_to(x, y, duration=duration)
            time.sleep(0.1)
        except Exception as e:
            self.log_message(f"鼠标跟随失败: {e}")

    def _fallback_pyautogui_click(self, x, y, gap):
        ok = bool(_pyautogui_click(
            x, y, self.click_button,
            gap if self.click_button == 'double' else None))
        if ok:
            self.log_message(f"使用pyautogui在位置 ({x}, {y}) 执行点击")
        else:
            self.log_message(f"点击失败且 pyautogui 不可用: ({x}, {y})")
        return ok

    def _record_click_result(self, ok):
        self.click_count += 1
        if ok:
            self.success_count += 1
            self._consecutive_click_failures = 0
            return
        self.fail_count += 1
        failures = getattr(self, '_consecutive_click_failures', 0) + 1
        self._consecutive_click_failures = failures
        if (failures >= 3 and self.success_count == 0
                and not getattr(self, '_last_abnormal_reason', '')):
            self._ui(self._mark_run_abnormal,
                     "连续 3 次点击失败，请检查输入后端或权限")

    def _click_once_at(self, x, y, hold_ms=None):
        """执行一次点击（或仅移动），并刷新计数显示。"""
        if getattr(self, 'mouse_move_only_cache', False):
            self.log_message(f"仅移动到位置 ({x}, {y})，未执行点击")
            return
        # FN-01/FN-02：支持按键类型与按住时长；FR-15 支持可配双击间隔
        effective_hold = self.hold_ms if hold_ms is None else max(0, int(hold_ms))
        gap = int(getattr(self, 'double_gap_cache', 30))
        cancel_event = getattr(getattr(self, '_click_run_local', None), 'cancel_event', None)
        ok = click_mouse(x, y, button=self.click_button, hold_ms=effective_hold,
                         double_gap_ms=gap, cancel_event=cancel_event)
        final_ok = bool(ok)
        if not ok and cancel_event is not None and cancel_event.is_set():
            self.log_message("点击已被停止取消，跳过 pyautogui 兜底")
            return
        if ok:
            self.log_message(f"在位置 ({x}, {y}) 执行点击[按键={self.click_button}]")
        else:
            final_ok = self._fallback_pyautogui_click(x, y, gap)
        self._record_click_result(final_ok)
        self._ui(self.click_count_label.config, text=str(self.click_count))
        self._ui(self._set_sb_counts)
        return final_ok

    def _limit_reached(self):
        """点击次数/运行时长达到上限时停止并返回 True。"""
        if self.click_limit and self.click_count >= self.click_limit:
            self.stop_clicking(reason=f"达到点击次数上限 ({self.click_limit} 次)")
            return True
        if self.duration_limit:
            elapsed_min = (time.time() - self.start_time) / 60.0
            if elapsed_min >= self.duration_limit:
                self.stop_clicking(reason=f"达到运行时长上限 ({self.duration_limit} 分钟)")
                return True
        return False

    def _target_window_ok(self):
        if not getattr(self, 'target_window_cache', ''):
            return True
        try:
            info = get_foreground_window_info()
        except Exception:
            return True
        # L10：兼容旧版/第三方返回 2 元组或单值的实现，不让窗口过滤中断点击。
        if isinstance(info, (tuple, list)):
            if len(info) >= 3:
                title, proc, klass = info[:3]
            elif len(info) == 2:
                title, proc = info
                klass = ''
            elif len(info) == 1:
                title, proc, klass = info[0], '', ''
            else:
                title, proc, klass = '', '', ''
        else:
            title, proc, klass = str(info or ''), '', ''
        return target_window_matches(self.target_window_cache, title, proc, klass)

    def _pause_for_target_window(self):
        """FR-E03：前台窗口不匹配时暂停点击，切回目标窗口后自动恢复。"""
        if not getattr(self, 'target_window_cache', ''):
            return self._run_active()
        while self._run_active():
            if self._target_window_ok():
                if getattr(self, '_window_mismatch_active', False):
                    self._window_mismatch_active = False
                    self.log_message("目标窗口已恢复，自动继续点击")
                return True
            if not getattr(self, '_window_mismatch_active', False):
                self._window_mismatch_active = True
                self.log_message("前台窗口不匹配，已暂停点击（切回目标窗口后恢复）")
                self.show_operation_message(
                    "前台窗口不匹配，已暂停点击；切回目标窗口后自动恢复", level='operation')
            time.sleep(0.2)
        return False

    def _interval_changed(self):
        if not self._interval_change_event.is_set():
            return False
        self._interval_change_event.clear()
        return True

    def _spin_until(self, deadline):
        while self._run_active():
            if self._interval_changed():
                return True
            if time.perf_counter() >= deadline:
                break
        return self._run_active()

    def _sleep_until(self, deadline):
        while self._run_active():
            if self._interval_changed():
                return True
            remain = deadline - time.perf_counter()
            if remain <= 0:
                break
            if remain > 0.004:
                time.sleep(min(max(0.0005, remain - 0.003), 0.05))
            else:
                time.sleep(0.0002)
        return self._run_active()

    def _wait_exact(self, seconds):
        """高精度等待：≤50ms 纯自旋，避免 Windows 定时器粒度把 20ms 拖成 60ms+。"""
        if seconds <= 0:
            return self._run_active()
        deadline = time.perf_counter() + seconds
        if seconds <= 0.05:
            return self._spin_until(deadline)
        return self._sleep_until(deadline)

    def _click_base_interval(self):
        base = self._effective_interval_seconds()
        if getattr(self, 'rhythm_mode', 'interval') == 'cps':
            base = _engine_cps_interval_seconds(
                getattr(self, 'cps_min_cache', 10),
                getattr(self, 'cps_max_cache', 50),
                _RANDOM)
        if getattr(self, 'prevent_sleep_cache', False):
            self.prevent_system_sleep()
        return base

    def _wait_click_interval(self, base, last_click_at, lead_est):
        """等待一个间隔；返回 (scheduled_target, lead_est, 是否继续运行)。"""
        if base <= 0.05 and last_click_at is not None:
            scheduled_target = last_click_at + self._jittered_wait(base) - lead_est
            if not self._wait_exact(scheduled_target - time.perf_counter()):
                return None, lead_est, False
            return scheduled_target, lead_est, True
        if not self._wait_interval(base):
            return None, lead_est, False
        return None, lead_est, True

    def _click_loop_failsafe(self, failsafe_base):
        # 只移动不点击模式没有真实点击，位移急停不参与判定（正常用鼠标不应被急停）
        if (self.failsafe_enabled and self._run_active()
                and not getattr(self, 'mouse_move_only_cache', False)
                and self._failsafe_armed
                and self._failsafe_triggered(failsafe_base)):
            self.stop_clicking(reason="鼠标位移触发安全停止 (failsafe)")
            return True
        return False

    def _perform_click(self, points, point_idx, base, scheduled_target, lead_est):
        x, y, point_idx = self._next_click_point(points, point_idx)
        self._move_before_click(x, y)
        click_at = time.perf_counter()
        hold_override = None
        if getattr(self, 'duty_pct_cache', 0):
            hold_override = _engine_duty_hold_ms(base, self.duty_pct_cache)
        self._click_once_at(x, y, hold_ms=hold_override)
        # T05824：程序自身移动/点击完成后刷新基线，仅捕获用户之后的位移
        if self.failsafe_enabled:
            self._failsafe_base = get_cursor_pos()
            self._failsafe_armed = True
        if scheduled_target is not None:
            excess = click_at - scheduled_target
            lead_est = 0.7 * lead_est + 0.3 * max(0.0, min(excess, base))
        return point_idx, click_at, lead_est

    def _click_loop_wait(self, last_click_at, lead_est):
        """等待下一个点击周期；返回 (base, last, lead, failsafe_base, target, action)。"""
        gate = getattr(self, '_pause_gate', None)
        if gate is not None and gate.paused():
            if not gate.wait_until_resumed(lambda: self._run_active()):
                return None, last_click_at, lead_est, None, None, 'break'
            last_click_at = time.perf_counter()
        base = self._click_base_interval()
        failsafe_base = (getattr(self, '_failsafe_base', None)
                         if getattr(self, '_failsafe_armed', False) else None)
        scheduled_target, lead_est, keep_running = self._wait_click_interval(
            base, last_click_at, lead_est)
        if not keep_running:
            return base, last_click_at, lead_est, failsafe_base, scheduled_target, 'break'
        gate = getattr(self, '_pause_gate', None)
        if gate is not None and gate.paused():
            return (base, time.perf_counter(), lead_est, failsafe_base,
                    scheduled_target, 'continue')
        return base, last_click_at, lead_est, failsafe_base, scheduled_target, 'ok'

    def click_loop(self, run_id=None):
        if run_id is not None:
            self._click_run_local.run_id = run_id
        # 多点位序列模式（FN-03）
        points = self.multi_points if self.use_multi_points else None
        point_idx = 0
        last_click_at = time.perf_counter()
        lead_est = 0.001  # 等待结束到点击动作之间的预估开销，按实测自适应
        while self._run_active():
            try:
                base, last_click_at, lead_est, failsafe_base, scheduled_target, action = \
                    self._click_loop_wait(last_click_at, lead_est)
                if action == 'break':
                    break
                if action == 'continue':
                    continue
                if self._click_loop_failsafe(failsafe_base):
                    return
                # FR-E03：前台窗口校验，不匹配则循环等待（不点击），切回后继续
                if not self._pause_for_target_window():
                    return
                # 计算本次点击坐标并执行（含鼠标跟随/仅移动模式）
                point_idx, click_at, lead_est = self._perform_click(
                    points, point_idx, base, scheduled_target, lead_est)
                last_click_at = click_at
                # 安全：点击次数 / 运行时长上限（CX-02）
                if self._limit_reached():
                    break
            except Exception as e:
                self.log_message(f"点击过程中发生错误: {e}")
                self.exception_count += 1
                self._ui(self._mark_run_abnormal,
                         "点击异常：%s" % str(e)[:80])
                self._ui(self._set_sb_counts)
                time.sleep(1)
                
    def _read_interval(self):
        """读取并校验点击间隔，非法时行内红字提示并返回 None。"""
        unit_var = getattr(self, 'interval_unit_var', None)
        unit = unit_var.get() if unit_var is not None else 's'
        value, error = _engine_validate_interval_for_unit(self.interval_var.get(), unit)
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_cps_range(self):
        """FR-15：读取并校验随机 CPS 范围。"""
        value, error = _engine_validate_cps_range(self.cps_min_var.get(), self.cps_max_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_duty_pct(self):
        """FR-15：读取占空比（0=关闭，10–90%）。"""
        value, error = _engine_validate_duty(self.duty_pct_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_double_gap(self):
        """FR-15：读取双击间隔（1–500ms）。"""
        value, error = _engine_validate_double_gap(self.double_gap_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_countdown(self):
        """读取并校验启动倒计时（0-5 秒）。"""
        value, error = _engine_validate_countdown(self.countdown_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_click_limit(self):
        """读取并校验点击次数上限（0 表示无限）。"""
        value, error = _engine_validate_click_limit(self.click_limit_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_duration_limit(self):
        """读取并校验运行时长上限（分钟，0 表示无限）。"""
        value, error = _engine_validate_duration_limit(self.duration_limit_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_jitter(self):
        """读取并校验随机抖动百分比（0-100）。"""
        value, error = _engine_validate_jitter(self.jitter_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _read_hold_ms(self):
        """读取并校验按住时长（毫秒）。"""
        value, error = _engine_validate_hold_ms(self.hold_ms_var.get())
        if error:
            self.show_field_error(error)
            return None
        self.clear_field_error()
        return value

    def _startup_summary(self, interval, countdown, click_limit, duration_limit, jitter, hold_ms):
        """拼装启动日志摘要（把可选片段从主流程中拆出，降低认知复杂度）。"""
        unit_text = {'ms': '毫秒', 's': '秒', 'min': '分钟', 'h': '小时'}.get(
            getattr(self, 'interval_unit', 's'), '秒')
        parts = [
            "启动配置: 模式=" + str(self.config['click_mode']) + ", 间隔=" + str(interval) + unit_text,
            ", 按键=" + str(self.click_button) + ", 按住=" + str(hold_ms) + "ms",
        ]
        if jitter:
            parts.append(f", 抖动={jitter}%")
        if getattr(self, 'rhythm_mode', 'interval') == 'cps':
            parts.append(", 随机CPS=%s-%s" % (self.cps_min_cache, self.cps_max_cache))
        if getattr(self, 'duty_pct_cache', 0):
            parts.append(", 占空比=%s%%" % self.duty_pct_cache)
        if self.click_button == 'double':
            parts.append(", 双击间隔=%sms" % getattr(self, 'double_gap_cache', 30))
        if self.use_multi_points:
            parts.append(", 多点位")
        if countdown:
            parts.append(", 倒计时=" + str(countdown) + "秒")
        if click_limit:
            parts.append(", 次数上限=" + str(click_limit))
        if duration_limit:
            parts.append(", 时长上限=" + str(duration_limit) + "分钟")
        if self.failsafe_enabled:
            parts.append(", failsafe开")
        return "".join(parts)

    def _read_basic_start_parameters(self):
        interval = self._read_interval()
        if interval is None:
            return None
        countdown = self._read_countdown()
        if countdown is None:
            return None
        click_limit = self._read_click_limit()
        if click_limit is None:
            return None
        duration_limit = self._read_duration_limit()
        if duration_limit is None:
            return None
        jitter = self._read_jitter()
        if jitter is None:
            return None
        hold_ms = self._read_hold_ms()
        if hold_ms is None:
            return None
        use_cps = bool(self.use_cps_var.get())
        if not use_cps:
            # H4：按住时长不得超过一个点击间隔，否则实际周期被 hold 拉长。
            interval_seconds = _engine_effective_interval_seconds(
                interval, self.interval_unit_var.get())
            if interval_seconds > 0 and hold_ms > interval_seconds * 1000.0:
                self.show_field_error(
                    "按住时长不能超过点击间隔（当前约 %d ms）"
                    % int(interval_seconds * 1000))
                return None
        return {
            'interval': interval, 'countdown': countdown,
            'click_limit': click_limit, 'duration_limit': duration_limit,
            'jitter': jitter, 'hold_ms': hold_ms, 'use_cps': use_cps,
        }

    def _read_advanced_start_parameters(self, basic):
        use_cps = basic['use_cps']
        cps_range = self._read_cps_range() if use_cps else (None, None)
        if use_cps and cps_range is None:
            return None
        duty_pct = self._read_duty_pct()
        if duty_pct is None:
            return None
        double_gap_ms = self._read_double_gap()
        if double_gap_ms is None:
            return None
        basic.update({
            'cps_range': cps_range, 'duty_pct': duty_pct,
            'double_gap_ms': double_gap_ms,
        })
        return basic

    def _read_start_parameters(self):
        basic = self._read_basic_start_parameters()
        if basic is None:
            return None
        return self._read_advanced_start_parameters(basic)

    def _apply_start_runtime(self, params):
        self._run_id += 1
        run_id = self._run_id
        cancel_event = threading.Event()
        self._click_cancel_event = cancel_event
        self.is_running = True
        self.click_count = 0
        self.success_count = 0
        self.fail_count = 0
        self.exception_count = 0
        self._daily_run_recorded = False
        self._consecutive_click_failures = 0
        self._last_abnormal_reason = ''
        self._pending_end_summary = False
        self.countdown_cancelled = False
        self._interval_change_event.clear()
        self.startup_countdown = params['countdown']
        self.click_limit = params['click_limit']
        self.duration_limit = params['duration_limit']
        self.mouse_move_only_cache = self.mouse_move_only_var.get()
        # 只移动不点击模式不产生真实点击，failsafe 不生效（即使旧配置勾选也忽略）
        self.failsafe_enabled = bool(self.failsafe_var.get()) and not self.mouse_move_only_cache
        # T05824：首次点击前不启用位移基线，避免用户点“开始”后自然移开鼠标被误判
        self._failsafe_armed = False
        self._failsafe_base = get_cursor_pos() if self.failsafe_enabled else None
        self.start_time = time.time()
        # P1 状态（FN-01 / FN-02 / CX-07 / FN-03 / CX-11）
        self.interval_unit = self.interval_unit_var.get()
        self.jitter_pct = params['jitter']
        self.rhythm_mode = 'cps' if params['use_cps'] else 'interval'
        cps_range = params['cps_range']
        self.cps_min_cache = cps_range[0] if cps_range else None
        self.cps_max_cache = cps_range[1] if cps_range else None
        self.duty_pct_cache = params['duty_pct']
        self.double_gap_cache = params['double_gap_ms']
        self.click_button = self.click_button_var.get()
        self.hold_ms = params['hold_ms']
        self.use_multi_points = self.use_multi_points_var.get()
        # 后台点击线程只读以下缓存，禁止在非主线程调用 Tk Var.get()
        self.interval_seconds_cache = params['interval']
        self.prevent_sleep_cache = self.prevent_sleep_var.get()
        self.target_window_cache = self.target_window_var.get().strip()
        self._window_mismatch_active = False
        self.mouse_follow_cache = self.mouse_follow_var.get()
        self.mouse_speed_cache = float(self.mouse_speed_var.get())
        self.click_mode_cache = self.mode_var.get()
        self.multi_points = self.config.get('multi_points', [])
        return run_id, cancel_event

    def _persist_start_config(self, params):
        self.config['autostart'] = self.autostart_var.get()
        self.config['interval_seconds'] = params['interval']
        self.config['click_mode'] = self.mode_var.get()
        self.config['prevent_sleep'] = self.prevent_sleep_var.get()
        self.config['mouse_follow_enabled'] = self.mouse_follow_var.get()
        self.config['mouse_move_speed'] = float(self.mouse_speed_var.get())
        self.config['mouse_move_only'] = self.mouse_move_only_var.get()
        # P0 持久化安全/体验参数（CX-02 / CX-04 / CX-06）
        self.config['startup_countdown'] = self.startup_countdown
        self.config['click_limit'] = self.click_limit
        self.config['duration_limit'] = self.duration_limit
        self.config['failsafe_enabled'] = self.failsafe_enabled
        self.config['close_to_tray'] = self.close_to_tray_var.get()
        # P1 持久化（FN-01 / FN-02 / CX-07 / FN-03 / CX-11）
        self.config['interval_unit'] = self.interval_unit
        self.config['jitter_pct'] = self.jitter_pct
        self.config['rhythm_mode'] = self.rhythm_mode
        cps_range = params['cps_range']
        if cps_range and cps_range[0] is not None:
            self.config['cps_min'] = cps_range[0]
            self.config['cps_max'] = cps_range[1]
        self.config['duty_pct'] = self.duty_pct_cache
        self.config['double_click_gap_ms'] = self.double_gap_cache
        self.config['click_button'] = self.click_button
        self.config['hold_ms'] = self.hold_ms
        self.config['use_multi_points'] = self.use_multi_points
        self.save_config()

    def start_clicking(self, source='manual'):
        # FR-L01：统一守卫，按钮与 F6 热键（toggle_clicking）都经过此处，避免绕过 UI 禁用
        if not self.input_ok:
            messagebox.showerror("启动已禁用", self.input_reason)
            return
        # H3：旧线程尚未退出时拒绝启动，避免 is_running 被新运行重新置 True 后旧线程复活。
        if self.click_thread is not None and self.click_thread.is_alive():
            self.show_operation_message(
                "上一次点击仍在收尾，请稍候再启动。", level='operation')
            self.log_message("启动被拒绝：上一次点击线程尚未退出")
            return
        # FR-13：录制/回放占用真实输入时，不允许自动点击同时启动。
        if self._macro_ui_busy():
            self.show_operation_message(
                "录制或回放宏正在进行，请先停止后再启动自动点击。", level='operation')
            return
        try:
            params = self._read_start_parameters()
            if params is None:
                return

            self._close_end_summary()
            snapshot = self._confirmation_snapshot(
                params['interval'], params['countdown'], params['click_limit'],
                params['duration_limit'], params['jitter'], params['hold_ms'],
                rhythm_mode='cps' if params['use_cps'] else 'interval',
                cps_range=params['cps_range'], duty_pct=params['duty_pct'],
                double_gap_ms=params['double_gap_ms'])
            if not self._confirm_start(snapshot, source):
                self.log_message("启动已取消：用户在启动确认框选择取消")
                return

            run_id, cancel_event = self._apply_start_runtime(params)
            self._persist_start_config(params)

            self.log_message(self._startup_summary(
                params['interval'], params['countdown'], params['click_limit'],
                params['duration_limit'], params['jitter'], params['hold_ms']))
            if self.mouse_move_only_var.get():
                self.log_message("只移动不点击模式: 启用")

            self.click_thread = threading.Thread(
                target=self.run_clicking, args=(run_id, cancel_event), daemon=True)
            self.click_thread.start()

            # 更新状态指示器（含底部状态条与窗口标题联动）
            self._do_set_status("运行中", 'green')

            # 更新按钮状态（倒计时期间停止按钮即作为取消键）
            self.start_btn.config(state=tk.DISABLED)
            self.stop_btn.config(state=tk.NORMAL)
            self.pause_btn.config(state=tk.NORMAL, text=" 暂停")
            self.is_paused = False
            self._pause_gate.resume()
            # FR-A03：运行中允许修改间隔，由 trace 热更新到点击线程缓存
            self.interval_entry.config(state=tk.NORMAL)

            self.log_message("自动点击已启动")

            # CX-12：托盘状态区分（运行中）
            self._update_tray_status(True)

        except ValueError:
            messagebox.showerror("错误", "请输入有效的数字")
        except Exception as e:
            self.log_message(f"启动失败: {e}")
            messagebox.showerror("错误", f"启动失败: {e}")
            
    def _tray_status_text(self):
        """T06152：托盘 Tooltip 显示状态、剩余约束与当前档案。"""
        profile = str(self.config.get('current_profile') or '').strip() or '默认'
        if not self.is_running:
            state = '已停止'
        elif self.is_paused:
            state = '已暂停'
        else:
            state = '运行中'
        parts = ["AutoClicker - " + state]
        if self.is_running:
            if getattr(self, 'click_limit', 0):
                parts.append("剩余 %d 次" % max(0, self.click_limit - getattr(self, 'click_count', 0)))
            if getattr(self, 'duration_limit', 0):
                left = max(0, int(self.duration_limit * 60 - (time.time() - self.start_time)))
                parts.append("剩余 %02d:%02d" % (left // 60, left % 60))
        parts.append("档案:" + profile[:20])
        return " | ".join(parts)

    def _update_tray_tooltip(self):
        text = self._tray_status_text()
        if text == self._tray_tip_text:
            return
        self._tray_tip_text = text
        try:
            if IS_WINDOWS and getattr(self, 'tray_icon_created', False) and hasattr(self, 'tray_nid'):
                new_nid = self.tray_nid[:5] + (text[:127],)
                win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, new_nid)
                self.tray_nid = new_nid
            elif getattr(self, 'tray_icon', None) is not None:
                try:
                    self.tray_icon.title = text
                except Exception:
                    pass
        except Exception:
            pass

    def _update_tray_status(self, running):
        """T06152：托盘区分运行/暂停/停止，菜单提供暂停、继续与停止。"""
        try:
            self._update_tray_tooltip()
            menu = getattr(self, 'tray_menu', None)
            if menu is not None:
                count = int(getattr(self, '_tray_dynamic_count', 0) or 0)
                try:
                    if count:
                        menu.delete(0, count - 1)
                except Exception:
                    pass
                inserted = 0
                if running:
                    if self.is_paused:
                        menu.insert_command(0, label="继续点击", command=self.resume_clicking)
                    else:
                        menu.insert_command(0, label="暂停点击", command=self.pause_clicking)
                    menu.insert_command(1, label="停止点击", command=self.emergency_stop)
                    inserted = 2
                else:
                    menu.insert_command(0, label="启动点击", command=self.start_clicking)
                    inserted = 1
                menu.insert_separator(inserted)
                self._tray_dynamic_count = inserted + 1
        except Exception:
            pass

    def _join_click_thread(self):
        if not self.click_thread:
            return
        try:
            # 自动停止（点击上限/failsafe）会在点击线程内回调本方法，
            # 此时 join 自身会抛 RuntimeError 并中断后续状态复位（CX-02）。
            if threading.current_thread() is not self.click_thread:
                self.click_thread.join(timeout=2)
        except RuntimeError:
            pass

    def _record_stopped_run(self, reason, was_running):
        # REQ-004 / FR-02：等点击线程收尾后再记录快照，确保成功/失败计数完整
        try:
            runtime = max(0.0, time.time() - getattr(self, 'start_time', time.time()))
            self.last_run_stats = {
                'timestamp': datetime.now().isoformat(timespec='seconds'),
                'click_count': getattr(self, 'click_count', 0),
                'success_count': getattr(self, 'success_count', 0),
                'fail_count': getattr(self, 'fail_count', 0),
                'exception_count': getattr(self, 'exception_count', 0),
                'runtime_seconds': round(runtime, 1),
                'interval_seconds': self._effective_interval_seconds(),
                'interval_value': self.config.get('interval_seconds', 0),
                'interval_unit': self.config.get('interval_unit', 's'),
                'mode': self.config.get('click_mode', ''),
                'button': getattr(self, 'click_button', ''),
                'stop_reason': str(reason or '').strip() or '手动停止',
            }
            self._pending_end_summary = bool(
                was_running and not getattr(self, '_suppress_end_summary', False))
            self.log_message(_run_report.log_summary_line(self.last_run_stats))
            if was_running:
                self._record_daily_run(self.last_run_stats)
        except Exception:
            pass

    def stop_clicking(self, reason=""):
        was_running = bool(getattr(self, 'is_running', False))
        # H3：先让旧线程的令牌失效，再置 is_running=False；否则旧线程可能在新一轮启动后复活。
        self._run_id = getattr(self, '_run_id', 0) + 1
        # H4：唤醒仍在按住等待的点击线程，并在 join 后兜底释放鼠标键。
        cancel_event = getattr(self, '_click_cancel_event', None)
        if cancel_event is not None:
            cancel_event.set()
        self.is_running = False
        self.is_paused = False
        self.countdown_cancelled = False
        try:
            self._pause_gate.resume()
        except Exception:
            pass

        self._join_click_thread()
        release_mouse_buttons()
        self._record_stopped_run(reason, was_running)
        self.allow_system_sleep()

        if threading.current_thread() is threading.main_thread():
            self._apply_stopped_ui()
        else:
            self._ui(self._apply_stopped_ui)

        if reason:
            self.log_message("自动点击已停止（原因：" + str(reason) + "）")
        else:
            self.log_message("自动点击已停止")

    def _apply_stopped_ui(self):
        """停止后的主线程 UI 复位（后台线程自动停止时经 _ui 队列调用）。"""
        # 更新状态指示器（含底部状态条与窗口标题联动）
        self._do_set_status("已停止", self._color('muted'))
        self.next_click_label.config(text="--")

        # P2 状态条复位（UI-03）
        self._stop_runtime_tick()
        try:
            self.countdown_bar['value'] = 0
            self.sb_countdown_label.config(text="--")
            self.sb_runtime_label.config(text="运行时长: 00:00")
            self._set_sb_counts()
        except Exception:
            pass

        # 更新按钮状态
        # FR-L01：Wayland 降级下停止后不得把启动按钮误恢复为可用
        self.start_btn.config(state=tk.NORMAL if self.input_ok else tk.DISABLED)
        self.stop_btn.config(state=tk.DISABLED)
        try:
            self.pause_btn.config(state=tk.DISABLED, text=" 暂停")
        except Exception:
            pass
        self.interval_entry.config(state=tk.NORMAL)

        # CX-12：托盘状态区分（已停止）
        self._update_tray_status(False)

        # FR-02：停止后展示运行摘要；退出清理时由 _suppress_end_summary 抑制
        pending_summary = bool(getattr(self, '_pending_end_summary', False))
        self._pending_end_summary = False
        if pending_summary and not getattr(self, '_suppress_end_summary', False):
            try:
                self.show_end_summary()
            except Exception as e:
                try:
                    self.log_message("展示运行结束摘要失败: " + str(e))
                except Exception:
                    pass

    def emergency_stop(self):
        """P0 独立急停（CX-01）：停止自动点击；FR-13 录制/回放同样走这里。"""
        reason = "用户按下紧急停止键 (F8/Esc)"
        if self._macro_record_countdown_active or self._macro_recording:
            self.stop_macro_recording(save=True, reason=reason)
            return
        if self._macro_play_countdown_active or self._macro_playing:
            self.stop_macro_playback(reason=reason)
            return
        if self.is_running:
            self.stop_clicking(reason=reason)
            
    def toggle_clicking(self):
        if self.is_running:
            self.stop_clicking()
        else:
            self.start_clicking()

    # ==================== T06150 暂停 / 继续 ====================
    def pause_clicking(self):
        """暂停点击：保留计数与运行时长，点击线程进入闸门等待。"""
        if not self.is_running or self.is_paused:
            return False
        self.is_paused = True
        self._pause_gate.pause()
        self._apply_pause_ui()
        self.log_message("自动点击已暂停（计数保留，继续后从下一周期执行）")
        return True

    def resume_clicking(self):
        """继续点击：清空暂停闸门；点击循环从下一周期重新计时。"""
        if not self.is_running or not self.is_paused:
            return False
        self.is_paused = False
        self._pause_gate.resume()
        self._apply_pause_ui()
        self.log_message("自动点击已继续")
        return True

    def toggle_pause(self):
        if not self.is_running:
            return False
        return self.resume_clicking() if self.is_paused else self.pause_clicking()

    def _apply_pause_ui(self):
        """主线程刷新暂停相关按钮与状态环。"""
        paused = bool(self.is_paused)
        try:
            self.pause_btn.config(text=" 继续" if paused else " 暂停",
                                  state=tk.NORMAL if self.is_running else tk.DISABLED)
        except Exception:
            pass
        if paused:
            self._do_set_status("已暂停", self._color('warning'))
            self._set_run_ring(
                'paused', '已暂停', '计数保留',
                detail="已暂停 · 计数保留 %d 次；继续后从下一周期执行" % self.click_count)
        elif self.is_running:
            self._do_set_status("运行中", self._color('success'))
            self._set_run_ring('running', '运行中', '正在执行',
                               detail='点击线程运行中')
        try:
            self._update_tray_status(True)
        except Exception:
            pass

    def test_click(self):
        # FR-L01：测试点击同样是真实模拟输入，Wayland 下先给出原因，避免"点了没反应"
        if not self.input_ok:
            messagebox.showerror("测试点击已禁用", self.input_reason)
            return
        try:
            x, y = self.get_click_position()

            result = messagebox.askyesno("测试点击",
                                         f"将在位置 ({x}, {y}) 执行一次真实点击\n是否继续？")

            if result:
                # 修复 F-1：原先只弹窗不真实点击，现移动并执行一次真实点击（CX-03）
                move_mouse(x, y)
                time.sleep(0.05)
                ok = click_mouse(x, y)
                landed = get_cursor_pos()
                self.log_message("测试点击已执行：目标=(" + str(x) + ", " + str(y) + ")，"
                                "落点=" + str(landed) + "，结果=" + ("成功" if ok else "降级pyautogui"))
                messagebox.showinfo("测试点击",
                                   f"已在位置 ({x}, {y}) 执行一次真实点击\n实际落点：{landed}")

        except Exception as e:
            error_msg = f"测试点击失败: {e}"
            self.log_message(error_msg)
            messagebox.showerror("错误", error_msg)
    
    def clear_log(self):
        """清空日志（UI-04）：清空缓冲区与文本框"""
        try:
            self._log_buffer = []
            self._render_log()
            print("日志已清空")
        except Exception as e:
            print(f"清空日志失败: {e}")

    # ==================== P2 日志：分级着色 / 过滤 / 复制（UI-04） ====================
    def _log_level(self, msg):
        m = msg.lower()
        if any(k in msg for k in ('失败', '错误', '异常', 'error', 'exception', 'traceback')) or 'fail' in m:
            return 'err'
        if any(k in msg for k in ('警告', '警示')) or 'warn' in m:
            return 'warn'
        return ''

    @staticmethod
    def _log_tag(level):
        """日志级别到 Text tag 的映射（S3358：避免嵌套三元表达式）"""
        if level == 'err':
            return 'lvl_err'
        if level == 'warn':
            return 'lvl_warn'
        return ''

    def _render_log(self):
        """按当前过滤条件重绘日志文本框（UI-04）"""
        try:
            flt = (self._log_filter or '').lower()
            self.log_text.config(state=tk.NORMAL)
            self.log_text.delete(1.0, tk.END)
            for entry, level in self._log_buffer:
                if flt and flt not in entry.lower():
                    continue
                tag = self._log_tag(level)
                self.log_text.insert(tk.END, entry, tag)
            self._trim_log_widget()
            self.log_text.see(tk.END)
            self.log_text.config(state=tk.DISABLED)
        except Exception:
            pass

    def filter_log(self):
        """应用关键字过滤（UI-04）"""
        try:
            self._log_filter = (self.log_filter_var.get() or '').strip()
            self._render_log()
        except Exception:
            pass

    def copy_log(self):
        """复制当前（过滤后）日志内容到剪贴板（UI-04）"""
        try:
            flt = (self._log_filter or '').lower()
            lines = [e for e, _ in self._log_buffer if not flt or flt in e.lower()]
            text = ''.join(lines)
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.log_message("已复制日志内容到剪贴板")
        except Exception as e:
            print(f"复制日志失败: {e}")

    def toggle_log_collapse(self, auto=False):
        """折叠/展开日志内容区（UI-01）；auto 标记来自紧凑布局的自动折叠。"""
        try:
            if getattr(self, '_log_collapsed', False):
                self.log_inner.pack(fill=tk.BOTH, expand=True)
                self.log_toggle_btn.config(text="收起")
                self._log_collapsed = False
                self._log_auto_collapsed = False
            else:
                self.log_inner.pack_forget()
                self.log_toggle_btn.config(text="展开")
                self._log_collapsed = True
                self._log_auto_collapsed = bool(auto)
        except Exception:
            pass

    def _trim_log_widget(self):
        """FR-H01：界面只保留最近 500 行，避免 8 小时运行后 Text 控件无限增长。"""
        try:
            end_line = int(self.log_text.index('end-1c').split('.')[0])
            if end_line > 500:
                self.log_text.delete('1.0', f'{end_line - 500}.0')
        except Exception:
            pass

    # ==================== FR-13 录制与回放 ====================
    def _macro_ui_busy(self):
        """录制倒计时、录制中、回放倒计时或回放线程任一存在即视为占用。"""
        thread = getattr(self, '_macro_play_thread', None)
        return bool(
            self._macro_recording
            or self._macro_record_countdown_active
            or self._macro_playing
            or self._macro_play_countdown_active
            or (thread is not None and thread.is_alive()))

    def _macro_set_status(self, text, kind='muted'):
        try:
            self._macro_status_kind = kind
            colors = {
                'primary': self._color('primary'),
                'success': self._color('success'),
                'warning': self._color('warning'),
                'danger': self._color('danger'),
                'muted': self._color('muted'),
            }
            self.macro_status_var.set(text)
            self.macro_status_label.config(foreground=colors.get(kind, colors['muted']))
        except Exception:
            pass

    def _macro_set_detail(self, text):
        try:
            self.macro_detail_var.set(str(text or ''))
        except Exception:
            pass

    def _macro_set_preview(self, text):
        try:
            self.macro_preview.config(state=tk.NORMAL)
            self.macro_preview.delete('1.0', tk.END)
            if text:
                self.macro_preview.insert('1.0', text)
            self.macro_preview.config(state=tk.DISABLED)
        except Exception:
            pass

    def _macro_control_states(self):
        idle = not (self._macro_ui_busy()
                    or bool(getattr(self, 'is_running', False)))
        recording = bool(getattr(self, '_macro_recording', False))
        record_countdown = bool(getattr(self, '_macro_record_countdown_active', False))
        playing = bool(getattr(self, '_macro_playing', False))
        play_countdown = bool(getattr(self, '_macro_play_countdown_active', False))
        recorder_paused = bool(getattr(self._macro_recorder, 'paused', False))
        player_paused = bool(getattr(self._macro_player, 'paused', False))
        record_pause_text = "继续" if recorder_paused else "暂停"
        record_stop_text = "停止并保存" if recording else "取消倒计时"
        play_pause_text = "继续回放" if player_paused else "暂停回放"
        return {
            'idle': idle,
            'recording': recording,
            'record_stop': recording or record_countdown,
            'record_pause_text': record_pause_text,
            'record_stop_text': record_stop_text,
            'playing': playing,
            'play_stop': playing or play_countdown,
            'play_pause_text': play_pause_text,
            'combo_state': 'readonly' if idle else 'disabled',
            'play_enabled': idle and bool(self._macro_entries),
        }

    @staticmethod
    def _set_macro_button(widget, enabled, text=None):
        state = tk.NORMAL if enabled else tk.DISABLED
        if text is None:
            widget.config(state=state)
        else:
            widget.config(state=state, text=text)

    def _set_macro_lib_children(self, idle):
        lib_row = getattr(self, 'macro_lib_row', None)
        if lib_row is None:
            return
        for child in lib_row.winfo_children():
            if isinstance(child, (ttk.Button, ttk.Entry)):
                child.config(state=tk.NORMAL if idle else tk.DISABLED)

    def _apply_macro_controls(self, states):
        self._set_macro_button(self.macro_record_btn, states['idle'])
        self._set_macro_button(
            self.macro_record_pause_btn, states['recording'],
            states['record_pause_text'])
        self._set_macro_button(
            self.macro_record_stop_btn, states['record_stop'],
            states['record_stop_text'])
        self.macro_combo.config(state=states['combo_state'])
        self._set_macro_button(self.macro_play_btn, states['play_enabled'])
        self._set_macro_button(
            self.macro_play_pause_btn, states['playing'],
            states['play_pause_text'])
        self._set_macro_button(self.macro_play_stop_btn, states['play_stop'])
        for widget in (self.macro_name_entry, self.macro_speed_spin,
                       self.macro_loop_spin):
            self._set_macro_button(widget, states['idle'])
        self._set_macro_lib_children(states['idle'])

    def _macro_update_controls(self):
        """按录制/回放/自动点击状态统一启停按钮，避免入口互相踩踏。"""
        try:
            self._apply_macro_controls(self._macro_control_states())
        except Exception:
            pass

    def _current_macro_entry(self):
        try:
            values = list(self.macro_combo['values'])
            if not values or not self._macro_entries:
                return None
            index = int(self.macro_combo.current())
            if index < 0 or index >= len(self._macro_entries):
                return None
            return self._macro_entries[index]
        except Exception:
            return None

    def _macro_entry_label(self, entry):
        name = entry.get('name') or os.path.basename(entry.get('path', ''))
        return name if entry.get('valid') else name + ' [损坏]'

    def refresh_macro_list(self, select_path=None, quiet=False):
        """重新扫描宏目录；坏文件保留在列表中，便于行内看到错误原因。"""
        try:
            os.makedirs(self.macro_dir, exist_ok=True)
            self._macro_entries = _macro.list_macros(self.macro_dir)
            labels = [self._macro_entry_label(entry) for entry in self._macro_entries]
            self.macro_combo['values'] = labels
            target = select_path or self._macro_last_path
            select_index = -1
            for index, entry in enumerate(self._macro_entries):
                if target and os.path.abspath(entry['path']) == os.path.abspath(target):
                    select_index = index
                    break
            if select_index < 0 and self._macro_entries:
                select_index = 0
            if select_index >= 0:
                self.macro_combo.current(select_index)
                self.on_macro_selected(quiet=quiet)
            else:
                self.macro_combo.set('')
                self._macro_last_macro = None
                self._macro_last_path = ''
                self._macro_set_preview('')
                if not quiet:
                    self._macro_set_status("宏目录中还没有宏文件，先录制一个。", 'muted')
                    self._macro_set_detail(
                        "宏目录：" + self.macro_dir + "；文件可手工编辑后重新回放。")
        except Exception as exc:
            self._macro_set_status("读取宏目录失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))
        if getattr(self, 'macro_recent_var', None) is not None:
            self.macro_recent_var.set(
                _macro.recent_label(self._macro_recent, self.macro_dir))
        self._macro_update_controls()

    def on_macro_selected(self, quiet=False):
        entry = self._current_macro_entry()
        if entry is None:
            return
        self._macro_last_path = entry.get('path', '')
        try:
            data = _macro.load_macro(entry['path'])
            self._macro_last_macro = data
            steps = len(data['steps'])
            duration = _macro.duration_ms(data)
            self._macro_set_preview(_macro.preview_lines(data, limit=5))
            if getattr(self, 'macro_hotkey_var', None) is not None:
                self.macro_hotkey_var.set(self._macro_hotkey_bindings.get(
                    os.path.abspath(entry['path']), ''))
            if not quiet:
                self._macro_set_status("已选择宏：%s" % data['name'], 'primary')
            self._macro_set_detail("共 %d 步 · 预计 %s · %s" % (
                steps, _macro.format_duration(duration), entry['path']))
        except _macro.MacroError as exc:
            self._macro_last_macro = None
            self._macro_set_status("宏文件损坏，无法回放", 'danger')
            self._macro_set_detail(MSG_INLINE_DIAGNOSTIC % exc)
            self._macro_set_preview("")
            if not quiet:
                self.log_message("宏文件损坏：%s（%s）" % (entry['path'], exc))
        except Exception as exc:
            self._macro_last_macro = None
            self._macro_set_status("宏文件读取失败", 'danger')
            self._macro_set_detail(str(exc))
            self._macro_set_preview("")
        self._macro_update_controls()

    def _macro_entry_for_path(self, path):
        try:
            target = os.path.abspath(path)
            for entry in self._macro_entries:
                if os.path.abspath(entry.get('path', '')) == target:
                    return entry
        except Exception:
            pass
        return None

    def _select_macro_path(self, path):
        entry = self._macro_entry_for_path(path)
        if entry is None:
            self.refresh_macro_list(select_path=path, quiet=True)
            entry = self._macro_entry_for_path(path)
        if entry is None:
            return False
        try:
            index = self._macro_entries.index(entry)
            self.macro_combo.current(index)
            self.on_macro_selected(quiet=True)
            return True
        except Exception:
            return False

    def _macro_touch_recent(self, path):
        try:
            self._macro_recent = _macro.push_recent(self._macro_recent, path)
            self.config['macro_recent'] = self._macro_recent
            self.save_config()
            if getattr(self, 'macro_recent_var', None) is not None:
                self.macro_recent_var.set(
                    _macro.recent_label(self._macro_recent, self.macro_dir))
        except Exception as exc:
            self.log_message("记录宏最近使用失败：" + str(exc))

    def _start_macro_by_path(self, path):
        """宏热键入口：选中指定宏后走与按钮相同的 3 秒倒计时与安全校验。"""
        if not self._select_macro_path(path):
            self._macro_set_status("宏热键指向的文件不存在", 'danger')
            self._macro_set_detail(str(path))
            self.log_message("宏热键忽略：文件不存在 %s" % path)
            return
        self.start_macro_playback()

    def rename_macro(self):
        entry = self._current_macro_entry()
        if entry is None:
            return
        try:
            from tkinter import simpledialog
            old_name = entry.get('name') or os.path.splitext(
                os.path.basename(entry.get('path', '')))[0]
            name = simpledialog.askstring(
                "重命名宏", "输入新的宏名称：", initialvalue=old_name, parent=self.root)
            if not name:
                return
            old_path = entry['path']
            new_path, data = _macro.rename_macro(old_path, name, self.macro_dir)
            hotkey = self._macro_hotkey_bindings.pop(
                os.path.abspath(old_path), None)
            if hotkey:
                self._macro_hotkey_bindings[os.path.abspath(new_path)] = hotkey
            self.config['macro_hotkeys'] = self._macro_hotkey_bindings
            self._macro_recent = [
                dict(item, path=new_path)
                if os.path.abspath(item.get('path', '')) == os.path.abspath(old_path)
                else item for item in self._macro_recent]
            self.config['macro_recent'] = self._macro_recent
            self.save_config()
            self.refresh_macro_list(select_path=new_path, quiet=True)
            if hotkey:
                self._register_hotkeys()
            self._macro_set_status("已重命名：%s" % data['name'], 'success')
            self.log_message("宏已重命名：%s → %s" % (old_path, new_path))
        except _macro.MacroError as exc:
            self._macro_set_status("重命名失败：" + str(exc), 'danger')
        except Exception as exc:
            self._macro_set_status("重命名失败：" + str(exc), 'danger')
            self.log_message("重命名宏失败：" + str(exc))

    def delete_macro(self):
        entry = self._current_macro_entry()
        if entry is None:
            return
        try:
            name = entry.get('name') or os.path.basename(entry['path'])
            if not messagebox.askyesno("删除宏", "确认删除“%s”？此操作不可恢复。" % name):
                return
            path = entry['path']
            _macro.delete_macro(path)
            self._macro_hotkey_bindings.pop(os.path.abspath(path), None)
            self.config['macro_hotkeys'] = self._macro_hotkey_bindings
            self._macro_recent = [
                item for item in self._macro_recent
                if os.path.abspath(item.get('path', '')) != os.path.abspath(path)]
            self.config['macro_recent'] = self._macro_recent
            self.save_config()
            self._register_hotkeys()
            self.refresh_macro_list(quiet=True)
            if getattr(self, 'macro_recent_var', None) is not None:
                self.macro_recent_var.set(
                    _macro.recent_label(self._macro_recent, self.macro_dir))
            self._macro_set_status("已删除宏：%s" % name, 'muted')
            self.log_message("宏已删除：%s" % path)
        except Exception as exc:
            self._macro_set_status("删除宏失败：" + str(exc), 'danger')
            self.log_message("删除宏失败：" + str(exc))

    def export_macro(self):
        entry = self._current_macro_entry()
        if entry is None:
            return
        try:
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                title="导出宏", defaultextension=JSON_EXTENSION,
                initialfile=(entry.get('name') or 'macro') + JSON_EXTENSION,
                filetypes=[(MSG_JSON_FILE, JSON_FILE_PATTERN), ("所有文件", "*.*")])
            if not path:
                return
            _macro.export_macro(entry['path'], path)
            self._macro_set_status("已导出宏：%s" % os.path.basename(path), 'success')
            self.log_message("宏已导出：%s" % path)
        except Exception as exc:
            self._macro_set_status("导出宏失败：" + str(exc), 'danger')

    def import_macro(self):
        try:
            from tkinter import filedialog
            path = filedialog.askopenfilename(
                title="导入宏", filetypes=[
                    (MSG_JSON_FILE, JSON_FILE_PATTERN), ("所有文件", "*.*")])
            if not path:
                return
            new_path, data = _macro.import_macro(path, self.macro_dir)
            self.refresh_macro_list(select_path=new_path, quiet=True)
            self._macro_set_status("已导入宏：%s" % data['name'], 'success')
            self.log_message("宏已导入：%s" % new_path)
        except Exception as exc:
            messagebox.showerror("导入宏", "导入失败：" + str(exc))

    def _macro_hotkey_conflict(self, entry, normalized, reserved):
        for bound_path, bound_key in self._macro_hotkey_bindings.items():
            if (str(bound_key).lower() == normalized
                    and os.path.abspath(bound_path) != os.path.abspath(entry['path'])):
                return "热键 %s 已绑定给另一个宏，请先解除" % normalized
        if normalized in reserved:
            return "热键 %s 已被启动/急停占用，不能绑定给宏" % normalized
        return ''

    def _macro_hotkey_registration_error(self, normalized):
        state = getattr(self, '_hotkey_state', {}) or {}
        macro_errors = state.get('macro_errors') or []
        registered = bool(state.get('registered'))
        macro_keys = state.get('macro_keys') or []
        state_error = str(state.get('error') or '').strip()
        # M4：宏错误为空不代表注册成功（keyboard 不可用/启动键失败时可能整批未注册）
        if not (macro_errors or state_error or not registered
                or normalized not in macro_keys):
            return ''
        return '; '.join(macro_errors) or state_error or '热键注册未生效'

    def _rollback_macro_hotkey(self, old):
        self._macro_hotkey_bindings = old
        self.config['macro_hotkeys'] = old
        self.save_config()
        self._register_hotkeys()

    def apply_macro_hotkey(self):
        entry = self._current_macro_entry()
        if entry is None:
            self._macro_set_status("先选择一个宏，再绑定热键", 'danger')
            return
        key = (self.macro_hotkey_var.get() or '').strip().lower()
        _, _, normalized, parse_error = _hotkey_parse(key)
        if parse_error:
            self._macro_set_status("宏热键无效：" + parse_error, 'danger')
            return
        reserved = {
            str(self.config.get('hotkey_start', 'f6')).lower(),
            str(self.config.get('hotkey_emergency', 'f8')).lower(), 'esc',
        }
        conflict = self._macro_hotkey_conflict(entry, normalized, reserved)
        if conflict:
            self._macro_set_status(conflict, 'danger')
            return
        old = dict(self._macro_hotkey_bindings)
        self._macro_hotkey_bindings[os.path.abspath(entry['path'])] = normalized
        self.config['macro_hotkeys'] = self._macro_hotkey_bindings
        self.save_config()
        self._register_hotkeys()
        reason = self._macro_hotkey_registration_error(normalized)
        if reason:
            self._rollback_macro_hotkey(old)
            self._macro_set_status("绑定失败：%s" % reason, 'danger')
            self.log_message("宏热键绑定失败：%s → %s（%s）" % (
                normalized, entry['path'], reason))
            return
        self._macro_set_status("已绑定宏热键：%s = %s" % (
            entry.get('name') or os.path.basename(entry['path']), normalized), 'success')
        self.log_message("宏热键已绑定：%s → %s" % (normalized, entry['path']))

    def clear_macro_hotkey(self):
        entry = self._current_macro_entry()
        if entry is None:
            return
        key = os.path.abspath(entry['path'])
        if key not in self._macro_hotkey_bindings:
            self._macro_set_status("当前宏未绑定热键", 'muted')
            return
        self._macro_hotkey_bindings.pop(key, None)
        self.config['macro_hotkeys'] = self._macro_hotkey_bindings
        self.save_config()
        self._register_hotkeys()
        self.macro_hotkey_var.set('')
        self._macro_set_status("宏热键已解除", 'muted')

    def open_macro_dir(self):
        try:
            os.makedirs(self.macro_dir, exist_ok=True)
            if IS_WINDOWS:
                os.startfile(self.macro_dir)
            elif IS_LINUX:
                import subprocess
                subprocess.Popen(['xdg-open', self.macro_dir])
            else:
                messagebox.showinfo("宏目录", self.macro_dir)
        except Exception as exc:
            self._macro_set_status("打开宏目录失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))

    def _macro_read_speed(self):
        try:
            value = float(self.macro_speed_var.get())
            if value < _macro.MIN_SPEED or value > _macro.MAX_SPEED:
                raise ValueError
            return value
        except (TypeError, ValueError):
            self._macro_set_status(
                "速度必须在 0.5–2.0 之间（每档 0.5x）。", 'danger')
            self._macro_set_detail("修改“速度”后再点回放；不会启动任何输入。")
            return None

    def _macro_read_loop(self):
        try:
            value = int(self.macro_loop_var.get())
            if value < 1 or value > _macro.MAX_LOOP_COUNT:
                raise ValueError
            return value
        except (TypeError, ValueError):
            self._macro_set_status(
                "循环次数必须在 1–99 之间。", 'danger')
            self._macro_set_detail("修改“循环”后再点回放；不会启动任何输入。")
            return None

    def _macro_screen_bounds(self):
        """当前虚拟屏范围；Windows 多显示器用 SM_*VIRTUALSCREEN，其他平台退回 Tk。"""
        try:
            if IS_WINDOWS and HAS_WIN32API:
                return {
                    'left': int(win32api.GetSystemMetrics(76)),
                    'top': int(win32api.GetSystemMetrics(77)),
                    'width': int(win32api.GetSystemMetrics(78)),
                    'height': int(win32api.GetSystemMetrics(79)),
                }
        except Exception:
            pass
        try:
            return {
                'left': int(self.root.winfo_vrootx()),
                'top': int(self.root.winfo_vrooty()),
                'width': max(1, int(self.root.winfo_vrootwidth())),
                'height': max(1, int(self.root.winfo_vrootheight())),
            }
        except Exception:
            return {'left': 0, 'top': 0, 'width': 1280, 'height': 720}

    def _macro_ignore_hwnd(self):
        """录制时忽略 AutoClicker 自身窗口上的点击，避免把操作界面录进去。"""
        if not (IS_WINDOWS and HAS_WIN32GUI):
            return None
        try:
            hwnd = int(self.root.winfo_id())
            return int(win32gui.GetAncestor(hwnd, 2)) or hwnd
        except Exception:
            try:
                return int(self.root.winfo_id())
            except Exception:
                return None

    def start_macro_recording(self):
        if self._macro_ui_busy():
            self._macro_set_status("已有录制或回放正在进行。", 'danger')
            self._macro_set_detail("先停止当前录制/回放，再开始新的录制。")
            return
        if getattr(self, 'is_running', False):
            self._macro_set_status("自动点击运行中，不能开始录制。", 'danger')
            self._macro_set_detail("请先按 F6 或“停止”结束自动点击，再录制宏。")
            return
        name = self.macro_name_var.get().strip()
        if not name:
            name = 'macro-' + datetime.now().strftime('%Y%m%d-%H%M%S')
            self.macro_name_var.set(name)
        self._macro_record_name = _macro.sanitize_macro_name(name)
        self._macro_record_countdown_active = True
        self._macro_record_countdown_left = 3
        self._macro_set_status("3 秒后开始录制，请切换到目标窗口…", 'warning')
        self._macro_set_detail("只记录点击/按键/延时，不记录鼠标轨迹；Esc/F8 停止并保存。")
        self._macro_set_preview("")
        self._do_set_status("录制倒计时", self._color('danger'))
        self.log_message("宏录制：3 秒倒计时开始（只记录离散动作）")
        self._macro_update_controls()
        self._macro_record_countdown_tick()

    def _macro_record_countdown_tick(self):
        if not self._macro_record_countdown_active:
            return
        try:
            if self._macro_record_countdown_left > 0:
                self._macro_set_status(
                    "录制倒计时 %d 秒…" % self._macro_record_countdown_left, 'warning')
                self._do_set_status(
                    "录制倒计时 %d" % self._macro_record_countdown_left,
                    self._color('danger'))
                self._macro_record_countdown_left -= 1
                self._macro_record_after_id = self.root.after(
                    1000, self._macro_record_countdown_tick)
                return
            self._macro_record_after_id = None
            self._macro_record_countdown_active = False
            self._begin_macro_recording()
        except Exception as exc:
            self._macro_record_countdown_active = False
            self._macro_set_status("开始录制失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))
            self._do_set_status("已停止", self._color('muted'))
            self._macro_update_controls()

    def _begin_macro_recording(self):
        try:
            from auto_clicker_layers.input_capture import InputCapture
            screen = self._macro_screen_bounds()
            self._macro_recorder = _macro.MacroRecorder(
                self._macro_record_name, screen=screen)
            self._macro_recorder.start()
            self._macro_recording = True
            self._macro_record_started_at = time.monotonic()
            self._macro_capture = InputCapture(
                self._on_macro_input_event,
                excluded_keys=[
                    self.config.get('hotkey_start', 'f6'),
                    self.config.get('hotkey_emergency', 'f8'),
                ],
                ignore_hwnd=self._macro_ignore_hwnd(),
            )
            capture_ok = self._macro_capture.start()
            self._macro_set_status("录制中：0 步", 'danger')
            detail = "只记录点击/按键/延时；Esc/F8 停止并保存。"
            if not capture_ok and self._macro_capture.error:
                detail += " 键盘监听不可用：" + self._macro_capture.error
                self.log_message("宏录制：键盘监听不可用，鼠标动作仍会记录（%s）" % (
                    self._macro_capture.error))
            self._macro_set_detail(detail)
            self._do_set_status("录制中", self._color('danger'))
            self._set_tray_recording(True)
            self._macro_update_controls()
            self._macro_record_tick()
            self.log_message("宏录制已开始：%s（鼠标 20ms 轮询 + 键盘 hook）" % (
                self._macro_recorder.name))
        except Exception as exc:
            self._macro_recording = False
            self._macro_recorder = None
            self._macro_capture = None
            self._macro_set_status("开始录制失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))
            self._do_set_status("已停止", self._color('muted'))
            self.log_message("宏录制启动失败：" + str(exc))
            self._macro_update_controls()

    def _macro_record_tick(self):
        recorder = self._macro_recorder
        if not self._macro_recording or recorder is None:
            return
        try:
            if recorder.should_stop:
                self.stop_macro_recording(
                    save=True, reason='达到最大步数 %d' % _macro.MAX_STEPS)
                return
            elapsed = time.monotonic() - self._macro_record_started_at
            if recorder.paused:
                self._macro_set_status(
                    "录制已暂停：%d 步" % recorder.step_count, 'warning')
            else:
                self._macro_set_status(
                    "录制中：%d 步" % recorder.step_count, 'danger')
            detail = "已录 %s；只记录点击/按键/延时；Esc/F8 停止并保存。" % (
                _macro.format_duration(int(elapsed * 1000)))
            if getattr(self._macro_capture, 'error', ''):
                detail += " 键盘监听不可用。"
            if getattr(self._macro_capture, 'mouse_error', ''):
                detail += " " + self._macro_capture.mouse_error + "。"
            truncated_gap = getattr(recorder, 'truncated_gap_ms', 0)
            if truncated_gap:
                detail += " 最长空闲 %s 已按 60 秒上限记录。" % (
                    _macro.format_duration(int(truncated_gap)))
            self._macro_set_detail(detail)
            self._macro_record_tick_id = self.root.after(500, self._macro_record_tick)
        except Exception as exc:
            try:
                self.log_message("宏录制状态刷新失败: %s: %s" % (type(exc).__name__, exc))
            except Exception:
                pass
            # 继续排下一拍，避免一次 UI 异常导致录制状态永久停更
            self._macro_record_tick_id = self.root.after(500, self._macro_record_tick)

    def toggle_macro_recording_pause(self):
        recorder = self._macro_recorder
        if not self._macro_recording or recorder is None:
            return
        try:
            if recorder.paused:
                recorder.resume()
                self._macro_set_status("录制中：%d 步" % recorder.step_count, 'danger')
                self.log_message("宏录制已继续")
            else:
                recorder.pause()
                self._macro_set_status(
                    "录制已暂停：%d 步" % recorder.step_count, 'warning')
                self.log_message("宏录制已暂停")
            self._macro_update_controls()
        except Exception as exc:
            self._macro_set_status("暂停/继续失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))

    def _cancel_macro_record_countdown(self):
        if not self._macro_record_countdown_active:
            return False
        self._macro_record_countdown_active = False
        if self._macro_record_after_id is not None:
            try:
                self.root.after_cancel(self._macro_record_after_id)
            except Exception:
                pass
            self._macro_record_after_id = None
        self._macro_set_status("录制已取消（尚未开始）", 'muted')
        self._macro_set_detail("没有创建宏文件；可重新点“开始录制”。")
        self._do_set_status("已停止", self._color('muted'))
        self._macro_update_controls()
        return True

    def _cleanup_macro_recording(self):
        recorder = self._macro_recorder
        self._macro_recording = False
        if self._macro_record_tick_id is not None:
            try:
                self.root.after_cancel(self._macro_record_tick_id)
            except Exception:
                pass
            self._macro_record_tick_id = None
        if self._macro_capture is not None:
            try:
                self._macro_capture.stop()
            except Exception:
                pass
            self._macro_capture = None
        self._macro_recorder = None
        return recorder

    def _save_macro_recording(self, recorder, save):
        if recorder is None or recorder.step_count <= 0:
            self._macro_set_status("没有录到动作，未保存", 'warning')
            self._macro_set_detail("只记录点击/按键/延时；请确认没有点在 AutoClicker 自身窗口上。")
            return
        if not save:
            self._macro_set_status("录制已丢弃（未保存）", 'muted')
            self._macro_set_detail("如需保留，请重新录制并点“停止并保存”。")
            return
        try:
            data = recorder.snapshot()
            path = _macro.unique_macro_path(self.macro_dir, data['name'])
            saved = _macro.save_macro(path, data)
            self._macro_last_macro = saved
            self._macro_last_path = path
            self.macro_name_var.set(saved['name'])
            filename = os.path.basename(path)
            self.refresh_macro_list(select_path=path, quiet=True)
            self._macro_set_status("已保存：%s" % filename, 'success')
            self._macro_set_detail("共 %d 步 · 预计 %s · %s" % (
                len(saved['steps']), _macro.format_duration(_macro.duration_ms(saved)), path))
            self._macro_set_preview(_macro.preview_lines(saved, limit=5))
            self.log_message("宏已保存：%s（%d 步）" % (path, len(saved['steps'])))
        except _macro.MacroError as exc:
            self._macro_set_status("保存宏失败：" + str(exc), 'danger')
            self._macro_set_detail(MSG_INLINE_DIAGNOSTIC % exc)
            self.log_message("宏保存失败：" + str(exc))
        except Exception as exc:
            self._macro_set_status("保存宏失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))
            self.log_message("宏保存失败：" + str(exc))

    def stop_macro_recording(self, save=True, reason=''):
        """结束录制；save=True 且已有动作时保存为 JSON。"""
        if self._cancel_macro_record_countdown():
            return
        if not self._macro_recording:
            return
        recorder = self._cleanup_macro_recording()
        self._set_tray_recording(False)
        self._do_set_status("已停止", self._color('muted'))
        if reason:
            self.log_message("宏录制结束（原因：%s）" % reason)
        self._save_macro_recording(recorder, save)
        self._macro_update_controls()

    def _on_macro_input_event(self, event):
        """采集线程回调：只碰线程安全缓冲，不直接访问 Tk。"""
        if not self._macro_recording or self._macro_recorder is None:
            return
        try:
            recorder = self._macro_recorder
            if event.get('type') == 'click':
                ok = recorder.add_click(
                    event.get('x', 0), event.get('y', 0),
                    event.get('button', 'left'), event.get('hold_ms', 0))
            elif event.get('type') == 'click_hold':
                ok = recorder.update_last_click_hold(
                    event.get('x', 0), event.get('y', 0),
                    event.get('button', 'left'), event.get('hold_ms', 0))
            elif event.get('type') == 'key':
                ok = recorder.add_key(
                    event.get('key', ''), event.get('action', 'press'))
            else:
                return
            if not ok and recorder.should_stop:
                self._ui(self.stop_macro_recording, True,
                         '达到最大步数 %d' % _macro.MAX_STEPS)
        except Exception:
            pass

    def _record_tray_icon_path(self):
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            path = os.path.join(self.log_dir, 'tray_record.ico')
            if os.path.exists(path):
                return path
            from PIL import Image, ImageDraw
            img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.ellipse((4, 4, 60, 60), fill='#d92b2b', outline='#8f1111', width=3)
            draw.rectangle((22, 22, 42, 42), fill='#ffffff')
            img.save(path, format='ICO', sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
            return path
        except Exception:
            return None

    def _set_tray_recording_windows(self, recording):
        if not recording:
            self._refresh_tray_icon()
            self._update_tray_status(bool(getattr(self, 'is_running', False)))
            return
        path = self._record_tray_icon_path()
        if not path:
            return
        hicon = win32gui.LoadImage(
            None, path, win32con.IMAGE_ICON, 32, 32,
            win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE)
        if not hicon:
            return
        new_nid = self.tray_nid[:4] + (hicon, "AutoClicker - 录制中")
        win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, new_nid)
        self.tray_nid = new_nid
        self._swap_tray_hicon(hicon)

    def _set_tray_recording_linux(self, recording):
        if not recording:
            self.tray_icon.title = "AutoClicker - 已停止"
            return
        path = self._record_tray_icon_path()
        if path:
            from PIL import Image
            self.tray_icon.icon = Image.open(path)
        self.tray_icon.title = "AutoClicker - 录制中"

    def _set_tray_recording(self, recording):
        """录制期间把托盘图标换成红色圆点；失败不影响录制本身。"""
        self._macro_record_tray_active = bool(recording)
        try:
            if IS_WINDOWS and HAS_WIN32GUI and getattr(self, 'tray_icon_created', False):
                self._set_tray_recording_windows(recording)
            elif IS_LINUX and getattr(self, 'tray_icon', None) is not None:
                self._set_tray_recording_linux(recording)
        except Exception as exc:
            try:
                self.log_message("切换托盘录制图标失败: %s: %s" % (
                    type(exc).__name__, exc))
            except Exception:
                pass

    def start_macro_playback(self):
        if self._macro_ui_busy():
            self._macro_set_status("已有录制或回放正在进行。", 'danger')
            self._macro_set_detail("先停止当前录制/回放，再开始回放。")
            return
        if getattr(self, 'is_running', False):
            self._macro_set_status("自动点击运行中，不能回放宏。", 'danger')
            self._macro_set_detail("请先按 F6 或“停止”结束自动点击，再回放宏。")
            return
        entry = self._current_macro_entry()
        if entry is None:
            self.refresh_macro_list()
            self._macro_set_status("没有可回放的宏文件。", 'danger')
            self._macro_set_detail("先录制并保存一个宏，或点“刷新”重新扫描宏目录。")
            return
        try:
            data = _macro.load_macro(entry['path'])
        except _macro.MacroError as exc:
            self._macro_set_status("宏文件损坏，无法回放", 'danger')
            self._macro_set_detail(MSG_INLINE_DIAGNOSTIC % exc)
            self.log_message("宏回放拒绝：文件损坏 %s" % exc)
            return
        speed = self._macro_read_speed()
        if speed is None:
            return
        loop = self._macro_read_loop()
        if loop is None:
            return
        self._macro_last_macro = data
        self._macro_last_path = entry['path']
        self._macro_touch_recent(entry['path'])
        self._macro_pending_play = (data, entry['path'], speed, loop)
        self._macro_play_bounds = data.get('screen') or self._macro_screen_bounds()
        self._macro_play_countdown_active = True
        self._macro_play_countdown_left = 3
        self._macro_set_status("3 秒后开始回放，请切换到目标窗口…", 'warning')
        self._macro_set_detail("共 %d 步 · 速度 %.1fx · 循环 %d 次；Esc/F8 随时停止。" % (
            len(data['steps']), speed, loop))
        self._do_set_status("回放倒计时", self._color('warning'))
        self.log_message("宏回放：3 秒倒计时（%s，%.1fx，%d 循环）" % (
            entry['path'], speed, loop))
        self._macro_update_controls()
        self._macro_play_countdown_tick()

    def _macro_play_countdown_tick(self):
        if not self._macro_play_countdown_active:
            return
        try:
            if self._macro_play_countdown_left > 0:
                self._macro_set_status(
                    "回放倒计时 %d 秒…" % self._macro_play_countdown_left, 'warning')
                self._do_set_status(
                    "回放倒计时 %d" % self._macro_play_countdown_left,
                    self._color('warning'))
                self._macro_play_countdown_left -= 1
                self._macro_play_after_id = self.root.after(
                    1000, self._macro_play_countdown_tick)
                return
            self._macro_play_after_id = None
            self._macro_play_countdown_active = False
            self._begin_macro_playback()
        except Exception as exc:
            self._macro_play_countdown_active = False
            self._macro_playing = False
            self._macro_player = None
            self._macro_set_status("开始回放失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))
            self._do_set_status("已停止", self._color('muted'))
            self._macro_update_controls()

    def _begin_macro_playback(self):
        pending = self._macro_pending_play
        self._macro_pending_play = None
        if pending is None:
            self._macro_set_status("回放计划已取消。", 'muted')
            self._macro_update_controls()
            return
        data, path, speed, loop = pending
        try:
            self._macro_play_token += 1
            token = self._macro_play_token
            self._macro_play_started_at = time.monotonic()
            self._macro_play_total_steps = len(data['steps'])
            self._macro_play_loop = loop
            self._macro_playing = True
            self._macro_player = _macro.MacroPlayer(
                data, self._macro_execute_step, speed=speed, loop_count=loop,
                on_progress=lambda loop_index, step_index, total:
                    self._macro_playback_on_progress(
                        token, loop_index, step_index, total))
            self._macro_play_thread = threading.Thread(
                target=self._macro_playback_worker,
                args=(self._macro_player, token),
                name='macro-player', daemon=True)
            self._macro_set_status("回放中…", 'primary')
            self._macro_set_detail("0/%d 步 · 循环 1/%d；Esc/F8 随时停止。" % (
                self._macro_play_total_steps, loop))
            self._do_set_status("回放中", self._color('primary'))
            self._macro_update_controls()
            self._macro_play_thread.start()
            self.log_message("宏回放开始：%s" % path)
        except Exception as exc:
            self._macro_playing = False
            self._macro_player = None
            self._macro_play_thread = None
            self._macro_set_status("开始回放失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))
            self._do_set_status("已停止", self._color('muted'))
            self.log_message("宏回放启动失败：" + str(exc))
            self._macro_update_controls()

    def _macro_playback_on_progress(self, token, loop_index, step_index, total):
        """播放线程回调：按比例降频投递 UI，避免长宏塞满主线程队列。"""
        if step_index % 5 == 0 or step_index + 1 >= total:
            self._ui(self._macro_playback_progress, token, loop_index, step_index, total)

    def _macro_playback_progress(self, token, loop_index, step_index, total):
        if token != self._macro_play_token or not self._macro_playing:
            return
        try:
            self._macro_set_status(
                "回放中：%d/%d 步 · 循环 %d/%d" % (
                    step_index + 1, total, loop_index + 1, self._macro_play_loop),
                'primary')
            self._macro_set_detail(
                "Esc/F8 可随时停止；停止后会自动释放按下的按键。")
        except Exception:
            pass

    def _macro_validate_point(self, x, y):
        bounds = self._macro_play_bounds or self._macro_screen_bounds()
        for label, rect in (('录制屏幕', bounds), ('当前屏幕', self._macro_screen_bounds())):
            if not self._macro_point_in_bounds(x, y, rect):
                raise _macro.MacroError(
                    "坐标越界：(%d, %d) 超出%s %dx%d" % (
                        x, y, label, rect['width'], rect['height']))

    def _macro_execute_pointer_step(self, step, step_type):
        x = int(step.get('x', 0))
        y = int(step.get('y', 0))
        self._macro_validate_point(x, y)
        if step_type == 'move':
            if not move_mouse(x, y):
                raise _macro.MacroError("移动鼠标失败：(%d, %d)" % (x, y))
            return
        if not click_mouse(x, y, step.get('button', 'left'), step.get('hold_ms', 0)):
            raise _macro.MacroError("点击失败：(%d, %d)" % (x, y))

    def _macro_execute_key_step(self, step):
        kb = _get_keyboard()
        if kb is None:
            raise _macro.MacroError("键盘模块不可用，无法回放按键")
        token = getattr(
            getattr(self, '_macro_play_local', None), 'token',
            self._macro_play_token)
        key = str(step.get('key', ''))
        action = step.get('action', 'press')
        try:
            if action == 'down':
                kb.press(key)
                with self._macro_key_lock:
                    self._macro_pressed_keys.setdefault(token, set()).add(key)
            elif action == 'up':
                kb.release(key)
                with self._macro_key_lock:
                    self._macro_pressed_keys.get(token, set()).discard(key)
            else:
                kb.press_and_release(key)
        except Exception as exc:
            raise _macro.MacroError("按键回放失败（%s %s）：%s" % (key, action, exc))

    def _macro_execute_step(self, step):
        """回放线程执行单步；失败抛 MacroError，由工人线程转成行内错误。"""
        if not self._macro_playing:
            raise _macro.MacroError(MSG_PLAYBACK_STOPPED)
        step_type = step.get('type')
        if step_type in ('move', 'click'):
            self._macro_execute_pointer_step(step, step_type)
        elif step_type == 'key':
            self._macro_execute_key_step(step)

    @staticmethod
    def _macro_point_in_bounds(x, y, rect):
        try:
            return (rect['left'] <= x < rect['left'] + rect['width']
                    and rect['top'] <= y < rect['top'] + rect['height'])
        except Exception:
            return True

    def _release_macro_keys(self, token=None):
        """M7：token 指定时只释放该次回放的键；token=None 释放全部（退出兜底）。"""
        with self._macro_key_lock:
            if token is None:
                keys = []
                for owned in self._macro_pressed_keys.values():
                    keys.extend(owned)
                self._macro_pressed_keys.clear()
            else:
                keys = list(self._macro_pressed_keys.pop(token, set()))
        if not keys:
            return
        kb = _get_keyboard()
        if kb is None:
            return
        for key in keys:
            try:
                kb.release(key)
            except Exception:
                pass

    def _macro_playback_worker(self, player, token):
        self._macro_play_local.token = token
        status = 'stopped'
        error = ''
        try:
            status = player.run()
        except _macro.MacroError as exc:
            error = str(exc)
        except Exception as exc:
            error = "回放异常：%s" % exc
        finally:
            self._release_macro_keys(token)
        self._ui(self._macro_playback_done, token, status, error)

    def _macro_playback_done(self, token, status, error):
        if token != self._macro_play_token:
            # 旧 worker 已退出，清掉可能残留的线程引用，供下一次回放使用。
            thread = getattr(self, '_macro_play_thread', None)
            if thread is not None and not thread.is_alive():
                self._macro_play_thread = None
            return
        self._macro_playing = False
        self._macro_player = None
        self._macro_play_thread = None
        self._macro_pending_play = None
        self._do_set_status("已停止", self._color('muted'))
        if error:
            self._macro_set_status("回放失败：" + error, 'danger')
            self._macro_set_detail(MSG_INLINE_DIAGNOSTIC % error)
            self.log_message("宏回放失败：" + error)
            try:
                self.show_operation_message(
                    "宏回放失败：" + error + "；已停止并释放按键。", level='operation')
            except Exception:
                pass
        elif status == 'finished':
            elapsed = time.monotonic() - self._macro_play_started_at
            self._macro_set_status(
                "回放完成：%d 步 × %d 循环" % (
                    self._macro_play_total_steps, self._macro_play_loop), 'success')
            self._macro_set_detail("用时 %s；可按原顺序重复回放，或修改 JSON 后刷新。" % (
                _macro.format_duration(int(elapsed * 1000))))
            self.log_message("宏回放完成：%d 步 × %d 循环，用时 %.2fs" % (
                self._macro_play_total_steps, self._macro_play_loop, elapsed))
        else:
            self._macro_set_status(MSG_PLAYBACK_STOPPED, 'warning')
            self._macro_set_detail("已停止并释放按下的按键；可重新选择宏回放。")
        self._macro_update_controls()

    def _cancel_macro_playback_timer(self):
        if self._macro_play_after_id is not None:
            try:
                self.root.after_cancel(self._macro_play_after_id)
            except Exception:
                pass
            self._macro_play_after_id = None
        self._macro_pending_play = None

    def _stop_macro_player_thread(self, player, thread):
        if player is not None:
            try:
                player.stop()
            except Exception:
                pass
        if (thread is not None and thread.is_alive()
                and threading.current_thread() is not thread):
            try:
                thread.join(timeout=1.5)
            except Exception:
                pass
        if thread is None or not thread.is_alive():
            self._macro_play_thread = None

    def _macro_playback_stop_message(self, countdown, playing, reason):
        if countdown:
            self._macro_set_status("回放倒计时已取消", 'muted')
            self._macro_set_detail("没有执行任何输入；可重新点“回放”。")
            return
        if not playing:
            return
        self._macro_set_status(MSG_PLAYBACK_STOPPED, 'warning')
        self._macro_set_detail(
            "已停止并释放按下的按键%s。" % (
                "（原因：" + reason + "）" if reason else ""))
        if reason:
            self.log_message("宏回放停止（原因：%s）" % reason)

    def stop_macro_playback(self, reason=''):
        countdown = self._macro_play_countdown_active
        playing = self._macro_playing
        old_token = self._macro_play_token
        self._macro_play_countdown_active = False
        self._macro_play_token += 1
        self._cancel_macro_playback_timer()
        player = self._macro_player
        thread = self._macro_play_thread
        self._macro_playing = False
        self._macro_player = None
        self._stop_macro_player_thread(player, thread)
        # 只释放本次回放拥有的键，旧 worker 收尾时再用自己的 token 兜底。
        self._release_macro_keys(old_token)
        self._do_set_status("已停止", self._color('muted'))
        self._macro_playback_stop_message(countdown, playing, reason)
        self._macro_update_controls()

    def toggle_macro_playback_pause(self):
        player = self._macro_player
        if not self._macro_playing or player is None:
            return
        try:
            player.toggle_pause()
            if player.paused:
                self._macro_set_status("回放已暂停", 'warning')
                self._macro_set_detail("暂停在当前步；点“继续回放”恢复。")
                self.log_message("宏回放已暂停")
            else:
                self._macro_set_status("回放中…", 'primary')
                self._macro_set_detail("已恢复；Esc/F8 随时停止。")
                self.log_message("宏回放已继续")
            self._macro_update_controls()
        except Exception as exc:
            self._macro_set_status("回放暂停/继续失败：" + str(exc), 'danger')
            self._macro_set_detail(str(exc))

    def _append_log_ui(self, log_entry, level):
        """主线程写入日志控件；后台线程统一通过 _ui() 投递到主线程。"""
        try:
            if self._log_filter:
                self._render_log()
            else:
                self.log_text.config(state=tk.NORMAL)
                tag = self._log_tag(level)
                self.log_text.insert(tk.END, log_entry, tag)
                self._trim_log_widget()
                self.log_text.see(tk.END)
                self.log_text.config(state=tk.DISABLED)
        except Exception:
            pass

    def log_message(self, message):
        try:
            timestamp = datetime.now().strftime("%H:%M:%S")
            log_entry = f"[{timestamp}] {message}\n"
            # 输出到控制台
            print(log_entry)
            # CX-10：同时写入磁盘日志
            if getattr(self, '_file_logger', None) is not None:
                try:
                    self._file_logger.info(message)
                except Exception:
                    pass
            else:
                pending = getattr(self, '_pending_logs', None)
                if pending is not None:
                    pending.append(message)
            # UI-04：写入缓冲区并按过滤条件渲染
            level = self._log_level(message)
            self._log_buffer.append((log_entry, level))
            if len(self._log_buffer) > 2000:
                self._log_buffer = self._log_buffer[-2000:]
            if threading.current_thread() is threading.main_thread():
                self._append_log_ui(log_entry, level)
            else:
                self._ui(self._append_log_ui, log_entry, level)
        except Exception as e:
            print(f"日志写入失败: {e}")
    
    def setup_tray_icon(self):
        """设置系统托盘图标和菜单（跨平台）"""
        try:
            # 创建原生托盘菜单（使用tkinter Menu）
            self._tray_dynamic_count = 0
            self.tray_menu = tk.Menu(
                self.root, tearoff=0,
                bg=self._color('surface'), fg=self._color('fg'),
                activebackground=self._color('primary'),
                activeforeground=self._color('on_primary'),
                selectcolor=self._color('surface_alt'), borderwidth=0)
            self.tray_menu.add_command(label="显示窗口", command=self.show_from_tray)
            self.tray_menu.add_separator()
            self.tray_menu.add_command(label="退出程序", command=self.exit_from_tray)
            
            self.tray_enabled = True
            self.tray_icon = None
            self.tray_icon_created = False
            
            # Windows 系统托盘
            if IS_WINDOWS and HAS_WIN32GUI:
                self._create_windows_tray_icon()
                if getattr(self, 'tray_icon_created', False):
                    self._update_tray_status(False)
                    # 托盘晚于录制初始化时补上红色图标
                    if self._macro_recording:
                        self._set_tray_recording(True)
            # Linux 系统托盘
            elif IS_LINUX and HAS_PYSTRAY and HAS_PIL:
                self._create_linux_tray_icon()
            
        except Exception as e:
            print(f"设置托盘菜单失败: {e}")
            self.tray_enabled = False
    
    def _create_linux_tray_icon(self):
        """创建 Linux 系统托盘图标（使用 pystray）"""
        try:
            from pystray import Menu, MenuItem
            
            def on_show(icon, item):
                self.show_window()
            
            def on_exit(icon, item):
                icon.stop()
                self.exit_application()
            
            menu = Menu(
                MenuItem("显示窗口", on_show, default=True),
                Menu.SEPARATOR,
                MenuItem("退出程序", on_exit)
            )
            
            icon_path = self._get_icon_path()
            if icon_path and os.path.exists(icon_path):
                try:
                    image = Image.open(icon_path)
                except Exception:
                    image = self._create_default_icon()
            else:
                image = self._create_default_icon()
            
            self.tray_icon = pystray.Icon(
                "AutoClicker",
                image,
                "自动点击工具",
                menu
            )
            
            def run_tray():
                self.tray_icon.run()
            
            tray_thread = threading.Thread(target=run_tray, daemon=True)
            tray_thread.start()
            print("Linux系统托盘图标创建成功")
            
        except Exception as e:
            print(f"创建Linux托盘图标失败: {e}")
    
    def _create_default_icon(self):
        """创建默认托盘图标"""
        try:
            from PIL import Image, ImageDraw
            img = Image.new('RGB', (64, 64), color='#28a745')
            draw = ImageDraw.Draw(img)
            draw.rectangle([10, 10, 54, 54], fill='#ffffff', outline='#28a745', width=3)
            draw.ellipse([20, 20, 44, 44], fill='#28a745')
            return img
        except Exception:
            return None
    
    def _create_windows_tray_icon(self):
        """创建Windows系统托盘图标"""
        try:
            # 创建一个隐藏的消息窗口来接收托盘消息
            # 类名带进程号：多个 AutoClicker 实例并存时，固定类名会触发
            # RegisterClass「类已存在」，导致后启动的实例没有托盘图标（T05257）。
            wc = win32gui.WNDCLASS()
            wc.lpfnWndProc = self._tray_window_proc
            wc.lpszClassName = "AutoClickerTrayMessageWindow_%d" % os.getpid()
            wc.hInstance = win32api.GetModuleHandle(None)
            
            class_atom = win32gui.RegisterClass(wc)
            
            # 创建隐藏的消息窗口
            self.tray_hwnd = win32gui.CreateWindow(
                class_atom,
                "AutoClickerTray",
                0, 0, 0, 0, 0,
                0, 0, wc.hInstance, None
            )
            
            # 加载自定义图标（浅/深两套 16/32px，由 _get_icon_path 按主题选择）
            hicon = None
            icon_path = self._get_icon_path()
            if icon_path and os.path.exists(icon_path):
                try:
                    hicon = win32gui.LoadImage(
                        None,
                        icon_path,
                        win32con.IMAGE_ICON,
                        32, 32,
                        win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE
                    )
                except Exception as e:
                    print(f"加载自定义图标失败: {e}")
            
            # 如果自定义图标加载失败，使用系统默认图标
            if not hicon:
                hicon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
            
            # 创建托盘图标数据结构
            flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
            
            # 创建托盘图标
            nid = (self.tray_hwnd,  # hWnd
                   0,               # uID
                   flags,           # uFlags
                   win32con.WM_USER + 20,  # uCallbackMessage
                   hicon,           # hIcon
                   "自动点击工具")  # szTip
            
            # 添加托盘图标（pywin32 的 Shell_NotifyIcon 成功时返回 None，
            # 不能按布尔值判断，否则每次都会误报「创建失败」并跳过后续状态同步）
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)
                self.tray_nid = nid
                self.tray_icon_created = True
                self._tray_hicon = hicon
                print("系统托盘图标创建成功")
            except Exception as e:
                print(f"系统托盘图标创建失败: {e}")
                self.tray_icon_created = False
                try:
                    win32gui.DestroyIcon(hicon)
                except Exception:
                    pass
                
        except Exception as e:
            print(f"创建Windows托盘图标失败: {e}")
            self.tray_icon_created = False
    
    def _get_icon_path(self):
        """获取图标文件路径：按当前主题选浅色/深色托盘图标。"""
        try:
            # 获取程序所在目录
            if getattr(sys, 'frozen', False):
                # 打包后的exe
                base_path = sys._MEIPASS if hasattr(sys, '_MEIPASS') else os.path.dirname(sys.executable)
            else:
                # 开发环境
                base_path = os.path.dirname(__file__)
            
            # 查找当前主题对应的双套图标（16/32px 已打包进 ICO）
            dark = bool(getattr(self, '_current_palette', {}).get('is_dark', False))
            preferred = 'tray_dark.ico' if dark else 'tray_light.ico'
            for name in (preferred, 'tray.ico', 'autoclicker.ico'):
                icon_path = os.path.join(base_path, 'icons', name)
                if os.path.exists(icon_path):
                    return icon_path
                
        except Exception:
            pass
        return None

    def _restyle_tray_menu(self):
        """L9：主题切换后同步托盘菜单前景/选中色。"""
        menu = getattr(self, 'tray_menu', None)
        if menu is None:
            return
        try:
            menu.configure(
                bg=self._color('surface'), fg=self._color('fg'),
                activebackground=self._color('primary'),
                activeforeground=self._color('on_primary'),
                selectcolor=self._color('surface_alt'))
        except Exception:
            pass

    def _swap_tray_hicon(self, hicon):
        """L9：托盘图标替换成功后销毁旧 HICON，避免主题切换反复泄漏 GDI 句柄。"""
        old = getattr(self, '_tray_hicon', None)
        self._tray_hicon = hicon
        if old and old != hicon:
            try:
                win32gui.DestroyIcon(old)
            except Exception:
                pass

    def _refresh_tray_icon(self):
        """主题切换后刷新托盘图标，避免深色任务栏仍显示浅色图标（T05257）。"""
        if not (IS_WINDOWS and HAS_WIN32GUI and getattr(self, 'tray_icon_created', False)):
            return
        try:
            icon_path = self._get_icon_path()
            if not icon_path or not os.path.exists(icon_path):
                return
            hicon = win32gui.LoadImage(
                None, icon_path, win32con.IMAGE_ICON, 32, 32,
                win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE)
            if not hicon:
                return
            new_nid = self.tray_nid[:4] + (hicon, self.tray_nid[5])
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, new_nid)
            self.tray_nid = new_nid
            self._swap_tray_hicon(hicon)
        except Exception as e:
            try:
                self.log_message("刷新托盘图标失败: %s: %s" % (type(e).__name__, e))
            except Exception:
                pass
    
    def _tray_window_proc(self, hwnd, msg, wparam, lparam):
        """托盘消息窗口处理函数"""
        if msg == win32con.WM_USER + 20:
            if lparam == win32con.WM_LBUTTONDBLCLK:
                # 双击左键 - 显示窗口
                self.show_from_tray()
            elif lparam == win32con.WM_RBUTTONUP:
                # 右键单击 - 显示托盘菜单
                self.show_tray_menu()
        elif msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
    
    def _remove_tray_icon(self):
        """移除系统托盘图标"""
        try:
            # 移除Windows托盘图标
            if HAS_WIN32GUI and hasattr(self, 'tray_icon_created') and self.tray_icon_created:
                if hasattr(self, 'tray_nid'):
                    win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, self.tray_nid)
                    self.tray_icon_created = False
            old_hicon = getattr(self, '_tray_hicon', None)
            self._tray_hicon = None
            if old_hicon:
                try:
                    win32gui.DestroyIcon(old_hicon)
                except Exception:
                    pass
            
            # 隐藏托盘菜单（如果正在显示）
            self.hide_tray_menu()
        except Exception as exc:
            try:
                self.log_message("移除托盘图标失败: %s: %s" % (
                    type(exc).__name__, exc))
            except Exception:
                pass
    
    def minimize_to_tray(self):
        """最小化到系统托盘"""
        try:
            # 隐藏主窗口
            self.root.withdraw()
        except Exception as e:
            print(f"最小化到托盘失败: {e}")
    
    def show_tray_menu(self, event=None):
        """显示托盘右键菜单：根据鼠标位置自适应定位，避免菜单超出屏幕边界。"""
        try:
            if hasattr(self, 'tray_menu'):
                # 使用Windows API获取鼠标位置（更可靠）
                try:
                    import win32gui
                    cursor_pos = win32gui.GetCursorPos()
                    x, y = cursor_pos[0], cursor_pos[1]
                except Exception:
                    # 备用方案：使用tkinter获取鼠标位置
                    x = self.root.winfo_pointerx()
                    y = self.root.winfo_pointery()
                
                screen_width = self.root.winfo_screenwidth()
                screen_height = self.root.winfo_screenheight()

                menu_width = 150
                menu_height = 80

                if x + menu_width > screen_width:
                    x = x - menu_width

                if y + menu_height > screen_height:
                    y = y - menu_height

                x = max(0, x)
                y = max(0, y)

                self.tray_menu.post(x, y)
                
        except Exception as e:
            print(f"显示托盘菜单失败: {e}")
    
    def hide_tray_menu(self):
        """隐藏托盘菜单"""
        try:
            if hasattr(self, 'tray_menu'):
                self.tray_menu.unpost()
        except Exception:
            pass
    
    def show_from_tray(self):
        """从托盘显示主窗口"""
        self.hide_tray_menu()
        self.show_window()
    
    def exit_from_tray(self):
        """从托盘退出程序"""
        self.hide_tray_menu()
        self.exit_application()
    
    def show_window(self):
        """从托盘还原窗口"""
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            self.log_message("程序已从托盘还原")
        except Exception as e:
            print(f"还原窗口失败: {e}")
    
    def on_closing(self):
        """窗口关闭处理：根据配置选择最小化到托盘或直接退出（CX-06）"""
        if self.config.get('close_to_tray', True):
            # 隐藏窗口而不是关闭
            self.root.withdraw()
            self.log_message("程序已最小化到系统托盘")
        else:
            self.exit_application()
    
    def _shutdown_macro_runtime(self):
        # FR-13：退出时先收尾录制/回放，避免全局 hook 或按下的按键遗留。
        try:
            if self._macro_record_countdown_active or self._macro_recording:
                self.stop_macro_recording(save=True, reason='程序退出')
            if self._macro_play_countdown_active or self._macro_playing:
                self.stop_macro_playback(reason='程序退出')
        except Exception:
            pass
        try:
            # 退出兜底：无论 worker 是否仍在，都释放所有回放按键。
            self._release_macro_keys()
        except Exception:
            pass

    def _shutdown_periodic_services(self):
        try:
            self._stop_runtime_tick()
        except Exception:
            pass
        try:
            self.stop_keepalive()
        except Exception:
            pass

    def _join_click_thread_on_exit(self):
        if not self.click_thread or not self.click_thread.is_alive():
            return
        try:
            # 唤醒 _wait_exact，避免长间隔下 join 等待整个睡眠周期
            self._interval_change_event.set()
            self.click_thread.join(timeout=1.5)
        except Exception:
            pass

    def _shutdown_after_click_thread(self):
        try:
            self._remove_tray_icon()
        except Exception:
            pass
        try:
            self.allow_system_sleep()
        except Exception:
            pass
        if keyboard:
            try:
                keyboard.unhook_all()
            except Exception:
                pass

    def _shutdown_runtime(self):
        """停止托盘、点击线程、保活与全局热键；任何一步失败都不得阻断退出。"""
        # H3/H4：退出同样让点击线程令牌失效并取消按住等待
        self._run_id = getattr(self, '_run_id', 0) + 1
        cancel_event = getattr(self, '_click_cancel_event', None)
        if cancel_event is not None:
            cancel_event.set()
        self.is_running = False
        self._shutdown_macro_runtime()
        self._shutdown_periodic_services()
        self._join_click_thread_on_exit()
        release_mouse_buttons()
        self._shutdown_after_click_thread()

    def _persist_state_on_exit(self):
        """退出前把当前 UI 状态写回配置。"""
        try:
            self.config['interval_seconds'] = int(self.interval_var.get())
            self.config['click_mode'] = self.mode_var.get()
            self.config['prevent_sleep'] = self.prevent_sleep_var.get()
            self.config['mouse_follow_enabled'] = self.mouse_follow_var.get()
            self.config['mouse_move_speed'] = float(self.mouse_speed_var.get())
            self.config['mouse_move_only'] = self.mouse_move_only_var.get()
            self.save_config()
        except Exception:
            pass

    def _cleanup_linux_instance_lock(self):
        """清理 Linux 单实例锁文件。"""
        if not (IS_LINUX and SINGLE_INSTANCE_LOCK_FD):
            return
        try:
            SINGLE_INSTANCE_LOCK_FD.close()
        except OSError:
            pass
        try:
            if os.path.exists(SINGLE_INSTANCE_LOCK_FILE):
                os.remove(SINGLE_INSTANCE_LOCK_FILE)
        except OSError:
            pass

    def exit_application(self):
        """完全退出应用程序 - 从托盘菜单调用（跨平台）"""
        try:
            self.log_message("开始退出程序：清理线程、托盘与全局热键")
        except Exception:
            pass
        self._suppress_end_summary = True
        self._pending_end_summary = False
        try:
            self._close_end_summary()
        except Exception:
            pass
        # FR-26：运行中直接退出也要把本次已发生的点击计入今日统计
        try:
            if self.is_running and not self._daily_run_recorded:
                self._record_daily_run({
                    'timestamp': datetime.now().isoformat(timespec='seconds'),
                    'click_count': getattr(self, 'click_count', 0),
                    'success_count': getattr(self, 'success_count', 0),
                    'fail_count': getattr(self, 'fail_count', 0),
                    'exception_count': getattr(self, 'exception_count', 0),
                    'runtime_seconds': max(
                        0.0, time.time() - getattr(self, 'start_time', time.time())),
                    'stop_reason': '程序退出',
                })
        except Exception:
            pass
        self.is_running = False
        try:
            self._shutdown_runtime()
        except Exception:
            pass
        try:
            self._persist_state_on_exit()
        except Exception:
            pass
        try:
            self._cleanup_linux_instance_lock()
        except Exception:
            pass
        try:
            self.flush_logging()
        except Exception:
            pass
        _write_crash_log("APP_EXIT", "exit_application: cleanup finished")
        try:
            self.root.quit()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


def activate_existing_window():
    """激活已存在的程序窗口（跨平台）"""
    if IS_WINDOWS:
        if EXISTING_WINDOW_HWND:
            try:
                win32gui.ShowWindow(EXISTING_WINDOW_HWND, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(EXISTING_WINDOW_HWND)
            except Exception:
                pass
        elif HAS_WIN32GUI:
            try:
                hwnd = win32gui.FindWindow(None, WINDOW_TITLE)
                if hwnd:
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass
    elif IS_LINUX:
        print("程序已在运行中")


def show_single_instance_warning():
    """显示单实例警告"""
    root = tk.Tk()
    root.withdraw()
    messagebox.showwarning("提示", "程序已在运行，请勿重复启动！")
    root.destroy()


def setup_dpi_awareness():
    """6.11.2 DPI 适配：开启进程级 DPI 感知，使点击坐标与物理像素一致。
    必须在创建 Tk 根窗口之前调用（否则对已创建的窗口不生效）。"""
    if sys.platform == 'win32':
        try:
            from ctypes import windll
            # 优先 per-monitor v2，回退 v1，再回退 SetProcessDPIAware
            try:
                windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                try:
                    windll.shcore.SetProcessDpiAwareness(1)
                except Exception:
                    windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_app_version():
    """产品版本（FR-04 双轨之一）。"""
    return APP_VERSION


def get_build_id():
    """日期构建号（FR-04 双轨之一）。"""
    return BUILD_ID


def get_version_text():
    """统一展示文本，供标题/关于页/日志使用。"""
    return "v%s (Build %s)" % (APP_VERSION, BUILD_ID)


def main():
    if '--version' in sys.argv or '-V' in sys.argv:
        print("AutoClicker %s" % get_version_text())
        return
    _install_crash_logging()
    _write_crash_log("APP_START", "version=%s argv=%s" % (get_version_text(), sys.argv))
    if not IS_SINGLE_INSTANCE:
        activate_existing_window()
        show_single_instance_warning()
        return
    
    setup_dpi_awareness()  # 必须在 tk.Tk() 之前，保证 DPI 感知对根窗口生效
    install_setting_restore_guards()
    root = tk.Tk()
    root.report_callback_exception = _tk_callback_exception

    app = AutoClicker(root)
    exit_code = 0
    try:
        app.root.mainloop()
    except (KeyboardInterrupt, SystemExit):
        import traceback
        _write_crash_log("APP_MAINLOOP_EXCEPTION", traceback.format_exc())
        raise
    except Exception:
        import traceback
        _write_crash_log("APP_MAINLOOP_EXCEPTION", traceback.format_exc())
        exit_code = 1
    finally:
        try:
            app.flush_logging()
        except Exception:
            pass
        _write_crash_log("APP_EXIT", "mainloop returned, exit_code=%d" % exit_code)
        # Windows 窗口版 onefile：强制结束 Python 解释器，确保临时目录中的
        # DLL/扩展句柄立即释放，避免 PyInstaller 父进程清理 _MEI 目录失败弹窗。
        # Linux 保留正常解释器退出，让 atexit 的 xset/系统设置恢复逻辑执行。
        if IS_WINDOWS:
            os._exit(exit_code)


if __name__ == "__main__":
    main()
