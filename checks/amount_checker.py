"""金额列专项检查模块（SRS 第七章 7.4）。

严格遵守 SRS 7.4 五项核心约束：
1. 合并单元格不能简单按普通列处理（跳过跨列合并与垂直合并续行，避免错列误报）。
2. 支持跨列金额表头（依赖 build_column_headers 的 gridSpan 透传）。
3. 不能仅根据单元格包含数字就判定为金额列（序号、年份、数量等不判为金额）。
4. 金额识别不确定时（如无金额表头但整列均为带小数位/千分位的财务数字），默认标记为待确认而非直接判错；
   同时支持在规范中配置 `suspected_column_policy`（needs_confirmation / treat_as_amount / ignore）、
   `header_keywords`（金额列表头关键词）与 `exclude_keywords`（排除关键词）。
5. 数字格式检查（小数位数一致性、千分位）与对齐方式检查分开执行。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from checks.alignment_checker import ALIGN_CN, format_alignment_cn, normalize_expected_alignments
from checks.font_checker import FontChecker
from checks.table_checker import classify_table_columns
from core.models import (
    AlignmentType,
    CheckIssue,
    ContentArea,
    IssueCategory,
    LocationRef,
    ParsedCell,
    ParsedDocument,
    ParsedTable,
    ResolutionStatus,
    Severity,
    TableColumnType,
)

# 合法金额字符串模式（允许可选币种符号、负号/括号负号、千分位逗号、小数位）
RE_AMOUNT_NUMBER = re.compile(
    r"^[¥￥$€]?\s*(?:\(\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*\)|(?:-|\+)?\d{1,3}(?:,\d{3})*(?:\.\d+)?|(?:-|\+)?\d+(?:\.\d+)?)$"
)
# 疑似金额数字（带两位小数或千分位，用于未知表头列触发“待确认”）
RE_SUSPECTED_AMOUNT = re.compile(r"^-?\d{1,3}(?:,\d{3})+\.\d{2}$|^-?\d+\.\d{2}$")
# 占位符（如 "-" / "—" / "/" 表示无金额，不报格式错误）
EMPTY_AMOUNT_PLACEHOLDERS = {"", "-", "—", "——", "/", "N/A", "无"}


def parse_amount_format(text: str) -> Optional[Tuple[int, bool, bool]]:
    """解析金额文本，返回 (小数位数, 是否含千分位, 整数部分位数>=4)。非数值返回 None。"""
    cleaned = text.strip()
    if cleaned in EMPTY_AMOUNT_PLACEHOLDERS:
        return None
    if not RE_AMOUNT_NUMBER.match(cleaned):
        return None
    # 剥离币种符号、括号与正负号
    num = re.sub(r"[¥￥$€()+\-\s]", "", cleaned)
    has_comma = "," in num
    if "." in num:
        int_part, dec_part = num.split(".", 1)
        dec_places = len(dec_part)
    else:
        int_part = num
        dec_places = 0
    raw_digits = int_part.replace(",", "")
    needs_comma = len(raw_digits) >= 4
    return dec_places, has_comma, needs_comma


class AmountChecker:
    """表格金额列专项检查器。"""

    def __init__(self) -> None:
        self._font_checker = FontChecker()

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        table_cfg = config.get("table", {})
        amt_cfg = table_cfg.get("amount") if isinstance(table_cfg, dict) else None
        if not isinstance(amt_cfg, dict):
            return issues, passed

        for table in doc.iter_all_tables():
            t_issues, t_passed = self._check_table(doc.file_name, table, amt_cfg)
            issues.extend(t_issues)
            passed += t_passed

        return issues, passed

    def _check_table(
        self, file_name: str, table: ParsedTable, amt_cfg: Dict[str, Any]
    ) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        header_rows, col_headers, col_types = classify_table_columns(table, amt_cfg=amt_cfg)
        expected_aligns = normalize_expected_alignments(amt_cfg.get("alignment"))
        font_cfg = amt_cfg.get("font")
        expected_decimals = amt_cfg.get("decimal_places")
        check_dec_consistency = bool(amt_cfg.get("check_decimal_consistency", True))
        require_comma = bool(amt_cfg.get("require_thousand_separator", False))
        check_nonnum = bool(amt_cfg.get("check_format_nonnum", True))
        suspected_policy = str(amt_cfg.get("suspected_column_policy", "needs_confirmation")).strip().lower()
        exclude_kws = tuple(
            str(k).strip().lower()
            for k in (amt_cfg.get("exclude_keywords") or [])
            if str(k).strip()
        )

        for col in range(1, table.max_col_count + 1):
            col_type = col_types.get(col, TableColumnType.UNKNOWN)
            col_cells = self._get_column_data_cells(table, col, header_rows)
            if not col_cells:
                continue

            header_text = col_headers.get(col, "")
            is_excluded = bool(exclude_kws and any(kw in header_text.lower() for kw in exclude_kws))

            # SRS 7.4 #3 & #4：未知表头列若全为疑似金额格式，按规范策略处理
            if col_type == TableColumnType.UNKNOWN:
                if is_excluded or suspected_policy == "ignore":
                    continue
                non_empty = [c.text.strip() for c in col_cells if c.text.strip() not in EMPTY_AMOUNT_PLACEHOLDERS]
                if len(non_empty) >= 2 and all(RE_SUSPECTED_AMOUNT.match(v) for v in non_empty):
                    if suspected_policy == "treat_as_amount":
                        col_type = TableColumnType.AMOUNT
                    else:
                        sample_preview = "、".join(non_empty[:3])
                        issues.append(
                            CheckIssue(
                                issue_id=0,
                                file_name=file_name,
                                location=LocationRef(
                                    area=ContentArea.TABLE,
                                    table_index=table.table_index,
                                    row_index=header_rows[0] if header_rows else 1,
                                    col_index=col,
                                    nested_table_path=table.nested_path,
                                ),
                                category=IssueCategory.AMOUNT,
                                check_item="疑似金额列识别",
                                actual_value=f"表头「{header_text or '空'}」未含金额关键词，但内容均为财务数字",
                                expected_value="确认是否应纳入金额列检查",
                                severity=Severity.NEEDS_CONFIRMATION,
                                rule_id="AMT-COL-CONFIRM",
                                suggestion="该列可能是金额列但表头未明确标注，可在「检查规范」中补充金额列表头关键词或调整疑似金额列策略。",
                                text_snippet=f"表头：{header_text or '空'}｜示例：{sample_preview}"[:48],
                            )
                        )
                        continue
                else:
                    continue

            if col_type != TableColumnType.AMOUNT:
                continue

            # === 确认属于金额列：分别执行字体、对齐、数字格式检查（SRS 7.4 #5）===
            observed_decimals: Dict[int, List[ParsedCell]] = {}

            for cell in col_cells:
                txt = cell.text.strip()
                if not txt:
                    continue

                # 1. 金额字体与字号检查
                if isinstance(font_cfg, dict):
                    for para in cell.paragraphs:
                        if not para.text.strip():
                            continue
                        f_issues, f_passed = self._font_checker.check_paragraph_runs(
                            file_name,
                            para,
                            font_cfg,
                            rule_prefix="AMT-FONT",
                            category=IssueCategory.AMOUNT,
                        )
                        issues.extend(f_issues)
                        passed += f_passed

                # 2. 金额对齐方式检查（独立于数字格式检查）
                if expected_aligns:
                    for para in cell.paragraphs:
                        if not para.text.strip():
                            continue
                        align_rv = para.effective_format.alignment
                        if align_rv.status == ResolutionStatus.INDETERMINATE or align_rv.value == AlignmentType.INDETERMINATE:
                            issues.append(
                                CheckIssue(
                                    issue_id=0,
                                    file_name=file_name,
                                    location=para.location,
                                    category=IssueCategory.AMOUNT,
                                    check_item="金额对齐方式",
                                    actual_value="无法判断",
                                    expected_value=format_alignment_cn(expected_aligns),
                                    severity=Severity.NEEDS_CONFIRMATION,
                                    rule_id="AMT-ALIGN",
                                    suggestion="未能可靠解析金额单元格对齐方式，请人工核对。",
                                    text_snippet=txt[:30],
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
                                        category=IssueCategory.AMOUNT,
                                        check_item="金额对齐方式",
                                        actual_value=ALIGN_CN.get(actual_code, actual_code),
                                        expected_value=format_alignment_cn(expected_aligns),
                                        severity=Severity.ERROR,
                                        rule_id="AMT-ALIGN",
                                        suggestion=f"金额列要求{format_alignment_cn(expected_aligns)}，建议调整该单元格对齐方式。",
                                        text_snippet=txt[:30],
                                    )
                                )
                            else:
                                passed += 1

                # 3. 金额数字格式与小数位数检查（独立于对齐检查）
                if txt in EMPTY_AMOUNT_PLACEHOLDERS:
                    continue
                parsed_num = parse_amount_format(txt)
                cell_loc = cell.paragraphs[0].location if cell.paragraphs else LocationRef(
                    area=ContentArea.TABLE,
                    table_index=table.table_index,
                    row_index=cell.row_index,
                    col_index=cell.col_index,
                    nested_table_path=table.nested_path,
                )
                if parsed_num is None:
                    if not check_nonnum:
                        continue
                    # 金额列出现非数字说明文字（如“见附注”）-> 待确认，不直接判错
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=file_name,
                            location=cell_loc,
                            category=IssueCategory.AMOUNT,
                            check_item="金额格式",
                            actual_value=txt[:30],
                            expected_value="标准金额数值格式",
                            severity=Severity.NEEDS_CONFIRMATION,
                            rule_id="AMT-FORMAT-NONNUM",
                            suggestion="金额列中出现非标准数值内容，请人工确认是否为注释或录入错误。",
                            text_snippet=txt[:30],
                        )
                    )
                    continue

                dec_places, has_comma, needs_comma = parsed_num
                observed_decimals.setdefault(dec_places, []).append(cell)

                if expected_decimals is not None:
                    if dec_places != int(expected_decimals):
                        issues.append(
                            CheckIssue(
                                issue_id=0,
                                file_name=file_name,
                                location=cell_loc,
                                category=IssueCategory.AMOUNT,
                                check_item="金额小数位数",
                                actual_value=f"{dec_places}位小数（{txt}）",
                                expected_value=f"{int(expected_decimals)}位小数",
                                severity=Severity.ERROR,
                                rule_id="AMT-DECIMAL",
                                suggestion=f"建议将金额统一保留 {int(expected_decimals)} 位小数。",
                                text_snippet=txt[:30],
                            )
                        )
                    else:
                        passed += 1

                if require_comma and needs_comma and not has_comma:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=file_name,
                            location=cell_loc,
                            category=IssueCategory.AMOUNT,
                            check_item="金额千分位分隔符",
                            actual_value=txt,
                            expected_value="使用千分位逗号分隔（如 1,000.00）",
                            severity=Severity.WARNING,
                            rule_id="AMT-THOUSAND-SEP",
                            suggestion="建议为四位及以上的金额数值添加千分位逗号分隔符。",
                            text_snippet=txt[:30],
                        )
                    )
                elif require_comma and needs_comma:
                    passed += 1

            # 4. 同列小数位数一致性检查（当规范未写死固定位数但开启一致性检查时）
            if check_dec_consistency and expected_decimals is None and len(observed_decimals) > 1:
                # 找出占比最高的位数作为基准
                dominant_dec = max(observed_decimals.items(), key=lambda kv: len(kv[1]))[0]
                for dec, cells in observed_decimals.items():
                    if dec == dominant_dec:
                        continue
                    for cell in cells:
                        loc = cell.paragraphs[0].location if cell.paragraphs else LocationRef(
                            area=ContentArea.TABLE,
                            table_index=table.table_index,
                            row_index=cell.row_index,
                            col_index=cell.col_index,
                        )
                        issues.append(
                            CheckIssue(
                                issue_id=0,
                                file_name=file_name,
                                location=loc,
                                category=IssueCategory.AMOUNT,
                                check_item="金额小数位数一致性",
                                actual_value=f"{dec}位小数（{cell.text.strip()}）",
                                expected_value=f"与同列多数保持一致（{dominant_dec}位小数）",
                                severity=Severity.WARNING,
                                rule_id="AMT-DECIMAL-CONSISTENCY",
                                suggestion=f"同列多数金额为 {dominant_dec} 位小数，建议统一小数位数。",
                                text_snippet=cell.text.strip()[:30],
                            )
                        )

        return issues, passed

    @staticmethod
    def _get_column_data_cells(
        table: ParsedTable, col: int, header_rows: List[int]
    ) -> List[ParsedCell]:
        """收集指定逻辑列的非合并数据单元格（严格跳过跨列合并与垂直合并续行）。"""
        result: List[ParsedCell] = []
        for row in table.rows:
            if row.row_index in header_rows:
                continue
            for cell in row.cells:
                if cell.col_index == col and cell.grid_span == 1 and not cell.is_merged_continuation:
                    result.append(cell)
        return result
