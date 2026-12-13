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
    """回归：主题切换只更新语义色，不再走旧 make_icon 双管线。"""

    def _new_app(self):
        app = object.__new__(app_module.AutoClicker)
        app._shade = lambda color: color + '-active'
        app.log_message = lambda *args, **kwargs: None
        app._theme_button_errors = []
        app._theme_button_error = lambda attr, exc: app._theme_button_errors.append((attr, exc))
        app.make_icon = mock.Mock(side_effect=AssertionError('不应再调用 make_icon 设置按钮图标'))
        return app

    @staticmethod
    def _palette():
        return {
            'success': '#00aa00', 'danger': '#cc0000', 'primary': '#0066cc',
            'warning': '#cc8800', 'muted': '#888888',
            'on_success': '#ffffff', 'on_danger': '#ffffff',
            'on_warning': '#ffffff', 'on_primary': '#ffffff', 'on_muted': '#ffffff',
        }

    def test_recolor_sets_semantic_colors_without_touching_image(self):
        app = self._new_app()
        observations = []

        class FakeButton:
            def __init__(self):
                self.kwargs = None

            def configure(self, **kwargs):
                self.kwargs = kwargs
                observations.append(kwargs)

        for attr in ('start_btn', 'stop_btn', 'pause_btn', 'test_btn', 'set_area_btn'):
            setattr(app, attr, FakeButton())
        controller = mock.Mock()
        controller.describe.return_value = {'icon': 'play_arrow'}
        app._icon_ui = controller

        app._recolor_action_buttons(self._palette())

        self.assertEqual(len(observations), 5)
        for kwargs in observations:
            self.assertIn('bg', kwargs)
            self.assertIn('activebackground', kwargs)
            self.assertIn('fg', kwargs)
            self.assertIn('activeforeground', kwargs)
            self.assertNotIn('image', kwargs)  # 图标统一由 ButtonIconController 负责
        self.assertEqual(controller.set_soft_base_colors.call_count, 5)
        app.make_icon.assert_not_called()
        self.assertFalse(app._theme_button_errors)

    def test_recolor_continues_when_one_button_raises(self):
        app = self._new_app()

        class FakeButton:
            def __init__(self, fail=False):
                self.fail = fail

            def configure(self, **kwargs):
                if self.fail:
                    raise tk.TclError('button destroyed')

        app.start_btn = FakeButton(fail=True)
        for attr in ('stop_btn', 'pause_btn', 'test_btn', 'set_area_btn'):
            setattr(app, attr, FakeButton())
        app._icon_ui = mock.Mock()
        app._icon_ui.describe.return_value = {'icon': 'stop'}

        app._recolor_action_buttons(self._palette())

        self.assertEqual(len(app._theme_button_errors), 1)
        self.assertEqual(app._theme_button_errors[0][0], 'start_btn')
        self.assertEqual(app._icon_ui.set_soft_base_colors.call_count, 4)
        app.make_icon.assert_not_called()

    def test_recolor_without_icon_controller_still_colors_buttons(self):
        app = self._new_app()
        app._icon_ui = None
        app.start_btn = mock.Mock()

        app._recolor_action_buttons(self._palette())

        app.start_btn.configure.assert_called_once()
        self.assertNotIn('image', app.start_btn.configure.call_args.kwargs)
        app.make_icon.assert_not_called()

    def test_apply_theme_returns_false_on_resolve_error(self):
        app = object.__new__(app_module.AutoClicker)
        app.log_message = lambda *args, **kwargs: None
        app._resolve_palette = mock.Mock(side_effect=RuntimeError('bad palette'))

        self.assertFalse(app._apply_theme())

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
