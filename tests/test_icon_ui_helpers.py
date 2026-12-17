# -*- coding: utf-8 -*-
"""单元测试：icon_ui.configure 包装与参数解析辅助函数（无 GUI 依赖）。"""
import unittest
from types import SimpleNamespace

from auto_clicker_layers import icon_ui


class _FakeWidget:
    """仅记录 configure 调用的假控件。"""

    def __init__(self):
        self.calls = []

    def configure(self, *args, **kwargs):
        self.calls.append((args, dict(kwargs)))
        return 'ok'


def _make_controller():
    controller = object.__new__(icon_ui.ButtonIconController)
    controller._originals = {}
    controller._entries = {}
    controller.events = []
    controller.respec = lambda widget: controller.events.append(('respec', widget))
    controller.refresh = lambda widget: controller.events.append(('refresh', widget))
    controller._apply_soft_state = lambda widget, disabled: controller.events.append(
        ('soft', widget, disabled))
    return controller


def _make_entry(soft=True, soft_disabled=False):
    return SimpleNamespace(
        soft=soft,
        soft_disabled=soft_disabled,
        normal_bg=None,
        normal_active_bg=None,
        normal_fg=None,
        normal_cursor=None,
    )


class ExtractSoftStateTests(unittest.TestCase):
    def test_kwargs_state_is_popped(self):
        kwargs = {'state': 'disabled', 'text': '确定'}
        soft_state, args = icon_ui._extract_soft_state((), kwargs)
        self.assertEqual(soft_state, 'disabled')
        self.assertEqual(args, ())
        self.assertNotIn('state', kwargs)

    def test_dict_arg_state_is_popped(self):
        kwargs = {}
        soft_state, args = icon_ui._extract_soft_state(
            ({'state': 'normal', 'text': '确定'},), kwargs)
        self.assertEqual(soft_state, 'normal')
        self.assertEqual(args, ({'text': '确定'},))

    def test_positional_state_pair_is_consumed(self):
        soft_state, args = icon_ui._extract_soft_state(
            ('state', 'disabled', 'extra'), {})
        self.assertEqual(soft_state, 'disabled')
        self.assertEqual(args, ('extra',))

    def test_without_state_keeps_args(self):
        original = ({'text': '开始'},)
        soft_state, args = icon_ui._extract_soft_state(original, {})
        self.assertIsNone(soft_state)
        self.assertEqual(args, original)


class ConfigureArgsHaveTextTests(unittest.TestCase):
    def test_text_in_kwargs(self):
        self.assertTrue(icon_ui._configure_args_have_text((), {'text': '暂停'}))

    def test_empty_args(self):
        self.assertFalse(icon_ui._configure_args_have_text((), {}))

    def test_text_in_dict_arg(self):
        self.assertTrue(icon_ui._configure_args_have_text(({'text': '继续'},), {}))
        self.assertFalse(icon_ui._configure_args_have_text(({'bg': '#fff'},), {}))

    def test_positional_key(self):
        self.assertTrue(icon_ui._configure_args_have_text(('text', '完成'), {}))
        self.assertFalse(icon_ui._configure_args_have_text(('bg', '#fff'), {}))


class SyncEntrySoftColorsTests(unittest.TestCase):
    def test_all_options_are_cached(self):
        entry = _make_entry()
        icon_ui._sync_entry_soft_colors(entry, {
            'bg': '#f5f5f5',
            'activebackground': '#e0e0e0',
            'fg': '#222222',
            'cursor': 'hand2',
        })
        self.assertEqual(entry.normal_bg, '#f5f5f5')
        self.assertEqual(entry.normal_active_bg, '#e0e0e0')
        self.assertEqual(entry.normal_fg, '#222222')
        self.assertEqual(entry.normal_cursor, 'hand2')

    def test_unrelated_options_are_ignored(self):
        entry = _make_entry()
        icon_ui._sync_entry_soft_colors(entry, {'text': '确定'})
        self.assertIsNone(entry.normal_bg)
        self.assertIsNone(entry.normal_active_bg)
        self.assertIsNone(entry.normal_fg)
        self.assertIsNone(entry.normal_cursor)


class RefreshAfterConfigureTests(unittest.TestCase):
    def test_soft_state_with_text_respecs_and_applies_state(self):
        controller = _make_controller()
        controller._refresh_after_configure('w', (), {'text': '暂停'}, 'disabled')
        self.assertEqual(controller.events, [('respec', 'w'), ('soft', 'w', True)])

    def test_soft_state_without_text_only_applies_state(self):
        controller = _make_controller()
        controller._refresh_after_configure('w', (), {}, 'normal')
        self.assertEqual(controller.events, [('soft', 'w', False)])

    def test_soft_state_zero_is_disabled(self):
        controller = _make_controller()
        controller._refresh_after_configure('w', ({'text': '开始'},), {}, 0)
        self.assertEqual(controller.events, [('respec', 'w'), ('soft', 'w', True)])

    def test_text_change_respecs(self):
        controller = _make_controller()
        controller._refresh_after_configure('w', ('text', '停止'), {}, None)
        self.assertEqual(controller.events, [('respec', 'w')])

    def test_state_change_refreshes(self):
        controller = _make_controller()
        controller._refresh_after_configure('w', (), {'state': 'normal'}, None)
        self.assertEqual(controller.events, [('refresh', 'w')])

    def test_unrelated_change_is_ignored(self):
        controller = _make_controller()
        controller._refresh_after_configure('w', ({'bg': '#000'},), {}, None)
        self.assertEqual(controller.events, [])


class WrapConfigureTests(unittest.TestCase):
    def test_text_update_respecs_and_keeps_original_behavior(self):
        controller = _make_controller()
        widget = _FakeWidget()
        controller._wrap_configure(widget)
        self.assertEqual(widget.config, widget.configure)
        result = widget.configure(text='开始')
        self.assertEqual(result, 'ok')
        self.assertEqual(widget.calls[-1], ((), {'text': '开始'}))
        self.assertEqual(controller.events, [('respec', widget)])
        # 幂等：重复包装不会再次替换
        wrapped = widget.configure
        controller._wrap_configure(widget)
        self.assertEqual(widget.configure, wrapped)

    def test_soft_button_state_is_intercepted(self):
        controller = _make_controller()
        widget = _FakeWidget()
        entry = _make_entry()
        controller._entries[widget] = entry
        controller._wrap_configure(widget)
        widget.configure(text='暂停', state='disabled', bg='#f5f5f5')
        # state 被拦截不传给原始 configure，颜色同步写入缓存
        self.assertEqual(widget.calls[-1], ((), {'text': '暂停', 'bg': '#f5f5f5'}))
        self.assertEqual(entry.normal_bg, '#f5f5f5')
        self.assertEqual(controller.events, [('respec', widget), ('soft', widget, True)])

    def test_soft_button_positional_dict_state(self):
        controller = _make_controller()
        widget = _FakeWidget()
        controller._entries[widget] = _make_entry()
        controller._wrap_configure(widget)
        widget.configure({'text': '继续', 'state': 'normal'})
        self.assertEqual(widget.calls[-1], (({'text': '继续'},), {}))
        self.assertEqual(controller.events, [('respec', widget), ('soft', widget, False)])

    def test_soft_button_pair_state(self):
        controller = _make_controller()
        widget = _FakeWidget()
        controller._entries[widget] = _make_entry()
        controller._wrap_configure(widget)
        widget.configure('state', 'disabled')
        self.assertEqual(widget.calls[-1], ((), {}))
        self.assertEqual(controller.events, [('soft', widget, True)])


if __name__ == '__main__':
    unittest.main(verbosity=2)