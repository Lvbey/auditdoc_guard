"""UI 纯 Python 状态与表单映射层（不依赖 PySide6，便于单元测试验证）。

提供：
1. 检查结果多维度筛选（按文件、分类、严重程度、页码、关键词，SRS 13.3）。
2. 多文件批量检查结果汇总统计（SRS 13.1）。
3. 规范 YAML 配置 <-> 可视化表单字段双向映射（SRS 12.4，全中文选项展示，普通用户无需手写 YAML）。
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Sequence, Tuple

from checks.table_checker import DEFAULT_AMOUNT_HEADER_KEYWORDS
from core.models import CheckIssue, CheckStatistics, DocumentCheckResult, Severity

# 规范管理页面全中文选项映射：(YAML 内部枚举值, 中文展示文案)
ALIGN_CHOICES: List[Tuple[str, str]] = [
    ("LEFT", "左对齐"),
    ("CENTER", "居中对齐"),
    ("RIGHT", "右对齐"),
    ("JUSTIFY", "两端对齐"),
    ("DISTRIBUTE", "分散对齐"),
]

ORIENT_CHOICES: List[Tuple[str, str]] = [
    ("PORTRAIT", "纵向"),
    ("LANDSCAPE", "横向"),
]

PAPER_CHOICES: List[Tuple[str, str]] = [
    ("A4", "A4（210×297mm）"),
    ("A3", "A3（297×420mm）"),
    ("B5", "B5（176×250mm）"),
    ("Letter", "信纸（Letter）"),
]

SUSPECTED_AMOUNT_CHOICES: List[Tuple[str, str]] = [
    ("needs_confirmation", "标为待确认（推荐，人工复核）"),
    ("treat_as_amount", "直接按金额列检查"),
    ("ignore", "忽略不提示"),
]

# 常用审计与办公字体列表（供下拉框选择，同时支持手动输入其他字体）
COMMON_CN_FONTS: List[str] = [
    "宋体",
    "仿宋",
    "仿宋_GB2312",
    "黑体",
    "楷体",
    "楷体_GB2312",
    "微软雅黑",
    "华文中宋",
    "方正小标宋简体",
    "方正仿宋_GBK",
    "等线",
    "思源宋体",
]

COMMON_LATIN_FONTS: List[str] = [
    "Times New Roman",
    "Arial",
    "Calibri",
    "Cambria",
    "Georgia",
    "Verdana",
    "Tahoma",
    "宋体",
]


def parse_keywords_text(text: str) -> List[str]:
    """将中英文逗号、顿号或分号分隔的关键词文本解析为去重列表。"""
    if not text or not text.strip():
        return []
    parts = re.split(r"[,，、;；\n]+", text.strip())
    result: List[str] = []
    for p in parts:
        item = p.strip()
        if item and item not in result:
            result.append(item)
    return result


def format_keywords_text(keywords: Any) -> str:
    """将关键词列表格式化为中文逗号分隔的可读文本。"""
    if not isinstance(keywords, (list, tuple)):
        return ""
    return "，".join(str(k).strip() for k in keywords if str(k).strip())


def aggregate_statistics(results: Sequence[DocumentCheckResult]) -> CheckStatistics:
    """汇总多个文档的检查统计指标。"""
    ok_results = [r for r in results if r.status == "ok"]
    return CheckStatistics(
        file_count=len(results),
        paragraph_count=sum(r.statistics.paragraph_count for r in ok_results),
        table_count=sum(r.statistics.table_count for r in ok_results),
        cell_count=sum(r.statistics.cell_count for r in ok_results),
        char_count=sum(r.statistics.char_count for r in ok_results),
        error_count=sum(r.statistics.error_count for r in ok_results),
        warning_count=sum(r.statistics.warning_count for r in ok_results),
        needs_confirmation_count=sum(r.statistics.needs_confirmation_count for r in ok_results),
        info_count=sum(r.statistics.info_count for r in ok_results),
        passed_check_count=sum(r.statistics.passed_check_count for r in ok_results),
    )


def collect_all_issues(results: Sequence[DocumentCheckResult]) -> List[CheckIssue]:
    """合并多文档结果中的全部问题。"""
    all_issues: List[CheckIssue] = []
    for res in results:
        if res.status == "ok":
            all_issues.extend(res.issues)
    return all_issues


def filter_issues(
    issues: Sequence[CheckIssue],
    file_name: str = "",
    category: str = "",
    severity: str = "",
    page_text: str = "",
    keyword: str = "",
) -> List[CheckIssue]:
    """按 SRS 13.3 支持多条件组合筛选与关键词搜索。"""
    kw = keyword.strip().lower()
    pg = page_text.strip()
    out: List[CheckIssue] = []
    for iss in issues:
        if file_name and file_name != "全部文件" and iss.file_name != file_name:
            continue
        if category and category != "全部分类" and iss.category.value != category:
            continue
        if severity and severity != "全部级别" and iss.severity.value != severity:
            continue
        if pg:
            if iss.page_number is None or str(iss.page_number) != pg:
                continue
        if kw:
            haystack = " ".join(
                [
                    iss.file_name,
                    iss.location.format_position(),
                    iss.category.value,
                    iss.check_item,
                    iss.actual_value,
                    iss.expected_value,
                    iss.rule_id,
                    iss.suggestion,
                    iss.text_snippet,
                ]
            ).lower()
            if kw not in haystack:
                continue
        out.append(iss)
    return out


def rule_config_to_form_dict(config: Dict[str, Any]) -> Dict[str, Any]:
    """将 YAML 规范字典提取为规范管理表单字段（SRS 12.4）。"""
    profile = config.get("profile", {})
    report_title = config.get("report_title", {})
    rt_font = report_title.get("font", {})
    body = config.get("body", {})
    body_font = body.get("font", {})
    h1 = config.get("heading1", {})
    h1_font = h1.get("font", {})
    h2 = config.get("heading2", {})
    h2_font = h2.get("font", {})
    h3 = config.get("heading3", {})
    h3_font = h3.get("font", {})
    table = config.get("table", {})
    tbl_header = table.get("header", {})
    tbl_header_font = tbl_header.get("font", {})
    tbl_text = table.get("text", {})
    tbl_text_font = tbl_text.get("font", {})
    tbl_amt = table.get("amount", {})
    tbl_amt_font = tbl_amt.get("font", {})
    page = config.get("page", {})

    amt_align = tbl_amt.get("alignment", "RIGHT")
    if isinstance(amt_align, list):
        amt_align = amt_align[0] if amt_align else "RIGHT"

    raw_amt_kws = tbl_amt.get("header_keywords")
    if not raw_amt_kws:
        raw_amt_kws = list(DEFAULT_AMOUNT_HEADER_KEYWORDS)

    return {
        "profile_name": str(profile.get("name", "")),
        "profile_version": str(profile.get("version", "1.0")),
        "report_title_ea_font": str(rt_font.get("east_asia", "黑体")),
        "body_ea_font": str(body_font.get("east_asia", "宋体")),
        "body_latin_font": str(body_font.get("latin", "Times New Roman")),
        "body_size_pt": float(body_font.get("size_pt", 12.0)),
        "body_bold": bool(body_font.get("bold", False)),
        "body_alignment": str(body.get("alignment", "JUSTIFY")),
        "body_indent_chars": float(body.get("first_line_indent_chars", 2.0)),
        "h1_ea_font": str(h1_font.get("east_asia", "黑体")),
        "h1_size_pt": float(h1_font.get("size_pt", 16.0)),
        "h1_bold": bool(h1_font.get("bold", True)),
        "h1_alignment": str(h1.get("alignment", "LEFT")),
        "h2_ea_font": str(h2_font.get("east_asia", "楷体")),
        "h3_ea_font": str(h3_font.get("east_asia", "仿宋")),
        "table_header_ea_font": str(tbl_header_font.get("east_asia", "宋体")),
        "table_header_alignment": str(tbl_header.get("alignment", "CENTER")),
        "table_text_ea_font": str(tbl_text_font.get("east_asia", "宋体")),
        "table_text_alignment": str(tbl_text.get("alignment", "LEFT")),
        "table_amount_ea_font": str(tbl_amt_font.get("east_asia", "宋体")),
        "table_amount_latin_font": str(tbl_amt_font.get("latin", "Times New Roman")),
        "table_amount_alignment": str(amt_align),
        "table_amount_decimals": int(tbl_amt.get("decimal_places", 2))
        if tbl_amt.get("decimal_places") is not None
        else 2,
        "table_amount_thousand_sep": bool(tbl_amt.get("require_thousand_separator", False)),
        "table_amount_suspected_policy": str(
            tbl_amt.get("suspected_column_policy", "needs_confirmation")
        ),
        "table_amount_header_keywords": format_keywords_text(raw_amt_kws),
        "table_amount_exclude_keywords": format_keywords_text(
            tbl_amt.get("exclude_keywords", [])
        ),
        "page_paper_size": str(page.get("paper_size", "A4")),
        "page_orientation": str(page.get("orientation", "PORTRAIT")),
    }


def apply_form_dict_to_rule_config(
    base_config: Dict[str, Any], form: Dict[str, Any]
) -> Dict[str, Any]:
    """将表单编辑结果写回 YAML 规范字典（保留其他未在表单展示的细粒度字段）。"""
    cfg = copy.deepcopy(base_config)
    cfg.setdefault("profile", {})["name"] = form["profile_name"]
    cfg["profile"]["version"] = form["profile_version"]

    if "report_title_ea_font" in form:
        cfg.setdefault("report_title", {}).setdefault("font", {})["east_asia"] = form[
            "report_title_ea_font"
        ]

    body = cfg.setdefault("body", {})
    body_font = body.setdefault("font", {})
    body_font["east_asia"] = form["body_ea_font"]
    body_font["latin"] = form["body_latin_font"]
    # 同步正文数字字体，避免用户修改正文英文字体后数字字体仍沿用旧值
    if "digit_font" in body_font:
        body_font["digit_font"] = form["body_latin_font"]
    body_font["size_pt"] = float(form["body_size_pt"])
    body_font["bold"] = bool(form["body_bold"])
    body["alignment"] = form["body_alignment"]
    body["first_line_indent_chars"] = float(form["body_indent_chars"])

    h1 = cfg.setdefault("heading1", {})
    h1_font = h1.setdefault("font", {})
    h1_font["east_asia"] = form["h1_ea_font"]
    h1_font["size_pt"] = float(form["h1_size_pt"])
    h1_font["bold"] = bool(form["h1_bold"])
    h1["alignment"] = form["h1_alignment"]

    if "h2_ea_font" in form:
        cfg.setdefault("heading2", {}).setdefault("font", {})["east_asia"] = form["h2_ea_font"]
    if "h3_ea_font" in form:
        cfg.setdefault("heading3", {}).setdefault("font", {})["east_asia"] = form["h3_ea_font"]

    table = cfg.setdefault("table", {})
    tbl_header = table.setdefault("header", {})
    tbl_header["alignment"] = form["table_header_alignment"]
    if "table_header_ea_font" in form:
        tbl_header.setdefault("font", {})["east_asia"] = form["table_header_ea_font"]

    tbl_text = table.setdefault("text", {})
    tbl_text["alignment"] = form["table_text_alignment"]
    if "table_text_ea_font" in form:
        tbl_text.setdefault("font", {})["east_asia"] = form["table_text_ea_font"]

    amt = table.setdefault("amount", {})
    amt["alignment"] = form["table_amount_alignment"]
    amt["decimal_places"] = int(form["table_amount_decimals"])
    amt["require_thousand_separator"] = bool(form["table_amount_thousand_sep"])
    if "table_amount_ea_font" in form:
        amt.setdefault("font", {})["east_asia"] = form["table_amount_ea_font"]
    if "table_amount_latin_font" in form:
        amt.setdefault("font", {})["latin"] = form["table_amount_latin_font"]
    if "table_amount_suspected_policy" in form:
        amt["suspected_column_policy"] = form["table_amount_suspected_policy"]
    if "table_amount_header_keywords" in form:
        amt["header_keywords"] = parse_keywords_text(str(form["table_amount_header_keywords"]))
    if "table_amount_exclude_keywords" in form:
        amt["exclude_keywords"] = parse_keywords_text(str(form["table_amount_exclude_keywords"]))

    page = cfg.setdefault("page", {})
    page["paper_size"] = form["page_paper_size"]
    page["orientation"] = form["page_orientation"]
    return cfg


SEVERITY_COLORS = {
    Severity.ERROR: ("#DC2626", "#FEF2F2"),
    Severity.WARNING: ("#D97706", "#FFFBEB"),
    Severity.NEEDS_CONFIRMATION: ("#2563EB", "#EFF6FF"),
    Severity.INFO: ("#475569", "#F8FAFC"),
}
