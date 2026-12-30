"""检查规范可视化表单管理页面（SRS 12.4：普通用户无需直接编辑 YAML）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from rules.rule_manager import RuleManager, RuleProfileError
from ui.state import apply_form_dict_to_rule_config, rule_config_to_form_dict

ALIGN_OPTIONS = ["LEFT", "CENTER", "RIGHT", "JUSTIFY", "DISTRIBUTE"]
ORIENT_OPTIONS = ["PORTRAIT", "LANDSCAPE"]
PAPER_OPTIONS = ["A4", "A3", "B5", "Letter"]


class RulesPage(QWidget):
    """检查规范列表与表单配置页。"""

    profiles_changed = Signal()

    def __init__(self, rule_manager: RuleManager, parent=None) -> None:
        super().__init__(parent)
        self.rule_manager = rule_manager
        self._profiles_meta: List[Dict[str, Any]] = []
        self._current_profile_id: Optional[str] = None
        self._current_is_builtin: bool = True
        self._current_config: Dict[str, Any] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        title = QLabel("检查规范管理")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        root.addWidget(title)

        body = QHBoxLayout()
        body.setSpacing(16)

        # 左侧规范列表与操作按钮
        left_panel = QVBoxLayout()
        self.profile_list = QListWidget()
        self.profile_list.setMinimumWidth(240)
        self.profile_list.currentRowChanged.connect(self._on_select_profile)
        left_panel.addWidget(self.profile_list, 1)

        btn_copy = QPushButton("复制为自定义规范")
        btn_import = QPushButton("导入 YAML 规范")
        btn_export = QPushButton("导出当前规范")
        btn_delete = QPushButton("删除自定义规范")
        btn_delete.setProperty("danger", True)

        btn_copy.clicked.connect(self._on_copy_profile)
        btn_import.clicked.connect(self._on_import_profile)
        btn_export.clicked.connect(self._on_export_profile)
        btn_delete.clicked.connect(self._on_delete_profile)

        for b in (btn_copy, btn_import, btn_export, btn_delete):
            left_panel.addWidget(b)

        body.addLayout(left_panel, 1)

        # 右侧可视化表单编辑器（SRS 12.4）
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_card = QFrame()
        form_card.setProperty("card", True)
        form_v = QVBoxLayout(form_card)
        form_v.setContentsMargins(20, 16, 20, 16)

        self.readonly_banner = QLabel(
            "当前为内置参考模板（只读）。请点击左侧「复制为自定义规范」后再修改。"
        )
        self.readonly_banner.setStyleSheet(
            "color: #1D4ED8; background-color: #EFF6FF; padding: 8px 10px; border-radius: 6px;"
        )
        form_v.addWidget(self.readonly_banner)

        form = QFormLayout()
        form.setSpacing(10)

        self.edt_name = QLineEdit()
        self.edt_version = QLineEdit()
        self.edt_body_ea = QLineEdit()
        self.edt_body_latin = QLineEdit()
        self.spn_body_size = QDoubleSpinBox()
        self.spn_body_size.setRange(5.0, 72.0)
        self.spn_body_size.setSingleStep(0.5)
        self.chk_body_bold = QCheckBox("允许正文加粗")
        self.cmb_body_align = QComboBox()
        self.cmb_body_align.addItems(ALIGN_OPTIONS)
        self.spn_body_indent = QDoubleSpinBox()
        self.spn_body_indent.setRange(0.0, 10.0)
        self.spn_body_indent.setSingleStep(0.5)

        self.edt_h1_ea = QLineEdit()
        self.spn_h1_size = QDoubleSpinBox()
        self.spn_h1_size.setRange(5.0, 72.0)
        self.spn_h1_size.setSingleStep(0.5)
        self.chk_h1_bold = QCheckBox("一级标题加粗")
        self.cmb_h1_align = QComboBox()
        self.cmb_h1_align.addItems(ALIGN_OPTIONS)

        self.cmb_tbl_header_align = QComboBox()
        self.cmb_tbl_header_align.addItems(ALIGN_OPTIONS)
        self.cmb_tbl_text_align = QComboBox()
        self.cmb_tbl_text_align.addItems(ALIGN_OPTIONS)
        self.cmb_amt_align = QComboBox()
        self.cmb_amt_align.addItems(ALIGN_OPTIONS)
        self.spn_amt_decimals = QSpinBox()
        self.spn_amt_decimals.setRange(0, 6)
        self.chk_amt_comma = QCheckBox("要求四位以上金额使用千分位逗号")

        self.cmb_paper = QComboBox()
        self.cmb_paper.addItems(PAPER_OPTIONS)
        self.cmb_orient = QComboBox()
        self.cmb_orient.addItems(ORIENT_OPTIONS)

        form.addRow("规范名称：", self.edt_name)
        form.addRow("版本号：", self.edt_version)
        form.addRow("正文中文字体：", self.edt_body_ea)
        form.addRow("正文英文字体：", self.edt_body_latin)
        form.addRow("正文字号 (pt)：", self.spn_body_size)
        form.addRow("", self.chk_body_bold)
        form.addRow("正文对齐方式：", self.cmb_body_align)
        form.addRow("正文首行缩进 (字符)：", self.spn_body_indent)
        form.addRow("一级标题字体：", self.edt_h1_ea)
        form.addRow("一级标题字号 (pt)：", self.spn_h1_size)
        form.addRow("", self.chk_h1_bold)
        form.addRow("一级标题对齐：", self.cmb_h1_align)
        form.addRow("表格表头对齐：", self.cmb_tbl_header_align)
        form.addRow("表格文字对齐：", self.cmb_tbl_text_align)
        form.addRow("金额列对齐方式：", self.cmb_amt_align)
        form.addRow("金额小数位数：", self.spn_amt_decimals)
        form.addRow("", self.chk_amt_comma)
        form.addRow("纸张规格：", self.cmb_paper)
        form.addRow("页面方向：", self.cmb_orient)

        form_v.addLayout(form)

        self.btn_save = QPushButton("保存规范修改")
        self.btn_save.setProperty("primary", True)
        self.btn_save.clicked.connect(self._on_save_profile)
        form_v.addWidget(self.btn_save)
        form_v.addStretch()

        scroll.setWidget(form_card)
        body.addWidget(scroll, 2)
        root.addLayout(body, 1)

        self.reload_list()

    def reload_list(self) -> None:
        self._profiles_meta = self.rule_manager.list_profiles()
        self.profile_list.clear()
        for item in self._profiles_meta:
            tag = "[参考]" if item["is_reference_template"] else "[自定义]"
            self.profile_list.addItem(QListWidgetItem(f"{tag} {item['name']}"))
        if self._profiles_meta:
            self.profile_list.setCurrentRow(0)

    def _on_select_profile(self, row: int) -> None:
        if row < 0 or row >= len(self._profiles_meta):
            return
        meta = self._profiles_meta[row]
        self._current_profile_id = meta["id"]
        self._current_is_builtin = bool(meta["is_builtin"])
        self._current_config = self.rule_manager.load_profile(meta["id"])
        data = rule_config_to_form_dict(self._current_config)

        self.edt_name.setText(data["profile_name"])
        self.edt_version.setText(data["profile_version"])
        self.edt_body_ea.setText(data["body_ea_font"])
        self.edt_body_latin.setText(data["body_latin_font"])
        self.spn_body_size.setValue(data["body_size_pt"])
        self.chk_body_bold.setChecked(data["body_bold"])
        self.cmb_body_align.setCurrentText(data["body_alignment"])
        self.spn_body_indent.setValue(data["body_indent_chars"])
        self.edt_h1_ea.setText(data["h1_ea_font"])
        self.spn_h1_size.setValue(data["h1_size_pt"])
        self.chk_h1_bold.setChecked(data["h1_bold"])
        self.cmb_h1_align.setCurrentText(data["h1_alignment"])
        self.cmb_tbl_header_align.setCurrentText(data["table_header_alignment"])
        self.cmb_tbl_text_align.setCurrentText(data["table_text_alignment"])
        self.cmb_amt_align.setCurrentText(data["table_amount_alignment"])
        self.spn_amt_decimals.setValue(data["table_amount_decimals"])
        self.chk_amt_comma.setChecked(data["table_amount_thousand_sep"])
        self.cmb_paper.setCurrentText(data["page_paper_size"])
        self.cmb_orient.setCurrentText(data["page_orientation"])

        self.readonly_banner.setVisible(self._current_is_builtin)
        self.btn_save.setEnabled(not self._current_is_builtin)

    def _collect_form(self) -> Dict[str, Any]:
        return {
            "profile_name": self.edt_name.text().strip(),
            "profile_version": self.edt_version.text().strip() or "1.0",
            "body_ea_font": self.edt_body_ea.text().strip(),
            "body_latin_font": self.edt_body_latin.text().strip(),
            "body_size_pt": self.spn_body_size.value(),
            "body_bold": self.chk_body_bold.isChecked(),
            "body_alignment": self.cmb_body_align.currentText(),
            "body_indent_chars": self.spn_body_indent.value(),
            "h1_ea_font": self.edt_h1_ea.text().strip(),
            "h1_size_pt": self.spn_h1_size.value(),
            "h1_bold": self.chk_h1_bold.isChecked(),
            "h1_alignment": self.cmb_h1_align.currentText(),
            "table_header_alignment": self.cmb_tbl_header_align.currentText(),
            "table_text_alignment": self.cmb_tbl_text_align.currentText(),
            "table_amount_alignment": self.cmb_amt_align.currentText(),
            "table_amount_decimals": self.spn_amt_decimals.value(),
            "table_amount_thousand_sep": self.chk_amt_comma.isChecked(),
            "page_paper_size": self.cmb_paper.currentText(),
            "page_orientation": self.cmb_orient.currentText(),
        }

    def _on_save_profile(self) -> None:
        if not self._current_profile_id or self._current_is_builtin:
            return
        try:
            updated = apply_form_dict_to_rule_config(self._current_config, self._collect_form())
            self.rule_manager.save_custom_profile(self._current_profile_id, updated)
            QMessageBox.information(self, "保存成功", "自定义检查规范已保存。")
            self.reload_list()
            self.profiles_changed.emit()
        except RuleProfileError as exc:
            QMessageBox.warning(self, "保存失败", str(exc))

    def _on_copy_profile(self) -> None:
        if not self._current_profile_id:
            return
        name, ok = QInputDialog.getText(self, "复制规范", "请输入新规范名称：", text="本单位审计规范")
        if not ok or not name.strip():
            return
        new_id = f"custom_{len(self._profiles_meta) + 1}"
        try:
            self.rule_manager.copy_profile(self._current_profile_id, new_id, name.strip())
            self.reload_list()
            self.profiles_changed.emit()
        except RuleProfileError as exc:
            QMessageBox.warning(self, "复制失败", str(exc))

    def _on_import_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入 YAML 规范", "", "YAML 文件 (*.yaml *.yml)")
        if not path:
            return
        try:
            self.rule_manager.import_profile(path)
            self.reload_list()
            self.profiles_changed.emit()
            QMessageBox.information(self, "导入成功", "检查规范已通过校验并导入。")
        except RuleProfileError as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def _on_export_profile(self) -> None:
        if not self._current_profile_id:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self, "导出规范", f"{self._current_profile_id}.yaml", "YAML 文件 (*.yaml)"
        )
        if not dest:
            return
        try:
            self.rule_manager.export_profile(self._current_profile_id, dest)
            QMessageBox.information(self, "导出成功", f"已导出至：{dest}")
        except RuleProfileError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def _on_delete_profile(self) -> None:
        if not self._current_profile_id:
            return
        try:
            self.rule_manager.delete_custom_profile(self._current_profile_id)
            self.reload_list()
            self.profiles_changed.emit()
        except RuleProfileError as exc:
            QMessageBox.warning(self, "无法删除", str(exc))
