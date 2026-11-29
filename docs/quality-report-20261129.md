# AutoClicker 质量报告（2026-11-29）

- 构建：2.0.2 / 20261129-005
- 测试：289 项通过（112.468s），源代码覆盖率 35.8%
- 构建与安装：PyInstaller 成功；安装版启动/退出 PASS（4.76s）
- Sonar：质量门 ERROR，new_coverage=38.3（阈值 80），new_violations=1（S1871 已修，最终扫描 CE 处理中），security hotspot=1（memory_monitor.py:110，低风险，待管理员复核）
- 安装包：release/publish/AutoClicker-2.0.2-20261129-005-win64-Setup.exe
- 遗留：23 个文件未提交；C 盘 0 可用，构建需继续把 TEMP/TMP 指向 F 盘。

未使用 NOSONAR，未伪造覆盖率。完整证据见 F 盘 quality-report-20261129.md。
