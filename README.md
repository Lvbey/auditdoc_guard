# 审计文档卫士（AuditDoc Guard）V1.0.0

完全本地离线运行的确定性 Word（`.docx`）格式解析与规则检查桌面软件，严格遵循《审计文档卫士（AuditDoc Guard）软件需求规格说明书 V1.0》全部五个阶段计划及第 23 章开发约束。

## 核心能力总览（阶段一至阶段五）

- **阶段一 · OOXML 核心解析引擎**：只读 `.docx` 校验（绝不修改原文件）、底层 OOXML 解析（正文/样式/编号/批注/脚注/尾注/页眉页脚/主题字体/分节页面设置/文本框去重/合并单元格/嵌套表格）、字符级与段落级分离样式继承、不可见字符扫描。
- **阶段二 · 确定性检查规则引擎**：YAML 规范管理与校验（内置审计报告与通用正式文档两套参考模板）、确定性段落分类器、八大检查模块（字体/对齐/段落排版/表格/金额列专项/不可见字符/页面格式/隐藏信息）、**可自由组装的检查项目录**（200 余项「对象 × 属性」原子检查，如正文中文字体、表格表头字体、金额列中文字体，规范按需勾选组装并持久化到 `checks:` 节）、**中英文括号混用包裹检测**（栈匹配识别「（…)」「(…）」等左右括号语言类型不一致，跨族嵌套不误报）、**表格单元格内容空格检测**（数字 / 文字内容的首尾与中间空格，含千分位误打成空格的「1 234.56」）、**正文千分位数字格式检测**（仅含逗号千位分隔符的数字：中间空格「1, 234.56」与两位小数合规性）、**插件扩展机制**（从本机目录热加载 `.rules.yaml` 声明式正则规则或 `.py` Python 插件，插件自带目录项元数据，规范页可勾选，无需重新打包）、统一可追溯结果模型。
- **阶段三 · PySide6 桌面界面与 SQLite 本地历史**：7 页现代桌面端（首页、文档检查、检查结果、不可见字符专题、规范管理、历史记录、软件设置与限制说明），拖拽批量导入、后台线程检查防卡顿、SQLite 本地记录；规范管理页为纯检查项组装器（新建规范默认不勾选任何项，关键词类为文本框、字体类为可编辑下拉），文档检查页按组只读展示已组装的检查项。
- **阶段四 · Excel 与离线 HTML 报告导出**：8 工作表 Excel 报告（含自动筛选与冻结首行）、零外链离线 HTML 报告（前端筛选/搜索/打印排版）、可选 LibreOffice 排版参考页码映射（绝不虚构页码）。
- **阶段五 · Windows 正式发布与验收**：多分辨率 `.ico` 图标、PyInstaller Windows x64 打包配置（`packaging/auditdoc_guard.spec`）、Inno Setup 安装包脚本（`packaging/installer.iss`）、一键构建脚本（`.bat` / `.ps1`）、用户使用说明（`docs/USER_MANUAL.md`）及全量验收自检报告（`docs/ACCEPTANCE_REPORT_V1.0.md`）。

## 快速运行（开发环境）

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 运行全部单元测试与性能基准
python -m unittest discover -s tests -v

# 3. 启动 PySide6 桌面程序
python -m app.main

# 4. 命令行检查并导出 Excel / HTML 报告
python cli.py check tests/samples/sample_audit_full.docx --profile audit_report_reference \
    --export-xlsx output/report.xlsx --export-html output/report.html
```

## Windows 一键打包（生成免 Python 安装包）

在 Windows 10/11 x64 环境（已安装 Python 3.11+，可选安装 Inno Setup 6）中双击或在终端运行：

```bat
packaging\build_windows.bat
```

或使用 PowerShell：

```powershell
.\packaging\build_windows.ps1
```

构建产物位于 `dist/AuditDocGuard/AuditDocGuard.exe` 及 `dist/installer/AuditDoc_Guard_Setup_V1.0.0_x64.exe`。

## 文档索引

- 用户使用说明：`docs/USER_MANUAL.md`
- 全量验收自检报告：`docs/ACCEPTANCE_REPORT_V1.0.md`
- OOXML 解析范围与已知限制：`LIMITATIONS.md`
