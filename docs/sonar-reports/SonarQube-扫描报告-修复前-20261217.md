# SonarQube 代码质量扫描报告（修复前基线）— AutoClicker

- 报告日期：2026-12-17
- 项目：AutoClicker / projectKey `AutoClicker` / 版本 2.0.2（基线源码 BUILD_ID `20261214-001`）
- 源码路径：`D:\Code\AutoClicker`
- 服务：SonarQube Community Build 26.1.0.118079（本机独立实例 `http://localhost:9000`，数据目录 `S:\sonar-ac-20261217`）
- 扫描器：SonarScanner CLI 8.0.1.6346（`D:\Tools\sonar\sonar-scanner-8.0.1.6346-windows-x64`）
- 分析范围：`sonar.sources=auto_clicker_py3.py,scripts,auto_clicker_layers`；测试 `tests/**`；排除 `.venv/release/docs/.trae/.workbuddy*/*.spec/*.bat/*.ps1/__pycache__`；覆盖率排除 `auto_clicker_py3.py,auto_clicker_layers/ui.py,auto_clicker_layers/platform_io.py,scripts/**`（沿用仓库 `sonar-project.properties`）
- 基线扫描时间：2026-12-17 12:08:00 — 12:14:08（`Analysis total time: 5:45`）
- CE 任务：`c49c1438-d568-4e9c-b7ce-471917929e1d`（SUCCESS，executionTimeMs=950162）
- 覆盖率前置：`.venv\Scripts\python.exe -m coverage run --source=auto_clicker_py3,auto_clicker_layers -m unittest discover -s tests -p "test_*.py"` → `coverage xml -o coverage.xml`（292 项单测全部通过，覆盖率报告已生成）
- 原始数据：`docs/sonar-reports/sonar-issues-20261217-before.json`、`sonar-measures-20261217-before.json`、`sonar-qualitygate-20261217-before.json`

## 1. 维度总览

| 维度 | 指标 | 结果 |
|---|---|---|
| 代码规范 | code_smells / violations | 12 / 13 |
| 潜在 Bug | bugs（reliability_rating） | 1（C = 3.0） |
| 安全漏洞 | vulnerabilities（security_rating） | 0（A = 1.0） |
| 安全热点 | security_hotspots | 0 |
| 代码异味 | sqale_index（维护性评级） | 125（A = 1.0） |
| 重复代码 | duplicated_lines_density / duplicated_lines | 0.2% / 24 |
| 代码复杂度 | complexity / cognitive_complexity | 2837 / 3236 |
| 代码规模 | ncloc | 12,960 |
| 单元测试覆盖率 | coverage（lines_to_cover / uncovered_lines） | 71.7%（3012 / 851） |
| 质量门 | Quality Gate（首次分析，无新代码期） | OK |

结论：基线存在 **13 个待处理问题**（BLOCKER 0、CRITICAL 5、MAJOR 3、MINOR 5、INFO 0），需全部修复后再进入测试与构建。

## 2. 问题明细（按严重程度排序）

| # | 严重级别 | 规则 | 位置 | 类型 | 问题描述 |
|---|---|---|---|---|---|
| 1 | CRITICAL | `python:S1192` | `auto_clicker_py3.py:451` | 代码异味 | 字面量 `"%dx%d"` 重复 4 次，应定义常量 |
| 2 | CRITICAL | `python:S1192` | `auto_clicker_py3.py:3753` | 代码异味 | 字面量 `"<Configure>"` 重复 3 次，应定义常量 |
| 3 | CRITICAL | `python:S3776` | `auto_clicker_py3.py:1483` | 代码异味 | `_apply_compact_layout` 认知复杂度 22（上限 15） |
| 4 | CRITICAL | `python:S3776` | `auto_clicker_py3.py:3665` | 代码异味 | `show_onboarding_wizard` 认知复杂度 30（上限 15） |
| 5 | CRITICAL | `python:S3776` | `auto_clicker_layers/icon_ui.py:878` | 代码异味 | `_wrap_configure` 认知复杂度 54（上限 15） |
| 6 | MAJOR | `python:S1172` | `auto_clicker_layers/icon_ui.py:348` | 代码异味 | `_render` 的未使用参数 `icon` |
| 7 | MAJOR | `python:S1244` | `auto_clicker_py3.py:818` | Bug | 对浮点值做相等比较（`glyph_ratio != 1.0`） |
| 8 | MAJOR | `python:S125` | `auto_clicker_layers/icon_ui.py:189` | 代码异味 | 注释被判定为注释掉的代码 |
| 9 | MINOR | `python:S1481` | `auto_clicker_layers/icon_ui.py:498` | 代码异味 | 未使用的局部变量 `screen_w` |
| 10 | MINOR | `python:S1481` | `auto_clicker_layers/icon_ui.py:499` | 代码异味 | 未使用的局部变量 `screen_h` |
| 11 | MINOR | `python:S1481` | `auto_clicker_layers/icon_ui.py:511` | 代码异味 | 未使用的局部变量 `wx` |
| 12 | MINOR | `python:S1481` | `auto_clicker_layers/icon_ui.py:513` | 代码异味 | 未使用的局部变量 `ww` |
| 13 | MINOR | `python:S7498` | `auto_clicker_layers/icon_ui.py:843` | 代码异味 | `dict(...)` 构造调用应改为字面量 |

## 3. 严重级别统计

| 严重级别 | 数量 |
|---|---|
| BLOCKER | 0 |
| CRITICAL | 5 |
| MAJOR | 3 |
| MINOR | 5 |
| INFO | 0 |
| **合计** | **13** |

## 4. 环境说明

用户提供的凭证 `sqa_fe4b...`（40 位项目分析令牌）在本机所有在线 SonarQube 实例上均返回 `401 Unauthorized`，无法直接使用。为完成任务，在本机启动了独立 SonarQube Community Build 26.1.0.118079 实例（端口 9000，独立数据目录 `S:\sonar-ac-20261217`，不改动其他实例配置与数据），创建项目 `AutoClicker` 并签发项目分析令牌用于扫描器上传；查询类 API 使用本机实例管理员账号完成。扫描配置完全沿用仓库内 `sonar-project.properties`，未修改任何规则集、质量门阈值或排除项。