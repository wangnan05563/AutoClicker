# -*- coding: utf-8 -*-
"""T06151 热键解析与探测单测。"""
import os
import queue
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auto_clicker_layers import hotkey


class HotkeyTests(unittest.TestCase):
    def test_parse_common(self):
        self.assertEqual(hotkey.parse_hotkey('Ctrl+Alt+K')[:2],
                         (hotkey.MOD_CTRL | hotkey.MOD_ALT, ord('K')))
        self.assertEqual(hotkey.parse_hotkey('f6')[:2], (0, 0x75))
        self.assertEqual(hotkey.parse_hotkey('shift+f12')[:2],
                         (hotkey.MOD_SHIFT, 0x70 + 11))

    def test_parse_invalid(self):
        for value in ('', 'ctrl+', 'ctrl+alt+a+b', 'ctrl+unknown'):
            _, _, _, error = hotkey.parse_hotkey(value)
            self.assertTrue(error, value)

    def test_shifted_symbols_add_shift(self):
        mods, vk, normalized, error = hotkey.parse_hotkey('Ctrl++')
        self.assertEqual(error, '')
        self.assertEqual(mods, hotkey.MOD_CTRL | hotkey.MOD_SHIFT)
        self.assertEqual(vk, 0xBB)
        self.assertEqual(normalized, 'ctrl+plus')
        mods, vk, _, error = hotkey.parse_hotkey('Ctrl+colon')
        self.assertEqual(error, '')
        self.assertEqual(mods, hotkey.MOD_CTRL | hotkey.MOD_SHIFT)
        self.assertEqual(vk, 0xBA)

    def test_probe_returns_tuple_and_does_not_claim(self):
        occupied, reason = hotkey.probe_windows_hotkey('ctrl+alt+k')
        self.assertIsInstance(occupied, bool)
        self.assertIsInstance(reason, str)
        # 探测失败不应阻断应用；仅冲突时 occupied=True
        if occupied:
            self.assertIn('占用', reason)

    def test_probe_invalid_hotkey(self):
        occupied, reason = hotkey.probe_windows_hotkey('ctrl+')
        self.assertFalse(occupied)
        self.assertTrue(reason)


class CoreHotkeyAnnotationTests(unittest.TestCase):
    """AC-03：注册失败信息必须指出是哪个键，供设置页与诊断中心展示。"""

    class _Kb:
        def __init__(self, failing):
            self.failing = failing

        def add_hotkey(self, key, action):
            if key == self.failing:
                raise RuntimeError('组合键已被其他程序占用（WinError 1409）')

    def _app(self):
        import auto_clicker_py3 as app_module
        app = object.__new__(app_module.AutoClicker)
        app._hotkey_queue = queue.Queue()
        app._hk_keys = []
        return app

    def test_start_key_failure_names_key(self):
        app = self._app()
        with self.assertRaises(RuntimeError) as ctx:
            app._register_core_hotkeys(self._Kb('f6'), 'f6', 'f8')
        self.assertIn('启动键 f6', str(ctx.exception))
        self.assertIn('WinError 1409', str(ctx.exception))
        self.assertEqual(app._hk_keys, [])

    def test_emergency_key_failure_names_key(self):
        app = self._app()
        with self.assertRaises(RuntimeError) as ctx:
            app._register_core_hotkeys(self._Kb('f8'), 'f6', 'f8')
        self.assertIn('紧急停止键 f8', str(ctx.exception))
        # 失败时函数内回滚：已注册的 f6 也必须注销并从记账里移除，避免界面上仍显示为已注册。
        self.assertEqual(app._hk_keys, [])

    def test_success_keeps_key_order(self):
        app = self._app()
        reserved = app._register_core_hotkeys(self._Kb(''), 'f6', 'f8')
        self.assertEqual(app._hk_keys, ['f6', 'f8', 'esc'])
        self.assertEqual(reserved, {'f6', 'f8', 'esc'})


if __name__ == '__main__':
    unittest.main()
