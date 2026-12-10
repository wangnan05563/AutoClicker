# -*- coding: utf-8 -*-
"""H2 / AC-10：ttk 基底主题必须固定 clam，且 ttkbootstrap 不得参与运行时。"""
import sys
import tkinter as tk
from tkinter import ttk
import types
import unittest
from unittest import mock

import auto_clicker_py3 as app_module


class ThemePinRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except tk.TclError as exc:
            raise unittest.SkipTest('无可用 Tk 显示：%s' % exc)
        cls.app = object.__new__(app_module.AutoClicker)
        cls.app.root = cls.root
        cls.app.config = {'theme_pack': 'light'}
        cls.app._ttk_base_theme = None
        cls.app._ttkb_style = 'sentinel'

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except Exception:
            pass

    def test_init_theme_pins_clam_without_ttkbootstrap(self):
        class ForbiddenStyle:
            def __init__(self, *args, **kwargs):
                raise AssertionError('ttkbootstrap.Style 不应被构造')

        fake = types.ModuleType('ttkbootstrap')
        fake.Style = ForbiddenStyle
        with mock.patch.dict(sys.modules, {'ttkbootstrap': fake}):
            self.app._init_theme()
        self.assertIsNone(self.app._ttkb_style)
        self.assertEqual(ttk.Style(self.root).theme_use(), 'clam')

    def test_pin_repairs_externally_changed_theme(self):
        style = ttk.Style(self.root)
        style.theme_use('alt')
        self.app._pin_ttk_base_theme()
        self.assertEqual(style.theme_use(), 'clam')

    def test_make_icon_reuses_same_photoimage(self):
        icon1 = self.app.make_icon('play', 20, '#ffffff')
        if icon1 is None:
            raise unittest.SkipTest('PIL/ImageTk 不可用')
        icon2 = self.app.make_icon('play', 20, '#ffffff')
        self.assertIs(icon1, icon2)


class ThemeRuntimeSafetyTests(unittest.TestCase):
    """回归：主题轮询不得无变化重建，图标不得先释放后配置。"""

    def _new_app(self):
        app = object.__new__(app_module.AutoClicker)
        app._icons_ready = True
        app._shade = lambda color: color
        app.log_message = lambda *args, **kwargs: None
        app._icon_play = 'old-play'
        app._icon_stop = 'old-stop'
        app._icon_target = 'old-target'
        app.make_icon = lambda kind, size, color: 'new-' + kind
        return app

    def test_button_configure_before_old_icon_reference_dropped(self):
        app = self._new_app()
        observations = []

        class FakeButton:
            def __init__(self, icon_attr):
                self.icon_attr = icon_attr

            def configure(self, **kwargs):
                if 'image' in kwargs:
                    observations.append(
                        (self.icon_attr, getattr(app, self.icon_attr), kwargs['image']))

        app.start_btn = FakeButton('_icon_play')
        app.stop_btn = FakeButton('_icon_stop')
        app.test_btn = FakeButton('_icon_target')
        pal = {
            'success': '#00aa00', 'danger': '#cc0000', 'primary': '#0066cc',
            'on_success': '#ffffff', 'on_danger': '#ffffff',
            'on_primary': '#ffffff',
        }
        app._recolor_action_buttons(pal)

        self.assertEqual(len(observations), 3)
        old_values = {
            '_icon_play': 'old-play',
            '_icon_stop': 'old-stop',
            '_icon_target': 'old-target',
        }
        kinds = {
            '_icon_play': 'play',
            '_icon_stop': 'stop',
            # T08731：测试点击语义为手形点按，不再是旧 target 图标
            '_icon_target': 'touch_app',
        }
        for icon_attr, old, _new in observations:
            # configure 执行时，旧的 Python 引用仍然存在；执行后才替换。
            self.assertEqual(old, old_values[icon_attr])
            self.assertEqual(getattr(app, icon_attr), 'new-' + kinds[icon_attr])

    def test_button_color_tcl_error_does_not_abort_icon_update(self):
        app = self._new_app()
        observations = []

        class FakeButton:
            def __init__(self, icon_attr, fail_color=False):
                self.icon_attr = icon_attr
                self.fail_color = fail_color

            def configure(self, **kwargs):
                if self.fail_color and 'image' not in kwargs:
                    raise tk.TclError('button destroyed')
                if 'image' in kwargs:
                    observations.append(
                        (self.icon_attr, getattr(app, self.icon_attr), kwargs['image']))

        app.start_btn = FakeButton('_icon_play', fail_color=True)
        app.stop_btn = FakeButton('_icon_stop')
        app.test_btn = FakeButton('_icon_target')
        pal = {
            'success': '#00aa00', 'danger': '#cc0000', 'primary': '#0066cc',
            'warning': '#cc8800', 'muted': '#888888',
            'on_success': '#ffffff', 'on_danger': '#ffffff',
            'on_primary': '#ffffff',
        }
        app._recolor_action_buttons(pal)

        # 一个按钮颜色配置抛 TclError 时，图标更新仍应完成。
        self.assertIn('start_btn', app._theme_button_errors)
        self.assertEqual(len(observations), 3)

    def test_apply_theme_returns_false_on_resolve_error(self):
        app = object.__new__(app_module.AutoClicker)
        app.log_message = lambda *args, **kwargs: None
        app._resolve_palette = mock.Mock(side_effect=RuntimeError('bad palette'))

        self.assertFalse(app._apply_theme())

    def test_load_action_icons_rolls_back_flag_on_failure(self):
        app = object.__new__(app_module.AutoClicker)
        app._icons_ready = False
        app._current_palette = {}
        app.log_message = lambda *args, **kwargs: None
        app._recolor_action_buttons = mock.Mock(side_effect=RuntimeError('boom'))

        app._load_action_icons()
        self.assertFalse(app._icons_ready)

    def test_system_theme_poll_applies_only_when_theme_changes(self):
        class FakeRoot:
            def __init__(self):
                self.after_calls = []
                self.cancelled = []
                self._job = 0

            def after(self, ms, callback):
                self._job += 1
                self.after_calls.append((ms, callback))
                return 'job-%d' % self._job

            def after_cancel(self, job):
                self.cancelled.append(job)

        app = object.__new__(app_module.AutoClicker)
        app.root = FakeRoot()
        app.theme_mode = 'system'
        app._last_system_dark = False
        app._system_theme_after_id = None
        app._system_is_dark = lambda: False
        app._apply_theme = mock.Mock()

        app._poll_system_theme()
        app._apply_theme.assert_not_called()
        self.assertEqual(app.root.after_calls[-1][0], 5000)

        app._system_is_dark = lambda: True
        app._poll_system_theme()
        app._apply_theme.assert_called_once()

        app._poll_system_theme()
        self.assertEqual(app._apply_theme.call_count, 1)

    def test_system_theme_poll_reschedules_after_apply_error(self):
        class FakeRoot:
            def __init__(self):
                self.after_calls = []

            def after(self, ms, callback):
                self.after_calls.append((ms, callback))
                return 'job'

            def after_cancel(self, job):
                pass

        app = object.__new__(app_module.AutoClicker)
        app.root = FakeRoot()
        app.theme_mode = 'system'
        app._last_system_dark = False
        app._system_theme_after_id = None
        app._system_is_dark = lambda: True
        app._apply_theme = mock.Mock(return_value=False)

        app._poll_system_theme()
        self.assertTrue(app.root.after_calls)
        self.assertEqual(app.root.after_calls[-1][0], 5000)
        # 应用失败不提交基线，下一次轮询必须再次尝试。
        self.assertFalse(app._last_system_dark)
        app._poll_system_theme()
        self.assertEqual(app._apply_theme.call_count, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
