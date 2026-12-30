"""检查结果展示、筛选、问题定位与报告导出页面（SRS 第十三章 / 第十四章）。"""

from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.models import CheckIssue, DocumentCheckResult, IssueCategory, Severity
from reports.excel_report import default_report_filename, export_excel_report
from reports.html_report import export_html_report
from ui.state import SEVERITY_COLORS, aggregate_statistics, collect_all_issues, filter_issues


class ResultsPage(QWidget):
    """检查统计、多维度筛选列表、问题详情定位与报告导出面板。"""

    report_exported = Signal(str)  # 导出路径，供主窗口回写历史记录

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._results: List[DocumentCheckResult] = []
        self._all_issues: List[CheckIssue] = []
        self._filtered_issues: List[CheckIssue] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        top_bar = QHBoxLayout()
        title = QLabel("检查结果")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.btn_export_xlsx = QPushButton("导出 Excel 报告")
        self.btn_export_xlsx.setProperty("primary", True)
        self.btn_export_html = QPushButton("导出离线 HTML 报告")
        self.btn_export_xlsx.clicked.connect(self._on_export_excel)
        self.btn_export_html.clicked.connect(self._on_export_html)
        top_bar.addWidget(title)
        top_bar.addStretch()
        top_bar.addWidget(self.btn_export_xlsx)
        top_bar.addWidget(self.btn_export_html)
        layout.addLayout(top_bar)

        stat_row = QHBoxLayout()
        stat_row.setSpacing(10)
        self.kpi_files = self._make_kpi("检查文件", "0", "#1E293B")
        self.kpi_errors = self._make_kpi("错误", "0", "#DC2626")
        self.kpi_warnings = self._make_kpi("警告", "0", "#D97706")
        self.kpi_confirm = self._make_kpi("待确认", "0", "#2563EB")
        self.kpi_passed = self._make_kpi("通过项", "0", "#16A34A")
        for card, _ in (
            self.kpi_files,
            self.kpi_errors,
            self.kpi_warnings,
            self.kpi_confirm,
            self.kpi_passed,
        ):
            stat_row.addWidget(card)
        layout.addLayout(stat_row)

        self.meta_counts_label = QLabel("段落数：0 · 表格数：0 · 单元格数：0 · 字符数：0")
        self.meta_counts_label.setStyleSheet("color: #64748B; font-size: 12px;")
        layout.addWidget(self.meta_counts_label)

        filter_row = QHBoxLayout()
        self.cmb_file = QComboBox()
        self.cmb_file.addItem("全部文件")
        self.cmb_category = QComboBox()
        self.cmb_category.addItems(["全部分类"] + [c.value for c in IssueCategory])
        self.cmb_severity = QComboBox()
        self.cmb_severity.addItems(["全部级别"] + [s.value for s in Severity])
        self.edt_keyword = QLineEdit()
        self.edt_keyword.setPlaceholderText("输入关键词搜索位置、规则编号、文本片段或建议...")

        for w in (self.cmb_file, self.cmb_category, self.cmb_severity):
            w.currentIndexChanged.connect(self._apply_filters)
        self.edt_keyword.textChanged.connect(self._apply_filters)

        filter_row.addWidget(self.cmb_file)
        filter_row.addWidget(self.cmb_category)
        filter_row.addWidget(self.cmb_severity)
        filter_row.addWidget(self.edt_keyword, 1)
        layout.addLayout(filter_row)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels(
            [
                "序号",
                "文件名",
                "页码",
                "位置",
                "检查项目",
                "对应文本",
                "实际值",
                "期望值",
                "严重程度",
                "规则编号",
                "处理建议",
            ]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 52)
        self.table.setColumnWidth(2, 56)
        self.table.setColumnWidth(3, 150)
        self.table.setColumnWidth(5, 220)
        self.table.itemSelectionChanged.connect(self._on_row_selected)

        self.detail_box = QTextEdit()
        self.detail_box.setReadOnly(True)
        self.detail_box.setMaximumHeight(160)
        self.detail_box.setPlaceholderText("点击上方问题列表中的任意一行，查看完整定位信息、对应文本片段与修改建议。")

        splitter.addWidget(self.table)
        splitter.addWidget(self.detail_box)
        splitter.setSizes([420, 150])
        layout.addWidget(splitter, 1)

    def set_results(self, results: List[DocumentCheckResult]) -> None:
        self._results = results
        self._all_issues = collect_all_issues(results)
        st = aggregate_statistics(results)

        self.kpi_files[1].setText(str(st.file_count))
        self.kpi_errors[1].setText(str(st.error_count))
        self.kpi_warnings[1].setText(str(st.warning_count))
        self.kpi_confirm[1].setText(str(st.needs_confirmation_count))
        self.kpi_passed[1].setText(str(st.passed_check_count))
        self.meta_counts_label.setText(
            f"段落数：{st.paragraph_count} · 表格数：{st.table_count} · "
            f"单元格数：{st.cell_count} · 字符数：{st.char_count}"
        )

        self.cmb_file.blockSignals(True)
        self.cmb_file.clear()
        self.cmb_file.addItem("全部文件")
        for r in results:
            self.cmb_file.addItem(r.file_name)
        self.cmb_file.blockSignals(False)

        self._apply_filters()

    def _on_export_excel(self) -> None:
        if not self._results:
            QMessageBox.information(self, "提示", "当前暂无检查结果可导出。")
            return
        suggested = default_report_filename(self._results, "xlsx")
        dest, _ = QFileDialog.getSaveFileName(self, "导出 Excel 报告", suggested, "Excel 工作簿 (*.xlsx)")
        if not dest:
            return
        out = export_excel_report(self._results, dest)
        self.report_exported.emit(str(out))
        QMessageBox.information(self, "导出成功", f"Excel 检查报告已保存至：\n{out}")

    def _on_export_html(self) -> None:
        if not self._results:
            QMessageBox.information(self, "提示", "当前暂无检查结果可导出。")
            return
        suggested = default_report_filename(self._results, "html")
        dest, _ = QFileDialog.getSaveFileName(self, "导出离线 HTML 报告", suggested, "HTML 网页 (*.html)")
        if not dest:
            return
        out = export_html_report(self._results, dest)
        self.report_exported.emit(str(out))
        QMessageBox.information(self, "导出成功", f"离线 HTML 检查报告已保存至：\n{out}")

    def _apply_filters(self) -> None:
        self._filtered_issues = filter_issues(
            self._all_issues,
            file_name=self.cmb_file.currentText(),
            category=self.cmb_category.currentText(),
            severity=self.cmb_severity.currentText(),
            keyword=self.edt_keyword.text(),
        )
        self.table.setRowCount(len(self._filtered_issues))
        for row_idx, iss in enumerate(self._filtered_issues):
            fg_hex, bg_hex = SEVERITY_COLORS.get(iss.severity, ("#1E293B", "#FFFFFF"))
            snippet_display = (iss.text_snippet or "—").replace("\n", "  ")
            vals = [
                str(iss.issue_id),
                iss.file_name,
                str(iss.page_number) if iss.page_number is not None else "—",
                iss.location.format_position(),
                iss.check_item,
                snippet_display,
                iss.actual_value,
                iss.expected_value,
                iss.severity.value,
                iss.rule_id,
                iss.suggestion,
            ]
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if col_idx == 5 and iss.text_snippet:
                    item.setToolTip(iss.text_snippet)
                if col_idx == 8:
                    item.setForeground(QBrush(QColor(fg_hex)))
                    item.setBackground(QBrush(QColor(bg_hex)))
                self.table.setItem(row_idx, col_idx, item)
        self.detail_box.clear()

    def _on_row_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row()
        if idx < 0 or idx >= len(self._filtered_issues):
            return
        iss = self._filtered_issues[idx]
        loc = iss.location
        page_str = f"第 {iss.page_number} 页" if iss.page_number is not None else "未映射（采用结构化定位，不伪造页码）"
        risk_line = f"风险分类：{iss.risk_type}\n" if iss.risk_type else ""
        detail = (
            f"【#{iss.issue_id} {iss.severity.value} · {iss.category.value}】{iss.check_item}（{iss.rule_id}）\n"
            f"所属文件：{iss.file_name} | 页码：{page_str}\n"
            f"精确定位：{loc.format_position()}\n"
            f"📍 如何找到：{loc.locate_hint()}\n"
            f"{risk_line}"
            f"实际值：{iss.actual_value}  |  期望值：{iss.expected_value}\n"
            f"对应文本：{iss.text_snippet or '（无文本片段）'}\n"
            f"处理建议：{iss.suggestion}"
        )
        self.detail_box.setPlainText(detail)

    @staticmethod
    def _make_kpi(label: str, value: str, color: str):
        card = QFrame()
        card.setProperty("card", True)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 10, 14, 10)
        lbl = QLabel(label)
        lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        val = QLabel(value)
        val.setStyleSheet(f"color: {color}; font-size: 22px; font-weight: 700;")
        v.addWidget(lbl)
        v.addWidget(val)
        return card, val
