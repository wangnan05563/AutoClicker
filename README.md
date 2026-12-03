# AutoClicker

<p align="center">
  <img src="docs/social-preview.png" alt="AutoClicker — 轻量、可控的桌面自动点击工具" width="720" />
</p>

<p align="center">
  <b>轻量 · 可控 · 跨平台</b><br />
  Windows 10/11 · Linux（银河麒麟等） · Python 3.7+ · MIT License
</p>

AutoClicker 是一款开源、轻量的桌面自动点击工具，面向重复点击、挂机签到、固定按钮连点、演示与测试等场景。它把点击节奏、点击位置和安全边界做成可配置项：既能按毫秒级间隔连续点击，也能精确框选区域、编排多点位序列，或录制一段操作后循环回放。所有点击均在本机执行，配置与日志保存在本地，不上传云端。

当前发布版本：**v2.0.2**（Build `20261130-002`）。

## 下载与安装

- **Windows 安装版（推荐）**：[AutoClicker-2.0.2-20261130-002-win64-Setup.exe](https://github.com/wangnan05563/AutoClicker/releases/download/v2.0.2/AutoClicker-2.0.2-20261130-002-win64-Setup.exe)
- **Windows 免安装版**：[AutoClicker-2.0.2-win64.zip](https://github.com/wangnan05563/AutoClicker/releases/download/v2.0.2/AutoClicker-2.0.2-win64.zip)
- **Linux / 源码运行**：参见下方「快速开始」，银河麒麟部署细节见 [部署指南](docs/银河麒麟部署指南.md)

发布说明与完整资产：[Releases · v2.0.2](https://github.com/wangnan05563/AutoClicker/releases/tag/v2.0.2)

## 快速开始

```bash
git clone https://github.com/wangnan05563/AutoClicker.git
cd AutoClicker
python -m venv .venv

# Windows
.venv\Scripts\activate
# Linux
source .venv/bin/activate

pip install -r requirements_py3.txt
python auto_clicker_py3.py
```

Linux 下模拟输入与全局热键依赖 **X11 会话**。纯 Wayland 环境会显示降级横幅并禁用启动与测试点击，详见 [Wayland 降级说明](docs/Wayland降级说明.md)。

## 使用方式

1. 选择间隔单位（ms / s / min / h）并设置点击间隔；需要更自然的节奏时，可开启随机抖动、随机 CPS 或占空比。
2. 选择点击目标：区域随机、区域中心、自定义区域，或使用多点位序列按列表循环点击。
3. 需要精确坐标时，打开取点遮罩框选区域；支持放大镜、方向键微调、多显示器与负坐标，设置完成后可用「测试点击位置」确认真实落点。
4. 设置次数 / 时长上限与急停热键，点击「启动自动点击」或按启动热键运行；F8 / Esc 可随时紧急停止。

配置保存在 `~/.auto_clicker_config_py3.json`，运行日志写入 `~/.auto_clicker_logs/autoclicker.log`（5MB × 5 轮转）。应用内可直接打开日志目录，也可导出运行摘要。

## 功能特性

- **点击与节奏**：支持 ms / s / min / h 四种间隔单位（1ms–24h）、0–100% 随机抖动、随机 CPS 区间、占空比与双击间隔；提供随机位置、中心点、自定义区域三种点击模式，以及鼠标左 / 右 / 中键、双击和按住时长配置，并支持鼠标跟随与「只移动不点击」。
- **多点位序列**：按屏幕坐标编排多个点击点，支持坐标拾取、手动输入、列表增删与循环执行，适合固定流程的重复操作。
- **精准取点**：全屏变暗 + 十字线 + 5×5 像素放大镜；拖拽框选或单击取点，方向键 1px、Shift + 方向键 10px 微调，支持虚拟屏、多显示器、负坐标与屏幕边缘吸附。
- **安全可控**：启动前确认间隔、目标、停止条件与热键；支持启动倒计时、点击次数上限、运行时长上限、鼠标移动即停（failsafe）、单实例运行与托盘启停；启动 / 停止与急停热键可自定义（默认 F6 / F8，Esc 始终急停）。
- **防锁屏保活**：独立后台线程周期性断言系统 / 显示器唤醒并做 1px 鼠标微抖动，不依赖点击任务运行，勾选即生效。
- **录制回放**：记录点击、按键与延时（不记录鼠标轨迹），支持 3 秒倒计时、暂停 / 继续、0.5–2x 速度、1–99 次循环与 JSON 保存；Esc / F8 可急停。
- **运行可视化**：运行台展示状态环、倒计时、今日点击与成功率、今日运行次数、下次计划；停止后自动汇总点击 / 成功 / 失败 / 异常 / 时长 / 停止原因，可导出 JSON 或 CSV。
- **诊断与隐私**：诊断中心覆盖输入后端、全局热键、开机自启、文件权限、打包资源、崩溃记录、会话 / DPI 与关键配置；一键生成脱敏诊断包，仅包含白名单环境字段、脱敏日志尾部与安全配置摘要，不含点击坐标、窗口标题或完整配置。
- **体验与兼容**：五套内置主题（晨曦 / 深空 / 高对比 / 海洋蓝 / 暖沙）与跟随系统，支持导入仅含颜色令牌的 JSON 用户主题包；简单 / 高级双模式；首次运行 3 步向导；高 DPI 适配；多配置方案导入导出；Windows 注册表 / Linux autostart 开机自启；支持后台低资源运行（内存约 20–30MB）。

## 技术栈

Python 3 + Tkinter/ttk 桌面界面，pyautogui 模拟输入，keyboard 注册全局热键，PyInstaller 打包；Windows 使用 pywin32 接入系统能力，Linux 使用 X11 / ydotool 输入后端。

## 打包为可执行文件

```bash
python scripts/build_exe.py
```

每次构建前会生成当天唯一的构建号（`YYYYMMDD-序号`），并同步写入 `package.json` 与 `auto_clicker_layers/version.py`；双击 `scripts/构建打包.bat` 与直接运行 `build_exe.py` 使用同一套逻辑。产物输出至 `release/dist/AutoClicker/`（onedir 目录，分发时需携带同目录依赖；安装包 / zip 已包含完整文件）。

Windows 安装包与发布资产由 `scripts/publish_package.ps1` 生成；构建配置见 `scripts/config.build.json`。

## 项目结构

```text
├── auto_clicker_py3.py        # 主程序入口
├── auto_clicker_layers/       # 配置、版本、主题等分层模块
├── icons/                     # 应用与托盘图标
├── scripts/                   # 构建、打包、版本与诊断脚本
├── docs/                      # PRD、部署指南、格式规范与验收报告
├── tests/                     # 单元 / GUI / 回归测试
└── release/                   # 构建产物输出目录（不纳入版本库）
```

## 更多文档

- [PRD-AutoClicker-v2.0](docs/PRD-AutoClicker-v2.0.md)：产品范围、40 条 FR 与 15 条 NFR
- [银河麒麟部署指南](docs/银河麒麟部署指南.md)：Kylin V10 SP1 安装、运行、打包与 FAQ
- [用户主题包格式](docs/主题包格式.md)：JSON 颜色令牌、导入校验与安全边界
- [诊断包格式与脱敏边界](docs/诊断包格式.md)：检查项、zip 结构与隐私边界
- [运行台状态与今日统计](docs/运行台统计.md)：状态颜色、统计字段与原子落盘
- [取点遮罩与坐标精度](docs/取点遮罩与坐标精度.md)：交互、吸附规则、多显示器与性能
- [录制回放 MVP](docs/录制回放-MVP设计.md)：宏 JSON、录制 / 回放与异常恢复
- [定时计划引擎设计](docs/定时计划引擎设计.md)：每日定时、工作日、跨零点与休眠补算
- [Wayland 降级说明](docs/Wayland降级说明.md)：X11 / Wayland 输入后端与降级路径
- [发布记录 v2.0.2](docs/发布记录-v2.0.2.md)：发布资产、构建号与遗留事项

## 参与贡献

欢迎通过 Issue 反馈问题、提交 PR。提交前请先开 Issue 描述使用场景与复现步骤；PR 保持单一主题，附测试结果，不要提交 `release/` 产物、本地配置或日志。安全相关问题请先私下联系维护者，避免公开披露可利用细节。

## 许可证

[MIT](LICENSE)
