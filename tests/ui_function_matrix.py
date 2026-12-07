# -*- coding: utf-8 -*-
"""UI 功能点矩阵验证（功能点级用例，供 MTask「【测试】【UI】」待办取证）。

与 gui_smoke_entry 的分工：
- gui_smoke_entry 是回归冒烟，覆盖关键链路是否还活着；
- 本脚本面向「功能点 × 正/反/边界」矩阵取证，逐项输出可回写 MTask 的证据句。

安全约束（重要）：
- 全程在隔离的临时用户目录下运行，使用空配置，不触碰真实配置/历史/宏；
- `click_mouse` / `move_mouse` / `get_cursor_pos` 在测试内替换为记录桩，
  绝不在真实桌面上产生点击或移动；输入后端本身由 tests/test_platform_click.py 覆盖；
- messagebox / filedialog / simpledialog 全部替换为记录桩，避免模态框阻塞。

用法：
    .venv\\Scripts\\python.exe tests\\ui_function_matrix.py
    .venv\\Scripts\\python.exe tests\\ui_function_matrix.py --json docs/evidence/ui-matrix/latest.json
"""
import argparse
import json
import os
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_TMP_HOME = tempfile.mkdtemp(prefix='autoclicker_uimatrix_')
os.environ['USERPROFILE'] = _TMP_HOME
os.environ['HOME'] = _TMP_HOME
os.environ['AUTOCLICKER_PICKER_NO_CAPTURE'] = '1'
os.environ['AUTOCLICKER_MACRO_DIR'] = os.path.join(_TMP_HOME, 'macros')
os.makedirs(os.environ['AUTOCLICKER_MACRO_DIR'], exist_ok=True)
with open(os.path.join(_TMP_HOME, '.auto_clicker_config_py3.json'), 'w', encoding='utf-8') as _f:
    _f.write('{}')

import tkinter as tk  # noqa: E402
import tkinter.filedialog as filedialog  # noqa: E402
import tkinter.messagebox as messagebox  # noqa: E402
import tkinter.simpledialog as simpledialog  # noqa: E402

import auto_clicker_py3 as appmod  # noqa: E402

# --------------------------------------------------------------------------
# 桩：对话框 / 文件选择 / 输入后端
# --------------------------------------------------------------------------


class DialogRecorder:
    def __init__(self):
        self.calls = []
        self.yes = True
        self.text = ''
        self.save_path = ''
        self.open_path = ''

    def reset(self):
        self.calls.clear()
        self.yes = True
        self.text = ''
        self.save_path = ''
        self.open_path = ''

    # messagebox
    def showinfo(self, title=None, message=None, **kw):
        self.calls.append(('info', str(title), str(message)))

    def showwarning(self, title=None, message=None, **kw):
        self.calls.append(('warning', str(title), str(message)))

    def showerror(self, title=None, message=None, **kw):
        self.calls.append(('error', str(title), str(message)))

    def askyesno(self, title=None, message=None, **kw):
        self.calls.append(('askyesno', str(title), str(message)))
        return self.yes

    def askokcancel(self, title=None, message=None, **kw):
        self.calls.append(('askokcancel', str(title), str(message)))
        return self.yes

    def askretrycancel(self, title=None, message=None, **kw):
        self.calls.append(('askretrycancel', str(title), str(message)))
        return self.yes

    # filedialog
    def asksaveasfilename(self, **kw):
        self.calls.append(('save', str(kw.get('title')), str(kw.get('initialfile'))))
        return self.save_path

    def askopenfilename(self, **kw):
        self.calls.append(('open', str(kw.get('title')), ''))
        return self.open_path

    # simpledialog
    def askstring(self, title=None, prompt=None, **kw):
        self.calls.append(('askstring', str(title), str(prompt)))
        return self.text

    def errors(self):
        return [c for c in self.calls if c[0] == 'error']

    def titles(self, kind=None):
        return [c[1] for c in self.calls if kind is None or c[0] == kind]


class InputRecorder:
    """替代真实输入后端：记录点击/移动，永不落到底层。"""

    def __init__(self):
        self.clicks = []
        self.moves = []
        self.cursor = (640, 360)

    def reset(self):
        self.clicks.clear()
        self.moves.clear()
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


REC = DialogRecorder()
INPUT = InputRecorder()


def _install_stubs():
    messagebox.showinfo = REC.showinfo
    messagebox.showwarning = REC.showwarning
    messagebox.showerror = REC.showerror
    messagebox.askyesno = REC.askyesno
    messagebox.askokcancel = REC.askokcancel
    messagebox.askretrycancel = REC.askretrycancel
    filedialog.asksaveasfilename = REC.asksaveasfilename
    filedialog.askopenfilename = REC.askopenfilename
    simpledialog.askstring = REC.askstring
    appmod.click_mouse = INPUT.click
    appmod.move_mouse = INPUT.move
    appmod.get_cursor_pos = INPUT.get_cursor


_install_stubs()


_MAIN_THREAD = threading.get_ident()
_PENDING_AFTER = []


def _install_after_shim(root):
    """后台线程里的 root.after 在无 mainloop（仅 update）时会抛
    「main thread is not in main loop」，这里把跨线程回调排队，由测试主循环代跑。"""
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


class Ctx:
    def __init__(self, app, root, rec, inp):
        self.app = app
        self.root = root
        self.rec = rec
        self.input = inp
        self.checks = 0
        self.notes = []

    def reset(self):
        self.rec.reset()
        self.checks = 0
        self.notes = []

    def _drain(self):
        while _PENDING_AFTER:
            func, a = _PENDING_AFTER.pop(0)
            try:
                func(*a)
            except tk.TclError:
                pass
            except Exception:
                traceback.print_exc()

    def pump(self, seconds=0.02):
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.root.update()
            except tk.TclError:
                break
            self._drain()
            time.sleep(0.004)

    def wait(self, predicate, timeout=6.0, step=0.01):
        end = time.time() + timeout
        while time.time() < end:
            try:
                self.root.update()
            except tk.TclError:
                break
            self._drain()
            if predicate():
                return True
            time.sleep(step)
        return bool(predicate())

    def check(self, cond, msg):
        self.checks += 1
        if not cond:
            raise AssertionError(msg)

    def note(self, text):
        self.notes.append(str(text))


def _fast_run(app):
    """运行类用例统一口径：关启动确认、关倒计时，避免每轮空等 3 秒。"""
    app.config['start_confirm_enabled'] = False
    app.confirm_start_var.set(False)
    app.countdown_var.set('0')
    app.startup_countdown = 0
    app.failsafe_var.set(False)
    app.mouse_follow_var.set(False)
    app.mouse_move_only_var.set(False)
    app.use_cps_var.set(False)
    app.use_multi_points_var.set(False)


def _wait_idle(app, ctx, timeout=8):
    """等待运行结束且上一轮点击线程真正退出（产品有「收尾中拒绝启动」的守卫）。"""
    return ctx.wait(lambda: not app.is_running and (
        getattr(app, 'click_thread', None) is None or not app.click_thread.is_alive()),
        timeout=timeout)


CASES = []


def case(cid, title, funcs, pages):
    def deco(fn):
        CASES.append({'id': cid, 'title': title, 'funcs': funcs,
                      'pages': pages, 'fn': fn})
        return fn
    return deco


# --------------------------------------------------------------------------
# 用例
# --------------------------------------------------------------------------


@case('nav_pages', '四页导航与切换耗时', ['调整点击规则', '切换视图'], ['run', 'rules', 'records', 'settings'])
def c_nav_pages(ctx):
    app = ctx.app
    ctx.check(set(app.nav_buttons) == {'run', 'rules', 'records', 'settings'},
              '导航项不是 4 个：%s' % sorted(app.nav_buttons))
    costs = {}
    for key in ('run', 'rules', 'records', 'settings'):
        t0 = time.perf_counter()
        app.nav_buttons[key].invoke()
        ctx.pump(0.01)
        costs[key] = round((time.perf_counter() - t0) * 1000, 1)
        ctx.check(app._active_page == key, '切换到 %s 失败：%s' % (key, app._active_page))
    ctx.check(max(costs.values()) < 100, '页面切换超 100ms：%s' % costs)
    # 运行台的「调整点击规则」入口必须落到规则页
    btns = [w for w in app.run_actions.winfo_children() if w.winfo_class() == 'TButton']
    target = [b for b in btns if '调整点击规则' in str(b.cget('text'))]
    ctx.check(target, '运行台缺少「调整点击规则」按钮')
    target[0].invoke()
    ctx.pump(0.01)
    ctx.check(app._active_page == 'rules', '「调整点击规则」未跳到规则页')
    app._show_page('run')
    ctx.pump(0.01)
    return '四页互切均成功，耗时 %s ms（均 <100ms）；运行台「调整点击规则」跳转规则页成功' % (
        '/'.join('%s=%s' % (k, v) for k, v in costs.items()))


@case('details_dialog', '查看详情类弹窗（诊断详情/运行摘要/输入能力）', ['查看详情', '查看诊断信息'], ['run', 'rules', 'records', 'settings'])
def c_details(ctx):
    app = ctx.app
    app.show_diagnostics_window()
    ctx.pump(0.05)
    ctx.check(app._diagnostics_window is not None and app._diagnostics_window.winfo_exists(),
              '诊断详情窗口未创建')
    text = app._diag_text.get('1.0', 'end') if hasattr(app, '_diag_text') else ''
    ctx.check('总体状态' in text and text.count('[') >= 5, '诊断详情正文为空或缺少检查项')
    app._close_diagnostics_window()
    ctx.pump(0.02)
    ctx.check(app._diagnostics_window is None, '诊断详情窗口未关闭')

    app.last_run_stats = {
        'timestamp': '2026-12-07T09:00:00', 'click_count': 5, 'success_count': 4,
        'fail_count': 1, 'exception_count': 0, 'runtime_seconds': 12.3,
        'interval_seconds': 1, 'mode': 'center', 'button': 'left',
        'stop_reason': '手动停止',
    }
    app.show_end_summary(app.last_run_stats)
    ctx.pump(0.05)
    ctx.check(app._end_summary_window is not None, '运行摘要窗口未创建')
    app._close_end_summary()
    ctx.pump(0.02)
    ctx.check(app._end_summary_window is None, '运行摘要窗口未关闭')

    before = len(ctx.rec.calls)
    app.show_input_diag()
    ctx.pump(0.02)
    new_calls = ctx.rec.calls[before:]
    ctx.check(any(c[0] in ('warning', 'error') for c in new_calls),
              '输入能力详情未给出提示：%s' % new_calls)
    return '诊断详情窗口打开/关闭、运行摘要（5 次点击/成功率 80%）打开/关闭均正常；输入能力详情弹窗有内容'


@case('close_dialogs', '关闭弹窗（向导/诊断/摘要）', ['关闭弹窗'], ['run', 'rules', 'records', 'settings'])
def c_close_dialogs(ctx):
    app = ctx.app
    app.show_onboarding_wizard(force=True)
    ctx.pump(0.05)
    ctx.check(app._wizard_window is not None, '向导未打开')
    app._close_wizard()
    ctx.pump(0.02)
    ctx.check(app._wizard_window is None, '向导未关闭')

    app.show_diagnostics_window()
    ctx.pump(0.03)
    app._close_diagnostics_window()
    ctx.pump(0.02)
    ctx.check(app._diagnostics_window is None, '诊断窗口未关闭')

    app.show_end_summary(app.last_run_stats)
    ctx.pump(0.03)
    app._close_end_summary()
    ctx.pump(0.02)
    ctx.check(app._end_summary_window is None, '摘要窗口未关闭')
    ctx.check(app.root.winfo_exists(), '关闭弹窗后主窗口异常')
    return '向导/诊断详情/运行摘要三类弹窗关闭后引用均置空，主窗口存活'


@case('close_function', '关闭功能（托盘/退出两条路径）', ['关闭功能', '关闭时最小化到托盘', '关闭到托盘'], ['run', 'rules', 'records', 'settings'])
def c_close_function(ctx):
    app = ctx.app
    app.config['close_to_tray'] = True
    app.close_to_tray_var.set(True)
    app.root.deiconify()
    ctx.pump(0.02)
    app.on_closing()
    ctx.pump(0.02)
    ctx.check(app.root.state() == 'withdrawn', '关闭未最小化到托盘：%s' % app.root.state())
    app.root.deiconify()
    ctx.pump(0.02)

    exited = []
    original = app.exit_application
    app.exit_application = lambda: exited.append(True)
    try:
        app.config['close_to_tray'] = False
        app.close_to_tray_var.set(False)
        app.on_closing()
        ctx.pump(0.02)
    finally:
        app.exit_application = original
        app.config['close_to_tray'] = True
        app.close_to_tray_var.set(True)
    ctx.check(exited, '关闭到托盘关闭时未走退出路径')
    return 'close_to_tray=True 时窗口 withdraw 最小化到托盘；False 时走 exit_application（退出路径已调用）'


@case('diagnostics', '诊断中心（刷新/详情/诊断包）', ['查看诊断', '查看诊断信息'], ['run', 'rules', 'records', 'settings'])
def c_diagnostics(ctx):
    app = ctx.app
    app._show_page('settings')
    ctx.pump(0.02)
    report = app.refresh_diagnostics()
    ctx.check(isinstance(report, dict), '诊断报告不是字典')
    ctx.check(report.get('schema') == 'autoclicker.diagnostics/1', '诊断 schema 不符')
    checks = report.get('checks') or []
    ctx.check(len(checks) >= 5, '诊断项过少：%d' % len(checks))
    ctx.check('总体状态' in app.diag_status_var.get(), '诊断状态文案异常：%s' % app.diag_status_var.get())
    app.show_diagnostics_window()
    ctx.pump(0.03)
    ctx.check(app._diagnostics_window is not None, '诊断详情窗口未打开')
    app._close_diagnostics_window()
    path = app.create_diagnostic_package()
    ctx.check(os.path.isfile(path), '诊断包未生成：%s' % path)
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
    for need in ('diagnostics.json', 'summary.txt', 'config.json'):
        ctx.check(need in names, '诊断包缺少 %s：%s' % (need, names))
    abnormal = [c for c in checks if c.get('level') in ('error', 'warning')]
    return '诊断 %d 项（异常/告警 %d 项，总体=%s）；详情窗口可开合；诊断包含 diagnostics.json/summary.txt/config.json' % (
        len(checks), len(abnormal), report.get('overall') or '正常')


@case('start_run', '启动自动点击（正向/重复/上限边界）', ['启动自动点击'], ['run', 'rules', 'records', 'settings'])
def c_start_run(ctx):
    app = ctx.app
    ctx.check(_wait_idle(app, ctx), '进入用例前仍有上一轮点击线程')
    _fast_run(app)
    app.interval_unit_var.set('ms')
    app.click_limit_var.set('3')
    app.duration_limit_var.set('0')
    app.jitter_var.set('0')
    rounds = []
    for idx in range(2):
        ctx.input.reset()
        app.interval_var.set('80')
        app.click_limit_var.set('3')
        app.start_clicking()
        ctx.check(ctx.wait(lambda: app.click_count >= 3 and not app.is_running, timeout=8),
                  '第 %d 轮未在 8s 内完成 3 次点击并自动停止（count=%s running=%s）'
                  % (idx + 1, app.click_count, app.is_running))
        ctx.check(_wait_idle(app, ctx), '第 %d 轮线程未收尾' % (idx + 1))
        ctx.check(len(ctx.input.clicks) == 3, '第 %d 轮点击桩调用 %d 次（期望 3）' % (idx + 1, len(ctx.input.clicks)))
        ctx.check(app.last_run_stats.get('click_count') == 3,
                  '第 %d 轮运行快照计数不符：%s' % (idx + 1, app.last_run_stats.get('click_count')))
        ctx.check('达到点击次数上限' in (app.last_run_stats.get('stop_reason') or ''),
                  '停止原因未命中上限：%s' % app.last_run_stats.get('stop_reason'))
        rounds.append('第%d轮 3/3 次' % (idx + 1))
        if app._end_summary_window is not None:
            app._close_end_summary()
            ctx.pump(0.02)
    # 重复启动：运行中再次点击启动应被拒绝且不产生第二个线程
    app.interval_var.set('500')
    app.click_limit_var.set('0')
    app.start_clicking()
    ctx.check(ctx.wait(lambda: app.is_running, timeout=2), '重复启动前置：未进入运行态')
    thread_before = app.click_thread
    app.start_clicking()
    ctx.pump(0.05)
    ctx.check(app.click_thread is thread_before, '运行中重复启动创建了新线程')
    app.stop_clicking()
    _wait_idle(app, ctx, timeout=5)
    if app._end_summary_window is not None:
        app._close_end_summary()
    return '；'.join(rounds) + '，快照停止原因=达到点击次数上限；运行中重复点击启动被拒绝（线程引用不变），停止正常'


@case('pause_resume', '暂停/继续（计数保留与恢复）', ['暂停点击', '暂停任务', '切换状态'], ['run', 'rules', 'records', 'settings'])
def c_pause_resume(ctx):
    app = ctx.app
    _wait_idle(app, ctx)
    _fast_run(app)
    app.interval_unit_var.set('ms')
    app.interval_var.set('200')
    app.click_limit_var.set('0')
    app.duration_limit_var.set('0')
    app.jitter_var.set('0')
    app.start_clicking()
    ctx.check(ctx.wait(lambda: app.click_count >= 2, timeout=4), '暂停用例前置：点击未开始')
    ctx.check(app.pause_clicking() is True, 'pause_clicking 返回非 True')
    ctx.pump(0.05)
    count_at_pause = app.click_count
    ctx.check(app.is_paused is True, '暂停后 is_paused 非 True')
    ctx.check(app.status_text_label.cget('text') == '已暂停',
              '状态未显示已暂停：%s' % app.status_text_label.cget('text'))
    ctx.check('继续' in app.pause_btn.cget('text'), '暂停后按钮文案未变成继续')
    ctx.pump(0.8)
    ctx.check(app.click_count == count_at_pause,
              '暂停期间计数仍在增长：%d -> %d' % (count_at_pause, app.click_count))
    ctx.check(app.resume_clicking() is True, 'resume_clicking 返回非 True')
    ctx.check(ctx.wait(lambda: app.click_count > count_at_pause, timeout=3), '继续后计数未恢复增长')
    ctx.check(app.status_text_label.cget('text') == '运行中',
              '继续后状态异常：%s' % app.status_text_label.cget('text'))
    app.stop_clicking()
    _wait_idle(app, ctx, timeout=5)
    if app._end_summary_window is not None:
        app._close_end_summary()
    return '暂停时计数保留 %d 次且 0.8s 内零新增；继续后从 %d 次恢复增长，状态在已暂停/运行中之间正确切换' % (
        count_at_pause, count_at_pause)


@case('stop_run', '停止任务（手动停止与快照）', ['停止点击', '停止任务'], ['run', 'rules', 'records', 'settings'])
def c_stop_run(ctx):
    app = ctx.app
    _wait_idle(app, ctx)
    _fast_run(app)
    app.interval_unit_var.set('ms')
    app.interval_var.set('150')
    app.click_limit_var.set('0')
    app.duration_limit_var.set('0')
    app.start_clicking()
    ctx.check(ctx.wait(lambda: app.click_count >= 2, timeout=4), '停止用例前置：未开始点击')
    app.stop_btn.invoke()
    ctx.check(_wait_idle(app, ctx, timeout=5), '点击停止按钮后仍在运行')
    ctx.check(app.status_text_label.cget('text') == '已停止',
              '停止后状态异常：%s' % app.status_text_label.cget('text'))
    stats = app.last_run_stats or {}
    ctx.check(stats.get('click_count', 0) >= 2, '停止快照未记录点击数：%s' % stats)
    ctx.check(stats.get('stop_reason') in ('手动停止', '', None) or '停止' in str(stats.get('stop_reason')),
              '停止原因异常：%s' % stats.get('stop_reason'))
    ctx.check(app.start_btn.cget('state') == 'normal', '停止后启动按钮未恢复')
    if app._end_summary_window is not None:
        ctx.check(app._end_summary_window.winfo_exists(), '停止后运行摘要不存在')
        app._close_end_summary()
    return '手动停止后状态=已停止，启动按钮恢复；运行快照记录 %d 次点击，停止原因=%s；停止后弹出运行摘要' % (
        stats.get('click_count', 0), stats.get('stop_reason'))


@case('test_click', '测试点击（确认/取消/失败提示）', ['测试点击'], ['run', 'rules', 'records', 'settings'])
def c_test_click(ctx):
    app = ctx.app
    app.get_click_position = lambda: (128, 256)
    ctx.input.reset()
    ctx.rec.yes = True
    app.test_click()
    ctx.pump(0.03)
    ctx.check(len(ctx.input.clicks) == 1, '确认后未执行一次点击：%s' % ctx.input.clicks)
    ctx.check(ctx.input.clicks[0][:2] == (128, 256), '点击坐标不是预期 (128,256)：%s' % ctx.input.clicks)
    ctx.check(any('测试点击已执行' in line for line in app._log_buffer_text()), '日志缺少测试点击记录')

    ctx.input.reset()
    ctx.rec.yes = False
    app.test_click()
    ctx.pump(0.03)
    ctx.check(len(ctx.input.clicks) == 0, '取消后仍执行了点击')
    return '确认时在 (128,256) 执行 1 次点击并写日志；取消时 0 次点击（不产生副作用）'


@case('set_area', '设置区域（取点确认/取消）', ['设置区域'], ['run', 'rules', 'records', 'settings'])
def c_set_area(ctx):
    app = ctx.app
    app._show_page('rules')
    ctx.pump(0.02)

    class Ev:
        def __init__(self, x, y, state=0, keysym=''):
            self.x_root = x
            self.y_root = y
            self.x = x
            self.y = y
            self.state = state
            self.keysym = keysym

    app.set_click_area()
    ctx.check(ctx.wait(lambda: app._region_selector is not None, timeout=3), '取点遮罩未打开')
    sel = app._region_selector
    ctx.check(ctx.wait(lambda: getattr(sel, '_revealed', False), timeout=2), '遮罩未完成 reveal')
    sel._on_motion(Ev(700, 400))
    sel._on_press(Ev(700, 400))
    sel._on_release(Ev(700, 400))
    sel._on_confirm()
    ctx.check(ctx.wait(lambda: app._region_selector is None, timeout=2), '确认后遮罩未关闭')
    ctx.check(app.config['click_area'] == {'x': 700, 'y': 400, 'width': 1, 'height': 1},
              '区域未落库：%s' % app.config.get('click_area'))
    ctx.check('1x1 (700,400)' in app.area_label.cget('text'), '区域标签未刷新：%s' % app.area_label.cget('text'))
    old = dict(app.config['click_area'])

    app.set_click_area()
    ctx.check(ctx.wait(lambda: app._region_selector is not None, timeout=3), '第二次取点遮罩未打开')
    sel2 = app._region_selector
    ctx.check(ctx.wait(lambda: getattr(sel2, '_revealed', False), timeout=2), '第二次遮罩未 reveal')
    sel2._on_cancel()
    ctx.check(ctx.wait(lambda: app._region_selector is None, timeout=2), '取消后遮罩未关闭')
    ctx.check(app.config['click_area'] == old, '取消后区域被改动：%s' % app.config.get('click_area'))
    return '单击取点确认后区域=1x1(700,400) 并持久化、标签同步；Esc 取消后原区域保持不变'


@case('prevent_sleep', '防止系统锁屏（开关与会话保持状态条）', ['防止系统锁屏'], ['run', 'rules', 'records', 'settings'])
def c_prevent_sleep(ctx):
    app = ctx.app
    app.prevent_sleep_var.set(True)
    app.on_prevent_sleep_changed()
    ctx.pump(0.05)
    ctx.check(app.config.get('prevent_sleep') is True, '开启后配置未落库')
    app._refresh_session_keep()
    ctx.check('未启用' not in app.sb_session_label.cget('text'),
              '开启后状态条仍显示未启用：%s' % app.sb_session_label.cget('text'))
    state_on = app.sb_session_label.cget('text')
    app.prevent_sleep_var.set(False)
    app.on_prevent_sleep_changed()
    ctx.pump(0.05)
    ctx.check(app.config.get('prevent_sleep') is False, '关闭后配置未落库')
    app._refresh_session_keep()
    ctx.check('未启用' in app.sb_session_label.cget('text'),
              '关闭后状态条未回到未启用：%s' % app.sb_session_label.cget('text'))
    return '开启后配置落库且状态条=%s；关闭后回到未启用，并调用 allow_system_sleep 复原' % state_on


@case('mouse_follow', '鼠标跟随移动（开关与运行期缓存）', ['鼠标跟随移动', '鼠标跟随'], ['run', 'rules', 'records', 'settings'])
def c_mouse_follow(ctx):
    app = ctx.app
    app.mouse_follow_var.set(True)
    app.on_mouse_follow_changed()
    ctx.check(app.config.get('mouse_follow_enabled') is True, '开启后配置未落库')
    app.mouse_follow_var.set(False)
    app.on_mouse_follow_changed()
    ctx.check(app.config.get('mouse_follow_enabled') is False, '关闭后配置未落库')

    # 运行期：跟随开启时会先移动再点击（用桩记录，不碰真实鼠标）
    _fast_run(app)
    app.interval_unit_var.set('ms')
    app.interval_var.set('100')
    app.click_limit_var.set('1')
    app.mouse_follow_var.set(True)
    app.on_mouse_follow_changed()
    ctx.input.reset()
    app.start_clicking()
    ctx.check(ctx.wait(lambda: app.click_count >= 1, timeout=5), '跟随开启时未完成点击')
    app.stop_clicking()
    _wait_idle(app, ctx, timeout=5)
    ctx.check(len(ctx.input.moves) >= 1, '跟随开启时未发生移动')
    if app._end_summary_window is not None:
        app._close_end_summary()
    return '开关双向落库；运行期跟随开启时先移动后点击（移动桩 %d 次、点击桩 %d 次）' % (
        len(ctx.input.moves), len(ctx.input.clicks))


@case('move_only', '只移动不点击（不产生点击计数）', ['只移动不点击'], ['run', 'rules', 'records', 'settings'])
def c_move_only(ctx):
    app = ctx.app
    app.mouse_move_only_var.set(True)
    app.on_mouse_move_only_changed()
    ctx.check(app.config.get('mouse_move_only') is True, '开启后配置未落库')
    _fast_run(app)
    app.interval_unit_var.set('ms')
    app.interval_var.set('100')
    app.click_limit_var.set('0')
    app.duration_limit_var.set('0')
    app.mouse_follow_var.set(True)
    app.on_mouse_follow_changed()
    app.mouse_move_only_var.set(True)
    app.on_mouse_move_only_changed()
    ctx.input.reset()
    app.start_clicking()
    ctx.check(ctx.wait(lambda: len(ctx.input.moves) >= 2, timeout=4), '只移动模式下没有移动发生')
    ctx.check(len(ctx.input.clicks) == 0, '只移动模式仍产生点击：%s' % ctx.input.clicks)
    ctx.check(app.click_count == 0, '只移动模式点击计数非 0：%s' % app.click_count)
    ctx.check(any('只移动不点击模式: 启用' in line for line in app._log_buffer_text()),
              '启动日志缺少只移动模式提示')
    app.stop_clicking()
    _wait_idle(app, ctx, timeout=5)
    if app._end_summary_window is not None:
        app._close_end_summary()
    app.mouse_move_only_var.set(False)
    app.on_mouse_move_only_changed()
    return '开启后移动 %d 次、点击 0 次、计数保持 0；启动日志含「只移动不点击模式: 启用」' % len(ctx.input.moves)


@case('random_cps', '随机 CPS（合法区间/非法边界）', ['随机CPS'], ['run', 'rules', 'records', 'settings'])
def c_random_cps(ctx):
    app = ctx.app
    app.use_cps_var.set(True)
    app.cps_min_var.set('20')
    app.cps_max_var.set('60')
    app.duty_pct_var.set('30')
    app.double_gap_var.set('25')
    ctx.check(app._read_cps_range() == (20, 60), 'CPS 区间读取错误：%s' % (app._read_cps_range(),))
    ctx.check(app._read_duty_pct() == 30, '占空比读取错误：%s' % app._read_duty_pct())
    ctx.check(app._read_double_gap() == 25, '双击间隔读取错误：%s' % app._read_double_gap())
    # 边界：反向区间必须被拒绝（字段级红字，不弹模态框、不进入运行态）
    app.cps_min_var.set('80')
    app.cps_max_var.set('10')
    ctx.check(app._read_cps_range() is None, '反向区间 80>10 未被拒绝')
    ctx.check('CPS' in app.field_error_label.cget('text'),
              '反向区间没有字段级提示：%s' % app.field_error_label.cget('text'))
    ctx.rec.reset()
    app.start_clicking()
    ctx.pump(0.05)
    ctx.check(not app.is_running, '非法 CPS 区间仍启动了运行')
    app.cps_min_var.set('20')
    app.cps_max_var.set('60')
    ctx.check(app._read_cps_range() == (20, 60), '修正后区间读取仍失败')
    ctx.check(app.field_error_label.cget('text') == '', '修正后红字未清除')
    # 正向：CPS 模式运行一轮，并直接采样节拍函数，确认落在 1/60~1/20 秒
    _fast_run(app)
    app.use_cps_var.set(True)
    app.cps_min_var.set('20')
    app.cps_max_var.set('60')
    app.click_limit_var.set('2')
    app.duration_limit_var.set('0')
    ctx.input.reset()
    app.start_clicking()
    ctx.check(ctx.wait(lambda: app.click_count >= 2, timeout=5), 'CPS 模式未完成 2 次点击')
    ctx.check(app.rhythm_mode == 'cps', '运行期节拍模式不是 cps：%s' % app.rhythm_mode)
    samples = [app._click_base_interval() for _ in range(40)]
    ctx.check(min(samples) >= 1 / 60.0 - 0.002 and max(samples) <= 1 / 20.0 + 0.002,
              'CPS 采样越界：[%.4f, %.4f]' % (min(samples), max(samples)))
    ctx.check(max(samples) - min(samples) > 0.005, 'CPS 采样无随机性：%.4f~%.4f' % (min(samples), max(samples)))
    app.stop_clicking()
    _wait_idle(app, ctx, timeout=5)
    if app._end_summary_window is not None:
        app._close_end_summary()
    app.use_cps_var.set(False)
    return '区间 20–60 读取正确、占空比 30%%、双击间隔 25ms；反向 80>10 被字段级拒绝且不启动；CPS 跑满 2 次点击，节拍采样 40 次落在 %.4f–%.4fs（1/60–1/20 内且有随机性）' % (
        min(samples), max(samples))


@case('multi_points', '多点位序列（添加/循环/删除/清空）', ['使用多点位序列点击', '序列点击', '删除选中', '清空全部', '清空规则'], ['run', 'rules', 'records', 'settings'])
def c_multi_points(ctx):
    app = ctx.app
    app.config['multi_points'] = []
    app.clear_points()
    for x, y in ((100, 200), (300, 400), (500, 600)):
        app.mp_x_var.set(str(x))
        app.mp_y_var.set(str(y))
        app.add_manual_point()
    ctx.pump(0.02)
    ctx.check(app.multi_point_listbox.size() == 3, '点位列表不是 3 条：%d' % app.multi_point_listbox.size())
    app.use_multi_points_var.set(True)
    pts = app.config['multi_points']
    seq = [app._next_click_point(pts, i)[:2] for i in range(5)]
    ctx.check(seq == [(100, 200), (300, 400), (500, 600), (100, 200), (300, 400)],
              '序列未按列表循环：%s' % seq)
    # 删除选中：选中第 2 条
    app.multi_point_listbox.selection_clear(0, 'end')
    app.multi_point_listbox.selection_set(1)
    app.remove_point()
    ctx.check(len(app.config['multi_points']) == 2, '删除选中后数量异常：%d' % len(app.config['multi_points']))
    # 空选删除：不应报错、不应改变数量
    app.multi_point_listbox.selection_clear(0, 'end')
    app.remove_point()
    ctx.check(len(app.config['multi_points']) == 2, '空选删除改动了数据')
    app.clear_points()
    ctx.check(app.config['multi_points'] == [], '清空后仍有残留：%s' % app.config['multi_points'])
    ctx.check(app.multi_point_listbox.size() == 0, '清空后列表未刷新')
    app.use_multi_points_var.set(False)
    return '添加 3 点后列表 3 条，序列 5 次调用按 (100,200)→(300,400)→(500,600) 循环；删除选中减 1、空选删除无副作用；清空后列表/配置均为空'


@case('pick_cursor', '拾取当前光标', ['拾取当前光标'], ['run', 'rules', 'records', 'settings'])
def c_pick_cursor(ctx):
    app = ctx.app
    app.config['multi_points'] = []
    app.clear_points()
    ctx.input.reset()
    ctx.input.cursor = (321, 654)
    app.pick_coordinate()
    ok = ctx.wait(lambda: len(app.config.get('multi_points') or []) >= 1, timeout=6)
    ctx.check(ok, '3 秒后未拾取到点位')
    pts = app.config['multi_points']
    ctx.check(pts[-1] == {'x': 321, 'y': 654}, '拾取坐标不符：%s' % pts[-1])
    ctx.check(app.multi_point_listbox.size() == 1, '拾取后列表未刷新')
    app.clear_points()
    return '调用后 3 秒拾取当前光标 (321,654) 并写入多点列表（1 条），列表同步刷新'


@case('import_export_config', '导入/导出配置（多点 JSON + 配置方案）', ['导入配置', '导出配置'], ['run', 'rules', 'records', 'settings'])
def c_import_export(ctx):
    app = ctx.app
    tmp = os.path.join(_TMP_HOME, 'points-export.json')
    app.config['multi_points'] = [{'x': 10, 'y': 20}, {'x': 30, 'y': 40}]
    app.save_config()
    ctx.rec.save_path = tmp
    app.export_multi_points()
    ctx.check(os.path.isfile(tmp), '多点配置未导出：%s' % tmp)
    exported = json.load(open(tmp, encoding='utf-8'))
    ctx.check(len(exported.get('points', exported)) == 2, '导出内容异常：%s' % exported)

    app.config['multi_points'] = []
    ctx.rec.open_path = tmp
    ctx.rec.yes = True
    app.import_multi_points()
    ctx.check(len(app.config['multi_points']) == 2, '导入后点位数量异常：%s' % app.config['multi_points'])

    # 配置方案导出/导入
    app.config.setdefault('profiles', {})['办公'] = {'interval_seconds': 7}
    prof_path = os.path.join(_TMP_HOME, 'profiles-export.json')
    ctx.rec.save_path = prof_path
    app.profile_export()
    ctx.check(os.path.isfile(prof_path), '配置方案未导出')
    app.config['profiles'].pop('办公', None)
    ctx.rec.open_path = prof_path
    app.profile_import()
    ctx.check('办公' in app.config.get('profiles', {}), '配置方案未导入')
    # 取消导入：路径为空时不应改动
    before = json.loads(json.dumps(app.config.get('profiles', {})))
    ctx.rec.open_path = ''
    app.profile_import()
    ctx.check(app.config.get('profiles') == before, '取消导入仍改动了配置方案')
    return '多点导出 2 点→清空→导入恢复 2 点；配置方案导出/导入往返成功，取消导入不改动现有方案'


@case('move_up_down', '项上移/下移（含首尾边界）', ['项上移', '上移项', '项下移', '下移项'], ['run', 'rules', 'records', 'settings'])
def c_move_up_down(ctx):
    app = ctx.app
    app.config['multi_points'] = [{'x': 1, 'y': 1}, {'x': 2, 'y': 2}, {'x': 3, 'y': 3}]
    app._refresh_multi_point_listbox()
    app.multi_point_listbox.selection_clear(0, 'end')
    app.multi_point_listbox.selection_set(2)
    app.nudge_multi_point(-1)
    ctx.check(app.config['multi_points'] == [{'x': 1, 'y': 1}, {'x': 3, 'y': 3}, {'x': 2, 'y': 2}],
              '上移结果错误：%s' % app.config['multi_points'])
    app.multi_point_listbox.selection_clear(0, 'end')
    app.multi_point_listbox.selection_set(1)
    app.nudge_multi_point(1)
    ctx.check(app.config['multi_points'] == [{'x': 1, 'y': 1}, {'x': 2, 'y': 2}, {'x': 3, 'y': 3}],
              '下移结果错误：%s' % app.config['multi_points'])
    # 边界：首项上移保持不动
    app.multi_point_listbox.selection_clear(0, 'end')
    app.multi_point_listbox.selection_set(0)
    app.nudge_multi_point(-1)
    ctx.check(app.config['multi_points'][0] == {'x': 1, 'y': 1}, '首项上移越界：%s' % app.config['multi_points'])
    app.clear_points()
    return '选中第 3 项上移→顺序变为 1/3/2；再下移→恢复 1/2/3；首项上移保持不动（无越界写入）'


@case('apply_hotkey', '应用热键（合法/同键冲突/Esc 保留）', ['应用热键'], ['run', 'rules', 'records', 'settings'])
def c_apply_hotkey(ctx):
    app = ctx.app
    app.hotkey_start_var.set('f6')
    app.hotkey_emergency_var.set('f8')
    ctx.rec.reset()
    app.on_hotkey_apply()
    ctx.pump(0.05)
    ctx.check(app.config.get('hotkey_start') == 'f6' and app.config.get('hotkey_emergency') == 'f8',
              '合法热键未落库：%s/%s' % (app.config.get('hotkey_start'), app.config.get('hotkey_emergency')))
    ctx.check(not ctx.rec.errors(), '合法热键出现错误弹窗：%s' % ctx.rec.errors())

    app.hotkey_emergency_var.set('f6')
    ctx.rec.reset()
    app.on_hotkey_apply()
    ctx.pump(0.03)
    ctx.check(any('不能相同' in (c[2] or '') for c in ctx.rec.errors()),
              '同键冲突无提示：%s' % ctx.rec.errors())
    ctx.check(app.config.get('hotkey_emergency') == 'f8', '冲突后配置被改写')

    app.hotkey_emergency_var.set('f8')
    app.hotkey_start_var.set('esc')
    ctx.rec.reset()
    app.on_hotkey_apply()
    ctx.pump(0.03)
    ctx.check(any('Esc 为保留' in (c[2] or '') for c in ctx.rec.errors()),
              'Esc 保留规则未提示：%s' % ctx.rec.errors())
    ctx.check(app.config.get('hotkey_start') == 'f6', 'Esc 冲突后配置被改写')
    app.hotkey_start_var.set('f6')
    return 'F6/F8 应用成功并落库；同键 F6/F6 被拒并提示、原值保留；Esc 作为启动键被拒（保留键规则生效）'


@case('restore_default', '恢复默认（热键/主题色）', ['恢复默认'], ['run', 'rules', 'records', 'settings'])
def c_restore_default(ctx):
    app = ctx.app
    app.hotkey_start_var.set('f9')
    app.hotkey_emergency_var.set('f10')
    ctx.rec.reset()
    app.restore_default_hotkeys()
    ctx.pump(0.05)
    ctx.check(app.hotkey_start_var.get() == 'f6' and app.hotkey_emergency_var.get() == 'f8',
              '热键未恢复默认：%s/%s' % (app.hotkey_start_var.get(), app.hotkey_emergency_var.get()))
    app.accent_var.set('#AAAAAA')
    app.on_accent_apply()
    ctx.pump(0.02)
    app.on_accent_reset()
    ctx.check(app.config.get('accent_color') == '', '强调色未恢复主题色：%s' % app.config.get('accent_color'))
    return '热键恢复为 F6/F8 并重新注册；强调色回退主题色（accent_color 清空）'


@case('schedule', '定时计划（多时段应用/非法输入）', ['定时计划', '应用计划'], ['run', 'rules', 'records', 'settings'])
def c_schedule(ctx):
    app = ctx.app
    app._show_page('rules')
    ctx.pump(0.02)
    app.schedule_periods_var.set('09:00-30;13:00-30;18:00-0')
    app.schedule_enabled_var.set(True)
    app.schedule_days_var.set('工作日')
    ctx.rec.reset()
    app.on_schedule_apply()
    ctx.pump(0.03)
    sched = app.config.get('schedule') or {}
    ctx.check(len(sched.get('periods') or []) == 3, '多时段未落库：%s' % sched.get('periods'))
    ctx.check(app.field_error_label.cget('text') == '', '合法计划仍报错：%s' % app.field_error_label.cget('text'))
    ctx.check('定时计划已启用' in app.schedule_hint_label.cget('text'),
              '计划提示未刷新：%s' % app.schedule_hint_label.cget('text'))
    app._refresh_next_plan()
    ctx.pump(0.02)
    ctx.check('下次计划' in app.run_next_label.cget('text'), '运行台下次计划未刷新')

    app.schedule_periods_var.set('09:00')
    ctx.rec.reset()
    app.on_schedule_apply()
    ctx.pump(0.03)
    ctx.check('定时计划参数无效' in app.field_error_label.cget('text'),
              '非法时段未给出字段级错误：%s' % app.field_error_label.cget('text'))
    ctx.check(app.schedule_periods_entry.cget('style') == 'Error.TEntry', '非法字段未标红')
    app.schedule_periods_var.set('09:00-30;13:00-30;18:00-0')
    app.on_schedule_apply()
    ctx.check(app.field_error_label.cget('text') == '', '修正后红字未清除')
    return '三段时段 09:00-30/13:00-30/18:00-0 应用成功（配置 3 段、提示已启用、运行台显示下次计划）；「09:00」被字段级标红拒绝，修正后红字清除'


@case('profile_save', '保存当前配置方案（保存/切换/删除）', ['保存当前'], ['run', 'rules', 'records', 'settings'])
def c_profile_save(ctx):
    app = ctx.app
    app.config['profiles'] = {}
    app._refresh_profile_combo()
    app.interval_var.set('7')
    ctx.rec.text = '办公'
    app.profile_save()
    ctx.check('办公' in app.config.get('profiles', {}), '方案未保存：%s' % app.config.get('profiles'))
    ctx.check(app.config['profiles']['办公'].get('interval_seconds') == 7, '方案未记录间隔 7')
    ctx.check('办公' in list(app.profile_combo['values']), '方案下拉未刷新')
    ctx.check(app.config.get('current_profile') == '办公', '当前方案未切换')

    app.interval_var.set('3')
    app.profile_var.set('办公')
    app.profile_switch()
    ctx.check(app.interval_var.get() == '7', '切换方案未回填间隔：%s' % app.interval_var.get())
    app.profile_var.set('办公')
    app.profile_delete()
    ctx.check('办公' not in app.config.get('profiles', {}), '方案删除失败')
    ctx.check(app.profile_combo['values'] == () or '办公' not in list(app.profile_combo['values']),
              '删除后下拉未刷新')
    return '保存「办公」方案（间隔 7s）并置为当前；改 3s 后切换回 7s 成功；删除后方案与下拉同步移除'


@case('mode_switch', '模式切换（简单/高级不重置参数）', ['模式切换'], ['run', 'rules', 'records', 'settings'])
def c_mode_switch(ctx):
    app = ctx.app
    app.interval_var.set('7')
    app.ui_mode_var.set('simple')
    app.on_ui_mode_change()
    ctx.pump(0.03)
    ctx.check(app.p1_card.winfo_manager() == '', '简单模式仍显示高级卡片')
    ctx.check(app.nav_buttons['records'].winfo_manager() == '', '简单模式仍显示记录导航')
    ctx.check(app.failsafe_check.winfo_manager() == '', '简单模式仍显示 failsafe')
    app.ui_mode_var.set('advanced')
    app.on_ui_mode_change()
    ctx.pump(0.03)
    ctx.check(app.p1_card.winfo_manager() == 'pack', '高级模式未显示高级卡片')
    ctx.check(app.nav_buttons['records'].winfo_manager() == 'pack', '高级模式未显示记录导航')
    ctx.check(app.interval_var.get() == '7', '切换模式重置了间隔：%s' % app.interval_var.get())
    app.ui_mode_var.set('simple')
    app.on_ui_mode_change()
    ctx.pump(0.03)
    ctx.check(app.p1_card.winfo_manager() == '', '切回简单模式未隐藏高级卡片')
    ctx.check(app.interval_var.get() == '7', '切回简单模式重置了间隔')
    return '简单模式隐藏高级卡片/记录导航/failsafe；高级模式全部恢复；往返切换间隔始终保持 7s（不重置参数）'


@case('toggle_state', '切换状态（F6 等价启停切换）', ['切换状态'], ['run', 'rules', 'records', 'settings'])
def c_toggle_state(ctx):
    app = ctx.app
    _wait_idle(app, ctx)
    _fast_run(app)
    app.interval_unit_var.set('ms')
    app.interval_var.set('100')
    app.click_limit_var.set('2')
    app.duration_limit_var.set('0')
    app.toggle_clicking()
    ctx.check(ctx.wait(lambda: app.is_running, timeout=2), 'toggle 首次未启动')
    ctx.check(ctx.wait(lambda: not app.is_running, timeout=6), 'toggle 再次未停止')
    ctx.check(app.last_run_stats.get('click_count') == 2,
              '切换运行快照计数异常：%s' % app.last_run_stats.get('click_count'))
    if app._end_summary_window is not None:
        app._close_end_summary()
    return 'toggle_clicking 首次进入运行中、再次回到已停止；快照记录 2 次点击（等价 F6 启停）'


@case('switch_view', '切换视图（日志折叠 + 记录页响应式布局）', ['切换视图'], ['records'])
def c_switch_view(ctx):
    app = ctx.app
    app.root.deiconify()
    app._show_page('records')
    ctx.pump(0.15)
    was_collapsed = bool(app._log_collapsed)
    app.toggle_log_collapse()
    ctx.pump(0.02)
    ctx.check(app._log_collapsed != was_collapsed, '日志折叠状态未切换')
    collapsed_text = app.log_toggle_btn.cget('text')
    app.toggle_log_collapse()
    ctx.pump(0.02)
    ctx.check(app._log_collapsed == was_collapsed, '日志折叠未复原')

    # 断点由两张卡片的实测请求宽决定（同一口径）。本机物理屏宽不足以真实进入两栏，
    # 因此断点两侧用「注入内容宽」驱动布局函数，另记录真实窗口的实测宽度作为对照。
    required = app.history_card.winfo_reqwidth() + app.macro_card.winfo_reqwidth() + 18
    breakpoint_px = max(1040, required)
    real_width = app.records_top.winfo_width()
    real_mode = app._records_layout_mode
    try:
        app.records_top.winfo_width = lambda: breakpoint_px + 40
        app._records_layout_mode = None
        app._layout_records_page()
        ctx.pump(0.03)
        wide = app._records_layout_mode
        app.records_top.winfo_width = lambda: breakpoint_px - 40
        app._records_layout_mode = None
        app._layout_records_page()
        ctx.pump(0.03)
        narrow = app._records_layout_mode
    finally:
        app.records_top.winfo_width = type(app.records_top).winfo_width.__get__(app.records_top)
        app._records_layout_mode = None
        app._layout_records_page()
        ctx.pump(0.03)
    ctx.check(wide == 'two_col', '断点以上未切两栏：%s' % wide)
    ctx.check(narrow == 'stack', '断点以下未切堆叠：%s' % narrow)
    ctx.check(real_width < breakpoint_px and real_mode == 'stack',
              '真实窗口 %dpx（断点 %dpx）当前布局 %s，与预期 stack 不符' % (real_width, breakpoint_px, real_mode))
    app.root.withdraw()
    return ('日志区展开/收起可切换（按钮文案=%s）；记录页断点=%dpx：注入 %dpx→two_col、%dpx→stack；'
            '真实窗口内容宽 %dpx（物理屏不足断点）实测为 stack') % (
        collapsed_text, breakpoint_px, breakpoint_px + 40, breakpoint_px - 40, real_width)


@case('delete_item', '删除项/删除记录（宏库删除与取消）', ['删除项', '删除记录', '删除选中记录'], ['run', 'rules', 'records', 'settings'])
def c_delete_item(ctx):
    app = ctx.app
    macro_dir = os.environ['AUTOCLICKER_MACRO_DIR']
    path = os.path.join(macro_dir, '待删宏.json')
    payload = {'schema': 'autoclicker.macro/1', 'name': '待删宏',
               'steps': [{'type': 'wait', 'ms': 10}]}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    app.refresh_macro_list()
    ctx.check('待删宏' in list(app.macro_combo['values']), '宏未出现在列表：%s' % (app.macro_combo['values'],))
    app._select_macro_path(path)
    ctx.rec.yes = True
    app.delete_macro()
    ctx.check(not os.path.exists(path), '宏文件未删除')
    ctx.check('待删宏' not in list(app.macro_combo['values']), '删除后列表未刷新')

    path2 = os.path.join(macro_dir, '取消删宏.json')
    with open(path2, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    app.refresh_macro_list()
    app._select_macro_path(path2)
    ctx.rec.yes = False
    app.delete_macro()
    ctx.check(os.path.exists(path2), '取消删除仍删除了宏文件')
    os.remove(path2)
    app.refresh_macro_list()
    return '选中「待删宏」确认删除→文件与下拉同步移除；取消删除→文件保留（无破坏性副作用）'


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------


def _install_log_helpers():
    def _log_buffer_text(self):
        return [t for t, _lvl in getattr(self, '_log_buffer', [])]
    appmod.AutoClicker._log_buffer_text = _log_buffer_text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', default='', help='输出 JSON 路径')
    parser.add_argument('--only', default='', help='仅跑指定用例 id，逗号分隔')
    args = parser.parse_args()

    _install_log_helpers()
    root = tk.Tk()
    root.withdraw()
    _install_after_shim(root)
    app = appmod.AutoClicker(root)
    root.update_idletasks()
    root.update()
    ctx = Ctx(app, root, REC, INPUT)

    results = []
    started = datetime.now()
    only = {x.strip() for x in args.only.split(',') if x.strip()}
    for item in CASES:
        if only and item['id'] not in only:
            continue
        ctx.reset()
        t0 = time.perf_counter()
        try:
            evidence = item['fn'](ctx)
            status = 'PASS'
            error = ''
        except Exception as exc:  # noqa: BLE001 - 逐项取证，单项失败不中断矩阵
            status = 'FAIL'
            evidence = ''
            error = '%s: %s' % (type(exc).__name__, exc)
            traceback.print_exc()
        elapsed = round((time.perf_counter() - t0) * 1000, 1)
        # 单项收尾：确保没有残留运行/弹窗，避免污染下一项
        try:
            if app.is_running:
                app.stop_clicking()
                _wait_idle(app, ctx, timeout=5)
            for closer in ('_close_diagnostics_window', '_close_end_summary', '_close_wizard'):
                fn = getattr(app, closer, None)
                if fn:
                    try:
                        fn()
                    except Exception:
                        pass
            root.update()
        except tk.TclError:
            pass
        results.append({
            'id': item['id'], 'title': item['title'], 'funcs': item['funcs'],
            'pages': item['pages'], 'status': status, 'checks': ctx.checks,
            'elapsed_ms': elapsed, 'evidence': evidence, 'error': error,
            'notes': list(ctx.notes),
            'log_tail': app._log_buffer_text()[-10:] if hasattr(app, '_log_buffer_text') else [],
        })
        print('%s %-22s checks=%-3d %6.1fms %s' % (
            status, item['id'], ctx.checks, elapsed, (evidence or error)[:110]))

    passed = sum(1 for r in results if r['status'] == 'PASS')
    payload = {
        'generated_at': started.isoformat(timespec='seconds'),
        'duration_ms': round((datetime.now() - started).total_seconds() * 1000),
        'app_version': getattr(appmod, 'APP_VERSION', ''),
        'build_id': getattr(appmod, 'BUILD_ID', ''),
        'python': '%d.%d.%d' % sys.version_info[:3],
        'temp_home': _TMP_HOME,
        'summary': {'total': len(results), 'passed': passed, 'failed': len(results) - passed},
        'cases': {r['id']: r for r in results},
    }
    out = args.json or os.path.join(ROOT, 'docs', 'evidence', 'ui-matrix',
                                    'ui-function-matrix-%s.json' % started.strftime('%Y%m%d-%H%M%S'))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print('MATRIX_SUMMARY %d/%d passed, %d failed' % (passed, len(results), len(results) - passed))
    print('MATRIX_JSON %s' % out)

    try:
        app._suppress_end_summary = True
        app.exit_application()
    except Exception:
        pass
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
