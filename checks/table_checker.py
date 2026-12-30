"""表格检查模块（SRS 第七章 7.1 - 7.3）。

功能：
- 识别表格表头行（优先 w:tblHeader，否则默认第 1 行；支持多层跨列表头）
- 识别表格列类型：序号列、文字列、金额列、数量列、日期列、比例列、未知列
- 支持通过 YAML 规范配置自定义金额列表头关键词与排除关键词
- 按规则检查表头与普通单元格（非金额列）的字体、字号、加粗、对齐方式
- 金额列的专项检查交由 checks/amount_checker.py 独立执行，避免重复报错
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from checks.alignment_checker import ALIGN_CN, format_alignment_cn, normalize_expected_alignments
from checks.font_checker import FontChecker
from core.models import (
    AlignmentType,
    CheckIssue,
    IssueCategory,
    ParsedCell,
    ParsedDocument,
    ParsedTable,
    ResolutionStatus,
    Severity,
    TableColumnType,
)

# SRS 7.3 / 7.4 默认表头关键词映射
DEFAULT_AMOUNT_HEADER_KEYWORDS: Tuple[str, ...] = (
    "金额",
    "合计",
    "余额",
    "费用",
    "原值",
    "净值",
    "收入",
    "支出",
    "成本",
    "税额",
    "利润",
    "价款",
    "款项",
    "审定",
    "账面",
    "差异",
    "万元",
    "元）",
    "(元)",
)

HEADER_KEYWORDS: List[Tuple[TableColumnType, Tuple[str, ...]]] = [
    (TableColumnType.AMOUNT, DEFAULT_AMOUNT_HEADER_KEYWORDS),
    (TableColumnType.RATIO, ("比例", "占比", "增长率", "变动率", "比率", "百分比", "%", "％", "毛利率")),
    (TableColumnType.SERIAL, ("序号", "编号", "no.", "no", "序")),
    (TableColumnType.QUANTITY, ("数量", "个数", "次数", "件数", "台数", "人数", "笔数")),
    (TableColumnType.DATE, ("日期", "时间", "年度", "月份", "期间")),
    (TableColumnType.TEXT, ("项目", "名称", "内容", "说明", "摘要", "单位", "部门", "备注", "科目", "事项", "类别")),
]

RE_PERCENT = re.compile(r"^-?\d+(\.\d+)?\s*[%％]$")
RE_DATE_CELL = re.compile(r"^\d{4}[-/.年]\d{1,2}([-/.月]\d{1,2}日?)?$")
RE_SERIAL_CELL = re.compile(r"^\d{1,4}$")


def detect_header_row_indices(table: ParsedTable) -> List[int]:
    """识别表头行索引（1-based）；若未标注 w:tblHeader，则默认首行为表头。"""
    explicit = [r.row_index for r in table.rows if r.is_header]
    if explicit:
        return explicit
    return [1] if table.rows else []


def build_column_headers(table: ParsedTable, header_row_indices: List[int]) -> Dict[int, str]:
    """按逻辑列号汇总表头文本，支持水平合并跨列（gridSpan）表头向下透传。"""
    col_texts: Dict[int, List[str]] = {}
    for row in table.rows:
        if row.row_index not in header_row_indices:
            continue
        for cell in row.cells:
            txt = cell.text.strip()
            if not txt:
                continue
            for col in range(cell.col_index, cell.col_index + cell.grid_span):
                col_texts.setdefault(col, []).append(txt)
    return {col: " / ".join(parts) for col, parts in col_texts.items()}


def _normalize_keyword_list(raw: Any) -> Tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(str(k).strip().lower() for k in raw if str(k).strip())


def classify_table_columns(
    table: ParsedTable,
    amt_cfg: Optional[Dict[str, Any]] = None,
) -> Tuple[List[int], Dict[int, str], Dict[int, TableColumnType]]:
    """返回 (header_row_indices, col_header_texts, col_types)。

    支持通过 amt_cfg 传入：
    - header_keywords: 自定义金额列表头关键词列表（覆盖默认金额关键词）
    - exclude_keywords: 明确排除的金额列表头关键词列表（命中后不判为金额列）
    """
    header_rows = detect_header_row_indices(table)
    col_headers = build_column_headers(table, header_rows)
    col_types: Dict[int, TableColumnType] = {}

    custom_amt_kws = _normalize_keyword_list(amt_cfg.get("header_keywords")) if isinstance(amt_cfg, dict) else ()
    exclude_amt_kws = _normalize_keyword_list(amt_cfg.get("exclude_keywords")) if isinstance(amt_cfg, dict) else ()
    effective_amt_kws = custom_amt_kws if custom_amt_kws else tuple(k.lower() for k in DEFAULT_AMOUNT_HEADER_KEYWORDS)

    keyword_rules: List[Tuple[TableColumnType, Tuple[str, ...]]] = [
        (TableColumnType.AMOUNT, effective_amt_kws),
        *HEADER_KEYWORDS[1:],
    ]

    for col in range(1, table.max_col_count + 1):
        header_txt = col_headers.get(col, "")
        low = header_txt.lower()
        is_excluded_from_amount = bool(exclude_amt_kws and any(kw in low for kw in exclude_amt_kws))
        matched: TableColumnType = TableColumnType.UNKNOWN

        # 1. 优先根据表头关键词识别（SRS 7.3）
        for ctype, keywords in keyword_rules:
            if ctype == TableColumnType.AMOUNT and is_excluded_from_amount:
                continue
            if any(kw in low for kw in keywords):
                matched = ctype
                break

        # 2. 表头无法识别时，结合非合并数据单元格内容辅助判断（但不直接把纯数字判为金额）
        if matched == TableColumnType.UNKNOWN:
            samples = _collect_column_samples(table, col, header_rows)
            if samples:
                if all(RE_PERCENT.match(s) for s in samples):
                    matched = TableColumnType.RATIO
                elif all(RE_DATE_CELL.match(s) for s in samples):
                    matched = TableColumnType.DATE
                elif all(RE_SERIAL_CELL.match(s) for s in samples) and samples == [
                    str(i) for i in range(1, len(samples) + 1)
                ]:
                    matched = TableColumnType.SERIAL
                elif any(re.search(r"[\u4e00-\u9fff]", s) for s in samples):
                    matched = TableColumnType.TEXT

        col_types[col] = matched

    return header_rows, col_headers, col_types


def _collect_column_samples(
    table: ParsedTable, col: int, header_rows: List[int]
) -> List[str]:
    vals: List[str] = []
    for row in table.rows:
        if row.row_index in header_rows:
            continue
        for cell in row.cells:
            if cell.col_index == col and cell.grid_span == 1 and not cell.is_merged_continuation:
                t = cell.text.strip()
                if t:
                    vals.append(t)
    return vals


class TableChecker:
    """表格结构与常规单元格（表头、文本列、序号列等）格式检查器。"""

    def __init__(self) -> None:
        self._font_checker = FontChecker()

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        table_cfg = config.get("table")
        if not isinstance(table_cfg, dict):
            return issues, passed

        amt_cfg = table_cfg.get("amount") if isinstance(table_cfg.get("amount"), dict) else None

        for table in doc.iter_all_tables():
            header_rows, _, col_types = classify_table_columns(table, amt_cfg=amt_cfg)
            for row in table.rows:
                is_header = row.row_index in header_rows
                for cell in row.cells:
                    if cell.is_merged_continuation:
                        continue
                    col_type = col_types.get(cell.col_index, TableColumnType.UNKNOWN)

                    # 金额列数据单元格由 AmountChecker 专项负责，避免重复检查
                    if not is_header and col_type == TableColumnType.AMOUNT:
                        continue

                    # 跨列合并单元格（如跨全表的合并小计行/总标题行）不强套单列对齐规则
                    if not is_header and cell.grid_span > 1:
                        continue

                    sub_cfg = self._pick_cell_rule(table_cfg, is_header, col_type)
                    if not sub_cfg:
                        continue

                    c_issues, c_passed = self._check_cell(
                        doc.file_name, cell, sub_cfg, is_header, col_type
                    )
                    issues.extend(c_issues)
                    passed += c_passed

        return issues, passed

    @staticmethod
    def _pick_cell_rule(
        table_cfg: Dict[str, Any], is_header: bool, col_type: TableColumnType
    ) -> Dict[str, Any]:
        if is_header:
            return table_cfg.get("header") or {}
        if col_type.value in table_cfg and isinstance(table_cfg[col_type.value], dict):
            return table_cfg[col_type.value]
        if col_type == TableColumnType.TEXT:
            return table_cfg.get("text") or {}
        return {}

    def _check_cell(
        self,
        file_name: str,
        cell: ParsedCell,
        sub_cfg: Dict[str, Any],
        is_header: bool,
        col_type: TableColumnType,
    ) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0
        rule_tag = "HEADER" if is_header else col_type.value.upper()
        font_cfg = sub_cfg.get("font")
        expected_aligns = normalize_expected_alignments(sub_cfg.get("alignment"))

        for para in cell.paragraphs:
            if not para.text.strip():
                continue
            snippet = para.text.strip()[:30]

            # 1. 单元格字体检查
            if isinstance(font_cfg, dict):
                f_issues, f_passed = self._font_checker.check_paragraph_runs(
                    file_name,
                    para,
                    font_cfg,
                    rule_prefix=f"TBL-{rule_tag}-FONT",
                    category=IssueCategory.TABLE,
                )
                issues.extend(f_issues)
                passed += f_passed

            # 2. 单元格对齐方式检查
            if expected_aligns:
                align_rv = para.effective_format.alignment
                if align_rv.status == ResolutionStatus.INDETERMINATE or align_rv.value == AlignmentType.INDETERMINATE:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=file_name,
                            location=para.location,
                            category=IssueCategory.TABLE,
                            check_item="表格对齐方式",
                            actual_value="无法判断",
                            expected_value=format_alignment_cn(expected_aligns),
                            severity=Severity.NEEDS_CONFIRMATION,
                            rule_id=f"TBL-{rule_tag}-ALIGN",
                            suggestion="未能可靠解析该单元格对齐方式，请人工核对。",
                            text_snippet=snippet,
                        )
                    )
                else:
                    actual_code = (
                        align_rv.value.value
                        if isinstance(align_rv.value, AlignmentType)
                        else str(align_rv.value).upper()
                    )
                    if actual_code not in expected_aligns:
                        issues.append(
                            CheckIssue(
                                issue_id=0,
                                file_name=file_name,
                                location=para.location,
                                category=IssueCategory.TABLE,
                                check_item="表格表头对齐" if is_header else "表格对齐方式",
                                actual_value=ALIGN_CN.get(actual_code, actual_code),
                                expected_value=format_alignment_cn(expected_aligns),
                                severity=Severity.ERROR,
                                rule_id=f"TBL-{rule_tag}-ALIGN",
                                suggestion=f"建议将该单元格对齐方式调整为{format_alignment_cn(expected_aligns)}。",
                                text_snippet=snippet,
                            )
                        )
                    else:
                        passed += 1

        return issues, passed
