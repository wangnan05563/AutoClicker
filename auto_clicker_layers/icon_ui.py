# -*- coding: utf-8 -*-
"""T08731：按钮图标化 + 悬浮提示 + 点击动画（UI-07）。

设计约束（docs/视觉规范与UI框架评估.md）：
- 图标来自开源图标库 Material Icons（Apache-2.0，随包携带 `icons/MaterialIcons-Regular.ttf`），
  由 Pillow 按当前主题语义色实时渲染成 16/20/24/26 px 单色位图，避免为每套主题预置图片；
- 只改呈现层：按钮的 `text` 属性保留（无障碍、测试与提示文案仍可读取），
  通过 `compound='none'` 让 Tk 只画图标，从而满足「按钮不再显示文字」；
- 不新增第三方运行时依赖：Pillow 已是 pyautogui / 托盘图标的既有依赖，
  缺失时本模块整体降级为「保留文字」，不影响主流程。

对外入口：
- `IconFactory`：图标字体 -> `PhotoImage` 缓存渲染器；
- `ButtonIconController`：把一棵控件树里的 tk/ttk Button 批量图标化，
  附带 Tooltip、点击缩放动画、主题重着色与动态文案跟随；
- `resolve_button_icon`：按钮文案 -> (图标名, 名称, 功能描述)，供测试单独校验覆盖率。
"""
from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import ttk

# ==================== 开源图标码点（Material Icons, Apache-2.0） ====================
# 只登记本应用实际用到的 60 余枚图标，控制包体与维护面；新增按钮时在此追加。
MATERIAL_ICON_CODEPOINTS = {
    "play_arrow": 0xE037,
    "pause": 0xE034,
    "stop": 0xE047,
    "touch_app": 0xE913,
    "crop_free": 0xE3C2,
    "speed": 0xE9E4,
    "tune": 0xE429,
    "list_alt": 0xE0EE,
    "settings": 0xE8B8,
    "monitor_heart": 0xEAA2,
    "refresh": 0xE5D5,
    "visibility": 0xE8F4,
    "content_copy": 0xE14D,
    "folder_open": 0xE2C8,
    "close": 0xE5CD,
    "delete": 0xE872,
    "clear_all": 0xE0B8,
    "file_upload": 0xE2C6,
    "file_download": 0xE2C4,
    "chevron_right": 0xE5CC,
    "chevron_left": 0xE5CB,
    "skip_next": 0xE044,
    "my_location": 0xE55C,
    "add": 0xE145,
    "arrow_upward": 0xE5D8,
    "arrow_downward": 0xE5DB,
    "keyboard": 0xE312,
    "restore": 0xE8B3,
    "event_available": 0xE614,
    "save": 0xE161,
    "swap_horiz": 0xE8D4,
    "edit": 0xE3C9,
    "link": 0xE157,
    "link_off": 0xE16F,
    "filter_alt": 0xEF4F,
    "palette": 0xE40A,
    "check": 0xE5CA,
    "assistant": 0xE39F,
    "open_in_new": 0xE89E,
    "info": 0xE88E,
    "fiber_manual_record": 0xE061,
    "replay": 0xE042,
    "expand_less": 0xE5CE,
    "expand_more": 0xE5CF,
    "timer_off": 0xE426,
    "article": 0xEF42,
    "schedule": 0xE8B5,
    "sync": 0xE627,
    "lock": 0xE897,
    "cleaning_services": 0xF0FF,
    "code": 0xE86F,
    "grid_on": 0xE3EC,
}

# 旧版手绘图标名 -> 图标库语义名（保持 make_icon 的旧调用兼容）。
LEGACY_ICON_ALIASES = {
    'play': 'play_arrow',
    'stop': 'stop',
    'target': 'my_location',
    'gear': 'settings',
    'clipboard': 'article',
    'broom': 'cleaning_services',
    'funnel': 'filter_alt',
    'folder': 'folder_open',
    'shield': 'lock',
    'clock': 'schedule',
    'check': 'check',
    'repeat': 'sync',
    'laptop': 'article',
}

# 按钮文案 -> (图标名, 功能描述)。键是去掉首尾/连续空白后的文案，
# 因此 ' 启动自动点击' 与 '启动自动点击' 命中同一条。
BUTTON_SPECS = {
    # ---- 底部主操作条 ----
    '启动自动点击': ('play_arrow', '按当前参数开始自动点击（快捷键 F6）'),
    '暂停': ('pause', '暂停当前任务并保留计数，再次点击继续'),
    '继续': ('play_arrow', '从暂停处继续执行'),
    '停止': ('stop', '停止当前任务并展示本次运行摘要'),
    '测试点击': ('touch_app', '在目标位置执行一次试点击'),
    '设置区域': ('crop_free', '打开取点遮罩，框选区域或单击取点'),
    # ---- 左侧导航 ----
    '运行台': ('speed', '查看运行状态、今日统计与下次计划'),
    '规则': ('tune', '调整点击间隔、目标与安全参数'),
    '记录': ('list_alt', '查看运行历史、录制回放与运行日志'),
    '设置': ('settings', '主题外观、诊断中心与版本信息'),
    # ---- 运行台 ----
    '调整点击规则': ('tune', '切换到规则页调整点击参数'),
    '查看诊断': ('monitor_heart', '打开诊断中心查看环境检查结果'),
    # ---- 诊断中心 ----
    '刷新诊断': ('refresh', '重新执行全部环境与依赖检查'),
    '查看详情': ('visibility', '打开诊断中心查看完整检查项'),
    '一键复制诊断包': ('content_copy', '生成脱敏诊断包并复制到剪贴板'),
    '打开诊断目录': ('folder_open', '在文件管理器中打开诊断包目录'),
    '诊断': ('monitor_heart', '打开诊断中心'),
    # ---- 通用动作 ----
    '关闭': ('close', '关闭当前窗口'),
    '取消': ('close', '放弃本次操作并关闭窗口'),
    '继续并启动': ('play_arrow', '忽略提醒，按当前参数启动'),
    '导出 JSON': ('code', '把本次运行统计导出为 JSON 文件'),
    '导出 CSV': ('grid_on', '把本次运行统计导出为 CSV 文件'),
    '导出运行统计': ('file_upload', '导出最近一次运行统计（JSON 或 CSV）'),
    '导出': ('file_upload', '把选中内容导出为文件'),
    '导入': ('file_download', '从文件导入内容'),
    '导出配置': ('file_upload', '导出当前配置方案为 JSON'),
    '导入配置': ('file_download', '从 JSON 文件导入配置方案'),
    '清空': ('clear_all', '清空当前列表或日志内容'),
    '删除': ('delete', '删除选中的条目'),
    '删除选中': ('delete', '删除列表中选中的点位'),
    '刷新': ('refresh', '重新读取列表'),
    # ---- 首启向导 ----
    '下一步': ('chevron_right', '进入向导下一步'),
    '上一步': ('chevron_left', '返回向导上一步'),
    '完成并进入运行台': ('check', '保存向导设置并进入运行台'),
    '跳过（推荐安全）': ('skip_next', '使用推荐安全参数，跳过向导'),
    '框选区域': ('crop_free', '在屏幕上框选区域或单击取点'),
    '使用当前鼠标位置': ('my_location', '把当前光标位置作为点击目标'),
    # ---- 多点位序列 ----
    '拾取当前光标': ('my_location', '拾取光标坐标并填入点位'),
    '添加(手动)': ('add', '按输入坐标添加一个点位'),
    '上移': ('arrow_upward', '把选中点位向前调整'),
    '下移': ('arrow_downward', '把选中点位向后调整'),
    '应用热键': ('keyboard', '保存并注册自定义热键'),
    '恢复默认': ('restore', '恢复默认的启动与急停热键'),
    # ---- 定时计划 / 配置方案 ----
    '应用计划': ('event_available', '保存并启用定时计划'),
    '保存当前': ('save', '把当前参数保存为配置方案'),
    '切换': ('swap_horiz', '切换到选中的配置方案'),
    # ---- 目录 ----
    '打开日志目录': ('folder_open', '在文件管理器中打开日志目录'),
    '日志目录': ('folder_open', '打开运行日志所在目录'),
    '配置目录': ('folder_open', '打开配置文件所在目录'),
    '宏目录': ('folder_open', '打开宏文件保存目录'),
    # ---- 录制与回放 ----
    '重命名': ('edit', '重命名选中的宏文件'),
    '绑定': ('link', '为选中宏绑定全局热键'),
    '解除': ('link_off', '解除选中宏的热键'),
    '开始录制': ('fiber_manual_record', '3 秒后开始录制点击与按键'),
    '停止并保存': ('stop', '停止录制并保存为宏 JSON'),
    '取消倒计时': ('timer_off', '取消即将开始的录制'),
    '回放（3 秒）': ('replay', '3 秒后回放选中的宏'),
    '暂停回放': ('pause', '暂停宏回放，保留当前进度'),
    '继续回放': ('play_arrow', '从暂停处继续回放'),
    '停止回放': ('stop', '结束宏回放'),
    # ---- 日志工具 ----
    '过滤': ('filter_alt', '按关键字过滤日志'),
    '复制': ('content_copy', '复制当前日志内容到剪贴板'),
    '收起': ('expand_less', '折叠日志正文'),
    '展开': ('expand_more', '展开日志正文'),
    # ---- 主题 / 关于 ----
    '导入主题': ('palette', '导入 JSON 颜色令牌主题包'),
    '应用': ('check', '应用输入的主题色'),
    '恢复主题色': ('restore', '清除自定义强调色，恢复主题默认'),
    '复制版本': ('content_copy', '复制版本与构建号到剪贴板'),
    '首启向导': ('assistant', '重新打开三步首启向导'),
    '项目主页': ('open_in_new', '在浏览器中打开 GitHub 项目主页'),
    # ---- 提示条 ----
    '详情': ('info', '查看输入后端不可用的原因'),
    '×': ('close', '关闭提示条'),
}

# Fallback keyword rules: match order matters, longer semantics first.
KEYWORD_RULES = (
    ('完成', 'check', '完成并保存当前设置'),
    ('取消', 'close', '取消当前操作'),
    ('启动', 'play_arrow', '开始执行当前任务'),
    ('开始', 'play_arrow', '开始执行当前任务'),
    ('继续', 'play_arrow', '继续当前任务'),
    ('暂停', 'pause', '暂停当前任务'),
    ('停止', 'stop', '停止当前任务'),
    ('删除', 'delete', '删除选中项'),
    ('清空', 'clear_all', '清空当前内容'),
    ('刷新', 'refresh', '刷新当前数据'),
    ('导入', 'file_download', '导入文件'),
    ('导出', 'file_upload', '导出为文件'),
    ('保存', 'save', '保存当前设置'),
    ('复制', 'content_copy', '复制到剪贴板'),
    ('添加', 'add', '新增一条记录'),
    ('上移', 'arrow_upward', '向上移动'),
    ('下移', 'arrow_downward', '向下移动'),
    ('应用', 'check', '应用当前设置'),
    ('恢复', 'restore', '恢复默认值'),
    ('重命名', 'edit', '重命名选中项'),
    ('绑定', 'link', '绑定选中项'),
    ('解除', 'link_off', '解除绑定'),
    ('目录', 'folder_open', '打开目录'),
    ('诊断', 'monitor_heart', '打开诊断中心'),
    ('过滤', 'filter_alt', '按条件过滤'),
    ('主题', 'palette', '主题设置'),
    ('详情', 'info', '查看详情'),
    ('关闭', 'close', '关闭窗口'),
    ('上一步', 'chevron_left', '返回上一步'),
    ('下一步', 'chevron_right', '进入下一步'),
    ('跳过', 'skip_next', '跳过当前步骤'),
    ('区域', 'crop_free', '框选区域'),
    ('位置', 'my_location', '使用当前位置'),
    ('向导', 'assistant', '打开向导'),
    ('主页', 'open_in_new', '在浏览器打开主页'),
    ('版本', 'content_copy', '复制版本信息'),
    ('收起', 'expand_less', '折叠内容'),
    ('展开', 'expand_more', '展开内容'),
    ('录制', 'fiber_manual_record', '开始录制'),
    ('回放', 'replay', '回放宏'),
    ('查看', 'visibility', '查看详情'),
)

ICON_FONT_FILENAME = 'MaterialIcons-Regular.ttf'
DEFAULT_ICON_SIZE = 16
# 主操作条用更大的图标保证底部可点击面积；导航与次操作次之。
LARGE_LABELS = frozenset({'启动自动点击', '暂停', '继续', '停止', '测试点击'})
NAV_LABELS = frozenset({'运行台', '规则', '记录', '设置'})
MEDIUM_LABELS = frozenset({'设置区域'})
TINY_LABELS = frozenset({'×'})
LARGE_ICON_SIZE = 24
NAV_ICON_SIZE = 18
MEDIUM_ICON_SIZE = 18
TINY_ICON_SIZE = 14
# 点击动画的缩放比例：图标画布不变、字形缩到 80%，避免按钮尺寸抖动引起布局跳动。
PRESS_GLYPH_RATIO = 0.80


class IconSpec(object):
    """一个按钮的图标语义：图标名 + 悬浮提示标题 + 功能描述。"""

    __slots__ = ('icon', 'title', 'description')

    def __init__(self, icon, title, description):
        self.icon = icon
        self.title = title
        self.description = description


def normalize_label(text):
    """把按钮文案归一成查表键：全角空格转半角、压缩空白、去掉首尾空白。"""
    return ' '.join(str(text).replace('\u3000', ' ').split())


def resolve_button_icon(text):
    """按钮文案 -> IconSpec；无对应语义时返回 None（调用方记录未映射）。"""
    label = normalize_label(text)
    if not label:
        return None
    spec = BUTTON_SPECS.get(label)
    if spec is not None:
        return IconSpec(spec[0], label, spec[1])
    for keyword, icon, description in KEYWORD_RULES:
        if keyword in label:
            return IconSpec(icon, label, description)
    return None


def icon_font_path():
    """定位随包携带的图标字体；源码运行与 PyInstaller 打包后都可用。"""
    roots = []
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        roots.append(sys._MEIPASS)
    here = os.path.dirname(os.path.abspath(__file__))
    roots.append(os.path.dirname(here))
    roots.append(here)
    for root in roots:
        candidate = os.path.join(root, 'icons', ICON_FONT_FILENAME)
        if os.path.exists(candidate):
            return candidate
    return ''


class IconFactory(object):
    """图标字体渲染器：按 (图标, 尺寸, 颜色, 字形比例) 缓存 PhotoImage。"""

    def __init__(self, font_path=None, cache_limit=192):
        self.font_path = font_path if font_path is not None else icon_font_path()
        self.cache_limit = int(cache_limit)
        self._cache = {}
        self._fonts = {}
        self._disabled = False

    def available(self):
        return bool(self.font_path) and os.path.exists(self.font_path) and not self._disabled

    def _font(self, size):
        font = self._fonts.get(size)
        if font is None:
            from PIL import ImageFont
            font = ImageFont.truetype(self.font_path, size)
            self._fonts[size] = font
        return font

    def image(self, name, size=DEFAULT_ICON_SIZE, color='#333333', glyph_ratio=1.0):
        """渲染单色透明底图标；字体/ Pillow 不可用时返回 None。"""
        if not self.available():
            return None
        icon = LEGACY_ICON_ALIASES.get(str(name), str(name))
        codepoint = MATERIAL_ICON_CODEPOINTS.get(icon)
        if codepoint is None:
            return None
        try:
            size = max(8, int(size))
        except (TypeError, ValueError):
            size = DEFAULT_ICON_SIZE
        try:
            glyph_ratio = max(0.5, min(1.0, float(glyph_ratio)))
        except (TypeError, ValueError):
            glyph_ratio = 1.0
        key = (icon, size, str(color), round(glyph_ratio, 3))
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        try:
            photo = self._render(codepoint, size, color, glyph_ratio)
        except Exception:
            self._disabled = True
            return None
        if photo is None:
            return None
        if len(self._cache) >= self.cache_limit:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = photo
        return photo

    def _render(self, codepoint, size, color, glyph_ratio):
        from PIL import Image, ImageColor, ImageDraw, ImageTk
        try:
            rgb = ImageColor.getrgb(str(color))[:3]
        except (ValueError, TypeError):
            rgb = (51, 51, 51)
        # 3 倍超采样后缩放，16px 下的笔画仍然清晰（Material 图标是 24 栅格线性字形）。
        super_size = size * 3
        glyph_px = max(8, int(round(super_size * glyph_ratio)))
        font = self._font(glyph_px)
        canvas = Image.new('RGBA', (super_size, super_size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        char = chr(codepoint)
        bbox = font.getbbox(char)
        glyph_w = max(1, bbox[2] - bbox[0])
        glyph_h = max(1, bbox[3] - bbox[1])
        draw.text(((super_size - glyph_w) / 2.0 - bbox[0],
                   (super_size - glyph_h) / 2.0 - bbox[1]),
                  char, font=font, fill=tuple(rgb) + (255,))
        canvas = canvas.resize((size, size), Image.LANCZOS)
        return ImageTk.PhotoImage(canvas)


class TooltipManager(object):
    """轻量 Tooltip：延迟出现、跟随指针、主题配色、不抢焦点。

    单独一个 overrideredirect Toplevel 复用，避免为上百个按钮各建一个窗口。
    """

    def __init__(self, root, color_getter, delay=380, width=280, dpi_ratio=1.0):
        self.root = root
        self.color_getter = color_getter
        self.delay = int(delay)
        try:
            scale = max(1.0, min(float(dpi_ratio or 1.0), 2.0))
        except (TypeError, ValueError):
            scale = 1.0
        self.width = max(160, int(round(int(width) * scale)))
        self._after = None
        self._tip = None
        self._frame = None
        self._title_label = None
        self._desc_label = None
        self._widget = None
        self._payload = ('', '')

    def schedule(self, widget, title, description):
        self.cancel()
        self._widget = widget
        self._payload = (title or '', description or '')
        try:
            self._after = self.root.after(self.delay, self._show)
        except Exception:
            self._after = None

    def cancel(self):
        if self._after is not None:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None

    def hide(self):
        self.cancel()
        self._widget = None
        if self._tip is not None:
            try:
                self._tip.withdraw()
            except Exception:
                pass

    def hide_for(self, widget):
        """只在当前 Tooltip 属于该控件时隐藏，避免销毁 A 时误伤 B 的悬浮。"""
        if self._widget is widget:
            self.hide()

    def destroy(self):
        self.hide()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None

    def _ensure_tip(self):
        if self._tip is not None:
            return
        tip = tk.Toplevel(self.root)
        tip.withdraw()
        tip.overrideredirect(True)
        try:
            tip.attributes('-topmost', True)
        except Exception:
            pass
        frame = tk.Frame(tip, bd=0, highlightthickness=1)
        frame.pack(fill=tk.BOTH, expand=True)
        title = tk.Label(frame, text='', anchor=tk.W, justify=tk.LEFT,
                         font=('微软雅黑', 9, 'bold'))
        title.pack(fill=tk.X, padx=10, pady=(7, 1))
        desc = tk.Label(frame, text='', anchor=tk.W, justify=tk.LEFT,
                        font=('微软雅黑', 8), wraplength=self.width - 20)
        desc.pack(fill=tk.X, padx=10, pady=(0, 7))
        self._tip = tip
        self._frame = frame
        self._title_label = title
        self._desc_label = desc

    def _apply_palette(self):
        bg = self.color_getter('surface_alt')
        fg = self.color_getter('text')
        border = self.color_getter('border')
        muted = self.color_getter('muted')
        self._frame.configure(bg=bg, highlightbackground=border,
                              highlightcolor=border)
        self._title_label.configure(bg=bg, fg=fg)
        self._desc_label.configure(bg=bg, fg=muted)

    def _show(self):
        self._after = None
        widget = self._widget
        if widget is None:
            return
        try:
            if not widget.winfo_exists():
                return
        except Exception:
            return
        try:
            self._ensure_tip()
            self._apply_palette()
            title, description = self._payload
            self._title_label.configure(text=title)
            self._desc_label.configure(text=description)
            self._tip.update_idletasks()
            px, py = widget.winfo_pointerxy()
            # 使用虚拟桌面范围：主窗口在副屏时 Tooltip 不能被夹回主屏。
            try:
                vx = int(widget.winfo_vrootx())
                vy = int(widget.winfo_vrooty())
                vw = int(widget.winfo_vrootwidth())
                vh = int(widget.winfo_vrootheight())
            except Exception:
                vx, vy, vw, vh = 0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight()
            if vw <= 1 or vh <= 1:
                vx, vy = 0, 0
                vw, vh = widget.winfo_screenwidth(), widget.winfo_screenheight()
            right = vx + vw
            bottom = vy + vh
            # 远程桌面断开/锁屏时 Tk 可能返回越界坐标，回退到控件中心，避免提示框跑到屏幕外。
            if not (vx - 20000 <= px <= right + 20000) or not (vy - 20000 <= py <= bottom + 20000):
                px = widget.winfo_rootx() + widget.winfo_width() // 2
                py = widget.winfo_rooty() + widget.winfo_height() // 2
            width = max(self.width, self._frame.winfo_reqwidth())
            height = max(28, self._frame.winfo_reqheight())
            x = px + 14
            if x + width + 8 > right:
                x = max(vx + 8, px - width - 14)
            x = max(vx + 8, min(x, right - width - 8))
            # 优先贴在控件上方/下方，避免提示框盖住正在悬浮的按钮本身。
            wy = widget.winfo_rooty()
            wh = widget.winfo_height()
            y = wy - height - 8
            if y < vy + 8:
                y = wy + wh + 8
            if y + height + 8 > bottom:
                y = max(vy + 8, min(py - height - 12, bottom - height - 8))
            self._tip.geometry('+%d+%d' % (int(x), int(y)))
            self._tip.deiconify()
            self._tip.lift()
        except Exception:
            self.hide()


def _extract_soft_state(args, kwargs):
    """从 configure 调用的位置/关键字参数中拆出 state，返回 (soft_state, 剩余 args)。"""
    if 'state' in kwargs:
        return kwargs.pop('state'), args
    if args and isinstance(args[0], dict) and 'state' in args[0]:
        opts = dict(args[0])
        soft_state = opts.pop('state')
        return soft_state, (opts,)
    if len(args) >= 2 and args[0] == 'state':
        return args[1], tuple(args[2:])
    return None, args


def _configure_args_have_text(args, kwargs):
    """判断本次 configure 调用是否包含 text 选项。"""
    if 'text' in kwargs:
        return True
    if not args:
        return False
    first = args[0]
    if isinstance(first, dict):
        return 'text' in first
    return first == 'text'


def _sync_entry_soft_colors(entry, kwargs):
    """主题/强调色切换会改这些颜色，同步缓存，重新启用时才能还原。"""
    if 'bg' in kwargs:
        entry.normal_bg = kwargs['bg']
    if 'activebackground' in kwargs:
        entry.normal_active_bg = kwargs['activebackground']
    if 'fg' in kwargs:
        entry.normal_fg = kwargs['fg']
    if 'cursor' in kwargs:
        entry.normal_cursor = kwargs['cursor']


class _ButtonEntry(object):
    """单个按钮的图标状态（语义、像素尺寸、当前/按下位图、当前语义色）。"""

    __slots__ = ('spec', 'size', 'image', 'press_image', 'color',
                 'soft', 'soft_disabled', 'normal_bg', 'normal_active_bg',
                 'normal_fg', 'normal_cursor', 'real_command')

    def __init__(self, spec, size, image, color=None):
        self.spec = spec
        self.size = size
        self.image = image
        self.press_image = None
        self.color = color
        # T08731：主操作按钮的「软禁用」——不用 Tk 的 50% 点阵（图标会糊成网格），
        # 改为灰底 + 灰色图标，并自行拦截 command，视觉与行为都保持禁用语义。
        self.soft = False
        self.soft_disabled = False
        self.normal_bg = None
        self.normal_active_bg = None
        self.normal_fg = None
        self.normal_cursor = None
        self.real_command = None


class ButtonIconController(object):
    """把控件树里的按钮统一改成「图标 + Tooltip + 点击缩放」。

    - 幂等：同一控件重复 iconize 会被跳过；
    - 动态文案：包装 configure/config，'text' 或 'state' 变化时重新解析图标；
    - 主题切换：recolor() 按最新语义色重渲染；
    - 覆盖率：stats() 返回未映射文案，测试据此断言「没有漏网文字按钮」。
    """

    def __init__(self, root, color_getter, renderer, dpi_ratio=1.0, tooltip_delay=380,
                 tooltip_width=280, logger=None):
        self.root = root
        self.color_getter = color_getter
        self.renderer = renderer
        self.logger = logger
        try:
            self.dpi_ratio = max(1.0, min(float(dpi_ratio or 1.0), 2.0))
        except (TypeError, ValueError):
            self.dpi_ratio = 1.0
        self.tooltip = TooltipManager(
            root, color_getter, delay=tooltip_delay, width=tooltip_width,
            dpi_ratio=self.dpi_ratio)
        self._entries = {}
        self._originals = {}
        self._unmapped = {}
        self._failed = {}
        self._pressed = set()

    # ------------------------------------------------------------------ 公共 API
    def iconize_tree(self, top):
        """把 top 下所有尚未处理的按钮图标化，返回本次新增数量。"""
        added = 0
        for widget in self._walk(top):
            if widget in self._entries:
                continue
            if not self._is_button(widget):
                continue
            if self.iconize(widget):
                added += 1
        return added

    def iconize(self, widget):
        if widget in self._entries:
            return True
        try:
            text = widget.cget('text')
        except Exception:
            return False
        spec = resolve_button_icon(text)
        if spec is None:
            label = normalize_label(text)
            if label:
                self._unmapped[label] = label
            return False
        size = self._size_for(spec.title)
        color = self._icon_color(widget)
        image = self.renderer(spec.icon, size, color)
        if image is None:
            self._failed[spec.title] = 'renderer-unavailable'
            return False
        try:
            widget.configure(image=image, compound='none')
            # 图标化后文字不再绘制，原按钮的 width/height（按字符数）会把按钮
            # 撑成大块空白；恢复为自然尺寸，由图标 + padding 决定点击面积。
            # ttk.Button 没有 -height（高度由 style padding 决定），只归零 width。
            if isinstance(widget, ttk.Button):
                widget.configure(width=0)
            else:
                widget.configure(width=0, height=0)
        except tk.TclError:
            return False
        self._entries[widget] = _ButtonEntry(spec, size, image, color)
        self._wrap_configure(widget)
        self._bind(widget)
        return True

    def enable_soft_disable(self, widget):
        """主操作按钮改用「软禁用」：灰底灰图标，而不是 Tk 的 50% 点阵。

        Tk 的 `state=disabled` 会把整张图标按隔点重绘，20px 的暂停/停止图标
        会糊成一块网格。这里保留按钮可绘制状态，但把 command 包一层：
        逻辑禁用时点击无响应，视觉上切换为灰底 + 灰色图标。

        失败时必须保持「未接管」状态：否则 command 未替换、state 却被包装器
        转成 normal，会出现「看起来禁用、实际仍可点击」的危险假禁用。
        """
        entry = self._entries.get(widget)
        if entry is None or not isinstance(widget, tk.Button):
            return False
        if entry.soft:
            return True
        try:
            bg = widget.cget('bg')
            active_bg = widget.cget('activebackground')
            fg = widget.cget('fg')
            cursor = widget.cget('cursor')
            real_command = widget.cget('command')
        except tk.TclError:
            return False
        try:
            widget.configure(command=lambda w=widget: self._invoke_soft(w))
        except tk.TclError:
            return False
        entry.soft = True
        entry.normal_bg = bg
        entry.normal_active_bg = active_bg
        entry.normal_fg = fg
        entry.normal_cursor = cursor
        entry.real_command = real_command
        self._apply_soft_state(widget, self._raw_disabled(widget))
        return True

    def is_soft_disabled(self, widget):
        entry = self._entries.get(widget)
        return bool(entry is not None and entry.soft and entry.soft_disabled)

    def logical_state(self, widget):
        """对外的逻辑启用态：不受 Tk 软禁用必须保持 normal 的呈现约束影响。

        任何需要判断按钮是否可用的代码（键盘激活、无障碍、自动化）都应优先
        使用本方法，而不是直接读 `cget('state')`。
        """
        return 'disabled' if self._is_disabled(widget) else 'normal'

    def set_soft_base_colors(self, widget, bg=None, active_bg=None, fg=None):
        """主题切换时更新软禁用按钮的「启用态」配色，并按当前状态重绘。"""
        entry = self._entries.get(widget)
        if entry is None or not entry.soft:
            return
        if bg is not None:
            entry.normal_bg = bg
        if active_bg is not None:
            entry.normal_active_bg = active_bg
        if fg is not None:
            entry.normal_fg = fg
        self._apply_soft_state(widget, entry.soft_disabled)

    def recolor(self, widgets=None):
        """按当前配色重渲染图标（主题/强调色/导航选中态变化后调用）。"""
        targets = list(widgets) if widgets is not None else list(self._entries.keys())
        for widget in targets:
            self.refresh(widget)

    def refresh(self, widget, force=False):
        """刷新单个按钮图标；颜色未变时直接跳过，避免翻页时无谓重绘。"""
        entry = self._entries.get(widget)
        if entry is None:
            return
        color = self._icon_color(widget)
        if not force and entry.color is not None and entry.color == color:
            return
        image = self.renderer(entry.spec.icon, entry.size, color)
        if image is None:
            return
        try:
            widget.configure(image=image)
        except tk.TclError:
            return
        entry.image = image
        entry.color = color
        entry.press_image = None

    def stats(self):
        return {
            'iconized': len(self._entries),
            'unmapped': sorted(self._unmapped.keys()),
            'failed': sorted(self._failed.keys()),
        }

    def respec(self, widget):
        """按钮文案变化后重新解析图标语义（如「暂停」↔「继续」），并刷新图标与提示。"""
        entry = self._entries.get(widget)
        if entry is None:
            return
        try:
            text = widget.cget('text')
        except tk.TclError:
            return
        spec = resolve_button_icon(text)
        if spec is None:
            return
        entry.spec = spec
        entry.size = self._size_for(spec.title)
        self.refresh(widget, force=True)

    def describe(self, widget):
        entry = self._entries.get(widget)
        if entry is None:
            return None
        return {'icon': entry.spec.icon, 'title': entry.spec.title,
                'description': entry.spec.description, 'size': entry.size}

    def bind_tooltip(self, widget, title, description):
        """给非按钮控件（如导航标题、快捷键提示）挂同样的悬浮说明。"""
        widget.bind('<Enter>',
                    lambda event, w=widget: self.tooltip.schedule(w, title, description),
                    add='+')
        widget.bind('<Leave>', lambda event: self.tooltip.hide(), add='+')
        widget.bind('<ButtonPress-1>', lambda event: self.tooltip.hide(), add='+')
        widget.bind('<Destroy>', lambda event: self.tooltip.hide(), add='+')

    def bind_lifecycle(self):
        """应用失焦/最小化时收起 Tooltip，避免置顶浮层压在其他窗口上。"""
        try:
            self.root.bind('<Unmap>', lambda event: self.tooltip.hide(), add='+')
            self.root.bind('<FocusOut>', lambda event: self.tooltip.hide(), add='+')
        except Exception:
            pass

    # ------------------------------------------------------------------ 内部实现
    @staticmethod
    def _walk(widget):
        stack = list(widget.winfo_children())
        while stack:
            child = stack.pop(0)
            yield child
            try:
                stack.extend(child.winfo_children())
            except Exception:
                continue

    @staticmethod
    def _is_button(widget):
        if isinstance(widget, (tk.Checkbutton, tk.Radiobutton,
                               ttk.Checkbutton, ttk.Radiobutton)):
            return False
        return isinstance(widget, (tk.Button, ttk.Button))

    def _size_for(self, label):
        if label in LARGE_LABELS:
            base = LARGE_ICON_SIZE
        elif label in NAV_LABELS:
            base = NAV_ICON_SIZE
        elif label in MEDIUM_LABELS:
            base = MEDIUM_ICON_SIZE
        elif label in TINY_LABELS:
            base = TINY_ICON_SIZE
        else:
            base = DEFAULT_ICON_SIZE
        return max(10, int(round(base * self.dpi_ratio)))

    def _is_disabled(self, widget):
        entry = self._entries.get(widget)
        if entry is not None and entry.soft:
            return bool(entry.soft_disabled)
        return self._raw_disabled(widget)

    @staticmethod
    def _raw_disabled(widget):
        try:
            if isinstance(widget, ttk.Button):
                return 'disabled' in widget.state()
            return str(widget.cget('state')) == 'disabled'
        except Exception:
            return False

    def _invoke_soft(self, widget):
        entry = self._entries.get(widget)
        if entry is None or entry.soft_disabled:
            return None
        name = entry.real_command
        if not name:
            return None
        try:
            return widget.tk.call(name)
        except tk.TclError as exc:
            if self.logger is not None:
                try:
                    self.logger("软禁用按钮命令执行失败(%s): %s" % (
                        entry.spec.title, exc))
                except Exception:
                    pass
            return None

    def _apply_soft_state(self, widget, disabled):
        entry = self._entries.get(widget)
        if entry is None or not entry.soft:
            return
        entry.soft_disabled = bool(disabled)
        color = self._icon_color(widget)
        image = self.renderer(entry.spec.icon, entry.size, color)
        if disabled:
            bg = self.color_getter('surface_alt')
            active_bg = bg
            fg = self.color_getter('muted')
            cursor = 'arrow'
        else:
            bg = entry.normal_bg
            active_bg = entry.normal_active_bg
            fg = entry.normal_fg
            cursor = entry.normal_cursor or 'hand2'
        configure = self._originals.get(widget) or widget.configure
        opts = {'state': 'normal', 'bg': bg, 'activebackground': active_bg,
                    'fg': fg, 'cursor': cursor}
        if image is not None:
            opts['image'] = image
        try:
            # 关键：控件自身始终 normal，避免 Tk 对 image 做 disabled 点阵化。
            configure(**opts)
        except tk.TclError:
            return
        if image is not None:
            entry.image = image
            entry.press_image = None
        entry.color = color

    def _icon_color(self, widget):
        entry = self._entries.get(widget)
        if entry is not None and entry.soft and not entry.soft_disabled:
            if entry.normal_fg:
                return str(entry.normal_fg)
        if self._is_disabled(widget):
            if isinstance(widget, ttk.Button):
                # ttk 的 disabled 元素会对 image 再整体减淡一次；这里返回正常前景，
                # 交给 ttk 只减淡一次，避免灰度叠加后对比度低于 3:1。
                return self.color_getter('text')
            return self.color_getter('muted')
        if isinstance(widget, tk.Button):
            try:
                fg = widget.cget('fg')
                if fg:
                    return str(fg)
            except Exception:
                pass
        return self.color_getter('text')


    def _wrap_configure(self, widget):
        if widget in self._originals:
            return
        original = widget.configure
        self._originals[widget] = original

        def configure(*args, **kwargs):
            entry = self._entries.get(widget)
            soft_state = None
            if entry is not None and entry.soft:
                # 软禁用按钮不允许真正的 disabled 状态落到 Tk（会点阵化图标）；
                # 这里截获 state，转成自己的灰底灰图标 + command 拦截。
                soft_state, args = _extract_soft_state(args, kwargs)
            result = original(*args, **kwargs)
            if entry is not None and entry.soft and not entry.soft_disabled:
                _sync_entry_soft_colors(entry, kwargs)
            try:
                self._refresh_after_configure(widget, args, kwargs, soft_state)
            except tk.TclError:
                pass
            except Exception:
                pass
            return result

        try:
            widget.configure = configure
            widget.config = configure
        except Exception:
            pass

    def _refresh_after_configure(self, widget, args, kwargs, soft_state):
        has_text = _configure_args_have_text(args, kwargs)
        if soft_state is not None:
            if has_text:
                self.respec(widget)
            disabled = str(soft_state).lower() in ('disabled', '0')
            self._apply_soft_state(widget, disabled)
            return
        key = args[0] if args and isinstance(args[0], str) else None
        text_changed = key == 'text' or 'text' in kwargs
        state_changed = key == 'state' or 'state' in kwargs
        if not (text_changed or state_changed):
            return
        # 文案变化意味着图标语义可能变化，必须重解析；仅状态变化按颜色判断。
        if text_changed:
            self.respec(widget)
        else:
            self.refresh(widget)

    def _bind(self, widget):
        widget.bind('<Enter>',
                    lambda event, w=widget: self._on_enter(w), add='+')
        widget.bind('<Leave>',
                    lambda event: self.tooltip.hide(), add='+')
        widget.bind('<ButtonPress-1>',
                    lambda event, w=widget: self._on_press(w), add='+')
        widget.bind('<ButtonRelease-1>',
                    lambda event, w=widget: self._on_release(w), add='+')
        widget.bind('<Destroy>',
                    lambda event, w=widget: self._on_destroy(event, w), add='+')

    def _on_enter(self, widget):
        entry = self._entries.get(widget)
        if entry is None:
            return
        self.tooltip.schedule(widget, entry.spec.title, entry.spec.description)

    def _on_press(self, widget):
        entry = self._entries.get(widget)
        if entry is None or self._is_disabled(widget):
            return
        self.tooltip.hide()
        if entry.press_image is None:
            entry.press_image = self.renderer(
                entry.spec.icon, entry.size, self._icon_color(widget),
                PRESS_GLYPH_RATIO)
        if entry.press_image is None:
            return
        try:
            widget.configure(image=entry.press_image)
        except tk.TclError:
            return
        self._pressed.add(widget)
        # 兜底：按下后 160ms 自动复原，避免 release 事件被别处吞掉后图标一直缩小。
        try:
            widget.after(160, lambda w=widget: self._on_release(w))
        except Exception:
            pass

    def _on_release(self, widget):
        if widget not in self._pressed:
            return
        self._pressed.discard(widget)
        # 必须强制刷新：按下态只是临时换图，颜色没变时 refresh 会走短路。
        self.refresh(widget, force=True)

    def _on_destroy(self, event, widget):
        if getattr(event, 'widget', None) is not widget:
            return
        self.tooltip.hide_for(widget)
        self._entries.pop(widget, None)
        self._originals.pop(widget, None)
        self._pressed.discard(widget)
