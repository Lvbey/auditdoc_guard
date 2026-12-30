"""文档检查模块页面（SRS 第四章：文件导入、任务设置、进度与取消）。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.check_engine import CheckEngine, CheckOptions
from core.document_parser import DocumentValidationError, validate_docx_file
from core.models import DocumentCheckResult
from rules.rule_manager import RuleManager
from ui.widgets.drop_zone import FileDropZone
from ui.widgets.worker import BatchCheckWorker


class CheckPage(QWidget):
    """文档导入、规范选择与批量检查执行页。"""

    check_finished = Signal(list)  # list[DocumentCheckResult]

    def __init__(self, engine: CheckEngine, rule_manager: RuleManager, parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.rule_manager = rule_manager
        self._selected_files: List[Path] = []
        self._worker: Optional[BatchCheckWorker] = None
        self._profile_id_map: Dict[str, str] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel("文档检查")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(title)

        # 1. 拖拽与选择按钮
        self.drop_zone = FileDropZone()
        self.drop_zone.files_dropped.connect(self.add_files)
        layout.addWidget(self.drop_zone)

        btn_row = QHBoxLayout()
        self.btn_add_files = QPushButton("选择 DOCX 文件")
        self.btn_add_folder = QPushButton("选择文件夹（批量）")
        self.btn_clear = QPushButton("清空列表")
        self.btn_add_files.clicked.connect(self._on_pick_files)
        self.btn_add_folder.clicked.connect(self._on_pick_folder)
        self.btn_clear.clicked.connect(self._on_clear_files)
        btn_row.addWidget(self.btn_add_files)
        btn_row.addWidget(self.btn_add_folder)
        btn_row.addWidget(self.btn_clear)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # 2. 待检查文件列表与预校验状态
        self.file_table = QTableWidget(0, 3)
        self.file_table.setHorizontalHeaderLabels(["文件名称", "预校验状态", "文件路径"])
        self.file_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.file_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.file_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.file_table.setMaximumHeight(180)
        layout.addWidget(self.file_table)

        # 3. 检查任务设置卡片（SRS 4.2）
        cfg_card = QFrame()
        cfg_card.setProperty("card", True)
        cfg_layout = QVBoxLayout(cfg_card)
        cfg_layout.setContentsMargins(16, 12, 16, 12)
        cfg_layout.setSpacing(10)

        prof_row = QHBoxLayout()
        prof_row.addWidget(QLabel("检查规范："))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(280)
        prof_row.addWidget(self.profile_combo)
        prof_row.addStretch()
        cfg_layout.addLayout(prof_row)

        chk_grid = QGridLayout()
        self.chk_font = QCheckBox("字体与字号")
        self.chk_align = QCheckBox("段落对齐")
        self.chk_para = QCheckBox("段落排版（缩进/间距）")
        self.chk_table = QCheckBox("表格结构与格式")
        self.chk_amount = QCheckBox("金额列专项检查")
        self.chk_invisible = QCheckBox("不可见字符扫描")
        self.chk_page = QCheckBox("页面格式与分节")
        self.chk_hidden = QCheckBox("文档隐藏信息")
        for idx, cb in enumerate(
            [
                self.chk_font,
                self.chk_align,
                self.chk_para,
                self.chk_table,
                self.chk_amount,
                self.chk_invisible,
                self.chk_page,
                self.chk_hidden,
            ]
        ):
            cb.setChecked(True)
            chk_grid.addWidget(cb, idx // 4, idx % 4)
        cfg_layout.addLayout(chk_grid)
        layout.addWidget(cfg_card)

        # 4. 进度条与执行控制（SRS 4.3）
        prog_row = QHBoxLayout()
        self.status_label = QLabel("请导入 .docx 文档后点击「开始检查」。")
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.btn_start = QPushButton("开始检查")
        self.btn_start.setProperty("primary", True)
        self.btn_cancel = QPushButton("取消检查")
        self.btn_cancel.setProperty("danger", True)
        self.btn_cancel.setEnabled(False)

        self.btn_start.clicked.connect(self._on_start_check)
        self.btn_cancel.clicked.connect(self._on_cancel_check)

        prog_row.addWidget(self.progress_bar, 1)
        prog_row.addWidget(self.btn_start)
        prog_row.addWidget(self.btn_cancel)
        layout.addWidget(self.status_label)
        layout.addLayout(prog_row)

        self.refresh_profiles()

    def refresh_profiles(self) -> None:
        self.profile_combo.clear()
        self._profile_id_map.clear()
        for item in self.rule_manager.list_profiles():
            tag = " [参考模板]" if item["is_reference_template"] else " [自定义]"
            label = f"{item['name']}{tag}"
            self.profile_combo.addItem(label)
            self._profile_id_map[label] = item["id"]

    def _on_pick_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择 Word 文档", "", "Word 文档 (*.docx);;所有文件 (*.*)"
        )
        if paths:
            self.add_files([Path(p) for p in paths])

    def _on_pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择包含 Word 文档的文件夹")
        if folder:
            found = sorted(Path(folder).rglob("*.docx"))
            if not found:
                QMessageBox.information(self, "提示", "该文件夹中未找到 .docx 文档。")
                return
            self.add_files(found)

    def add_files(self, paths: List[Path]) -> None:
        existing = {str(p.resolve()) for p in self._selected_files}
        for p in paths:
            rp = str(p.resolve())
            if rp in existing:
                continue
            existing.add(rp)
            self._selected_files.append(p)
            status_text = "就绪"
            try:
                validate_docx_file(p)
            except DocumentValidationError as exc:
                status_text = f"无法检查：{exc.message}"
            row = self.file_table.rowCount()
            self.file_table.insertRow(row)
            self.file_table.setItem(row, 0, QTableWidgetItem(p.name))
            self.file_table.setItem(row, 1, QTableWidgetItem(status_text))
            self.file_table.setItem(row, 2, QTableWidgetItem(str(p)))
        self.status_label.setText(f"已导入 {len(self._selected_files)} 个文件。")

    def _on_clear_files(self) -> None:
        self._selected_files.clear()
        self.file_table.setRowCount(0)
        self.progress_bar.setValue(0)
        self.status_label.setText("已清空文件列表。")

    def _on_start_check(self) -> None:
        if not self._selected_files:
            QMessageBox.warning(self, "提示", "请先导入至少一个 .docx 文档。")
            return

        label = self.profile_combo.currentText()
        profile_id = self._profile_id_map.get(label, "audit_report_reference")
        profile_cfg = self.rule_manager.load_profile(profile_id)

        opts = CheckOptions(
            check_font=self.chk_font.isChecked(),
            check_alignment=self.chk_align.isChecked(),
            check_paragraph=self.chk_para.isChecked(),
            check_table=self.chk_table.isChecked(),
            check_amount=self.chk_amount.isChecked(),
            check_invisible_chars=self.chk_invisible.isChecked(),
            check_page=self.chk_page.isChecked(),
            check_hidden_info=self.chk_hidden.isChecked(),
        )

        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setMaximum(len(self._selected_files))
        self.progress_bar.setValue(0)

        self._worker = BatchCheckWorker(
            self.engine, self._selected_files, profile_cfg, opts, parent=self
        )
        self._worker.progress_changed.connect(self._on_progress)
        self._worker.all_finished.connect(self._on_finished)
        self._worker.start()

    def _on_cancel_check(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self.status_label.setText("正在取消检查任务...")

    def _on_progress(self, completed: int, total: int, filename: str, stage: str) -> None:
        self.progress_bar.setValue(completed)
        self.status_label.setText(f"[{completed}/{total}] {filename} — {stage}")

    def _on_finished(self, results: List[DocumentCheckResult], cancelled: bool) -> None:
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        if cancelled:
            self.status_label.setText(f"检查已取消（已完成 {len(results)} 个文件）。")
        else:
            self.status_label.setText(f"检查完成：共处理 {len(results)} 个文件。")
        self.check_finished.emit(results)
