"""可自由组装的检查项目录（唯一事实来源）。

设计目标：把「检查能力」拆成一个个原子项（对象 × 属性），如
「正文中文字体」「表格表头字体」「金额列中文字体」等，用户新建/编辑规范时
按需勾选组装，功能全部内置，但规范到底检查哪些内容由用户自由决定。

- 每个目录项包含：稳定 ID、所属分组、中文标签、值类型、YAML 读写路径、
  以及对应检查器 rule_id 的匹配模式（供引擎过滤与结果页归属）。
- 规范 YAML 通过顶层 ``checks:`` 节持久化组装结果：``[{id, enabled, value}]``。
- 旧规范（无 ``checks`` 节）首次加载时按既有角色节自动迁移生成。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

# ── 分组（顺序即 UI 展示顺序）──
GROUP_FONT = "font"
GROUP_ALIGN = "alignment"
GROUP_PARAGRAPH = "paragraph"
GROUP_TABLE = "table"
GROUP_AMOUNT = "amount"
GROUP_INVISIBLE = "invisible_chars"
GROUP_PAGE = "page"
GROUP_HIDDEN = "hidden_info"
GROUP_PLUGIN = "plugin"  # 插件扩展（动态注入，可为本组或任一内置组）

CHECK_GROUPS: List[Tuple[str, str]] = [
    (GROUP_FONT, "字体与字号"),
    (GROUP_ALIGN, "段落对齐"),
    (GROUP_PARAGRAPH, "段落排版（缩进/间距/分页）"),
    (GROUP_TABLE, "表格单元格"),
    (GROUP_AMOUNT, "金额列专项"),
    (GROUP_INVISIBLE, "不可见字符扫描"),
    (GROUP_PAGE, "页面格式与分节"),
    (GROUP_HIDDEN, "文档隐藏信息"),
    (GROUP_PLUGIN, "插件扩展"),
]

GROUP_LABEL: Dict[str, str] = dict(CHECK_GROUPS)

# 值类型
VK_TEXT = "text"          # 自由文本（字体名等）
VK_NUMBER = "number"      # 数值（字号 / 缩进 / 间距 / 毫米）
VK_CHOICE = "choice"      # 单选枚举（对齐 / 方向 / 纸张 / 策略）
VK_BOOL = "bool"          # 布尔
VK_FLAG = "flag"          # 仅开关，无值（如不可见字符扫描项）
VK_INT = "int"            # 整数（小数位数）

ALIGN_CHOICES: List[Tuple[str, str]] = [
    ("LEFT", "左对齐"),
    ("CENTER", "居中对齐"),
    ("RIGHT", "右对齐"),
    ("JUSTIFY", "两端对齐"),
    ("DISTRIBUTE", "分散对齐"),
]
ORIENT_CHOICES: List[Tuple[str, str]] = [("PORTRAIT", "纵向"), ("LANDSCAPE", "横向")]
PAPER_CHOICES: List[Tuple[str, str]] = [
    ("A4", "A4（210×297mm）"),
    ("A3", "A3（297×420mm）"),
    ("B5", "B5（176×250mm）"),
    ("Letter", "信纸（Letter）"),
]
SUSPECTED_CHOICES: List[Tuple[str, str]] = [
    ("needs_confirmation", "标为待确认（推荐，人工复核）"),
    ("treat_as_amount", "直接按金额列检查"),
    ("ignore", "忽略不提示"),
]
BOOL_CHOICES: List[Tuple[bool, str]] = [(True, "是"), (False, "否")]

ALIGN_LABEL: Dict[str, str] = {c: lbl for c, lbl in ALIGN_CHOICES}


@dataclass(frozen=True)
class CatalogItem:
    """一个可组装的原子检查项。"""

    item_id: str                       # 稳定 ID（写入 YAML checks 节）
    group: str                         # 所属分组
    label: str                         # 中文名（如「正文中文字体」）
    value_kind: str = VK_FLAG          # 值类型
    rule_patterns: Tuple[str, ...] = ()  # 匹配检查器 rule_id（支持 "PREFIX*SUFFIX"）
    path: Tuple[str, ...] = ()         # YAML 配置路径（如 ("body","font","east_asia")）
    choices: Tuple[Tuple[Any, str], ...] = ()  # VK_CHOICE 的选项
    unit: str = ""                     # 数值单位（pt / 字符 / mm）
    default_value: Any = None          # 新建规范且未配置时的默认值
    removable: bool = True             # 是否允许在规范中关闭
    description: str = ""              # 说明文案
    # 值格式化（用于只读展示），None 时按 value_kind 默认格式化
    formatter: Optional[Callable[[Any], str]] = None


def _dig(cfg: Dict[str, Any], path: Sequence[str]) -> Any:
    node: Any = cfg
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _set(cfg: Dict[str, Any], path: Sequence[str], value: Any) -> None:
    if not path:
        return
    node: Any = cfg
    for key in path[:-1]:
        if not isinstance(node.get(key), dict):
            node[key] = {}
        node = node[key]
    node[path[-1]] = value


def _erase(cfg: Dict[str, Any], path: Sequence[str]) -> None:
    """删除路径末键；若父字典因此为空则一并清理（保持 YAML 简洁）。"""
    if not path:
        return
    _set(cfg, path, None)
    node: Any = cfg
    parents: List[Tuple[Any, str]] = []
    for key in path[:-1]:
        if not isinstance(node.get(key), dict):
            return
        parents.append((node, key))
        node = node[key]
    node.pop(path[-1], None)
    for parent, key in reversed(parents):
        if isinstance(parent.get(key), dict) and not parent[key]:
            parent.pop(key, None)
        else:
            break


def _fmt_num(v: Any, unit: str = "") -> str:
    try:
        s = f"{float(v):g}"
    except (TypeError, ValueError):
        return "—"
    return f"{s}{unit}" if unit else s


def _fmt_align(v: Any) -> str:
    if isinstance(v, (list, tuple)):
        return "或".join(ALIGN_LABEL.get(str(x).upper(), str(x)) for x in v)
    if v is None:
        return "—"
    return ALIGN_LABEL.get(str(v).upper(), str(v))


def _fmt_orient(v: Any) -> str:
    return dict(ORIENT_CHOICES).get(str(v).upper(), "—") if v is not None else "—"


def _fmt_bool(v: Any) -> str:
    return "是" if bool(v) else "否"


def _fmt_font_bold(v: Any) -> str:
    return "加粗" if bool(v) else "不加粗"


def _fmt_font_italic(v: Any) -> str:
    return "斜体" if bool(v) else "不斜体"


def _fmt_font_underline(v: Any) -> str:
    return "有下划线" if bool(v) else "无下划线"


def _fmt_font_strike(v: Any) -> str:
    return "有删除线" if bool(v) else "无删除线"


def _kw_formatter(v: Any) -> str:
    if isinstance(v, list):
        return "，".join(str(x) for x in v) if v else "（无）"
    return "—"


# 段落角色（对象）与配置键 / 中文名
_PARA_ROLES: List[Tuple[str, str]] = [
    ("report_title", "报告标题"),
    ("heading1", "一级标题"),
    ("heading2", "二级标题"),
    ("heading3", "三级标题"),
    ("body", "正文"),
    ("table_title", "表标题"),
    ("date", "日期"),
    ("signature", "落款"),
]
# 表格列类型（对象）与配置键 / 中文名
_TABLE_COLS: List[Tuple[str, str]] = [
    ("header", "表格表头"),
    ("text", "表格文字"),
    ("amount", "金额列"),
    ("serial", "序号列"),
    ("quantity", "数量列"),
    ("date", "日期列"),
    ("ratio", "比例列"),
]

_FONT_PROPS: List[Tuple[str, str, str, str]] = [
    # (属性键, 中文名, rule 后缀, 值类型)
    ("east_asia", "中文字体", "EA", VK_TEXT),
    ("latin", "英文字体", "LATIN", VK_TEXT),
    ("size_pt", "字号", "SIZE", VK_NUMBER),
    ("bold", "加粗", "BOLD", VK_BOOL),
    ("italic", "斜体", "ITALIC", VK_BOOL),
    ("underline", "下划线", "UNDERLINE", VK_BOOL),
    ("strike", "删除线", "STRIKE", VK_BOOL),
]


def _build_catalog() -> List[CatalogItem]:
    items: List[CatalogItem] = []

    # ── 字体与字号：段落角色 × 字体属性 ──
    role_rule_prefix = {
        "report_title": "FONT-REPORT_TITLE",
        "heading1": "FONT-HEADING1",
        "heading2": "FONT-HEADING2",
        "heading3": "FONT-HEADING3",
        "body": "FONT-BODY",
        "table_title": "FONT-TABLE_TITLE",
        "date": "FONT-DATE",
        "signature": "FONT-SIGNATURE",
    }
    for role, role_label in _PARA_ROLES:
        for prop, prop_label, suffix, kind in _FONT_PROPS:
            fmt = None
            unit = "pt" if prop == "size_pt" else ""
            if prop == "bold":
                fmt = _fmt_font_bold
            elif prop == "italic":
                fmt = _fmt_font_italic
            elif prop == "underline":
                fmt = _fmt_font_underline
            elif prop == "strike":
                fmt = _fmt_font_strike
            items.append(
                CatalogItem(
                    item_id=f"{role}.font.{prop}",
                    group=GROUP_FONT,
                    label=f"{role_label}{prop_label}",
                    value_kind=kind,
                    rule_patterns=(f"{role_rule_prefix[role]}-{suffix}",),
                    path=(role, "font", prop),
                    unit=unit,
                    formatter=fmt,
                )
            )
    # 正文数字字体（独立项）
    items.append(
        CatalogItem(
            item_id="body.font.digit_font",
            group=GROUP_FONT,
            label="正文数字字体",
            value_kind=VK_TEXT,
            rule_patterns=("FONT-BODY-DIGIT",),
            path=("body", "font", "digit_font"),
        )
    )

    # ── 段落对齐：段落角色 × 对齐 ──
    for role, role_label in _PARA_ROLES:
        items.append(
            CatalogItem(
                item_id=f"{role}.alignment",
                group=GROUP_ALIGN,
                label=f"{role_label}对齐方式",
                value_kind=VK_CHOICE,
                rule_patterns=(f"ALIGN-{role.upper()}",),
                path=(role, "alignment"),
                choices=tuple(ALIGN_CHOICES),
            )
        )
    # 无法判定角色的短段落 → 待确认提示（检查器无配置键，默认开启；禁用后不再提示）
    items.append(
        CatalogItem(
            item_id="align.unknown_role",
            group=GROUP_ALIGN,
            label="未知类型段落提示",
            value_kind=VK_FLAG,
            rule_patterns=("ALIGN-UNKNOWN-ROLE",),
            path=("classification", "check_unknown_role"),
            default_value=True,
            description="无法自动判定类型（标题/正文/落款）的段落标为待确认。",
        )
    )

    # ── 段落排版：角色 × 缩进/间距/分页 ──
    para_props: List[Tuple[str, str, str, str, str, Any]] = [
        # (键, 中文名, rule 后缀, 值类型, 单位, 默认)
        ("first_line_indent_chars", "首行缩进", "INDENT", VK_NUMBER, "字符", 2.0),
        ("space_before_pt", "段前间距", "SPACE_BEFORE_PT", VK_NUMBER, "pt", 0.0),
        ("space_after_pt", "段后间距", "SPACE_AFTER_PT", VK_NUMBER, "pt", 0.0),
        ("page_break_before", "段前分页", "PAGE_BREAK_BEFORE", VK_BOOL, "", False),
        ("keep_with_next", "与下段同页", "KEEP_WITH_NEXT", VK_BOOL, "", False),
        ("keep_lines_together", "段中不分页", "KEEP_LINES_TOGETHER", VK_BOOL, "", False),
        ("widow_control", "孤行控制", "WIDOW_CONTROL", VK_BOOL, "", True),
    ]
    for role, role_label in _PARA_ROLES:
        for key, label, suffix, kind, unit, default in para_props:
            items.append(
                CatalogItem(
                    item_id=f"{role}.{key}",
                    group=GROUP_PARAGRAPH,
                    label=f"{role_label}{label}",
                    value_kind=kind,
                    rule_patterns=(f"PARA-{role.upper()}-{suffix}",),
                    path=(role, key),
                    unit=unit,
                    default_value=default,
                )
            )

    # 括号混用包裹检测（全文级，不区分角色；默认关闭，需在规范中显式启用）
    items.append(
        CatalogItem(
            item_id="bracket.mixed_pair",
            group=GROUP_PARAGRAPH,
            label="中英文括号混用包裹",
            value_kind=VK_FLAG,
            rule_patterns=("BRK-MIXED-PAIR",),
            path=("bracket_check", "check_mixed_brackets"),
            default_value=False,
            description="检测左右括号语言类型不一致的情况，如「（2024 年度)」「(见附注）」。",
        )
    )

    # 正文千分位数字格式（仅含逗号千位分隔符的数字；默认关闭，需在规范中显式启用）
    items.extend(
        [
            CatalogItem(
                item_id="body_number.inner_spaces",
                group=GROUP_PARAGRAPH,
                label="正文千分位数字中间空格",
                value_kind=VK_FLAG,
                rule_patterns=("BODY-NUM-INNER-WS",),
                path=("body_number", "check_inner_spaces"),
                default_value=False,
                description="检测正文段落中含千位分隔符的数字中间是否有空格，如「1, 234.56」「1 ,234」。无逗号数字不检查。",
            ),
            CatalogItem(
                item_id="body_number.two_decimals",
                group=GROUP_PARAGRAPH,
                label="正文千分位数字两位小数",
                value_kind=VK_FLAG,
                rule_patterns=("BODY-NUM-DECIMALS",),
                path=("body_number", "check_two_decimals"),
                default_value=False,
                description="检测正文段落中含千位分隔符的数字末尾是否保留两位小数，如「1,234」「1,234.5」不合规。无逗号数字不检查。",
            ),
        ]
    )

    # ── 表格单元格：字体 + 对齐 ──
    for col, col_label in _TABLE_COLS:
        if col == "amount":
            continue  # 金额列字体/对齐归入「金额列专项」
        for prop, prop_label, suffix, kind in _FONT_PROPS:
            fmt = None
            unit = "pt" if prop == "size_pt" else ""
            if prop == "bold":
                fmt = _fmt_font_bold
            elif prop == "italic":
                fmt = _fmt_font_italic
            elif prop == "underline":
                fmt = _fmt_font_underline
            elif prop == "strike":
                fmt = _fmt_font_strike
            items.append(
                CatalogItem(
                    item_id=f"table.{col}.font.{prop}",
                    group=GROUP_TABLE,
                    label=f"{col_label}{prop_label}",
                    value_kind=kind,
                    rule_patterns=(f"TBL-{col.upper()}-FONT-{suffix}",),
                    path=("table", col, "font", prop),
                    unit=unit,
                    formatter=fmt,
                )
            )
        items.append(
            CatalogItem(
                item_id=f"table.{col}.alignment",
                group=GROUP_TABLE,
                label=f"{col_label}对齐方式",
                value_kind=VK_CHOICE,
                rule_patterns=(f"TBL-{col.upper()}-ALIGN",),
                path=("table", col, "alignment"),
                choices=tuple(ALIGN_CHOICES),
            )
        )

    # ── 表格单元格内容空格（全文表格级；默认关闭，需在规范中显式启用）──
    items.extend(
        [
            CatalogItem(
                item_id="table.cell_whitespace.number",
                group=GROUP_TABLE,
                label="数字内容空格",
                value_kind=VK_FLAG,
                rule_patterns=("TBL-WS-NUMBER",),
                path=("table", "cell_whitespace", "check_number"),
                default_value=False,
                description="检测表格单元格中数字内容左右或中间是否有多余空格，如「 1,234.56」「1 234.56」。",
            ),
            CatalogItem(
                item_id="table.cell_whitespace.text",
                group=GROUP_TABLE,
                label="文字内容空格",
                value_kind=VK_FLAG,
                rule_patterns=("TBL-WS-TEXT",),
                path=("table", "cell_whitespace", "check_text"),
                default_value=False,
                description="检测表格单元格中文字内容左右或中间是否有多余空格，如「 主营业务收入」「应收 账款」。",
            ),
        ]
    )

    # ── 金额列专项 ──
    for prop, prop_label, suffix, kind in _FONT_PROPS:
        fmt = None
        unit = "pt" if prop == "size_pt" else ""
        if prop == "bold":
            fmt = _fmt_font_bold
        elif prop == "italic":
            fmt = _fmt_font_italic
        elif prop == "underline":
            fmt = _fmt_font_underline
        elif prop == "strike":
            fmt = _fmt_font_strike
        items.append(
            CatalogItem(
                item_id=f"table.amount.font.{prop}",
                group=GROUP_AMOUNT,
                label=f"金额列{prop_label}",
                value_kind=kind,
                rule_patterns=(f"AMT-FONT-{suffix}",),
                path=("table", "amount", "font", prop),
                unit=unit,
                formatter=fmt,
            )
        )
    items.extend(
        [
            CatalogItem(
                item_id="table.amount.alignment",
                group=GROUP_AMOUNT,
                label="金额列对齐方式",
                value_kind=VK_CHOICE,
                rule_patterns=("AMT-ALIGN",),
                path=("table", "amount", "alignment"),
                choices=tuple(ALIGN_CHOICES),
            ),
            CatalogItem(
                item_id="table.amount.decimal_places",
                group=GROUP_AMOUNT,
                label="金额小数位数",
                value_kind=VK_INT,
                rule_patterns=("AMT-DECIMAL",),
                path=("table", "amount", "decimal_places"),
                unit="位",
                default_value=2,
            ),
            CatalogItem(
                item_id="table.amount.check_decimal_consistency",
                group=GROUP_AMOUNT,
                label="金额小数位同列一致性",
                value_kind=VK_BOOL,
                rule_patterns=("AMT-DECIMAL-CONSISTENCY",),
                path=("table", "amount", "check_decimal_consistency"),
                default_value=True,
            ),
            CatalogItem(
                item_id="table.amount.require_thousand_separator",
                group=GROUP_AMOUNT,
                label="金额千分位分隔符",
                value_kind=VK_BOOL,
                rule_patterns=("AMT-THOUSAND-SEP",),
                path=("table", "amount", "require_thousand_separator"),
                default_value=False,
            ),
            CatalogItem(
                item_id="table.amount.suspected_column_policy",
                group=GROUP_AMOUNT,
                label="疑似金额列识别策略",
                value_kind=VK_CHOICE,
                rule_patterns=("AMT-COL-CONFIRM",),
                path=("table", "amount", "suspected_column_policy"),
                choices=tuple(SUSPECTED_CHOICES),
                default_value="needs_confirmation",
            ),
            CatalogItem(
                item_id="table.amount.format_nonnum",
                group=GROUP_AMOUNT,
                label="金额列非数字内容",
                value_kind=VK_FLAG,
                rule_patterns=("AMT-FORMAT-NONNUM",),
                path=("table", "amount", "check_format_nonnum"),
                default_value=True,
                removable=True,
                description="金额列出现非数字说明文字（如「见附注」）时标为待确认。",
            ),
            CatalogItem(
                item_id="table.amount.header_keywords",
                group=GROUP_AMOUNT,
                label="金额列表头关键词",
                value_kind=VK_TEXT,
                rule_patterns=(),
                path=("table", "amount", "header_keywords"),
                formatter=_kw_formatter,
                description="表头含这些关键词的列按金额列检查。",
            ),
            CatalogItem(
                item_id="table.amount.exclude_keywords",
                group=GROUP_AMOUNT,
                label="金额列排除关键词",
                value_kind=VK_TEXT,
                rule_patterns=(),
                path=("table", "amount", "exclude_keywords"),
                formatter=_kw_formatter,
                description="表头含这些关键词的列不按金额列检查。",
            ),
        ]
    )

    # ── 不可见字符 ──
    inv_items: List[Tuple[str, str, Tuple[str, ...], str, str]] = [
        ("inv.listed", "零宽/双向控制等不可见字符", ("INV-U+200B", "INV-U+200C", "INV-U+200D", "INV-U+FEFF", "INV-U+200E", "INV-U+200F", "INV-U+202A", "INV-U+202B", "INV-U+202C", "INV-U+202D", "INV-U+202E", "INV-U+2066", "INV-U+2067", "INV-U+2068", "INV-U+2069", "INV-U+00AD"), "check_listed_invisible", "零宽空格、BOM、双向控制字符等。"),
        ("inv.control", "异常控制字符", ("INV-U+0000", "INV-U+0001", "INV-U+0002", "INV-U+0003", "INV-U+0004", "INV-U+0005", "INV-U+0006", "INV-U+0007", "INV-U+0008", "INV-U+000B", "INV-U+000C", "INV-U+000E", "INV-U+000F", "INV-U+2028", "INV-U+2029"), "check_control_chars", "Cc 类控制字符与异常换行符。"),
        ("inv.tabs", "制表符", ("INV-U+0009",), "check_tabs", "制表符（Tab）。"),
        ("inv.fullwidth", "全角空格", ("INV-U+3000",), "check_fullwidth_space", "全角空格 U+3000。"),
        ("inv.consecutive", "连续空格", ("INV-U+0020",), "check_consecutive_spaces", "两个及以上连续半角空格。"),
        ("inv.special_ws", "特殊 Unicode 空白", ("INV-U+00A0", "INV-U+202F", "INV-U+2000", "INV-U+2001", "INV-U+2002", "INV-U+2003", "INV-U+2004", "INV-U+2005", "INV-U+2006", "INV-U+2007", "INV-U+2008", "INV-U+2009", "INV-U+200A", "INV-U+205F", "INV-U+1680"), "check_special_whitespace", "不换行空格、窄空格等各类 Unicode Zs 空白。"),
    ]
    for iid, label, patterns, key, desc in inv_items:
        path: Tuple[str, ...] = ("invisible_chars", key)
        items.append(
            CatalogItem(
                item_id=iid,
                group=GROUP_INVISIBLE,
                label=label,
                value_kind=VK_FLAG,
                rule_patterns=patterns,
                path=path,
                default_value=default,
                description=desc,
            )
        )

    # ── 页面格式 ──
    items.extend(
        [
            CatalogItem(
                item_id="page.paper_size",
                group=GROUP_PAGE,
                label="纸张大小",
                value_kind=VK_CHOICE,
                rule_patterns=("PAGE-PAPER-SIZE",),
                path=("page", "paper_size"),
                choices=tuple(PAPER_CHOICES),
                default_value="A4",
            ),
            CatalogItem(
                item_id="page.orientation",
                group=GROUP_PAGE,
                label="页面方向",
                value_kind=VK_CHOICE,
                rule_patterns=("PAGE-ORIENTATION",),
                path=("page", "orientation"),
                choices=tuple(ORIENT_CHOICES),
                default_value="PORTRAIT",
            ),
            CatalogItem(
                item_id="page.margin_top_mm",
                group=GROUP_PAGE,
                label="上边距",
                value_kind=VK_NUMBER,
                rule_patterns=("PAGE-MARGIN_TOP_MM",),
                path=("page", "margin_top_mm"),
                unit="mm",
                default_value=25.4,
            ),
            CatalogItem(
                item_id="page.margin_bottom_mm",
                group=GROUP_PAGE,
                label="下边距",
                value_kind=VK_NUMBER,
                rule_patterns=("PAGE-MARGIN_BOTTOM_MM",),
                path=("page", "margin_bottom_mm"),
                unit="mm",
                default_value=25.4,
            ),
            CatalogItem(
                item_id="page.margin_left_mm",
                group=GROUP_PAGE,
                label="左边距",
                value_kind=VK_NUMBER,
                rule_patterns=("PAGE-MARGIN_LEFT_MM",),
                path=("page", "margin_left_mm"),
                unit="mm",
                default_value=31.8,
            ),
            CatalogItem(
                item_id="page.margin_right_mm",
                group=GROUP_PAGE,
                label="右边距",
                value_kind=VK_NUMBER,
                rule_patterns=("PAGE-MARGIN_RIGHT_MM",),
                path=("page", "margin_right_mm"),
                unit="mm",
                default_value=31.8,
            ),
            CatalogItem(
                item_id="page.margin_tolerance_mm",
                group=GROUP_PAGE,
                label="页边距容差",
                value_kind=VK_NUMBER,
                rule_patterns=(),
                path=("page", "margin_tolerance_mm"),
                unit="mm",
                default_value=2.0,
            ),
            CatalogItem(
                item_id="page.section_diff",
                group=GROUP_PAGE,
                label="分节页面差异",
                value_kind=VK_FLAG,
                rule_patterns=("PAGE-SECTION-DIFF",),
                path=("page", "check_section_differences"),
                default_value=True,
            ),
        ]
    )

    # ── 隐藏信息 ──
    hidden_items: List[Tuple[str, str, str, str]] = [
        ("hidden.revisions", "未接受的修订记录", "HID-REVISIONS", "check_revisions"),
        ("hidden.comments", "文档批注", "HID-COMMENTS", "check_comments"),
        ("hidden.hidden_text", "隐藏文字", "HID-VANISH-TEXT", "check_hidden_text"),
        ("hidden.metadata", "作者元数据", "HID-METADATA", "check_author_metadata"),
        ("hidden.external_links", "外部链接", "HID-EXTERNAL-LINKS", "check_external_links"),
        ("hidden.embedded_objects", "嵌入对象", "HID-EMBEDDED-OBJECTS", "check_embedded_objects"),
    ]
    for iid, label, rule, key in hidden_items:
        items.append(
            CatalogItem(
                item_id=iid,
                group=GROUP_HIDDEN,
                label=label,
                value_kind=VK_FLAG,
                rule_patterns=(rule,),
                path=("hidden_info", key),
                default_value=True,
            )
        )

    return items


CATALOG: List[CatalogItem] = _build_catalog()

# 旧版「子项 ID」→ 新版目录项 ID 的映射（旧 check_items 节迁移用）。
# 一个旧子项可能对应多个目录项（如 font_east_asia 覆盖所有角色的中文字体）。
LEGACY_TO_CATALOG: Dict[str, List[str]] = {}
for _role, _ in _PARA_ROLES:
    LEGACY_TO_CATALOG.setdefault("font_east_asia", []).append(f"{_role}.font.east_asia")
    LEGACY_TO_CATALOG.setdefault("font_latin", []).append(f"{_role}.font.latin")
    LEGACY_TO_CATALOG.setdefault("font_size", []).append(f"{_role}.font.size_pt")
    LEGACY_TO_CATALOG.setdefault("font_bold", []).append(f"{_role}.font.bold")
    LEGACY_TO_CATALOG.setdefault("font_italic", []).append(f"{_role}.font.italic")
    LEGACY_TO_CATALOG.setdefault("font_underline", []).append(f"{_role}.font.underline")
    LEGACY_TO_CATALOG.setdefault("font_strike", []).append(f"{_role}.font.strike")
    LEGACY_TO_CATALOG.setdefault("align_paragraph", []).append(f"{_role}.alignment")
    LEGACY_TO_CATALOG.setdefault("para_indent", []).append(f"{_role}.first_line_indent_chars")
    LEGACY_TO_CATALOG.setdefault("para_space", []).extend(
        [f"{_role}.space_before_pt", f"{_role}.space_after_pt"]
    )
    LEGACY_TO_CATALOG.setdefault("para_pagination", []).extend(
        [
            f"{_role}.page_break_before",
            f"{_role}.keep_with_next",
            f"{_role}.keep_lines_together",
            f"{_role}.widow_control",
        ]
    )
LEGACY_TO_CATALOG.setdefault("align_paragraph", []).append("align.unknown_role")
# 括号混用检测挂在 paragraph 模块下，与段落对齐项同组迁移（旧规范默认视为未启用）
LEGACY_TO_CATALOG.setdefault("align_paragraph", []).append("bracket.mixed_pair")
# 正文千分位数字检测同样挂在 paragraph 模块下
LEGACY_TO_CATALOG.setdefault("align_paragraph", []).extend(
    ["body_number.inner_spaces", "body_number.two_decimals"]
)
LEGACY_TO_CATALOG.setdefault("font_digit", []).append("body.font.digit_font")
for _col, _ in _TABLE_COLS:
    if _col == "amount":
        continue
    LEGACY_TO_CATALOG.setdefault("font_east_asia", []).append(f"table.{_col}.font.east_asia")
    LEGACY_TO_CATALOG.setdefault("font_latin", []).append(f"table.{_col}.font.latin")
    LEGACY_TO_CATALOG.setdefault("font_size", []).append(f"table.{_col}.font.size_pt")
    LEGACY_TO_CATALOG.setdefault("font_bold", []).append(f"table.{_col}.font.bold")
    LEGACY_TO_CATALOG.setdefault("font_italic", []).append(f"table.{_col}.font.italic")
    LEGACY_TO_CATALOG.setdefault("font_underline", []).append(f"table.{_col}.font.underline")
    LEGACY_TO_CATALOG.setdefault("font_strike", []).append(f"table.{_col}.font.strike")
    LEGACY_TO_CATALOG.setdefault("table_align", []).append(f"table.{_col}.alignment")
# 单元格内容空格检测挂在 table 模块下，与表格对齐项同组迁移（旧规范默认视为未启用）
LEGACY_TO_CATALOG.setdefault("table_align", []).extend(
    ["table.cell_whitespace.number", "table.cell_whitespace.text"]
)
LEGACY_TO_CATALOG.setdefault("font_east_asia", []).append("table.amount.font.east_asia")
LEGACY_TO_CATALOG.setdefault("font_latin", []).append("table.amount.font.latin")
LEGACY_TO_CATALOG.setdefault("font_size", []).append("table.amount.font.size_pt")
LEGACY_TO_CATALOG.setdefault("font_bold", []).append("table.amount.font.bold")
LEGACY_TO_CATALOG.setdefault("font_italic", []).append("table.amount.font.italic")
LEGACY_TO_CATALOG.setdefault("font_underline", []).append("table.amount.font.underline")
LEGACY_TO_CATALOG.setdefault("font_strike", []).append("table.amount.font.strike")
LEGACY_TO_CATALOG.update(
    {
        "amount_align": ["table.amount.alignment"],
        "amount_decimal": ["table.amount.decimal_places", "table.amount.check_decimal_consistency"],
        "amount_thousand": ["table.amount.require_thousand_separator"],
        "amount_suspected": ["table.amount.suspected_column_policy"],
        "amount_format": ["table.amount.format_nonnum"],
        "inv_listed": ["inv.listed"],
        "inv_control": ["inv.control"],
        "inv_tabs": ["inv.tabs"],
        "inv_fullwidth": ["inv.fullwidth"],
        "inv_consecutive": ["inv.consecutive"],
        "inv_special_ws": ["inv.special_ws"],
        "page_paper": ["page.paper_size"],
        "page_orientation": ["page.orientation"],
        "page_margin": [
            "page.margin_top_mm",
            "page.margin_bottom_mm",
            "page.margin_left_mm",
            "page.margin_right_mm",
        ],
        "page_section_diff": ["page.section_diff"],
        "hidden_revisions": ["hidden.revisions"],
        "hidden_comments": ["hidden.comments"],
        "hidden_text": ["hidden.hidden_text"],
        "hidden_metadata": ["hidden.metadata"],
        "hidden_links": ["hidden.external_links"],
        "hidden_objects": ["hidden.embedded_objects"],
    }
)
CATALOG_LEGACY_KEY: Dict[str, str] = {}
for _legacy, _ids in LEGACY_TO_CATALOG.items():
    for _iid in _ids:
        CATALOG_LEGACY_KEY.setdefault(_iid, _legacy)


def legacy_enabled_map_to_checks(legacy: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """旧 ``check_items: {旧子项ID: bool}`` → 新版 checks（值从底层配置读取）。"""
    checks = sync_checks_from_config(config)
    for legacy_id, ids in LEGACY_TO_CATALOG.items():
        if legacy_id in legacy and not bool(legacy[legacy_id]):
            for iid in ids:
                checks[iid] = dict(checks.get(iid, {"value": None}), enabled=False)
    return checks


CATALOG_BY_ID: Dict[str, CatalogItem] = {it.item_id: it for it in CATALOG}
CATALOG_BY_GROUP: Dict[str, List[CatalogItem]] = {g: [] for g, _ in CHECK_GROUPS}
for _it in CATALOG:
    CATALOG_BY_GROUP[_it.group].append(_it)

# ── 插件目录项动态注入 ──

_PLUGIN_ITEMS: List[CatalogItem] = []


def _all_items() -> List[CatalogItem]:
    """内置目录 + 已注册的插件目录项。"""
    return CATALOG + _PLUGIN_ITEMS


def register_plugin_items(items: List[CatalogItem]) -> List[str]:
    """把插件目录项注入全局目录；返回被拒绝的 item_id（与内置冲突或重复）。"""
    rejected: List[str] = []
    for it in items:
        if it.item_id in CATALOG_BY_ID:
            rejected.append(it.item_id)
            continue
        CATALOG_BY_ID[it.item_id] = it
        CATALOG_BY_GROUP.setdefault(it.group, []).append(it)
        _PLUGIN_ITEMS.append(it)
    if _PLUGIN_ITEMS:
        # 兼容层按分组镜像，需同步
        try:
            from rules import check_items as _ci

            _ci.ITEMS_BY_MODULE.clear()
            _ci.ITEMS_BY_MODULE.update({m: list(v) for m, v in CATALOG_BY_GROUP.items()})
            _ci.CHECK_ITEMS[:] = [it for g, _ in CHECK_GROUPS for it in CATALOG_BY_GROUP.get(g, [])]
        except Exception:  # noqa: BLE001
            pass
    return rejected


def unregister_plugin_items() -> None:
    """移除全部插件目录项（重新加载插件前调用）。"""
    for it in _PLUGIN_ITEMS:
        CATALOG_BY_ID.pop(it.item_id, None)
        lst = CATALOG_BY_GROUP.get(it.group)
        if lst and it in lst:
            lst.remove(it)
    _PLUGIN_ITEMS.clear()
    try:
        from rules import check_items as _ci

        _ci.ITEMS_BY_MODULE.clear()
        _ci.ITEMS_BY_MODULE.update({m: list(v) for m, v in CATALOG_BY_GROUP.items()})
        _ci.CHECK_ITEMS[:] = [it for g, _ in CHECK_GROUPS for it in CATALOG_BY_GROUP.get(g, [])]
    except Exception:  # noqa: BLE001
        pass


def plugin_items() -> List[CatalogItem]:
    return list(_PLUGIN_ITEMS)


# ── 规范 checks 节读写 ──

def read_checks(config: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """读取规范 checks 节 → {item_id: {"enabled": bool, "value": Any}}。

    兼容任意形态；未知 ID 忽略。
    """
    out: Dict[str, Dict[str, Any]] = {}
    raw = config.get("checks") if isinstance(config, dict) else None
    if isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            iid = str(entry.get("id", ""))
            if iid in CATALOG_BY_ID:
                out[iid] = {
                    "enabled": bool(entry.get("enabled", True)),
                    "value": entry.get("value"),
                }
    return out


def write_checks(config: Dict[str, Any], checks: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """把组装结果写回规范 checks 节（就地修改并返回）。

    同时按 ``enabled``/``value`` 同步底层角色配置节，确保检查器读到的值一致：
    - 启用且有值 → 写入 path
    - 启用且无值（flag 型或未填）→ 若 path 当前无值则写默认值
    - 禁用 → 若该 path 不被其他启用项共享则删除（保持 YAML 干净）
    """
    cfg = config if isinstance(config, dict) else {}
    ordered: List[Dict[str, Any]] = []
    # 避免共享 path（如 body.font 与正文字号多个项）被误删：先收集所有启用项路径
    enabled_paths: Dict[Tuple[str, ...], List[str]] = {}
    for it in _all_items():
        state = checks.get(it.item_id)
        if state is None or state.get("enabled", False):
            enabled_paths.setdefault(it.path, []).append(it.item_id)

    for it in _all_items():
        state = checks.get(it.item_id)
        if state is None:
            continue
        enabled = bool(state.get("enabled", True))
        value = state.get("value")
        entry: Dict[str, Any] = {"id": it.item_id, "enabled": enabled}
        if it.value_kind != VK_FLAG:
            if path_is_keywords(it.path):
                entry["value"] = _parse_keywords(value)
            else:
                entry["value"] = value if value not in (None, "") else it.default_value
        ordered.append(entry)

        if not it.path:
            continue
        if enabled:
            if it.value_kind == VK_FLAG:
                _set(cfg, it.path, True)
            elif path_is_keywords(it.path):
                _set(cfg, it.path, _parse_keywords(value))
            else:
                v = value if value not in (None, "") else it.default_value
                _set(cfg, it.path, v)
        else:
            if it.value_kind == VK_FLAG:
                # flag 型禁用必须显式写 False：检查器对缺失键普遍回退为默认开启
                _set(cfg, it.path, False)
            elif it.path not in enabled_paths:
                _erase(cfg, it.path)

    cfg["checks"] = ordered
    return cfg


def path_is_keywords(path: Sequence[str]) -> bool:
    return bool(path) and str(path[-1]).endswith("_keywords")


def _parse_keywords(value: Any) -> List[str]:
    """字符串（中英文逗号/顿号/分号分隔）或列表 → 去重关键词列表。"""
    if isinstance(value, (list, tuple)):
        parts = [str(x) for x in value]
    else:
        import re

        parts = re.split(r"[,，、;；\n]+", str(value or ""))
    out: List[str] = []
    for p in parts:
        s = p.strip()
        if s and s not in out:
            out.append(s)
    return out


def sync_checks_from_config(config: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """按底层角色配置节反推 checks 状态（迁移旧规范 / 表单修改后回写）。

    规则：
    - flag 型：path 处显式为 False → 禁用；为 True → 启用；未设置 → 启用当且仅当
      检查器默认即开启（``removable`` 且 ``default_value`` 为 True 的项除外，
      例如 inv.listed / inv.control / inv.special_ws 检查器默认即扫描）。
    - 其他类型：path 处有值 → 启用且 value=该值；否则 → 禁用。
    """
    cfg = config if isinstance(config, dict) else {}
    out: Dict[str, Dict[str, Any]] = {}
    for it in _all_items():
        v = _dig(cfg, it.path) if it.path else None
        if it.value_kind == VK_FLAG:
            if v is None:
                # 检查器默认开启的扫描项（无显式键）视为启用；需显式开启的项视为禁用
                on = bool(it.default_value) and it.item_id in _DEFAULT_ON_FLAGS
            else:
                on = bool(v)
            out[it.item_id] = {"enabled": on, "value": None}
        else:
            on = v is not None and v != ""
            out[it.item_id] = {"enabled": on, "value": v if on else None}
    return out


# 检查器在无显式配置键时默认开启的扫描项（迁移旧规范时视为启用）
_DEFAULT_ON_FLAGS = {
    "align.unknown_role",
    "inv.listed",
    "inv.control",
    "inv.special_ws",
    "hidden.revisions",
    "hidden.comments",
    "hidden.hidden_text",
    "hidden.metadata",
    "hidden.external_links",
    "hidden.embedded_objects",
    "table.amount.check_decimal_consistency",
    "table.amount.format_nonnum",
    "page.section_diff",
}


def merge_checks_with_config(
    config: Dict[str, Any], overrides: Optional[Dict[str, Dict[str, Any]]] = None
) -> Dict[str, Dict[str, Any]]:
    """规范 checks 节 + 临时覆盖（如检查页临时调整，不写回规范）。

    优先级：``checks`` 节 > 旧 ``check_items`` 节（自动迁移） > 按底层配置反推。
    """
    cfg = config if isinstance(config, dict) else {}
    base = read_checks(cfg)
    if not base:
        legacy = cfg.get("check_items")
        if isinstance(legacy, dict):
            base = legacy_enabled_map_to_checks(legacy, cfg)
        else:
            base = sync_checks_from_config(cfg)
    if overrides:
        for iid, st in overrides.items():
            if iid in CATALOG_BY_ID:
                base[iid] = dict(st)
    return base


def enabled_item_ids(checks: Dict[str, Dict[str, Any]]) -> List[str]:
    return [iid for iid, st in checks.items() if st.get("enabled", False)]


def format_item_value(item: CatalogItem, value: Any) -> str:
    """把项的值格式化为可读文本（用于只读展示）。"""
    if item.value_kind == VK_FLAG:
        return "检查"
    if value is None or value == "" or value == []:
        return "—"
    if item.formatter is not None:
        try:
            return str(item.formatter(value))
        except Exception:
            return "—"
    if isinstance(value, (list, tuple)):
        return _kw_formatter(value)
    if item.value_kind == VK_CHOICE:
        for code, label in item.choices:
            if str(code).upper() == str(value).upper() or code == value:
                return label
        return str(value)
    if item.value_kind in (VK_NUMBER, VK_INT):
        return _fmt_num(value, item.unit)
    if item.value_kind == VK_BOOL:
        return _fmt_bool(value)
    return str(value)


def checks_summary(checks: Dict[str, Dict[str, Any]]) -> Dict[str, List[Tuple[str, str]]]:
    """按分组汇总启用的检查项 → {group: [(label, 可读值), ...]}（用于检查页按组展示）。"""
    out: Dict[str, List[Tuple[str, str]]] = {g: [] for g, _ in CHECK_GROUPS}
    for it in _all_items():
        st = checks.get(it.item_id)
        if not st or not st.get("enabled", False):
            continue
        out.setdefault(it.group, []).append((it.label, format_item_value(it, st.get("value"))))
    return out


def enabled_rule_filter(checks: Dict[str, Dict[str, Any]]):
    """返回判断函数：rule_id 对应目录项被禁用时返回 True；全部启用时返回 None。"""
    disabled = [it for it in _all_items() if it.rule_patterns and not checks.get(it.item_id, {}).get("enabled", False)]
    if not disabled:
        return None

    def _disabled(rule_id: str) -> bool:
        for it in disabled:
            for pat in it.rule_patterns:
                if _match_pattern(rule_id, pat):
                    return True
        return False

    return _disabled


def _match_pattern(rule_id: str, pattern: str) -> bool:
    if "*" not in pattern:
        # 连续空格等按前缀匹配：INV-U+0020×3 / INV-U+0020×23 均归属 INV-U+0020
        if pattern.startswith("INV-") and rule_id.startswith(pattern + "×"):
            return True
        return rule_id == pattern
    prefix, _, suffix = pattern.partition("*")
    if prefix and not rule_id.startswith(prefix):
        return False
    if suffix and not rule_id.endswith(suffix):
        return False
    return True


def find_item_for_rule(rule_id: str) -> Optional[CatalogItem]:
    """rule_id → 目录项（用于结果页归属）。"""
    for it in _all_items():
        for pat in it.rule_patterns:
            if _match_pattern(rule_id, pat):
                return it
    return None


def filter_issues_by_checks(issues, checks: Dict[str, Dict[str, Any]]) -> Tuple[List[Any], int]:
    """按启用的目录项过滤问题列表；返回 (保留的问题, 被过滤数量)。"""
    is_disabled = enabled_rule_filter(checks)
    if is_disabled is None:
        return issues, 0
    kept: List[Any] = []
    removed = 0
    for iss in issues:
        if is_disabled(iss.rule_id or ""):
            removed += 1
        else:
            kept.append(iss)
    return kept, removed


def default_checks() -> Dict[str, Dict[str, Any]]:
    """全部目录项启用并取默认值（新建规范的起点）。"""
    return {
        it.item_id: {"enabled": True, "value": it.default_value}
        for it in _all_items()
    }


def empty_checks() -> Dict[str, Dict[str, Any]]:
    """全部禁用（用于「从零组装」）。"""
    return {it.item_id: {"enabled": False, "value": None} for it in _all_items()}


def checks_to_config_pair(checks: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """规范化：保证每个目录项都有条目且 value 类型正确。"""
    out: Dict[str, Dict[str, Any]] = {}
    for it in _all_items():
        st = checks.get(it.item_id) or {}
        enabled = bool(st.get("enabled", False))
        value = st.get("value")
        if enabled and (value in (None, "") and it.value_kind != VK_FLAG):
            value = it.default_value
        out[it.item_id] = {"enabled": enabled, "value": value}
    return out


def validate_checks(checks: Dict[str, Dict[str, Any]]) -> List[str]:
    """校验组装结果（值类型/范围），返回错误列表。"""
    errors: List[str] = []
    for it in _all_items():
        st = checks.get(it.item_id)
        if not st or not st.get("enabled", False):
            continue
        v = st.get("value")
        label = it.label
        if it.value_kind in (VK_NUMBER, VK_INT):
            if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
                errors.append(f"「{label}」必须为数值，当前为：{v}")
                continue
            if it.value_kind == VK_INT:
                if int(v) != v or v < 0 or v > 6:
                    errors.append(f"「{label}」必须为 0 到 6 之间的整数，当前为：{v}")
            elif v < 0 or v > (200 if it.unit in ("pt", "字符", "mm") else 100000):
                limit = 200 if it.unit in ("pt", "字符", "mm") else 100000
                errors.append(f"「{label}」必须在 0 到 {limit} 之间，当前为：{v}")
        elif it.value_kind == VK_CHOICE:
            valid = [str(c).upper() for c, _ in it.choices]
            if v is None or str(v).upper() not in valid:
                errors.append(f"「{label}」取值无效，当前为：{v}")
        elif it.value_kind == VK_BOOL:
            if not isinstance(v, bool):
                errors.append(f"「{label}」必须为布尔值，当前为：{v}")
        elif it.value_kind == VK_TEXT:
            if v is not None and not isinstance(v, (str, list)):
                errors.append(f"「{label}」必须为字符串，当前为：{v}")
            if isinstance(v, str) and not v.strip():
                errors.append(f"「{label}」不能为空字符串")
    return errors
