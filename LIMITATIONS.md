# OOXML 解析范围与已知限制（SRS 第 8.3 / 23.12 条）

本文档显式记录 **AuditDoc Guard（阶段一：核心解析引擎）** 当前支持与尚未支持的 OOXML 结构限制，遵循 SRS 第 23 章第 12 条约束。

## 一、阶段一已完整支持的 OOXML 结构

1. **核心部件解析**：`word/document.xml`、`word/styles.xml`、`word/numbering.xml`（段落编号引用提取）、`word/settings.xml`、`word/comments.xml`、`word/footnotes.xml`、`word/endnotes.xml`、`word/header*.xml`、`word/footer*.xml`、`word/theme/theme1.xml`、`docProps/core.xml`。
2. **格式继承解析**：
   - Run 级属性：直接格式 -> 字符样式（及 `basedOn` 链）-> 段落样式 `rPr`（及 `basedOn` 链）-> 表格样式 `rPr` -> 默认段落样式 -> `docDefaults/rPrDefault` -> 主题字体（含中文 `script="Hans"` 映射）。
   - 段落级属性：直接 `pPr` -> 段落样式 `pPr`（及 `basedOn` 链）-> 表格样式 `pPr` -> `docDefaults/pPrDefault` -> OOXML 默认值。
   - 无法可靠解析字体或对齐方式时，标记为 `indeterminate`，不武断判错。
3. **表格结构**：普通表格、跨列合并（`w:gridSpan`）、跨行合并（`w:vMerge`）、表头行标记（`w:tblHeader`）、嵌套表格、单元格垂直对齐与底纹填充。
4. **文本框与修订**：支持 `w:txbxContent` 提取，并处理 `mc:AlternateContent`（优先 `mc:Choice`，避免与 `mc:Fallback` 重复计入）；支持统计 `w:ins` / `w:del` 修订及 `w:vanish` 隐藏文字。
5. **不可见字符扫描**：覆盖正文、表格（含嵌套表格）、页眉、页脚、脚注、尾注、文本框，完整覆盖 SRS 8.2 全部 Unicode 编码清单及连续空格、异常控制字符、特殊空白字符。

## 二、阶段一已知限制（暂未支持或延后阶段实现）

1. **真实页码定位**：DOCX 本身不存储稳定的物理分页信息。遵循 SRS 2.3 与 23.11，阶段一**绝不伪造页码**，所有结果均采用结构化定位（区域/段落序号/表格序号/行列号）；真实分页映射将在阶段四结合 Word/WPS/LibreOffice 渲染引擎实现。
2. **表格条件样式（`w:tblStylePr`）**：阶段一已解析表格样式的顶层 `pPr`/`rPr`，但尚未完整展开 `w:tblStylePr` 中的条件格式（如 `firstRow`、`band1Horz`、`lastCol`）。若某单元格字体/对齐仅依赖条件表格样式且未显式定义，后续阶段二/三可进一步细化。
3. **嵌入式图表与 SmartArt**：`word/charts/*.xml` 与 `word/diagrams/*.xml` 内的图形文本暂未纳入扫描；解析器检测到此类部件时会在 `parse_limitations` 中明确提示。
4. **OMML 数学公式**：`m:oMath` / `m:oMathPara` 内部的公式字符暂未纳入字体与不可见字符检查；检测到时会在 `parse_limitations` 中明确提示。
5. **旧版与受限格式**：暂不支持 `.doc`、`.docm`（含宏）、`.dotx`、`.pdf` 及加密保护的 DOCX；导入校验会拦截并给出明确原因。
6. **域代码结果（Complex Fields `w:fldChar`）**：自动页码、目录（TOC）等域代码内部指令文本与显示文本的精细区分将在阶段二段落分类与检查引擎中完善。
