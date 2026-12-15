# T08731 按钮图标化 UI 实测

- 时间：2026-12-15T09:41:29
- 版本：2.0.2（Build 20261214-001）  Python 3.14.6
- 窗口：660x480（最小 600x440，DPI 比 1.00）
- 图标：66 个按钮全部图标化，未映射 无，渲染失败 无
- 结果：8/8 通过，断言 61 条

## 用例与截图

- [PASS] 初始窗口紧凑且底部条不裁切（window_compact，10 条断言）
  - 窗口 660x480（旧 1000x720，面积 -56.0%），最小 600x440，DPI 比 1.00
- [PASS] 全部按钮图标化/无文字/有 Tooltip（icon_coverage，11 条断言）
  - 63 个按钮全部图标化（compound=none、无未映射、均带 Tooltip）；主操作/导航语义抽查通过
- [PASS] 悬浮提示内容与显示时机（tooltip，9 条断言）
  - Tooltip 380ms 延迟出现、标题/描述正确、离开即隐藏、不改变窗口尺寸
- [PASS] 点击缩放动画与复原（press_animation，13 条断言）
  - 按下图标缩至 80% 并复原；导航/测试按钮同样有反馈，禁用按钮不误触；软禁用灰底灰图标；暂停↔继续换图标
- [PASS] 主题切换图标重着色（theme_recolor，4 条断言）
  - 深/浅主题切换后图标按语义色重渲染（导航选中态保持反白）
- [PASS] 四页关键界面截图（pages，4 条断言）
  - 运行台/规则/记录/设置四页截图完成，页面内按钮全部图标化
- [PASS] 四类弹窗按钮图标化（dialogs，6 条断言）
  - 诊断/向导/启动确认/结束摘要四类弹窗按钮均图标化（4/5/2/3 个/窗口）
- [PASS] DPI 图标尺寸与按钮像素尺寸（dpi_sizes，4 条断言）
  - 主操作图标 24px、导航 18px（DPI 比 1.00），按钮为固定像素尺寸

## 截图文件

- `01-initial-window.png`
- `02-hover-tooltip.png`
- `03-press-scaled.png`
- `04-press-restored.png`
- `05-dark-theme.png`
- `06-page-records.png`
- `06-page-rules.png`
- `06-page-run.png`
- `06-page-settings.png`
- `07-dialog-diagnostics.png`
- `08-dialog-wizard.png`
- `09-dialog-start-confirm.png`
- `10-dialog-end-summary.png`
