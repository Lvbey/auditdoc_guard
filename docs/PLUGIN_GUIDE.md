# AuditDoc Guard 检查插件编写指南

> 本文档面向 **AI 助手和开发者**。照此文档编写即可生成可直接投入使用的检查插件，无需阅读源码。
> 文中所有字段名、类型、枚举值均与软件当前版本（v1.0.0）的实际代码一致。

---

## 0. 快速决策：该写哪种插件？

```
需求能用「在文本中查找某个正则 / 关键词 → 报问题」表达吗？
├── 能  → 写【声明式规则插件】（*.rules.yaml，零代码，推荐）
└── 不能（需要读字体、对齐、表格结构、节属性等 OOXML 信息，或需要复杂逻辑）
       → 写【Python 插件】（*.py）
```

典型例子：
| 需求 | 类型 |
|---|---|
| 正文出现「待补充」「TODO」即报 | YAML |
| 正文出现 `（…)` 中英文括号混用 | YAML（正则可表达） |
| 表格单元格内数字首尾有空格 | YAML |
| 正文段落首行缩进不是 2 字符 | Python（需读 `effective_format`） |
| 金额列字体不是仿宋 | Python（需读 run 级字体） |
| 标题没设置「与下段同页」 | Python（需读段落属性） |

---

## 1. 插件目录与生效方式

| 项目 | 值 |
|---|---|
| 插件目录 | `~/.auditdoc_guard/plugins/`（Windows：`C:\Users\<用户名>\.auditdoc_guard\plugins\`） |
| 生效时机 | **重启软件**后加载；运行中放入不自动加载 |
| 文件类型 | `*.rules.yaml`（声明式规则）、`*.py`（Python 插件） |
| 子目录 | **不**递归扫描，必须放在插件目录根下 |
| 查看目录 | 软件设置页「检查插件目录」 |

加载失败不会影响主程序。加载错误会在引擎 `plugin_errors` 列表中记录；Python 插件运行时异常会在检查结果中产出一条 `rule_id="PLUGIN-ERROR"` 的警告，内置检查照常执行。

---

## 2. 目录项（items）—— 插件与规范的接口

**每个检查项必须先声明为一个「目录项」**，否则规范页看不到、无法勾选、引擎不会执行。两种插件共用同一套目录项结构。

### 2.1 字段定义

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | str | ✅ | 全局唯一。**必须以插件 id 为前缀**（如插件 id 为 `myco.rules`，则项 id 必须是 `myco.rules.xxx`），否则加载被拒 |
| `label` | str | ✅ | 中文名，显示在规范页组装器 |
| `rule_id` | str | ✅ | 该项产出问题的 `rule_id`。引擎按它做细粒度过滤，**必须与实际产出的 `rule_id` 完全一致** |
| `group` | str | ❌ | 所属分组，默认 `plugin`。可选值见 2.2 |
| `path` | list[str] | ❌ | 规范 YAML 中的配置路径，如 `["myco", "check_todo"]` → 写到 `myco: {check_todo: true}`。不填则只通过 `checks:` 节管理 |
| `value_kind` | str | ❌ | 值类型，默认 `flag`。可选值见 2.3 |
| `unit` | str | ❌ | 数值单位（如 `字`、`pt`），显示在输入框旁 |
| `default` | any | ❌ | 默认值。`flag` 型默认 `false` |
| `description` | str | ❌ | 说明，显示在规范页 tooltip |

### 2.2 `group` 可选值

| group | 含义 | 归入引擎模块 |
|---|---|---|
| `plugin` | **插件扩展**（推荐，有独立分组） | — |
| `font` | 字体与字号 | font |
| `alignment` | 段落对齐 | alignment |
| `paragraph` | 段落排版 | paragraph |
| `table` | 表格单元格 | table |
| `amount` | 金额列专项 | amount |
| `invisible_chars` | 不可见字符 | invisible_chars |
| `page` | 页面格式 | page |
| `hidden_info` | 隐藏信息 | hidden_info |

> 建议新插件一律用 `plugin`，便于用户在规范页一眼区分内置与扩展项。

### 2.3 `value_kind` 可选值

| value_kind | 规范页控件 | 写入规范 YAML 的值 | 适用 |
|---|---|---|---|
| `flag` | 「开关项」文字 | 启用时写 `True` 到 path | 纯开关，无参数（**默认**） |
| `bool` | 是/否复选框 | `true`/`false` | 需要显式开关值 |
| `number` | 小数输入框 | 数值 | 阈值、字号等 |
| `int` | 整数输入框（0–6） | 整数 | 小数位数等 |
| `text` | 文本框 | 字符串 | 字体名、关键词 |
| `choice` | 单选下拉 | 选项 code | 枚举值（需在 Python 插件中另附 choices，YAML 规则插件不建议用） |

### 2.4 规范 YAML 中的最终形态

用户在规范页勾选并保存后，插件项会同时写到两处：

```yaml
# 1) checks 节：每项一条，记录启用状态与值
checks:
  - {id: myco.rules.todo, enabled: true, value: null}      # flag 型 value 为 null
  - {id: myco.py.limit, enabled: true, value: 800}         # number 型记录实际值

# 2) path 指向的配置节（便于插件直接读 config）
myco:
  check_todo: true
  limit: 800
```

未勾选时：`flag` 型显式写 `false` 到 path；其他类型删除 path 节点。

---

## 3. 声明式规则插件（`*.rules.yaml`）

### 3.1 完整结构

```yaml
plugin:
  id: myco.rules              # 必填，唯一前缀
  name: 本单位专项检查         # 显示名
  version: "1.0"
  description: 一句话说明
  # module: paragraph         # 可选，缺省按 group 推导；一般不需要填
  items:                      # 必填，非空
    - id: myco.rules.todo
      label: 待办标记残留
      group: plugin
      rule_id: MYCO-TODO
      path: [myco, check_todo]
      default: false
      description: 正文出现 TODO / 待补充等占位标记。

rules:                        # 必填，非空；每条引用一个 item
  - item: myco.rules.todo
    scope: body
    pattern: '(?i)\bTODO\b|待补充|XXX+'
    severity: warning
    label: 待办标记
    expected: 正式报告不应残留待办标记
    suggestion: 发现「{m}」，请补充完整或删除。
```

### 3.2 `rules` 条目字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `item` | ✅ | 引用 `plugin.items` 中的 id，必须存在 |
| `pattern` | ✅ | Python `re` 正则（`re.search` 语义）。**YAML 中正则含 `\` 或特殊字符时务必用单引号包裹** |
| `scope` | ❌ | 扫描范围，默认 `paragraph`，见 3.3 |
| `severity` | ❌ | `error` / `warning` / `info` / `needs_confirmation`，默认 `warning` |
| `label` | ❌ | 问题名称（`check_item`），默认用 item 的 label |
| `expected` | ❌ | 期望值文案，默认「符合规范要求」 |
| `suggestion` | ❌ | 建议文案，`{m}` 会被替换为命中的文本 |

### 3.3 `scope` 可选值

| scope | 扫描范围 | 问题分类（category） |
|---|---|---|
| `body` | **仅正文段落**（不含表格、页眉页脚、脚注） | 段落排版 |
| `paragraph` | **全文段落**（正文 + 表格单元格 + 页眉页脚 + 脚注尾注 + 文本框） | 段落排版 |
| `cell` | **仅表格单元格**内的段落（含嵌套表格） | 表格 |

### 3.4 执行语义

- 对每个段落文本执行 `re.search(pattern)`，命中即产出**一条**问题（同一段落同一规则不重复报）。
- 问题固定字段：`rule_id` = item 的 `rule_id`；`text_snippet` = 命中位置前后各 12 字；`actual_value` = `命中「<匹配文本前 30 字>」`。
- **规则只在对应 item 被启用时执行**。启用判定优先级：引擎 `enabled_items` → `path` 配置为真 → `checks:` 节中该项 `enabled: true`。三者都没有时**不执行**（保守，避免误报）。

### 3.5 常用正则片段

| 需求 | pattern |
|---|---|
| 中英文括号混用 `（…)` / `(…）` | `'（[^（）()]*\)\|[^（）()]*\(*\（[^（）()]*）'`（简化：`'（[^（）]*\)'` 与 `'\([^()]*）'` 分两条规则） |
| 千分位逗号后有空格 | `'\d,\s+\d'` |
| 连续标点 | `'[，。；：]{2,}'` |
| 中文与数字间无空格（审计报告通常要求有） | `'[\u4e00-\u9fff]\d'` |
| 全角数字/字母 | | `'[０-９Ａ-Ｚａ-ｚ]'` |
| 多个全角空格 | `'\u3000{2,}'` |
| 落款日期格式 `2024年12月31日` 之外的写法 | `'\d{4}[-/.]\d{1,2}[-/.]\d{1,2}'` |

---

## 4. Python 插件（`*.py`）

### 4.1 最小骨架

```python
from __future__ import annotations
from typing import Any, Dict, List, Tuple

from core.models import (
    CheckIssue, ContentArea, IssueCategory, LocationRef,
    ParsedDocument, Severity,
)

PLUGIN = {
    "id": "myco.py",
    "name": "本单位 Python 检查",
    "version": "1.0",
    "description": "说明",
    "module": "paragraph",           # 可选；仅影响挂载模块，一般无需关心
    "items": [
        {
            "id": "myco.py.long_para",
            "label": "超长段落",
            "group": "plugin",
            "rule_id": "MYCO-LONG-PARA",
            "path": ["myco", "max_paragraph_chars"],
            "value_kind": "number",
            "unit": "字",
            "default": 800,
            "description": "正文段落超过阈值字数时提示。",
        }
    ],
}


def check(doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
    """返回 (问题列表, 通过数)。必须可调用；异常会被引擎捕获并产出 PLUGIN-ERROR。"""
    issues: List[CheckIssue] = []
    passed = 0

    # 1. 读配置（规范 YAML）
    cfg = config.get("myco") or {}
    limit = cfg.get("max_paragraph_chars")
    if not isinstance(limit, (int, float)) or limit <= 0:
        return issues, 0    # path 无值 → 视为未启用

    # 2. 读 checks 节确认启用（path 有值时引擎已保证 enabled=True，此步可选）
    if not _is_enabled(config, "myco.py.long_para"):
        return issues, 0

    # 3. 遍历并产出
    for para in doc.paragraphs:
        n = len(para.text.strip())
        if not n:
            continue
        if n > limit:
            issues.append(CheckIssue(
                issue_id=0,                         # 引擎会重新编号
                file_name=doc.file_name,
                location=para.location,             # 直接复用段落的 LocationRef
                category=IssueCategory.PARAGRAPH,
                check_item="超长段落",
                actual_value=f"段落长度 {n} 字",
                expected_value=f"不超过 {limit} 字",
                severity=Severity.INFO,
                rule_id="MYCO-LONG-PARA",            # ★ 必须等于 item 的 rule_id
                suggestion="段落过长，建议拆分或改用列表 / 表格。",
                text_snippet=para.text[:40],
            ))
        else:
            passed += 1
    return issues, passed


def _is_enabled(config: Dict[str, Any], item_id: str) -> bool:
    checks = config.get("checks")
    if isinstance(checks, list):
        for e in checks:
            if isinstance(e, dict) and e.get("id") == item_id:
                return bool(e.get("enabled", False))
    if isinstance(checks, dict):
        st = checks.get(item_id)
        if isinstance(st, dict):
            return bool(st.get("enabled", False))
    return False
```

### 4.2 `PLUGIN` 元数据字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | ✅ | 唯一前缀，建议 `单位简称.用途`，**只允许字母、数字、下划线、点** |
| `name` | ❌ | 显示名，默认同 id |
| `version` | ❌ | 默认 `"1.0"` |
| `description` | ❌ | 说明 |
| `module` | ❌ | 挂载模块（仅信息用途，插件执行不受内置模块开关控制） |
| `items` | ✅ | 目录项列表，字段同第 2 节 |

### 4.3 `check()` 函数契约

```python
def check(doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]
```

- **必须返回二元组** `(issues, passed)`；`passed` 为通过检查的计数（用于统计）。
- 产出的每条 `CheckIssue.rule_id` **必须等于某个已声明 item 的 `rule_id`**，否则引擎细粒度过滤时会丢弃该问题。
- 抛出异常不会拖垮整次检查，但会产出一条 `PLUGIN-ERROR` 警告——请在插件内部自行 `try/except` 处理可预见的错误。
- **严格只读**：绝不修改 `doc` 或磁盘文件。

### 4.4 启用判定（插件自行处理）

引擎对 Python 插件**不**做内置模块级别的开关控制，由插件自己判断是否执行。推荐顺序：

1. 读 `path` 对应的配置值，无值或为假 → 不执行；
2. 或读 `config["checks"]` 中该项 `enabled`（见 4.1 的 `_is_enabled`）；
3. 引擎在产出后还会按 `enabled_items` 再过滤一遍，双保险。

---

## 5. `ParsedDocument` API 速查

### 5.1 文档顶层

```python
doc.file_name: str                  # 文件名
doc.file_path: str
doc.sha256: str
doc.paragraphs: List[ParsedParagraph]        # 正文段落（不含表格内）
doc.tables: List[ParsedTable]                # 正文顶层表格
doc.sections: List[Section]                  # 节（页面设置）
doc.header_paragraphs / footer_paragraphs    # 页眉 / 页脚段落
doc.header_tables / footer_tables            # 页眉 / 页脚中的表格
doc.footnote_paragraphs / endnote_paragraphs # 脚注 / 尾注
doc.textbox_paragraphs                       # 文本框段落
doc.hidden_info: HiddenInfoSummary           # 批注数、修订数、隐藏文字数等
doc.parse_limitations: List[str]             # 解析器记录的限制说明

# 遍历器（推荐）
doc.iter_all_paragraphs()   # 全文段落：正文 + 表格(含嵌套) + 页眉页脚 + 脚注尾注 + 文本框
doc.iter_all_tables()       # 全部表格：正文 + 页眉页脚，含嵌套
```

### 5.2 `ParsedParagraph`

```python
para.location: LocationRef          # 定位信息，直接传给 CheckIssue.location
para.text: str                      # 段落全文（各 run 拼接）
para.role: ParagraphRole            # 分类角色，见 5.6
para.style_id / para.style_name: Optional[str]
para.num_id: Optional[str]          # 编号列表 ID（非空 = 列表项）
para.ilvl: Optional[int]            # 列表层级
para.runs: List[ParsedRun]
para.effective_format: EffectiveParagraphFormat
para.is_tracked_insertion / para.is_tracked_deletion: bool
```

### 5.3 `EffectiveParagraphFormat`（段落有效格式，已做样式继承解析）

每个属性均为 `ResolvedValue`，用 `.value` 取值、`.status` 判断可信度：

```python
fmt = para.effective_format
fmt.alignment                       # AlignmentType: LEFT/CENTER/RIGHT/JUSTIFY/DISTRIBUTE/INDETERMINATE
fmt.first_line_indent_chars         # float，首行缩进字符数
fmt.first_line_indent_twips         # int
fmt.left_indent_twips / right_indent_twips
fmt.space_before_pt / space_after_pt  # float
fmt.line_spacing                    # float
fmt.line_spacing_rule               # str
fmt.keep_with_next: bool            # 「与下段同页」
fmt.keep_lines_together: bool       # 「段中不分页」
fmt.page_break_before: bool         # 「段前分页」
fmt.widow_control: bool
```

> `ResolvedValue.status` ∈ `{"resolved", "indeterminate"}`。为 `indeterminate` 时应产出 `Severity.NEEDS_CONFIRMATION` 而非直接判错。

**首行缩进有两个独立属性**，务必注意：
- `first_line_indent_chars` 读的是 OOXML `w:firstLineChars`（Word 中以「字符」为单位设置缩进时才写入，`200` = 2 字符）；
- `first_line_indent_twips` 读的是 `w:firstLine`（以厘米 / 磅设置时写入）。
- 只用字符或只用绝对值设置，另一个就是 `0` / `ooxml_default`。**直接读 `first_line_indent_chars` 会把「用厘米设置的 2 字符缩进」误判为 0**。
- 正确做法：复用内置的 `_estimate_first_line_chars(para)`——优先 `firstLineChars`，否则按首 run 字号把 twips 换算为字符数；返回 `None` 表示无法判断。

### 5.4 `ParsedRun`（文本片段及其字体）

```python
run.text: str
run.run_index: int
run.effective_format: EffectiveRunFormat
run.is_tracked_insertion / run.is_tracked_deletion: bool
run.char_style_id: Optional[str]
```

`EffectiveRunFormat` 字段（均为 `ResolvedValue`，`.value` 取值）：

| 字段 | 含义 | `.value` 类型 |
|---|---|---|
| `east_asia_font` | 中文字体 | str |
| `latin_font` | 英文/数字字体 | str |
| `cs_font` | 复杂文种字体 | str |
| `size_pt` | 字号（磅） | float |
| `size_cn_name` | 中文字号名（如「小四」） | Optional[str] |
| `bold` / `italic` / `underline` / `strike` | 加粗/斜体/下划线/删除线 | bool |
| `color_rgb` | 字体颜色 | str（如 `"FF0000"`） |
| `char_spacing_pt` | 字符间距 | float |
| `hidden` | 是否隐藏文字 | bool |

**注意**：字体检查只在 run **含对应文字**时才有意义。例如中文字体只对含汉字的 run 判定；纯数字单元格的中文字体设为什么都不影响显示。写检查时先用正则筛选 run。

### 5.5 表格

```python
tbl.table_index: int                # 1-based
tbl.area: ContentArea               # 正文 / 页眉 / 页脚
tbl.rows: List[ParsedRow]
tbl.style_id: Optional[str]

row.row_index: int                  # 1-based
row.is_header: bool                 # 仅反映 w:tblHeader 显式标注；★ 很多文档不写，判表头请用 classify_table_columns 的 header_rows
row.cells: List[ParsedCell]

cell.row_index / cell.col_index: int          # 均 1-based
cell.grid_span: int                            # 水平合并跨列数
cell.v_merge: Optional[str]                    # "restart" / "continue"
cell.is_merged_continuation: bool              # 被合并掉的占位单元格 → 通常跳过
cell.vertical_alignment: Optional[str]
cell.shading_fill: Optional[str]               # 底纹色
cell.paragraphs: List[ParsedParagraph]
cell.nested_tables: List[ParsedTable]
cell.text: str                                 # 各段落用 \n 拼接
```

**辅助函数**（可直接 import 使用）：

```python
from checks.table_checker import classify_table_columns, detect_header_row_indices
header_rows, col_headers, col_types = classify_table_columns(tbl, amt_cfg=None)
# header_rows: List[int]            表头行号
# col_headers: Dict[int, str]       列号 → 表头文本（跨列表头已合并）
# col_types:   Dict[int, TableColumnType]  列号 → serial/text/amount/quantity/date/ratio/unknown
```

### 5.6 枚举值

```python
ParagraphRole: report_title | heading1 | heading2 | heading3 | body | date | signature
             | table_title | table_header | table_text | table_amount
             | header | footer | footnote | endnote | textbox | empty | unknown

Severity:          ERROR="错误" | WARNING="警告" | NEEDS_CONFIRMATION="待确认" | INFO="提示"
IssueCategory:     FONT | ALIGNMENT | PARAGRAPH | TABLE | AMOUNT | INVISIBLE_CHAR | PAGE | HIDDEN_INFO
ContentArea:       BODY | TABLE | HEADER | FOOTER | FOOTNOTE | ENDNOTE | TEXTBOX | PAGE | DOCUMENT
AlignmentType:     LEFT | CENTER | RIGHT | JUSTIFY | DISTRIBUTE | INDETERMINATE
TableColumnType:   serial | text | amount | quantity | date | ratio | unknown
```

### 5.7 `CheckIssue` 完整字段

```python
CheckIssue(
    issue_id: int = 0,          # 引擎统一重新编号，填 0 即可
    file_name: str,             # doc.file_name
    location: LocationRef,      # 直接用 para.location；无合适定位时 LocationRef(area=ContentArea.DOCUMENT)
    category: IssueCategory,    # 决定报告分表
    check_item: str,            # 问题名称，如「正文字体」
    actual_value: str,          # 实际情况，如「仿宋」
    expected_value: str,        # 期望情况，如「宋体」
    severity: Severity,
    rule_id: str,               # ★ 必须与 item.rule_id 一致
    suggestion: str,            # 修改建议
    text_snippet: str = "",     # 原文片段（≤48 字），便于用户定位
    risk_type: Optional[str] = None,  # 格式错误 | 隐私风险 | 文档结构风险 | 提醒事项
)
```

### 5.8 `LocationRef`

```python
LocationRef(
    area: ContentArea,                    # 必填
    paragraph_index: Optional[int] = None,
    table_index: Optional[int] = None,    # 1-based
    row_index: Optional[int] = None,
    col_index: Optional[int] = None,
    section_index: Optional[int] = None,
    part_name: Optional[str] = None,      # 如 "word/header1.xml"
    note_id: Optional[str] = None,
    nested_table_path: Optional[str] = None,
    page_number: Optional[int] = None,    # 通常为 None（不伪造页码）
)
loc.format_position()   # → "正文 表格2 第3行第1列 段落1"
```

---

## 6. 可复用的内置工具函数

| 函数 | 来源 | 用途 |
|---|---|---|
| `_estimate_first_line_chars(para)` | `checks.paragraph_checker` | **首行缩进字符数**（chars 优先，twips 按字号换算；无法判断返回 `None`）|
| `classify_table_columns(tbl, amt_cfg)` / `detect_header_row_indices(tbl)` | `checks.table_checker` | 表头行 / 列类型识别 |
| `build_paragraph_snippet(para)` | `core.models` | 带角色的段落摘要 |
| `find_mismatched_brackets(text)` | `checks.bracket_checker` | 括号混用检测 |
| `find_thousand_numbers(text)` | `checks.body_number_checker` | 千分位数字识别 |
| `normalize_expected_alignments(x)` / `format_alignment_cn(x)` | `checks.alignment_checker` | 对齐枚举转中文 |
| `InvisibleCharChecker().scan_paragraph(file_name, para)` | `checks.invisible_char_checker` | 不可见字符扫描 |

> 这些函数名以 `_` 开头的属于模块内部实现，但在当前版本可直接 import；软件升级后可能变动，插件中引用时请加 `try/except ImportError` 兜底。

---

## 7. 完整示例

### 7.1 声明式：中英文括号混用 + 中文数字间缺空格

```yaml
plugin:
  id: acme.format
  name: 事务所格式专项
  version: "1.0"
  description: 正文格式专项检查。
  items:
    - id: acme.format.bracket
      label: 正文括号混用
      group: plugin
      rule_id: ACME-BRACKET
      path: [acme, check_bracket]
      default: false
      description: 检测「（…）」与「(…)」混用。
    - id: acme.format.cn_digit_space
      label: 中文与数字间空格
      group: plugin
      rule_id: ACME-CN-DIGIT
      path: [acme, check_cn_digit]
      default: false
      description: 中文与数字之间应有空格，如「2024 年」。

rules:
  - item: acme.format.bracket
    scope: body
    pattern: '（[^（）()]*\)'
    severity: error
    label: 中文左括号配英文右括号
    expected: 左右括号使用同一语言类型
    suggestion: 发现「{m}」，请统一为「（…）」或「(…)」。
  - item: acme.format.bracket
    scope: body
    pattern: '\([^()（）]*）'
    severity: error
    label: 英文左括号配中文右括号
    expected: 左右括号使用同一语言类型
    suggestion: 发现「{m}」，请统一为「（…）」或「(…)」。
  - item: acme.format.cn_digit_space
    scope: body
    pattern: '[\u4e00-\u9fff]\d|\d[\u4e00-\u9fff]'
    severity: info
    label: 中文与数字间缺空格
    expected: 中文与数字之间保留一个空格
    suggestion: 发现「{m}」，建议在中文与数字之间加空格。
```

### 7.2 Python：正文首行缩进必须为 2 字符

```python
from __future__ import annotations
from typing import Any, Dict, List, Tuple

from checks.paragraph_checker import _estimate_first_line_chars
from core.models import (
    CheckIssue, IssueCategory, ParsedDocument, ParagraphRole, Severity,
)

PLUGIN = {
    "id": "acme.indent",
    "name": "首行缩进检查",
    "version": "1.0",
    "description": "正文段落首行缩进必须为指定字符数。",
    "items": [{
        "id": "acme.indent.body",
        "label": "正文首行缩进",
        "group": "plugin",
        "rule_id": "ACME-INDENT",
        "path": ["acme_indent", "chars"],
        "value_kind": "number",
        "unit": "字符",
        "default": 2,
        "description": "仅检查分类为 body 的段落。",
    }],
}

def check(doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
    issues: List[CheckIssue] = []
    passed = 0
    cfg = config.get("acme_indent") or {}
    expected = cfg.get("chars")
    if not isinstance(expected, (int, float)):
        return issues, 0

    for para in doc.paragraphs:
        if para.role != ParagraphRole.BODY or not para.text.strip():
            continue
        # 优先 firstLineChars；无则按首 run 字号把 twips 换算成字符数（见 5.3 说明）
        actual = _estimate_first_line_chars(para)
        if actual is None:
            issues.append(CheckIssue(
                issue_id=0, file_name=doc.file_name, location=para.location,
                category=IssueCategory.PARAGRAPH, check_item="正文首行缩进",
                actual_value="无法判断", expected_value=f"{expected} 字符",
                severity=Severity.NEEDS_CONFIRMATION, rule_id="ACME-INDENT",
                suggestion="未能可靠解析首行缩进，请人工核对。",
                text_snippet=para.text[:40],
            ))
            continue
        if abs(actual - float(expected)) > 0.25:    # 允许 ±0.25 字符误差
            issues.append(CheckIssue(
                issue_id=0, file_name=doc.file_name, location=para.location,
                category=IssueCategory.PARAGRAPH, check_item="正文首行缩进",
                actual_value=f"{actual:g} 字符", expected_value=f"{expected} 字符",
                severity=Severity.ERROR, rule_id="ACME-INDENT",
                suggestion=f"请将首行缩进调整为 {expected} 字符。",
                text_snippet=para.text[:40],
            ))
        else:
            passed += 1
    return issues, passed
```

### 7.3 Python：表格金额列字体检查（演示 run 级访问与列类型）

```python
from __future__ import annotations
import re
from typing import Any, Dict, List, Tuple

from core.models import CheckIssue, IssueCategory, ParsedDocument, Severity, TableColumnType
from checks.table_checker import classify_table_columns

_CJK = re.compile(r"[\u4e00-\u9fff]")

PLUGIN = {
    "id": "acme.amtfont",
    "name": "金额列字体检查",
    "version": "1.0",
    "description": "金额列含中文的单元格字体必须为指定字体。",
    "items": [{
        "id": "acme.amtfont.ea",
        "label": "金额列中文字体",
        "group": "plugin",
        "rule_id": "ACME-AMT-EA",
        "path": ["acme_amt", "east_asia_font"],
        "value_kind": "text",
        "default": "仿宋",
        "description": "只检查含汉字的 run。",
    }],
}

def check(doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
    issues: List[CheckIssue] = []
    passed = 0
    expected = (config.get("acme_amt") or {}).get("east_asia_font")
    if not isinstance(expected, str) or not expected.strip():
        return issues, 0

    for tbl in doc.iter_all_tables():
        header_rows, _, col_types = classify_table_columns(tbl)
        for row in tbl.rows:
            # 用 classify_table_columns 的表头行号，而不是 row.is_header：
            # 后者只反映 w:tblHeader 显式标注，大量文档不写。
            if row.row_index in header_rows:
                continue
            for cell in row.cells:
                if cell.is_merged_continuation or col_types.get(cell.col_index) != TableColumnType.AMOUNT:
                    continue
                for para in cell.paragraphs:
                    for run in para.runs:
                        if not _CJK.search(run.text):
                            continue                        # 纯数字 run 不判字体
                        rv = run.effective_format.east_asia_font
                        actual = rv.value if rv.status.value == "resolved" else None
                        if actual == expected:
                            passed += 1
                            continue
                        issues.append(CheckIssue(
                            issue_id=0, file_name=doc.file_name, location=para.location,
                            category=IssueCategory.TABLE, check_item="金额列中文字体",
                            actual_value=str(actual or "无法判断"), expected_value=expected,
                            severity=Severity.ERROR if actual else Severity.NEEDS_CONFIRMATION,
                            rule_id="ACME-AMT-EA",
                            suggestion=f"请将金额列中文字体改为「{expected}」。",
                            text_snippet=para.text[:40],
                        ))
    return issues, passed
```

---

## 8. 编写检查清单（提交前逐项核对）

- [ ] 插件 `id` 唯一，所有 `items[].id` 以它为前缀（`<plugin_id>.<name>`）
- [ ] 每个 item 的 `rule_id` 与实际产出的 `CheckIssue.rule_id` **完全一致**
- [ ] YAML 中的正则用单引号包裹；含 `\` 的已验证能被 Python `re` 编译
- [ ] `path` 不与内置配置路径冲突（内置顶层键：`profile / classification / report_title / heading1-3 / body / date / signature / table_title / table / page / invisible_chars / hidden_info / bracket_check / body_number / checks`）
- [ ] Python 插件：`check()` 返回 `(List[CheckIssue], int)` 二元组
- [ ] Python 插件：不修改 `doc`，不写磁盘，不联网
- [ ] Python 插件：配置缺失 / 类型错误时安全返回 `([], 0)`，不抛异常
- [ ] 枚举用 `from core.models import ...` 导入，不手写字符串
- [ ] 本地验证：放入插件目录 → 重启 → 规范页「插件扩展」组可见 → 勾选保存 → 检查含目标问题的 docx 能报、不含的不报

---

## 9. 本地验证脚本

把下面脚本保存为 `_verify_plugin.py`，放在项目根目录运行（需项目源码环境）：

```python
"""用法：python _verify_plugin.py <插件文件路径>"""
import os, sys, shutil, tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
plugin = Path(sys.argv[1]).resolve()
td = Path(tempfile.mkdtemp())
pdir = td / "plugins"; pdir.mkdir()
shutil.copy(plugin, pdir)

import rules.plugins as P
P.get_plugins_dir = lambda: pdir
plugins, errors = P.load_plugins()
print("加载结果:", [(p.plugin_id, p.kind, [i.item_id for i in p.items]) for p in plugins])
print("加载错误:", errors)
if errors or not plugins:
    sys.exit(1)

from core.check_engine import CheckEngine
from rules.rule_manager import RuleManager
from rules.check_catalog import read_checks, write_checks
from docx import Document

rm = RuleManager(custom_dir=td / "custom")
eng = CheckEngine(rm)
print("引擎插件错误:", eng.plugin_errors)

rm.copy_profile("audit_report_reference", "verify", "验证规范")
cfg = rm.load_profile("verify")
checks = read_checks(cfg)
for p in plugins:
    for it in p.items:
        checks[it.item_id] = {"enabled": True, "value": it.default_value if it.value_kind != "flag" else True}
write_checks(cfg, checks)
rm.save_custom_profile("verify", cfg)
print("已写入配置:", {k: v for k, v in cfg.items() if not isinstance(v, (list, dict)) or k == "checks"})

doc = Document()
doc.add_paragraph(input("请输入一段测试正文: ") or "TODO 待补充，2024 年。")
sample = td / "sample.docx"; doc.save(str(sample))

res = eng.check_file(sample, profile="verify")
plugin_rids = {it.rule_patterns[0] for p in plugins for it in p.items}
hits = [i for i in res.issues if i.rule_id in plugin_rids or i.rule_id == "PLUGIN-ERROR"]
print(f"插件产出 {len(hits)} 条:")
for i in hits:
    print(f"  {i.rule_id} | {i.check_item} | {i.actual_value} | {i.suggestion}")
```

---

## 10. 常见错误与排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 规范页看不到插件项 | 加载失败 / id 前缀不对 / rule_id 为空 | 查看引擎 `plugin_errors`；核对 items 字段 |
| 「items[0] id 必须以插件 id 开头」 | item.id 前缀与 plugin.id 不一致 | 改为 `<plugin_id>.xxx` |
| 「value_kind 无效」 | 拼写错误 | 只允许 flag/bool/number/int/text/choice |
| 「rule_id 归属应为唯一」或问题被吞 | 产出 rule_id 与 item.rule_id 不一致 | 统一 |
| 规范页阈值显示 True | value_kind 用了 flag 但需要数值 | 改 `number` / `int` |
| 规则明明匹配却不报 | item 未被启用（path 无值且 checks 无记录） | 在规范页勾选并保存 |
| 检查结果出现 PLUGIN-ERROR | `check()` 抛异常 | 看提示中的异常文本；插件内加 try/except |
| 数值项保存时报「必须在 0 到 N 之间」 | 超出校验范围 | pt/字符/mm 单位上限 200；其他单位上限 100000 |
| 修改插件后不生效 | 未重启 | 插件在引擎构造时加载一次 |
| 表头行被当成数据行报错 | 用 `row.is_header` 判表头 | 改用 `classify_table_columns(tbl)` 返回的 `header_rows` |
| 用厘米设置的缩进被判成 0 | 只读了 `first_line_indent_chars` | 用 `_estimate_first_line_chars(para)` |
| 短段落没被 `role == BODY` 命中 | 分类器要求 ≥20 字或有句读 / 缩进才判 body | 这是预期行为；要检查短段落请放宽角色过滤 |

---

## 附：与内置检查重叠时的处理

内置已有：字体/字号/加粗等 7 类段落与表格属性、对齐、缩进间距分页、金额列小数位/千分位/对齐/疑似列策略、不可见字符 6 项、页面 8 项、隐藏信息 6 项、括号混用、表格单元格数字/文字空格、正文千分位数字中间空格与两位小数。

写插件前先确认需求是否已被内置覆盖（规范页搜索框可查）。若只是参数不同（如字体期望值），**直接在规范页改内置项的值**，不需要写插件。
