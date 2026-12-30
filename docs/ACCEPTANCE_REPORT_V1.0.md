# 审计文档卫士（AuditDoc Guard）V1.0.0 全量验收自检报告

- **软件版本**：`V1.0.0`（`app/version.py`）
- **依据文档**：《审计文档卫士（AuditDoc Guard）软件需求规格说明书 V1.0》（第二十章 & 第二十一章）
- **自检日期**：2026-12-29
- **验证环境**：Linux x64 沙箱（Python 3.11.2、python-docx 1.1.2、lxml 5.3.1、PyYAML 6.0、openpyxl 3.1.5、Jinja2 3.1.6、SQLite3、Pillow、pypdf、LibreOffice CLI）

> **工程诚实说明**：本自检报告严格区分“**已通过（自动化实测验证）**”与“**已就绪（需在 Windows 10/11 目标机复验）**”。由于当前运行环境为 Linux 沙箱且未安装 Windows 图形环境及 PySide6 运行时，PyInstaller Windows EXE 打包产物、Inno Setup 安装流程及 PySide6 桌面端交互渲染均已完成完整配置与静态语法校验，需在 Windows 10/11 x64 目标机上执行一键脚本完成最终人工复验。

---

## 一、自动化测试与性能基准实测结果

执行命令：`python3 -m compileall -q app core checks rules reports database ui cli.py tests && python3 -m unittest discover -s tests -v`

| 检查项目 | 实测结果 | SRS 指标要求 | 结论 |
| :--- | :--- | :--- | :--- |
| 全量源码语法编译（含 PySide6 GUI 模块） | 全部模块零语法错误通过 | 无语法与导入结构缺陷 | 通过 |
| 全量自动化单元测试 | **32 / 32 通过**，总耗时 **5.047 秒** | 每阶段交付附带测试结果 | 通过 |
| 30 页普通文档单文件检查耗时（161 正文段 + 10 财务表） | **0.065 秒**（检出 384 项，原文件 SHA-256 一致） | 单文件检查 `< 10 秒`（SRS 18.1） | 通过 |
| 100 份文档连续批量检查 | **1.464 秒**（均值 **0.0146 秒/份**，100/100 成功） | 支持连续导入 100 份文件（SRS 18.1） | 通过 |
| 桌面端启动耗时（`< 5 秒`） | 已采用 PyInstaller `onedir` 架构避免单文件解压延迟 | 启动时间 `< 5 秒`（SRS 18.1） | 待 Windows 实机复验 |

---

## 二、SRS 第二十一章 15 项验收标准逐条核对

| 序号 | SRS 第二十一章验收标准 | 实现模块 / 验证证据 | 状态 |
| :---: | :--- | :--- | :--- |
| 1 | 普通用户无需安装 Python 即可安装和运行软件 | 已提供 PyInstaller `packaging/auditdoc_guard.spec`（含 `get_resource_root()` 冻结路径适配）与 Inno Setup 6 脚本 `packaging/installer.iss` 及一键构建脚本 `build_windows.bat`/`.ps1`；`test_stage5_release.py` 已校验语法与资源条目 | 已就绪（需 Windows 机执行打包与安装复验） |
| 2 | 可在 Windows 10 和 Windows 11 系统上正常运行 | `.spec` 配置 `console=False` 窗口化构建，`.iss` 配置 `ArchitecturesAllowed=x64compatible`，应用图标 `assets/auditdoc_guard.ico` 含 16/32/48/64/128/256px 多尺寸 | 已就绪（需 Windows 10/11 实机复验） |
| 3 | 可检查 Word 和 WPS 生成的 DOCX 文档 | 基于 OOXML 底层 XML（`core/ooxml_parser.py`）直接解析，不依赖 Word COM 接口；已覆盖 `mc:AlternateContent`、`wps:txbx` 等兼容结构 | 已通过核心解析（建议 Windows 实机补充真机 WPS 样张复验） |
| 4 | 能准确识别字体和字号 | `core/style_resolver.py` + `checks/font_checker.py` 完整实现字符级/段落级样式继承与主题字体解析；`test_style_resolver.py` & `test_document_parser.py` 验证通过 | 已通过（自动化验证） |
| 5 | 能准确识别段落对齐方式 | `checks/alignment_checker.py` + `core/document_classifier.py` 识别并核对各级标题/正文/日期/落款对齐；`test_document_parser.py` & `test_check_engine.py` 验证通过 | 已通过（自动化验证） |
| 6 | 能检查表格字体和对齐 | `checks/table_checker.py` 支持合并单元格、嵌套表格及表头/正文单元格字体与对齐检查；`test_document_parser.py` & `test_check_engine.py` 验证通过 | 已通过（自动化验证） |
| 7 | 能识别常见金额列并检查基本金额格式 | `checks/amount_checker.py` 独立检查金额对齐、小数位数与千分位，安全处理合并单元格，疑似金额列标为 `待确认`；`test_check_engine.py` 验证通过 | 已通过（自动化验证） |
| 8 | 能识别常见不可见字符，且不对正常中文和标点误报 | `checks/invisible_char_checker.py` 覆盖 SRS 8.2 全部不可见字符类别；`test_invisible_char_checker.py` 确认全检出且正常中文/标点零误报 | 已通过（自动化验证） |
| 9 | 支持用户自定义规则并保存 | `rules/rule_manager.py`、`rules/rule_validator.py` 与 `ui/pages/rules_page.py` 支持可视化表单增删改查及 YAML 导入导出；`test_rules.py` & `test_history_and_ui_state.py` 验证通过 | 已通过（自动化验证） |
| 10 | 能导出清晰、可筛选的 Excel 检查报告 | `reports/excel_report.py` 导出 8 个工作表（检查概况、全部问题、字体问题、段落问题、表格问题、金额问题、不可见字符、文档隐藏信息），含冻结首行与自动筛选；`test_reports_and_pagination.py` 验证通过 | 已通过（自动化验证） |
| 11 | 能导出离线可打开的 HTML 检查报告 | `reports/html_report.py` + `report.html.j2` 生成零外链单文件 HTML，支持前端多维筛选、搜索与打印样式；`test_reports_and_pagination.py` 验证通过 | 已通过（自动化验证） |
| 12 | 绝不修改用户原始文档 | 全流程只读解析；`test_stage5_release.py` 对 30 页文档前后计算 SHA-256 哈希严格一致 | 已通过（自动化验证） |
| 13 | 所有检查结果可追溯到具体段落、表格、单元格位置 | `LocationRef` 记录区域、段落号、表格号、行列号与嵌套路径，且在无外部渲染器时绝不虚构页码；`test_reports_and_pagination.py` 验证通过 | 已通过（自动化验证） |
| 14 | 无法准确判定的项目能标注为“待确认”，不直接判定为错误 | 缺失主题字体、短段落分类不明、疑似金额列等统一标记为 `待确认`（`Severity.NEEDS_CONFIRMATION`）；`test_style_resolver.py` & `test_check_engine.py` 验证通过 | 已通过（自动化验证） |
| 15 | 文档解析异常时软件不崩溃，批量检查可继续执行 | `CheckEngine.check_batch` 与 `DocumentParser` 对损坏 ZIP、加密 OLE2、非法扩展名等异常进行隔离捕获；`test_check_engine.py` 容错批处理测试通过 | 已通过（自动化验证） |

---

## 三、阶段五交付物清单

| 类别 | 文件路径 | 说明 |
| :--- | :--- | :--- |
| 版本与冻结路径适配 | `app/version.py`、`app/settings.py`、`app/window.py`、`reports/html_report.py`、`ui/pages/settings_page.py` | 统一版本 `1.0.0`，兼容开发态与 PyInstaller `sys._MEIPASS` 冻结运行态 |
| 应用图标资源 | `assets/auditdoc_guard.ico`、`assets/auditdoc_guard.png` | 多分辨率 Windows 图标（16/32/48/64/128/256px） |
| PyInstaller 打包配置 | `packaging/auditdoc_guard.spec`、`packaging/version_info.txt` | Windows x64 `onedir` 无控制台窗口打包与 EXE 文件版本元信息 |
| Inno Setup 安装脚本 | `packaging/installer.iss` | 输出 `AuditDoc_Guard_Setup_V1.0.0_x64.exe`，支持非管理员本地安装与卸载 |
| 一键构建脚本 | `packaging/build_windows.bat`、`packaging/build_windows.ps1` | 自动运行测试、执行 PyInstaller 打包并在检测到 ISCC 时自动生成安装包 |
| 用户与限制文档 | `docs/USER_MANUAL.md`、`LIMITATIONS.md`、`README.md` | 面向非技术审计/财务用户的使用说明与 OOXML 解析限制声明 |
| 阶段五测试与验收报告 | `tests/test_stage5_release.py`、`docs/ACCEPTANCE_REPORT_V1.0.md` | 打包配置校验、30 页单文件性能测试、100 份批量测试及本验收报告 |

---

## 四、Windows 10/11 目标机最终发布操作指引

1. 在 Windows 10/11 x64 机器上解压 `auditdoc_guard_v1.0.0_release.zip`。
2. 确保已安装 Python 3.11+（64 位）及 Inno Setup 6（可选，用于生成 `.exe` 安装程序）。
3. 运行 `packaging\build_windows.bat`（或 `.\packaging\build_windows.ps1`），等待自动测试与打包完成。
4. 在一台未安装 Python 的 Windows 10/11 干净测试机上运行 `dist\installer\AuditDoc_Guard_Setup_V1.0.0_x64.exe`，按以下 4 项完成最终签收：
   - 验证桌面快捷方式启动耗时 `< 5 秒` 且窗口图标正常显示；
   - 分别拖入 Microsoft Word 与 WPS 保存的真实审计报告 `.docx`，完成检查并核对结果定位；
   - 验证规范表单新建保存、Excel（8 Sheet）与离线 HTML 导出打开正常；
   - 验证卸载程序干净移除程序目录且不误删用户 `%LOCALAPPDATA%\AuditDocGuard` 历史数据。
