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
        self.edt_keyword.setPlaceholderText("输入关键词搜索位置、检查项目、文本片段或建议...")

        for w in (self.cmb_file, self.cmb_category, self.cmb_severity):
            w.currentIndexChanged.connect(self._apply_filters)
        self.edt_keyword.textChanged.connect(self._apply_filters)

        filter_row.addWidget(self.cmb_file)
        filter_row.addWidget(self.cmb_category)
        filter_row.addWidget(self.cmb_severity)
        filter_row.addWidget(self.edt_keyword, 1)
        layout.addLayout(filter_row)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.table = QTableWidget(0, 10)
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
        # 「对应文本」等列支持右键复制（原始文本含空格，可直接粘贴到 Word 查找）
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)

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
            f"【#{iss.issue_id} {iss.severity.value} · {iss.category.value}】{iss.check_item}\n"
            f"所属文件：{iss.file_name} | 页码：{page_str}\n"
            f"精确定位：{loc.format_position()}\n"
            f"📍 如何找到：{loc.locate_hint()}\n"
            f"{risk_line}"
            f"实际值：{iss.actual_value}  |  期望值：{iss.expected_value}\n"
            f"对应文本：{iss.text_snippet or '（无文本片段）'}\n"
            f"处理建议：{iss.suggestion}"
        )
        self.detail_box.setPlainText(detail)

    def _on_table_context_menu(self, pos) -> None:
        """表格右键菜单：复制单元格 / 复制对应文本（原始值）/ 复制整行 / 复制定位信息。"""
        from PySide6.QtWidgets import QMenu

        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        row, col = idx.row(), idx.column()
        if row < 0 or row >= len(self._filtered_issues):
            return
        iss = self._filtered_issues[row]
        header = self.table.horizontalHeaderItem(col).text() if self.table.horizontalHeaderItem(col) else ""
        col_snippet = self._col_of("对应文本")

        menu = QMenu(self)
        act_cell = menu.addAction(f"复制「{header}」单元格")
        if col == col_snippet and iss.text_snippet:
            menu.setDefaultAction(act_cell)
        menu.addSeparator()
        act_text = menu.addAction("复制对应文本（原始文本，含空格）")
        act_text.setEnabled(bool(iss.text_snippet))
        act_loc = menu.addAction("复制精确定位信息")
        menu.addSeparator()
        act_row = menu.addAction("复制整行（制表符分隔，可粘贴到 Excel）")

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is act_cell:
            self._copy_cell(row, col)
        elif chosen is act_text:
            self._copy_snippet(row)
        elif chosen is act_loc:
            self._copy_location(row)
        elif chosen is act_row:
            self._copy_row(row)

    def _col_of(self, header_text: str) -> int:
        for c in range(self.table.columnCount()):
            it = self.table.horizontalHeaderItem(c)
            if it and it.text() == header_text:
                return c
        return -1

    @staticmethod
    def _to_clipboard(text: str) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)

    def _copy_cell(self, row: int, col: int) -> None:
        """复制单元格；「对应文本」列复制原始 text_snippet（保留首尾空格，可直接粘贴到 Word 查找）。"""
        if row < 0 or row >= len(self._filtered_issues):
            return
        iss = self._filtered_issues[row]
        if col == self._col_of("对应文本") and iss.text_snippet:
            self._to_clipboard(iss.text_snippet)
            return
        item = self.table.item(row, col)
        self._to_clipboard(item.text() if item else "")

    def _copy_snippet(self, row: int) -> None:
        if 0 <= row < len(self._filtered_issues):
            self._to_clipboard(self._filtered_issues[row].text_snippet or "")

    def _copy_location(self, row: int) -> None:
        if not (0 <= row < len(self._filtered_issues)):
            return
        iss = self._filtered_issues[row]
        loc = iss.location
        page = f"第 {iss.page_number} 页 | " if iss.page_number is not None else ""
        self._to_clipboard(f"{iss.file_name} | {page}{loc.format_position()} | {loc.locate_hint()}")

    def _copy_row(self, row: int) -> None:
        """整行制表符分隔，可直接粘贴到 Excel；「对应文本」用原始值。"""
        if not (0 <= row < len(self._filtered_issues)):
            return
        iss = self._filtered_issues[row]
        col_snippet = self._col_of("对应文本")
        cells = []
        for c in range(self.table.columnCount()):
            if c == col_snippet and iss.text_snippet:
                cells.append(iss.text_snippet)
            else:
                it = self.table.item(row, c)
                cells.append(it.text() if it else "")
        self._to_clipboard("\t".join(cells))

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
