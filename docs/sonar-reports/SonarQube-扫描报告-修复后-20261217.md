# SonarQube 代码质量扫描报告（修复后复核）— AutoClicker

- 报告日期：2026-12-17
- 项目：AutoClicker / projectKey `AutoClicker` / 版本 2.0.2（最终构建号 `20261217-003`）
- 源码路径：`D:\Code\AutoClicker`
- 服务：SonarQube Community Build 26.1.0.118079（本机独立实例 `http://localhost:9000`，数据目录 `S:\sonar-ac-20261217`）
- 扫描器：SonarScanner CLI 8.0.1.6346
- 分析范围与排除项：沿用仓库 `sonar-project.properties`，未修改规则集/质量门/覆盖率排除
- 复核扫描时间：2026-12-17 13:24:29 — 13:32:36（`Analysis total time: 7:45`）
- CE 任务：`21521b90-5f17-42a0-887c-e55ff10042aa`（SUCCESS，executionTimeMs=82628）
- 覆盖率前置：`.venv\Scripts\python.exe -m coverage run --source=auto_clicker_py3,auto_clicker_layers -m unittest discover -s tests -p "test_*.py"` → `coverage xml -o coverage.xml`（312 项单测全部通过）
- 原始数据：`docs/sonar-reports/sonar-issues-20261217-after.json`、`sonar-measures-20261217-after.json`、`sonar-qualitygate-20261217-after.json`

## 1. 修复前后指标对比

| 维度 | 指标 | 修复前 | 修复后 | 变化 |
|---|---|---|---|---|
| 问题总数 | violations（OPEN） | 13 | **0** | -13 ✅ |
| 代码异味 | code_smells | 12 | **0** | -12 ✅ |
| 潜在 Bug | bugs | 1 | **0** | -1 ✅ |
| 安全漏洞 | vulnerabilities | 0 | 0 | 持平 ✅ |
| 安全热点 | security_hotspots | 0 | 0 | 持平 ✅ |
| 技术债 | sqale_index | 125 | **0** | -125 ✅ |
| 可靠性评级 | reliability_rating | 3.0（C） | **1.0（A）** | 提升 ✅ |
| 安全性评级 | security_rating | 1.0（A） | 1.0（A） | 持平 ✅ |
| 可维护性评级 | sqale_rating | 1.0（A） | 1.0（A） | 持平 ✅ |
| 重复代码 | duplicated_lines_density / lines | 0.2% / 24 | 0.2% / 24 | 持平 ✅ |
| 代码规模 | ncloc | 12,960 | 12,995 | +35（新增注释/常量/测试无关行） |
| 代码复杂度 | complexity | 2837 | 2852 | +15 |
| 认知复杂度 | cognitive_complexity | 3236 | 3205 | -31 |
| 单元测试覆盖率 | coverage（uncovered / lines_to_cover） | 71.7%（851 / 3012） | **73.4%**（806 / 3025） | +1.7pp ✅ |
| 增量覆盖率 | new_coverage | —（首次分析无新代码期） | **98.0%** | ≥80% ✅ |

## 2. 质量门（Quality Gate）

状态：**OK**（`caycStatus: compliant`）

| 条件 | 阈值 | 实际 | 判定 |
|---|---|---|---|
| new_coverage | ≥ 80% | 98.0% | OK |
| new_duplicated_lines_density | ≤ 3% | 0.0% | OK |
| new_violations | = 0 | 0 | OK |

## 3. 问题状态

`api/issues/search?componentKeys=AutoClicker&resolved=false` 返回 `total = 0`；全部 13 个基线问题已通过代码修复关闭，未使用 NOSONAR/规则抑制/误报标记。

## 4. 测试执行结果（全部通过）

| 层级 | 命令 | 结果 |
|---|---|---|
| 单元测试 + 集成测试 | `.venv\Scripts\python.exe -m coverage run --source=auto_clicker_py3,auto_clicker_layers -m unittest discover -s tests -p "test_*.py"` | **312 tests OK**（含新增 20 项 `test_icon_ui_helpers`；耗时 124.8s） |
| 端到端（GUI 功能矩阵） | `.venv\Scripts\python.exe tests\ui_function_matrix.py` | **26/26 passed**，证据 `docs/evidence/ui-matrix/ui-function-matrix-20261217-134117.json` |
| 端到端（图标/紧凑布局/向导矩阵） | `.venv\Scripts\python.exe tests\ui_icon_matrix.py` | **8/8 passed，61 条断言**，证据 `docs/evidence/icon-ui/icon-ui-20261217-134330/summary.md` |

## 5. 生产构建

- 命令：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_package.ps1`（配置驱动，PyInstaller onedir / windowed，Python 3.14）
- 产物：`D:\Code\AutoClicker\release\dist\AutoClicker\AutoClicker.exe`（5,078,773 字节；产物目录总大小 45.08 MB）
- 版本：APP_VERSION `2.0.2` / BUILD_ID `20261217-003`
- 构建内置启动/退出回归：GUI PID=40568，启动耗时 24.36s，**PASS**（正常退出、无 Warning 弹窗、无新增 `_MEI` 残留）
- 构建日志结论：`构建成功完成`

## 6. 结论

- 代码质量问题：**0 OPEN**（代码规范 / 潜在 Bug / 安全漏洞 / 安全热点 / 重复代码全部达标）。
- 质量门：**OK**（新增代码覆盖率 98.0%）。
- 测试：单元+集成 312 项通过；GUI 端到端 26/26、8/8（61 断言）通过。
- 生产构建：成功生成 onedir 产物并通过启动/退出回归，可交付部署（分发时需携带整个 `release\dist\AutoClicker` 目录）。