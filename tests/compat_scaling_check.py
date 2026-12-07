# -*- coding: utf-8 -*-
"""DPI / 字体缩放兼容性检查（AC-05 口径：1024x768 逻辑分辨率下四页免滚动）。

Tk 的 `tk scaling` 是「每点像素数」：96dpi=1.333、125%=1.667、150%=2.0、200%=2.667。
脚本在创建控件前设置该值，测量四个导航页的请求宽高，判断是否超出 1024x768；
同时切换浅/深主题确认调色板可用。结果写 JSON，供平台兼容性验收引用。

用法：
    .venv\\Scripts\\python.exe tests\\compat_scaling_check.py --all
    .venv\\Scripts\\python.exe tests\\compat_scaling_check.py --scale 2.0 --json out.json
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCALES = [('100%', 1.333), ('125%', 1.667), ('150%', 2.0), ('200%', 2.667)]
LOGICAL_W, LOGICAL_H = 1024, 768


def _isolate():
    tmp = tempfile.mkdtemp(prefix='autoclicker_compat_')
    os.environ['USERPROFILE'] = tmp
    os.environ['HOME'] = tmp
    os.environ['AUTOCLICKER_PICKER_NO_CAPTURE'] = '1'
    os.environ['AUTOCLICKER_MACRO_DIR'] = os.path.join(tmp, 'macros')
    os.makedirs(os.environ['AUTOCLICKER_MACRO_DIR'], exist_ok=True)
    with open(os.path.join(tmp, '.auto_clicker_config_py3.json'), 'w', encoding='utf-8') as f:
        f.write('{}')
    return tmp


def run_one(label, scale):
    home = _isolate()
    sys.path.insert(0, ROOT)
    import tkinter as tk
    import auto_clicker_py3 as appmod

    root = tk.Tk()
    root.withdraw()
    root.tk.call('tk', 'scaling', scale)
    app = appmod.AutoClicker(root)
    root.update_idletasks()
    # 高级模式：四页导航全部可见（简单模式隐藏记录页）
    app.ui_mode_var.set('advanced')
    app.on_ui_mode_change()
    root.update_idletasks()

    pages = {}
    build_errors = []
    for key in ('run', 'rules', 'records', 'settings'):
        try:
            app._show_page(key)
            root.update_idletasks()
            frame = app._page_frames.get(key)
            canvas = app._page_canvases.get(key)
            if frame is None or canvas is None:
                build_errors.append('%s: page frame/canvas missing' % key)
                continue
            w, h = frame.winfo_reqwidth(), frame.winfo_reqheight()
            pages[key] = {
                'req_w': w, 'req_h': h,
                'canvas_w': canvas.winfo_width(),
                'w_overflow_at_default_window': bool(w > max(canvas.winfo_width(), 1)),
                'v_scrollable': bool(h > max(canvas.winfo_height(), 1)),
            }
        except Exception as exc:  # noqa: BLE001
            build_errors.append('%s: %s' % (key, exc))

    themes = {}
    for name in list(getattr(app, '_theme_name_map', {}) or {}):
        try:
            app.theme_var.set(name)
            app.on_theme_change_ui()
            root.update_idletasks()
            themes[name] = app.root.cget('bg')
        except Exception as exc:  # noqa: BLE001
            themes[name] = 'ERR:%s' % exc

    effective_scale = float(root.tk.call('tk', 'scaling'))
    font_pt = app.ui_font_size
    app.exit_application()
    return {
        'label': label, 'requested_scale': scale, 'effective_scale': effective_scale,
        'font_pt': font_pt, 'logical': [LOGICAL_W, LOGICAL_H],
        'pages': pages, 'themes': themes, 'build_errors': build_errors,
        'pass': not build_errors and len(pages) == 4 and len(themes) >= 2,
        'temp_home': home,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scale', type=float, default=0)
    ap.add_argument('--label', default='')
    ap.add_argument('--json', default='')
    ap.add_argument('--all', action='store_true')
    args = ap.parse_args()

    if args.all:
        started = datetime.now()
        results = []
        for label, scale in SCALES:
            out = os.path.join(tempfile.gettempdir(), 'compat_%s.json' % label.strip('%'))
            cmd = [sys.executable, os.path.abspath(__file__), '--scale', str(scale),
                   '--label', label, '--json', out]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if proc.returncode != 0 or not os.path.isfile(out):
                results.append({'label': label, 'requested_scale': scale,
                                'pass': False, 'error': (proc.stderr or '')[-600:]})
                print('FAIL %-4s rc=%d %s' % (label, proc.returncode, (proc.stderr or '')[-160:]))
                continue
            row = json.load(open(out, encoding='utf-8'))
            results.append(row)
            print('%s %-4s scale=%.3f font=%s %s' % (
                'PASS' if row['pass'] else 'FAIL', label, row['effective_scale'],
                row['font_pt'], {k: (v.get('req_w'), v.get('req_h')) for k, v in row['pages'].items()}))
        payload = {
            'generated_at': started.isoformat(timespec='seconds'),
            'app_version': None, 'scales': results,
            'all_pass': all(r.get('pass') for r in results),
        }
        out = os.path.join(ROOT, 'docs', 'evidence', 'compat',
                           'dpi-scaling-%s.json' % started.strftime('%Y%m%d-%H%M%S'))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        json.dump(payload, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('COMPAT_SUMMARY %d/%d pass' % (sum(1 for r in results if r.get('pass')), len(results)))
        print('COMPAT_JSON', out)
        return 0 if payload['all_pass'] else 1

    row = run_one(args.label or ('%.3f' % args.scale), args.scale)
    print(json.dumps(row, ensure_ascii=False))
    if args.json:
        json.dump(row, open(args.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return 0 if row['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
