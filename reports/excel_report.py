"""Excel (XLSX) 检查报告导出模块（SRS 第十四章 14.1 / 14.3）。

严格包含 SRS 14.1 规定的 8 个工作表：
1. 检查概况
2. 全部问题
3. 字体问题
4. 段落问题（含对齐、段落排版、页面格式）
5. 表格问题
6. 金额问题
7. 不可见字符
8. 文档隐藏信息

所有问题明细表均启用自动筛选（AutoFilter）与冻结首行表头（freeze_panes = "A2"）。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import List, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.models import CheckIssue, DocumentCheckResult, IssueCategory, Severity
from ui.state import aggregate_statistics, collect_all_issues

HEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
TITLE_FONT = Font(name="Microsoft YaHei", size=14, bold=True, color="0F172A")
SUBHEADER_FILL = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

SEV_STYLES = {
    Severity.ERROR: (
        Font(name="Microsoft YaHei", size=10, bold=True, color="B91C1C"),
        PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
    ),
    Severity.WARNING: (
        Font(name="Microsoft YaHei", size=10, bold=True, color="B45309"),
        PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
    ),
    Severity.NEEDS_CONFIRMATION: (
        Font(name="Microsoft YaHei", size=10, bold=True, color="1D4ED8"),
        PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid"),
    ),
    Severity.INFO: (
        Font(name="Microsoft YaHei", size=10, color="475569"),
        PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid"),
    ),
}

THIN_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)

ISSUE_COLUMNS = [
    ("序号", 8),
    ("文件名", 24),
    ("页码", 8),
    ("位置", 24),
    ("问题分类", 12),
    ("检查项目", 18),
    ("实际值", 22),
    ("期望值", 22),
    ("严重程度", 10),
    ("规则编号", 20),
    ("对应文本", 28),
    ("处理建议", 34),
]

HIDDEN_COLUMNS = [
    ("序号", 8),
    ("文件名", 24),
    ("风险分类", 14),
    ("检查项目", 18),
    ("实际值", 28),
    ("期望值", 24),
    ("严重程度", 10),
    ("规则编号", 18),
    ("处理建议", 38),
]


def default_report_filename(
    results: Sequence[DocumentCheckResult], ext: str, report_date: date | None = None
) -> str:
    """按 SRS 14.3 生成默认报告文件名：原文件名称_格式检查报告_年月日.{ext}。"""
    d_str = (report_date or date.today()).strftime("%Y%m%d")
    if len(results) == 1:
        stem = Path(results[0].file_name).stem
    else:
        stem = f"批量文档_{len(results)}份"
    return f"{stem}_格式检查报告_{d_str}.{ext.lstrip('.')}"


def export_excel_report(
    results: Sequence[DocumentCheckResult], output_path: str | Path
) -> Path:
    """将单份或多份检查结果导出为 8 工作表 XLSX 报告。"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    # 默认活动表改为“检查概况”
    ws_overview = wb.active
    ws_overview.title = "检查概况"
    _build_overview_sheet(ws_overview, results)

    all_issues = collect_all_issues(results)

    sheet_specs = [
        ("全部问题", all_issues),
        ("字体问题", [i for i in all_issues if i.category == IssueCategory.FONT]),
        (
            "段落问题",
            [
                i
                for i in all_issues
                if i.category in (IssueCategory.ALIGNMENT, IssueCategory.PARAGRAPH, IssueCategory.PAGE)
            ],
        ),
        ("表格问题", [i for i in all_issues if i.category == IssueCategory.TABLE]),
        ("金额问题", [i for i in all_issues if i.category == IssueCategory.AMOUNT]),
        ("不可见字符", [i for i in all_issues if i.category == IssueCategory.INVISIBLE_CHAR]),
    ]
    for title, subset in sheet_specs:
        ws = wb.create_sheet(title=title)
        _build_issue_sheet(ws, subset)

    ws_hidden = wb.create_sheet(title="文档隐藏信息")
    hidden_issues = [i for i in all_issues if i.category == IssueCategory.HIDDEN_INFO]
    _build_hidden_sheet(ws_hidden, hidden_issues)

    wb.save(out)
    return out


def _build_overview_sheet(ws, results: Sequence[DocumentCheckResult]) -> None:
    stats = aggregate_statistics(results)

    ws["A1"] = "审计文档卫士（AuditDoc Guard）— 格式检查概况报告"
    ws["A1"].font = TITLE_FONT
    ws.merge_cells("A1:G1")
    ws.row_dimensions[1].height = 28

    # 1. 汇总指标区
    summary_rows = [
        ("检查文件数", stats.file_count, "错误数量", stats.error_count),
        ("检查段落数", stats.paragraph_count, "警告数量", stats.warning_count),
        ("检查表格数", stats.table_count, "待确认数量", stats.needs_confirmation_count),
        ("检查单元格数", stats.cell_count, "提示数量", stats.info_count),
        ("检查字符数", stats.char_count, "通过项目数", stats.passed_check_count),
    ]
    for idx, (k1, v1, k2, v2) in enumerate(summary_rows, start=3):
        ws.cell(idx, 1, k1).fill = SUBHEADER_FILL
        ws.cell(idx, 1).font = Font(name="Microsoft YaHei", size=10, bold=True)
        ws.cell(idx, 2, v1).font = BODY_FONT
        ws.cell(idx, 4, k2).fill = SUBHEADER_FILL
        ws.cell(idx, 4).font = Font(name="Microsoft YaHei", size=10, bold=True)
        ws.cell(idx, 5, v2).font = BODY_FONT
        for c in (1, 2, 4, 5):
            ws.cell(idx, c).border = THIN_BORDER

    # 2. 文件明细表
    start_row = 10
    file_headers = ["文件名", "检查状态", "使用规范", "错误", "警告", "待确认", "SHA-256（前16位）"]
    for col_idx, h in enumerate(file_headers, start=1):
        cell = ws.cell(start_row, col_idx, h)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER
    ws.row_dimensions[start_row].height = 24

    for r_offset, res in enumerate(results, start=1):
        r = start_row + r_offset
        vals = [
            res.file_name,
            "正常" if res.status == "ok" else f"失败：{res.error_message}",
            f"{res.profile_name} (v{res.profile_version})",
            res.statistics.error_count,
            res.statistics.warning_count,
            res.statistics.needs_confirmation_count,
            res.sha256[:16] if res.sha256 else "—",
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws.cell(r, c_idx, val)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="center" if c_idx in (2, 4, 5, 6, 7) else "left",
                vertical="center",
            )

    # 3. 显式解析范围限制说明（SRS 8.3 / 23.12）
    lim_start = start_row + len(results) + 3
    ws.cell(lim_start, 1, "检查范围与解析限制说明：").font = Font(
        name="Microsoft YaHei", size=10, bold=True, color="B45309"
    )
    seen_lims: List[str] = []
    for res in results:
        for lim in res.parse_limitations:
            if lim not in seen_lims:
                seen_lims.append(lim)
    if not seen_lims:
        seen_lims.append("无额外解析限制。")
    for idx, lim in enumerate(seen_lims, start=1):
        ws.cell(lim_start + idx, 1, f"{idx}. {lim}").font = BODY_FONT

    col_widths = [26, 16, 28, 12, 12, 12, 22]
    for i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def _build_issue_sheet(ws, issues: Sequence[CheckIssue]) -> None:
    for col_idx, (title, width) in enumerate(ISSUE_COLUMNS, start=1):
        cell = ws.cell(1, col_idx, title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.row_dimensions[1].height = 24

    for r_idx, iss in enumerate(issues, start=2):
        vals = [
            iss.issue_id,
            iss.file_name,
            iss.page_number if iss.page_number is not None else "—",
            iss.location.format_position(),
            iss.category.value,
            iss.check_item,
            iss.actual_value,
            iss.expected_value,
            iss.severity.value,
            iss.rule_id,
            iss.text_snippet,
            iss.suggestion,
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws.cell(r_idx, c_idx, val)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="center" if c_idx in (1, 3, 5, 9) else "left",
                vertical="center",
                wrap_text=True,
            )
            if c_idx == 9 and iss.severity in SEV_STYLES:
                font, fill = SEV_STYLES[iss.severity]
                cell.font = font
                cell.fill = fill

    last_row = max(1, len(issues) + 1)
    last_col = get_column_letter(len(ISSUE_COLUMNS))
    ws.auto_filter.ref = f"A1:{last_col}{last_row}"
    ws.freeze_panes = "A2"


def _build_hidden_sheet(ws, issues: Sequence[CheckIssue]) -> None:
    for col_idx, (title, width) in enumerate(HIDDEN_COLUMNS, start=1):
        cell = ws.cell(1, col_idx, title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.row_dimensions[1].height = 24

    for r_idx, iss in enumerate(issues, start=2):
        vals = [
            iss.issue_id,
            iss.file_name,
            iss.risk_type or "提醒事项",
            iss.check_item,
            iss.actual_value,
            iss.expected_value,
            iss.severity.value,
            iss.rule_id,
            iss.suggestion,
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws.cell(r_idx, c_idx, val)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="center" if c_idx in (1, 3, 7) else "left",
                vertical="center",
                wrap_text=True,
            )
            if c_idx == 7 and iss.severity in SEV_STYLES:
                font, fill = SEV_STYLES[iss.severity]
                cell.font = font
                cell.fill = fill

    last_row = max(1, len(issues) + 1)
    last_col = get_column_letter(len(HIDDEN_COLUMNS))
    ws.auto_filter.ref = f"A1:{last_col}{last_row}"
    ws.freeze_panes = "A2"
