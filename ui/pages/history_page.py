"""历史记录管理页面（SRS 第十五章：SQLite 本地记录，支持搜索与删除）。"""

from __future__ import annotations

from typing import List

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.history import HistoryRepository
from database.models import HistoryRecord


class HistoryPage(QWidget):
    """本地检查历史列表页。"""

    history_changed = Signal(int)

    def __init__(self, repo: HistoryRepository, parent=None) -> None:
        super().__init__(parent)
        self.repo = repo
        self._records: List[HistoryRecord] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("历史记录")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(title)

        top_row = QHBoxLayout()
        self.edt_search = QLineEdit()
        self.edt_search.setPlaceholderText("按文件名、规范名称或 SHA-256 搜索历史记录...")
        self.edt_search.textChanged.connect(self.refresh)

        btn_del = QPushButton("删除选中")
        btn_del.setProperty("danger", True)
        btn_clear = QPushButton("清空全部")
        btn_del.clicked.connect(self._on_delete_selected)
        btn_clear.clicked.connect(self._on_clear_all)

        top_row.addWidget(self.edt_search, 1)
        top_row.addWidget(btn_del)
        top_row.addWidget(btn_clear)
        layout.addLayout(top_row)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["检查时间", "文件名称", "规范", "状态", "错误", "警告", "待确认", "SHA-256", "报告路径"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        self.refresh()

    def refresh(self) -> None:
        self._records = self.repo.list_records(keyword=self.edt_search.text())
        self.table.setRowCount(len(self._records))
        for r_idx, rec in enumerate(self._records):
            vals = [
                rec.checked_at,
                rec.file_name,
                rec.profile_name,
                "正常" if rec.status == "ok" else f"失败({rec.error_message or ''})",
                str(rec.error_count),
                str(rec.warning_count),
                str(rec.needs_confirmation_count),
                rec.sha256[:16] + "..." if rec.sha256 else "—",
                rec.report_path or "未导出",
            ]
            for c_idx, v in enumerate(vals):
                self.table.setItem(r_idx, c_idx, QTableWidgetItem(v))
        self.history_changed.emit(len(self._records))

    def _on_delete_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row()
        if 0 <= idx < len(self._records) and self._records[idx].id is not None:
            self.repo.delete_record(self._records[idx].id)
            self.refresh()

    def _on_clear_all(self) -> None:
        reply = QMessageBox.question(
            self, "确认清空", "确定要清空全部本地历史记录吗？此操作不影响原始 Word 文档。"
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.repo.clear_all()
            self.refresh()
