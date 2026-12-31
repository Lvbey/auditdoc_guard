"""文档检查模块页面（SRS 第四章：文件导入、任务设置、进度与取消）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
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
from rules.check_catalog import merge_checks_with_config
from rules.rule_manager import RuleManager
from ui.widgets.check_group_view import CheckGroupView
from ui.widgets.drop_zone import FileDropZone
from ui.widgets.worker import BatchCheckWorker


class _SafeComboBox(QComboBox):
    """禁用鼠标滚轮误触切换规范的下拉框。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        event.ignore()


class CheckPage(QWidget):
    """文档导入、规范选择与批量检查执行页。"""

    check_finished = Signal(list)  # list[DocumentCheckResult]
    go_to_rules = Signal()         # 用户点击「去组装检查项」时请求切换到规范页

    def __init__(
        self,
        engine: CheckEngine,
        rule_manager: RuleManager,
        settings=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.rule_manager = rule_manager
        self.settings = settings  # AppSettings 或 None；用于读写默认规范
        self._selected_files: List[Path] = []
        self._worker: Optional[BatchCheckWorker] = None
        self._current_checks: Dict[str, Dict[str, Any]] = {}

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
        self.profile_combo = _SafeComboBox()
        self.profile_combo.setMinimumWidth(280)
        prof_row.addWidget(self.profile_combo)
        self.chk_remember_profile = QCheckBox("记住为默认规范")
        self.chk_remember_profile.setToolTip(
            "勾选后切换规范会自动写入软件设置，下次启动沿用；取消勾选则保持设置中的默认规范不变。"
        )
        if self.settings is not None:
            self.chk_remember_profile.setChecked(bool(getattr(self.settings, "remember_last_profile", True)))
        prof_row.addWidget(self.chk_remember_profile)
        prof_row.addStretch()
        cfg_layout.addLayout(prof_row)
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        self.chk_remember_profile.toggled.connect(self._on_remember_toggled)

        # 页码映射开关：调用本地 Word/WPS/LibreOffice 渲染以回填真实页码（较耗时，默认关闭）
        map_row = QHBoxLayout()
        self.chk_map_pages = QCheckBox("启用真实页码映射")
        self.chk_map_pages.setToolTip(
            "调用本机 Word/WPS/LibreOffice 将文档渲染为 PDF 以回填问题的真实页码。\n"
            "未启用时采用结构化段落定位（不伪造页码）。\n"
            "注意：会延长每个文件数秒的处理时间。"
        )
        map_row.addWidget(self.chk_map_pages)
        map_row.addStretch()
        cfg_layout.addLayout(map_row)

        # 当前规范组装的检查项（按组只读展示，组装在「检查规范」页完成）
        self.group_view = CheckGroupView()
        self.group_view.link_to_rules.connect(self.go_to_rules.emit)
        cfg_layout.addWidget(self.group_view)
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

    def refresh_profiles(self, preferred_profile_id: str = "") -> None:
        """刷新规范下拉框。

        选中优先级：显式指定（刚保存/复制的规范）> 软件设置中的默认规范 > 当前选中 > 第一项。
        """
        current_id = self.profile_combo.currentData()
        settings_default = str(getattr(self.settings, "default_profile", "") or "") if self.settings else ""
        target_id = preferred_profile_id or settings_default or (str(current_id) if current_id else "")

        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        target_index = 0
        for idx, item in enumerate(self.rule_manager.list_profiles()):
            tag = " [参考模板]" if item["is_reference_template"] else " [自定义]"
            label = f"{item['name']}{tag}"
            self.profile_combo.addItem(label, item["id"])
            if target_id and item["id"] == target_id:
                target_index = idx
        if self.profile_combo.count() > 0:
            self.profile_combo.setCurrentIndex(target_index)
        self.profile_combo.blockSignals(False)
        self._on_profile_changed()

    def _persist_default_profile(self, profile_id: str) -> None:
        if self.settings is None or not profile_id:
            return
        try:
            self.settings.default_profile = profile_id
            self.settings.save()
        except Exception:
            pass

    def _on_remember_toggled(self, checked: bool) -> None:
        if self.settings is None:
            return
        self.settings.remember_last_profile = checked
        if checked:
            # 开启记住时立即把当前规范写入默认
            self._persist_default_profile(str(self.profile_combo.currentData() or ""))
        else:
            try:
                self.settings.save()
            except Exception:
                pass

    def _on_profile_changed(self) -> None:
        profile_id = str(self.profile_combo.currentData() or "")
        # 规范切换：刷新「已组装检查项」只读分组展示
        if not profile_id:
            cfg = {}
        else:
            try:
                cfg = self.rule_manager.load_profile(profile_id)
            except Exception:
                cfg = {}
        self._current_checks = merge_checks_with_config(cfg)
        self.group_view.set_config(cfg)
        # 记住为默认规范
        if (
            profile_id
            and self.settings is not None
            and self.chk_remember_profile.isChecked()
            and getattr(self.settings, "remember_last_profile", True)
        ):
            if self.settings.default_profile != profile_id:
                self._persist_default_profile(profile_id)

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

        profile_id = str(self.profile_combo.currentData() or "audit_report_reference")
        profile_cfg = self.rule_manager.load_profile(profile_id)

        # 本次任务的检查项 = 规范中组装启用的项；全部启用时走原有模块级快速路径
        enabled_items = {iid: bool(st.get("enabled")) for iid, st in self._current_checks.items()}
        if not enabled_items or all(enabled_items.values()):
            enabled_items = None

        opts = CheckOptions(enabled_items=enabled_items)

        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setMaximum(len(self._selected_files))
        self.progress_bar.setValue(0)

        self._worker = BatchCheckWorker(
            self.engine, self._selected_files, profile_cfg, opts,
            map_pages=self.chk_map_pages.isChecked(), parent=self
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
