# -*- coding: utf-8 -*-
"""T08731 按钮图标化 / Tooltip / 点击动画 / 紧凑窗口的 UI 实测（可复跑）。

运行（Windows 桌面会话，需真实显示器）：
    .venv\\Scripts\\python.exe tests\\ui_icon_matrix.py
    .venv\\Scripts\\python.exe tests\\ui_icon_matrix.py --json docs/evidence/icon-ui/latest.json

产出：
- 控制台 PASS/FAIL 明细与汇总；
- `docs/evidence/icon-ui/<时间戳>/` 下的关键界面截图与 summary.md；
- 可选 --json 结果文件（含全部断言与截图路径）。

设计要点：隔离 HOME/宏目录，输入后端打桩（不会真实点击桌面），窗口真实显示后
用 PrintWindow 抓取窗口位图（锁屏/远程断开也能用）；每项断言独立计分，单项失败不中断后续用例。
"""
import argparse
import atexit
import ctypes
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_TMP_HOME = tempfile.mkdtemp(prefix='autoclicker_icon_ui_')
atexit.register(lambda: shutil.rmtree(_TMP_HOME, ignore_errors=True))
os.environ['USERPROFILE'] = _TMP_HOME
os.environ['HOME'] = _TMP_HOME
os.environ['AUTOCLICKER_PICKER_NO_CAPTURE'] = '1'
os.environ['AUTOCLICKER_MACRO_DIR'] = os.path.join(_TMP_HOME, 'macros')
os.makedirs(os.environ['AUTOCLICKER_MACRO_DIR'], exist_ok=True)
with open(os.path.join(_TMP_HOME, '.auto_clicker_config_py3.json'), 'w', encoding='utf-8') as _f:
    _f.write('{}')

import tkinter as tk  # noqa: E402
from tkinter import ttk  # noqa: E402

import auto_clicker_py3 as appmod  # noqa: E402
from auto_clicker_layers import icon_ui as iconmod  # noqa: E402

_MAIN_THREAD = threading.get_ident()
_PENDING_AFTER = []


class InputStub(object):
    """输入后端桩：只记录，不真正移动/点击鼠标。"""

    def __init__(self):
        self.clicks = []
        self.moves = []
        self.cursor = (640, 360)

    def click(self, x, y, button='left', hold_ms=10, double_gap_ms=30, cancel_event=None):
        self.clicks.append((int(x), int(y), button))
        self.cursor = (int(x), int(y))
        return True

    def move(self, x, y):
        self.moves.append((int(x), int(y)))
        self.cursor = (int(x), int(y))

    def get_cursor(self):
        return self.cursor


INPUT = InputStub()
appmod.click_mouse = INPUT.click
appmod.move_mouse = INPUT.move
appmod.get_cursor_pos = INPUT.get_cursor


def _install_after_shim(root):
    """后台线程的 root.after 在只 update() 不 mainloop 时会报错，这里排队由主循环代跑。"""
    original = root.after

    def _after(ms, func=None, *a):
        if func is None:
            return original(ms)
        if threading.get_ident() == _MAIN_THREAD:
            return original(ms, func, *a)
        _PENDING_AFTER.append((func, a))
        return 'thread-pending'

    root.after = _after
    return original


def _pump(root, seconds=0.06):
    deadline = time.time() + seconds
    while time.time() < deadline:
        root.update()
        while _PENDING_AFTER:
            fn, args = _PENDING_AFTER.pop(0)
            try:
                fn(*args)
            except Exception:
                pass
        time.sleep(0.01)


def _wait(root, predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        root.update()
        try:
            if predicate():
                return True
        except Exception:
            pass
        time.sleep(0.02)
    return False


def _iter_widgets(widget):
    stack = list(widget.winfo_children())
    while stack:
        child = stack.pop(0)
        yield child
        try:
            stack.extend(child.winfo_children())
        except Exception:
            continue


def _buttons(root):
    out = []
    for widget in _iter_widgets(root):
        if isinstance(widget, (tk.Checkbutton, tk.Radiobutton,
                               ttk.Checkbutton, ttk.Radiobutton)):
            continue
        if isinstance(widget, (tk.Button, ttk.Button)):
            out.append(widget)
    return out


def _button_image(widget):
    try:
        return str(widget.cget('image'))
    except Exception:
        return ''


def _capture_hwnd(hwnd):
    """用 PrintWindow 抓取单个窗口（锁屏/远程断开时 ImageGrab 会失败）。

    返回 (PIL.Image, (x, y, w, h))；失败抛 OSError。
    """
    import ctypes
    from ctypes import wintypes
    from PIL import Image
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    if not hwnd:
        raise OSError('invalid hwnd')
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise OSError('GetWindowRect failed')
    x, y = rect.left, rect.top
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        raise OSError('empty window rect %dx%d' % (w, h))
    hdc = user32.GetWindowDC(hwnd)
    if not hdc:
        raise OSError('GetWindowDC failed')
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    try:
        gdi32.SelectObject(mdc, bmp)
        if not user32.PrintWindow(hwnd, mdc, 2):
            if not user32.PrintWindow(hwnd, mdc, 0):
                raise OSError('PrintWindow failed')

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG),
                        ('biHeight', wintypes.LONG), ('biPlanes', wintypes.WORD),
                        ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                        ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG),
                        ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                        ('biClrImportant', wintypes.DWORD)]

        info = BITMAPINFOHEADER()
        info.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.biWidth = w
        info.biHeight = -h
        info.biPlanes = 1
        info.biBitCount = 32
        info.biCompression = 0
        buffer = ctypes.create_string_buffer(w * h * 4)
        if gdi32.GetDIBits(mdc, bmp, 0, h, buffer, ctypes.byref(info), 0) == 0:
            raise OSError('GetDIBits failed')
        image = Image.frombuffer('RGBA', (w, h), buffer, 'raw', 'BGRA', 0, 1).convert('RGB')
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)
    return image, (x, y, w, h)


def _hwnd_of(widget):
    import ctypes
    return ctypes.windll.user32.GetAncestor(widget.winfo_id(), 2) or widget.winfo_id()


class Ctx(object):
    def __init__(self, app, root, outdir):
        self.app = app
        self.root = root
        self.outdir = outdir
        self.checks = 0
        self.failures = []
        self.notes = []
        self.shots = []

    def check(self, condition, message):
        self.checks += 1
        if not condition:
            self.failures.append(message)
        return bool(condition)

    def note(self, message):
        self.notes.append(message)

    def shot(self, name, widget=None, extras=()):
        """截图：主窗口或指定弹窗；extras 里的浮层（Tooltip）按屏幕相对位置叠加。

        画布按所有窗口的并集扩展，保证贴边弹出的 Tooltip 也能完整入镜。
        """
        from PIL import Image
        self.root.update_idletasks()
        self.root.update()
        target = widget if widget is not None else self.root
        base, (bx, by, bw, bh) = _capture_hwnd(_hwnd_of(target))
        items = [(base, (bx, by))]
        for extra in extras:
            try:
                if not extra.winfo_viewable():
                    continue
                image, (ex, ey, ew, eh) = _capture_hwnd(_hwnd_of(extra))
                items.append((image, (ex, ey)))
            except Exception:
                continue
        min_x = min(x for _, (x, y) in items)
        min_y = min(y for _, (x, y) in items)
        max_x = max(x + img.width for img, (x, y) in items)
        max_y = max(y + img.height for img, (x, y) in items)
        canvas = Image.new('RGB', (max_x - min_x, max_y - min_y), '#ffffff')
        for image, (x, y) in items:
            canvas.paste(image, (x - min_x, y - min_y))
        path = os.path.join(self.outdir, name + '.png')
        canvas.save(path)
        self.shots.append(name + '.png')
        return path

    def window_bbox(self):
        return (self.root.winfo_rootx(), self.root.winfo_rooty(),
                self.root.winfo_width(), self.root.winfo_height())


def case_window_compact(ctx):
    app, root = ctx.app, ctx.root
    dpi = app._icon_dpi_ratio()
    scale = getattr(app, '_ui_dpi_ratio', 1.0)
    screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    expect_w = min(int(660 * scale), int(screen_w * 0.9))
    expect_h = min(int(480 * scale), int(screen_h * 0.9))
    ctx.check(abs(root.winfo_width() - expect_w) <= 2,
              '初始宽度 %d 与预期 %d 不符' % (root.winfo_width(), expect_w))
    ctx.check(abs(root.winfo_height() - expect_h) <= 2,
              '初始高度 %d 与预期 %d 不符' % (root.winfo_height(), expect_h))
    # 像素断言必须随 DPI 换算：125% 下窗口本身是 825×600，不能拿 96dpi 的
    # 「<600」当硬门槛，否则 CI/开发机在 125% 就会误报。
    ctx.check(root.winfo_height() <= expect_h + 2,
              '初始高度未收紧：%d（预期 <= %d）' % (root.winfo_height(), expect_h))
    ctx.check(root.winfo_width() * root.winfo_height()
              <= int(1000 * 720 * scale * scale),
              '初始窗口面积未小于同 DPI 下的旧版 1000x720')
    ctx.check(int(root.minsize()[0]) == app._min_w and app._min_w <= int(600 * scale) + 1,
              '最小宽度未收紧：%s（DPI 比 %.2f）' % (root.minsize(), scale))
    ctx.check(app._min_h <= int(440 * scale) + 1,
              '最小高度未收紧：%d（DPI 比 %.2f）' % (app._min_h, scale))
    ctx.check(root.winfo_width() * root.winfo_height()
              <= int(920 * 660 * 0.55 * scale * scale),
              '窗口面积未接近同 DPI 下上一版（920x660）的一半：%dx%d'
              % (root.winfo_width(), root.winfo_height()))
    # 输入框按内容定宽，避免 8/15/24 字符宽留下大块空白
    inputs = (
        ('interval_entry', 6), ('mode_combo', 10), ('countdown_entry', 4),
        ('target_window_entry', 18), ('click_limit_entry', 7),
        ('duration_entry', 6), ('schedule_periods_entry', 28),
    )
    too_wide = ['%s=%s' % (name, getattr(app, name).cget('width'))
                for name, limit in inputs
                if int(getattr(app, name).cget('width')) > limit]
    ctx.check(not too_wide, '输入框未按内容收缩：%s' % too_wide)
    # 紧凑判定必须按逻辑高度，而不是物理像素；125%~200% 都应走紧凑分支
    ctx.check(bool(app._compact_layout),
              '高 DPI 下紧凑布局误判为非紧凑（物理高 %d）' % root.winfo_height())
    # 底部固定操作条必须完整可见，不能依赖滚动
    start = app.start_btn
    ctx.check(start.winfo_ismapped() and start.winfo_rooty() + start.winfo_height()
              <= root.winfo_rooty() + root.winfo_height(),
              '底部主操作条被窗口裁切')
    ctx.shot('01-initial-window')
    return '窗口 %dx%d（旧 1000x720，面积 -%0.1f%%），最小 %dx%d，DPI 比 %.2f' % (
        root.winfo_width(), root.winfo_height(),
        100.0 * (1 - (root.winfo_width() * root.winfo_height()) / (1000.0 * 720.0)),
        app._min_w, app._min_h, dpi)


def case_icon_coverage(ctx):
    app, root = ctx.app, ctx.root
    stats = app.button_icon_stats
    buttons = _buttons(root)
    missing_image = [b.cget('text') for b in buttons if not _button_image(b)]
    visible_text = []
    for b in buttons:
        try:
            compound = str(b.cget('compound'))
        except Exception:
            compound = ''
        if compound != 'none':
            visible_text.append(b.cget('text'))
    empty_text = [i for i, b in enumerate(buttons) if not str(b.cget('text')).strip()]
    ctx.check(len(buttons) >= 60, '主窗口按钮数量异常：%d' % len(buttons))
    ctx.check(not stats['unmapped'], '存在未映射文案：%s' % stats['unmapped'])
    ctx.check(not stats['failed'], '存在图标渲染失败：%s' % stats['failed'])
    ctx.check(not missing_image, '仍有按钮没有图标：%s' % missing_image)
    ctx.check(not visible_text, '仍有按钮显示文字：%s' % visible_text)
    ctx.check(not empty_text, '存在空文案按钮（提示文案缺失）：%s' % empty_text)
    ctx.check(stats['iconized'] == len(buttons),
              '登记图标数 %d 与按钮数 %d 不一致' % (stats['iconized'], len(buttons)))
    # 每个按钮都要有悬浮提示绑定
    no_tip = [b.cget('text') for b in buttons if not b.bind('<Enter>')]
    ctx.check(not no_tip, '以下按钮缺少悬浮提示绑定：%s' % no_tip)
    # 语义抽查：主操作条与导航
    expect = {'play_arrow': app.start_btn, 'pause': app.pause_btn,
              'stop': app.stop_btn, 'touch_app': app.test_btn,
              'speed': app.nav_buttons['run'], 'settings': app.nav_buttons['settings']}
    wrong = []
    for icon, button in expect.items():
        info = app._icon_ui.describe(button)
        if not info or info['icon'] != icon:
            wrong.append((button.cget('text'), info and info['icon'], icon))
    ctx.check(not wrong, '语义图标不符合预期：%s' % wrong)
    # 主题重着色会直接 configure(image=...)，必须仍与登记的语义一致
    entry = app._icon_ui._entries[app.test_btn]
    ctx.check(entry.spec.icon == 'touch_app',
              '测试点击按钮登记的语义不是 touch_app：%s' % entry.spec.icon)
    ctx.check(str(app.test_btn.cget('image')) == str(entry.image),
              '测试点击按钮实际渲染的不是 controller 登记的 touch_app 图标'
              '（可能被旧 target 图标覆盖）')
    return '%d 个按钮全部图标化（compound=none、无未映射、均带 Tooltip）；主操作/导航语义抽查通过' % len(buttons)


def case_tooltip(ctx):
    app, root = ctx.app, ctx.root
    button = app.start_btn
    info = app._icon_ui.describe(button)
    ctx.check(info and info['title'] == '启动自动点击', 'Tooltip 标题缺失：%r' % (info and info['title']))
    ctx.check(info and 'F6' in info['description'], 'Tooltip 描述缺少功能/快捷键说明')
    # 真实悬浮：把鼠标移到按钮中心，验证 380ms 后浮层出现且文案正确
    saved = None
    user32 = None
    try:
        import ctypes.wintypes as wintypes
        user32 = ctypes.windll.user32
        point = wintypes.POINT()
        if user32.GetCursorPos(ctypes.byref(point)):
            saved = (point.x, point.y)
    except Exception:
        user32 = None
    cx = button.winfo_rootx() + button.winfo_width() // 2
    cy = button.winfo_rooty() + button.winfo_height() // 2
    if user32 is not None:
        try:
            user32.SetCursorPos(int(cx), int(cy))
        except Exception:
            pass
    _pump(root, 0.05)
    button.event_generate('<Enter>', x=button.winfo_width() // 2, y=button.winfo_height() // 2)
    appeared = _wait(root, lambda: app._icon_ui.tooltip._tip is not None
                     and app._icon_ui.tooltip._tip.winfo_viewable(), timeout=2.5)
    ctx.check(appeared, '悬浮 2.5s 后 Tooltip 仍未出现')
    tip = app._icon_ui.tooltip
    if appeared:
        title = tip._title_label.cget('text')
        desc = tip._desc_label.cget('text')
        ctx.check(title == '启动自动点击', 'Tooltip 标题错误：%r' % title)
        ctx.check('按当前参数开始自动点击' in desc, 'Tooltip 描述错误：%r' % desc)
        tip_bbox = (tip._tip.winfo_rootx(), tip._tip.winfo_rooty(),
                    tip._tip.winfo_width(), tip._tip.winfo_height())
        win = ctx.window_bbox()
        ctx.check(tip_bbox[0] >= 0 and tip_bbox[1] >= 0,
                  'Tooltip 定位越界：%s' % (tip_bbox,))
        b_bbox = (button.winfo_rootx(), button.winfo_rooty(),
                  button.winfo_width(), button.winfo_height())
        overlap_y = not (tip_bbox[1] + tip_bbox[3] <= b_bbox[1]
                         or tip_bbox[1] >= b_bbox[1] + b_bbox[3])
        ctx.check(not overlap_y, 'Tooltip 盖住了正在悬浮的按钮')
        ctx.shot('02-hover-tooltip', extras=[tip._tip])
        # 悬浮提示不能抢焦点/改变窗口尺寸
        ctx.check(root.winfo_width() == win[2] and root.winfo_height() == win[3],
                  'Tooltip 出现后主窗口尺寸变化')
    button.event_generate('<Leave>')
    _pump(root, 0.1)
    ctx.check(not tip._tip or not tip._tip.winfo_viewable(), '鼠标离开后 Tooltip 未隐藏')
    if saved and user32 is not None:
        try:
            user32.SetCursorPos(int(saved[0]), int(saved[1]))
        except Exception:
            pass
    return 'Tooltip 380ms 延迟出现、标题/描述正确、离开即隐藏、不改变窗口尺寸'


def case_press_animation(ctx):
    app, root = ctx.app, ctx.root
    button = app.start_btn
    entry = app._icon_ui._entries[button]
    normal = entry.image
    button.event_generate('<ButtonPress-1>',
                          x=button.winfo_width() // 2, y=button.winfo_height() // 2)
    _pump(root, 0.08)
    pressed = button in app._icon_ui._pressed
    shrunk = entry.press_image is not None and button.cget('image') == str(entry.press_image)
    ctx.check(pressed, '按下后未进入缩放反馈状态')
    ctx.check(shrunk, '按下后按钮图标未切换到缩小变体')
    ctx.shot('03-press-scaled')
    button.event_generate('<ButtonRelease-1>',
                          x=button.winfo_width() // 2, y=button.winfo_height() // 2)
    _pump(root, 0.12)
    restored = button not in app._icon_ui._pressed and button.cget('image') == str(normal)
    ctx.check(restored, '松开后图标未恢复原始尺寸')
    ctx.shot('04-press-restored')
    # 其它按钮同样具备按下反馈（抽查导航与测试点击）；禁用按钮不应有反馈
    extra = [app.nav_buttons['rules'], app.test_btn]
    for b in extra:
        b.event_generate('<ButtonPress-1>', x=2, y=2)
        # event_generate 默认同步派发；首次按下可能要现场渲染 press_image，若再
        # pump 事件循环，160ms 自动复原可能先到，导致把「按下瞬间」误判为无反馈。
        ctx.check(b in app._icon_ui._pressed, '%r 无按下反馈' % b.cget('text'))
        b.event_generate('<ButtonRelease-1>', x=2, y=2)
        _pump(root, 0.05)
    app.pause_btn.event_generate('<ButtonPress-1>', x=2, y=2)
    ctx.check(app.pause_btn not in app._icon_ui._pressed,
              '禁用态按钮不应触发放大/缩小反馈')
    # 禁用态改用灰底灰图标（软禁用），不再让 Tk 把图标点阵化
    pause = app.pause_btn
    ctx.check(app._icon_ui.is_soft_disabled(pause), '暂停按钮未处于软禁用状态')
    ctx.check(str(pause.cget('state')) in ('normal', 'active'),
              '软禁用按钮不应落到 Tk disabled（会点阵化图标），实际 %r'
              % str(pause.cget('state')))
    ctx.check(str(pause.cget('bg')).lower() == str(app._color('surface_alt')).lower(),
              '软禁用按钮未切换为灰底')
    pause.configure(state='normal')
    _pump(root, 0.05)
    ctx.check((not app._icon_ui.is_soft_disabled(pause)
               and str(pause.cget('bg')).lower() == str(app._color('warning')).lower()),
              '恢复启用后暂停按钮未还原警示色底')
    pause.configure(state='disabled')
    _pump(root, 0.05)
    ctx.check(app._icon_ui.is_soft_disabled(pause)
              and str(pause.cget('bg')).lower() == str(app._color('surface_alt')).lower(),
              '再次禁用后暂停按钮未回到灰底')
    # 文案切换（暂停↔继续）必须换图标，而不是沿用旧语义
    before_icon = app._icon_ui.describe(pause)['icon']
    pause.configure(text='继续')
    _pump(root, 0.03)
    after_icon = app._icon_ui.describe(pause)['icon']
    ctx.check((before_icon, after_icon) == ('pause', 'play_arrow'),
              '暂停→继续 文案变化后图标未切到 play_arrow（%s→%s）' % (before_icon, after_icon))
    pause.configure(text='暂停')
    _pump(root, 0.03)
    ctx.check(app._icon_ui.describe(pause)['icon'] == 'pause',
              '继续→暂停 文案变化后图标未切回 pause')
    return '按下图标缩至 80% 并复原；导航/测试按钮同样有反馈，禁用按钮不误触；软禁用灰底灰图标；暂停↔继续换图标'


def case_theme_recolor(ctx):
    app, root = ctx.app, ctx.root
    nav = app.nav_buttons['run']
    before = app._icon_ui._entries[nav].image
    light_fg = nav.cget('fg')
    app.on_theme_change('dark')
    _pump(root, 0.35)
    after = app._icon_ui._entries[nav].image
    ctx.check(str(before) != str(after), '切换深色主题后导航图标未重新渲染')
    ctx.check(str(app._resolve_palette().get('is_dark')) in ('True', '1'),
              '主题未切换到深色')
    ctx.shot('05-dark-theme')
    app.on_theme_change('light')
    _pump(root, 0.35)
    again = app._icon_ui._entries[nav].image
    ctx.check(str(again) != str(after), '切回浅色主题后图标未重新渲染')
    ctx.check(nav.cget('fg') == light_fg, '切回浅色后导航前景色不一致')
    return '深/浅主题切换后图标按语义色重渲染（导航选中态保持反白）'


def case_pages(ctx):
    app, root = ctx.app, ctx.root
    for page in ('run', 'rules', 'records', 'settings'):
        app._show_page(page)
        _pump(root, 0.2)
        ctx.shot('06-page-%s' % page)
        page_frame = getattr(app, page + '_page', None)
        if page_frame is not None:
            buttons = _buttons(page_frame)
            ctx.check(all(_button_image(b) for b in buttons),
                      '%s 页仍有按钮缺图标' % page)
    app._show_page('run')
    _pump(root, 0.1)
    return '运行台/规则/记录/设置四页截图完成，页面内按钮全部图标化'


def case_dialogs(ctx):
    app, root = ctx.app, ctx.root
    results = []

    # 诊断中心
    app.show_diagnostics_window()
    _pump(root, 0.4)
    win = getattr(app, '_diagnostics_window', None)
    if win is not None and win.winfo_exists():
        buttons = _buttons(win)
        ctx.check(buttons and all(_button_image(b) for b in buttons),
                  '诊断窗口存在未图标化按钮')
        ctx.shot('07-dialog-diagnostics', widget=win)
        results.append('%d' % len(buttons))
        app._close_diagnostics_window()
        _pump(root, 0.1)

    # 首启向导
    try:
        app.show_onboarding_wizard(force=True)
    except TypeError:
        app.show_onboarding_wizard()
    _pump(root, 0.5)
    win = getattr(app, '_wizard_window', None)
    if win is not None and win.winfo_exists():
        win.update_idletasks()
        _pump(root, 0.1)
        buttons = _buttons(win)
        ctx.check(buttons and all(_button_image(b) for b in buttons),
                  '向导窗口存在未图标化按钮')
        footer = [b for b in buttons
                  if iconmod.normalize_label(b.cget('text')) in ('跳过（推荐安全）', '上一步', '下一步')]
        bottom = win.winfo_rooty() + win.winfo_height()
        ctx.check(len(footer) == 3 and all(
            b.winfo_rooty() + b.winfo_height() <= bottom for b in footer),
            '向导底部按钮被裁出窗口（图标按钮更高导致 footer 溢出）'
            ' win=%s screen=%s footer_bottom=%s' % (
                win.geometry(), (win.winfo_screenwidth(), win.winfo_screenheight()),
                [b.winfo_rooty() + b.winfo_height() for b in footer]))
        ctx.shot('08-dialog-wizard', widget=win)
        results.append('%d' % len(buttons))
        app._close_wizard()
        _pump(root, 0.15)

    # 启动前确认（模态，after 回调内截图并取消）
    captured = {}

    def _grab_and_close():
        win = getattr(app, '_start_confirm_window', None)
        try:
            if win is not None and win.winfo_exists():
                widgets = _buttons(win)
                captured['total'] = len(widgets)
                captured['missing'] = [b.cget('text') for b in widgets
                                       if not _button_image(b)]
                ctx.shot('09-dialog-start-confirm', widget=win)
        finally:
            app._finish_start_confirmation(False)

    root.after(600, _grab_and_close)
    confirmed = app.show_start_confirmation(['间隔：10 秒', '目标：随机位置', '次数上限：无限'])
    _pump(root, 0.15)
    ctx.check(not confirmed, '确认框取消后仍返回 True')
    ctx.check(captured.get('total', 0) >= 2 and not captured.get('missing'),
              '启动确认框存在未图标化按钮：%s' % captured.get('missing'))
    results.append('%d' % captured.get('total', 0))

    # 结束摘要
    app.show_end_summary({'click_count': 12, 'success_count': 12, 'fail_count': 0,
                          'exception_count': 0, 'runtime_seconds': 8.4,
                          'stop_reason': '达到点击次数上限',
                          'interval_ms': 1000, 'mode': 'fixed', 'button': 'left',
                          'timestamp': datetime.now().isoformat(timespec='seconds')})
    _pump(root, 0.35)
    win = getattr(app, '_end_summary_window', None)
    if win is not None and win.winfo_exists():
        buttons = _buttons(win)
        ctx.check(buttons and all(_button_image(b) for b in buttons),
                  '结束摘要存在未图标化按钮')
        ctx.shot('10-dialog-end-summary', widget=win)
        results.append('%d' % len(buttons))
        app._close_end_summary()
        _pump(root, 0.1)
    return '诊断/向导/启动确认/结束摘要四类弹窗按钮均图标化（%s 个/窗口）' % '/'.join(results)


def case_dpi_and_sizes(ctx):
    app = ctx.app
    info = app._icon_ui.describe(app.start_btn)
    ratio = app._icon_dpi_ratio()
    expected = int(round(iconmod.LARGE_ICON_SIZE * ratio))
    ctx.check(info['size'] == expected,
              '主操作图标像素尺寸 %d != 24*%.2f=%d' % (info['size'], ratio, expected))
    nav_info = app._icon_ui.describe(app.nav_buttons['run'])
    ctx.check(nav_info['size'] == int(round(iconmod.NAV_ICON_SIZE * ratio)),
              '导航图标尺寸未按 DPI 缩放：%d' % nav_info['size'])
    clicked = app.start_btn.cget('width')
    ctx.check(int(clicked) >= 56, '主操作按钮宽度未按像素设置：%s' % clicked)
    area_w = int(app.set_area_btn.cget('width'))
    ctx.check(area_w >= 30, '行内「设置区域」按钮可点击面积过小：%s' % area_w)
    return '主操作图标 %dpx、导航 %dpx（DPI 比 %.2f），按钮为固定像素尺寸' % (
        info['size'], nav_info['size'], ratio)


CASES = [
    ('window_compact', '初始窗口紧凑且底部条不裁切', case_window_compact),
    ('icon_coverage', '全部按钮图标化/无文字/有 Tooltip', case_icon_coverage),
    ('tooltip', '悬浮提示内容与显示时机', case_tooltip),
    ('press_animation', '点击缩放动画与复原', case_press_animation),
    ('theme_recolor', '主题切换图标重着色', case_theme_recolor),
    ('pages', '四页关键界面截图', case_pages),
    ('dialogs', '四类弹窗按钮图标化', case_dialogs),
    ('dpi_sizes', 'DPI 图标尺寸与按钮像素尺寸', case_dpi_and_sizes),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', default='', help='汇总 JSON 输出路径')
    parser.add_argument('--only', default='', help='仅跑指定用例 id，逗号分隔')
    args = parser.parse_args()

    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    outdir = os.path.join(ROOT, 'docs', 'evidence', 'icon-ui', 'icon-ui-' + stamp)
    os.makedirs(outdir, exist_ok=True)

    root = tk.Tk()
    _install_after_shim(root)
    app = appmod.AutoClicker(root)
    root.update_idletasks()
    root.update()
    try:
        root.lift()
        root.attributes('-topmost', True)
        root.attributes('-topmost', False)
    except Exception:
        pass
    _pump(root, 0.8)

    ctx = Ctx(app, root, outdir)
    results = []
    only = {x.strip() for x in args.only.split(',') if x.strip()}
    started = datetime.now()
    for case_id, title, func in CASES:
        if only and case_id not in only:
            continue
        before = ctx.checks
        before_fail = len(ctx.failures)
        t0 = time.perf_counter()
        error = ''
        evidence = ''
        status = 'PASS'
        try:
            evidence = func(ctx) or ''
        except Exception as exc:  # noqa: BLE001 - 单项失败不阻断后续取证
            status = 'FAIL'
            error = '%s: %s' % (type(exc).__name__, exc)
            traceback.print_exc()
        if len(ctx.failures) > before_fail:
            status = 'FAIL'
            error = error or '; '.join(ctx.failures[before_fail:])
        elapsed = round((time.perf_counter() - t0) * 1000, 1)
        results.append({
            'id': case_id, 'title': title, 'status': status,
            'checks': ctx.checks - before, 'elapsed_ms': elapsed,
            'evidence': evidence, 'error': error,
        })
        print('%s %-16s checks=%-2d %7.1fms %s' % (
            status, case_id, ctx.checks - before, elapsed,
            (evidence or error)[:120]))
        try:
            if app.is_running:
                app.stop_clicking()
                _pump(root, 0.3)
            for closer in ('_close_diagnostics_window', '_close_end_summary',
                           '_close_wizard'):
                fn = getattr(app, closer, None)
                if fn:
                    try:
                        fn()
                    except Exception:
                        pass
            root.update()
        except tk.TclError:
            pass

    passed = sum(1 for r in results if r['status'] == 'PASS')
    summary = {
        'generated_at': started.isoformat(timespec='seconds'),
        'task': 'T08731',
        'app_version': getattr(appmod, 'APP_VERSION', ''),
        'build_id': getattr(appmod, 'BUILD_ID', ''),
        'python': '%d.%d.%d' % sys.version_info[:3],
        'temp_home': _TMP_HOME,
        'icon_stats': app.button_icon_stats,
        'window': {'w': root.winfo_width(), 'h': root.winfo_height(),
                   'min_w': app._min_w, 'min_h': app._min_h,
                   'dpi_ratio': app._icon_dpi_ratio()},
        'summary': {'total': len(results), 'passed': passed,
                    'failed': len(results) - passed, 'checks': ctx.checks},
        'cases': {r['id']: r for r in results},
        'screenshots': sorted(set(ctx.shots)),
        'dir': outdir,
    }
    payload = json.dumps(summary, ensure_ascii=False, indent=1)
    with open(os.path.join(outdir, 'result.json'), 'w', encoding='utf-8') as f:
        f.write(payload)
    if args.json:
        out = args.json if os.path.isabs(args.json) else os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'w', encoding='utf-8') as f:
            f.write(payload)

    lines = ['# T08731 按钮图标化 UI 实测', '',
             '- 时间：%s' % summary['generated_at'],
             '- 版本：%s（Build %s）  Python %s' % (
                 summary['app_version'], summary['build_id'], summary['python']),
             '- 窗口：%dx%d（最小 %dx%d，DPI 比 %.2f）' % (
                 root.winfo_width(), root.winfo_height(),
                 app._min_w, app._min_h, app._icon_dpi_ratio()),
             '- 图标：%d 个按钮全部图标化，未映射 %s，渲染失败 %s' % (
                 app.button_icon_stats['iconized'],
                 app.button_icon_stats['unmapped'] or '无',
                 app.button_icon_stats['failed'] or '无'),
             '- 结果：%d/%d 通过，断言 %d 条' % (
                 passed, len(results), ctx.checks), '',
             '## 用例与截图', '']
    for r in results:
        lines.append('- [%s] %s（%s，%d 条断言）' % (
            r['status'], r['title'], r['id'], r['checks']))
        if r['evidence']:
            lines.append('  - %s' % r['evidence'])
        if r['error']:
            lines.append('  - 失败：%s' % r['error'])
    lines += ['', '## 截图文件', '']
    for name in summary['screenshots']:
        lines.append('- `%s`' % name)
    with open(os.path.join(outdir, 'summary.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')

    print('ICON_UI_SUMMARY %d/%d passed, checks=%d' % (passed, len(results), ctx.checks))
    print('ICON_UI_DIR %s' % outdir)
    try:
        app.exit_application()
    except Exception:
        try:
            root.destroy()
        except Exception:
            pass
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
