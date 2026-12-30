"""不可见字符专项展示页面（SRS 第三章 / 第八章）。"""

from __future__ import annotations

from typing import List

from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.models import DocumentCheckResult, IssueCategory
from ui.state import collect_all_issues


class InvisiblePage(QWidget):
    """不可见字符专项扫描结果视图（默认仅报告，不自动删除，SRS 8.5）。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("不可见字符专项扫描")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        note = QLabel(
            "安全提示：不同不可见字符可能具有特定排版用途，软件默认仅报告位置与前后文，绝不自动删除或修改原文件。"
        )
        note.setStyleSheet("color: #B45309; background-color: #FFFBEB; padding: 8px 12px; border-radius: 6px;")

        self.summary_label = QLabel("当前扫描共发现 0 处不可见/异常空白字符。")
        self.summary_label.setStyleSheet("color: #475569;")

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["文件名", "位置", "字符名称与编码", "前后文高亮", "严重程度", "处理建议"]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)

        layout.addWidget(title)
        layout.addWidget(note)
        layout.addWidget(self.summary_label)
        layout.addWidget(self.table, 1)

    def set_results(self, results: List[DocumentCheckResult]) -> None:
        inv_issues = [
            iss
            for iss in collect_all_issues(results)
            if iss.category == IssueCategory.INVISIBLE_CHAR
        ]
        self.summary_label.setText(f"当前检查共发现 {len(inv_issues)} 处不可见/异常空白字符。")
        self.table.setRowCount(len(inv_issues))
        for row_idx, iss in enumerate(inv_issues):
            vals = [
                iss.file_name,
                iss.location.format_position(),
                iss.actual_value,
                iss.text_snippet,
                iss.severity.value,
                iss.suggestion,
            ]
            for col_idx, val in enumerate(vals):
                self.table.setItem(row_idx, col_idx, QTableWidgetItem(val))
