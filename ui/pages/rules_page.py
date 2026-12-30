"""检查规范可视化表单管理页面（SRS 12.4：普通用户无需直接编辑 YAML）。

交互优化：
1. 所有下拉框与数字输入框禁用鼠标滚轮误触改值（滚轮事件透传给外层滚动区域）。
2. 全部字体配置改为可编辑下拉框（预置常见中英文字体，亦支持手动输入）。
3. 对齐方式、页面方向、纸张规格、疑似金额列策略全部以中文展示。
4. 内置只读模板锁定表单控件，防止误以为已修改；保存/复制后自动保持选中并通知文档检查页同步选中。
5. 新增疑似金额列识别策略、金额列表头关键词与排除关键词配置。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import Qt, Signal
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

from rules.check_items import (
    CHECK_ITEMS,
    CHECK_MODULES,
    ITEMS_BY_MODULE,
    apply_enabled_map_to_config,
    default_enabled_map,
    describe_all_values,
    extract_enabled_map,
    sync_legacy_bool_keys,
)
from rules.rule_manager import RuleManager, RuleProfileError
from ui.state import (
    ALIGN_CHOICES,
    COMMON_CN_FONTS,
    COMMON_LATIN_FONTS,
    ORIENT_CHOICES,
    PAPER_CHOICES,
    SUSPECTED_AMOUNT_CHOICES,
    apply_form_dict_to_rule_config,
    rule_config_to_form_dict,
)


class NoWheelComboBox(QComboBox):
    """禁用鼠标滚轮误触改值的下拉框（滚轮事件透传给外层 QScrollArea）。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        event.ignore()


class NoWheelSpinBox(QSpinBox):
    """禁用鼠标滚轮误触改值的整数微调框。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        event.ignore()


class NoWheelDoubleSpinBox(QDoubleSpinBox):
    """禁用鼠标滚轮误触改值的小数微调框。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        event.ignore()


def _make_choice_combo(choices: Sequence[Tuple[str, str]]) -> NoWheelComboBox:
    """构建中文展示、内部保存 YAML 枚举值的下拉框。"""
    combo = NoWheelComboBox()
    for code, label in choices:
        combo.addItem(label, code)
    return combo


def _make_font_combo(fonts: Sequence[str]) -> NoWheelComboBox:
    """构建预置常用字体且允许自定义输入的可编辑字体下拉框。"""
    combo = NoWheelComboBox()
    combo.setEditable(True)
    combo.addItems(list(fonts))
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    return combo


def _set_combo_by_data(combo: QComboBox, code: str) -> None:
    idx = combo.findData(code)
    if idx >= 0:
        combo.setCurrentIndex(idx)
    else:
        # 大小写兼容回退
        target = str(code).strip().upper()
        for i in range(combo.count()):
            if str(combo.itemData(i)).upper() == target:
                combo.setCurrentIndex(i)
                return


def _get_combo_data(combo: QComboBox) -> str:
    data = combo.currentData()
    return str(data) if data is not None else combo.currentText().strip()


def _set_font_combo_text(combo: QComboBox, font_name: str) -> None:
    name = font_name.strip()
    idx = combo.findText(name)
    if idx >= 0:
        combo.setCurrentIndex(idx)
    else:
        combo.setEditText(name)


def _section_header(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        "font-size: 13px; font-weight: 700; color: #0F172A; "
        "padding-top: 8px; padding-bottom: 2px;"
    )
    return lbl


class RulesPage(QWidget):
    """检查规范列表与表单配置页。"""

    profiles_changed = Signal(str)  # 传出刚保存或复制的规范 ID，供文档检查页自动同步选中

    def __init__(self, rule_manager: RuleManager, parent=None) -> None:
        super().__init__(parent)
        self.rule_manager = rule_manager
        self._profiles_meta: List[Dict[str, Any]] = []
        self._current_profile_id: Optional[str] = None
        self._current_is_builtin: bool = True
        self._current_config: Dict[str, Any] = {}
        self._editable_widgets: List[QWidget] = []
        self._item_checkboxes: Dict[str, QCheckBox] = {}
        self._item_value_labels: Dict[str, QLabel] = {}
        self._module_checkbox: Dict[str, QCheckBox] = {}
        self._syncing_items = False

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
            "当前为内置参考模板（只读）。请先点击左侧「复制为自定义规范」，再修改并保存，保存后文档检查页将自动切换至该自定义规范。"
        )
        self.readonly_banner.setWordWrap(True)
        self.readonly_banner.setStyleSheet(
            "color: #1D4ED8; background-color: #EFF6FF; padding: 8px 10px; border-radius: 6px;"
        )
        form_v.addWidget(self.readonly_banner)

        form = QFormLayout()
        form.setSpacing(10)

        # 1. 基本信息
        self.edt_name = QLineEdit()
        self.edt_version = QLineEdit()

        # 2. 正文与标题字体及排版
        self.cmb_rt_ea = _make_font_combo(COMMON_CN_FONTS)
        self.cmb_body_ea = _make_font_combo(COMMON_CN_FONTS)
        self.cmb_body_latin = _make_font_combo(COMMON_LATIN_FONTS)
        self.spn_body_size = NoWheelDoubleSpinBox()
        self.spn_body_size.setRange(5.0, 72.0)
        self.spn_body_size.setSingleStep(0.5)
        self.chk_body_bold = QCheckBox("允许正文加粗")
        self.cmb_body_align = _make_choice_combo(ALIGN_CHOICES)
        self.spn_body_indent = NoWheelDoubleSpinBox()
        self.spn_body_indent.setRange(0.0, 10.0)
        self.spn_body_indent.setSingleStep(0.5)

        self.cmb_h1_ea = _make_font_combo(COMMON_CN_FONTS)
        self.spn_h1_size = NoWheelDoubleSpinBox()
        self.spn_h1_size.setRange(5.0, 72.0)
        self.spn_h1_size.setSingleStep(0.5)
        self.chk_h1_bold = QCheckBox("一级标题加粗")
        self.cmb_h1_align = _make_choice_combo(ALIGN_CHOICES)
        self.cmb_h2_ea = _make_font_combo(COMMON_CN_FONTS)
        self.cmb_h3_ea = _make_font_combo(COMMON_CN_FONTS)

        # 3. 表格与金额列配置
        self.cmb_tbl_header_ea = _make_font_combo(COMMON_CN_FONTS)
        self.cmb_tbl_header_align = _make_choice_combo(ALIGN_CHOICES)
        self.cmb_tbl_text_ea = _make_font_combo(COMMON_CN_FONTS)
        self.cmb_tbl_text_align = _make_choice_combo(ALIGN_CHOICES)
        self.cmb_amt_ea = _make_font_combo(COMMON_CN_FONTS)
        self.cmb_amt_latin = _make_font_combo(COMMON_LATIN_FONTS)
        self.cmb_amt_align = _make_choice_combo(ALIGN_CHOICES)
        self.spn_amt_decimals = NoWheelSpinBox()
        self.spn_amt_decimals.setRange(0, 6)
        self.chk_amt_comma = QCheckBox("要求四位以上金额使用千分位逗号")

        # 4. 疑似金额列识别配置
        self.cmb_amt_suspected_policy = _make_choice_combo(SUSPECTED_AMOUNT_CHOICES)
        self.edt_amt_header_kws = QLineEdit()
        self.edt_amt_header_kws.setPlaceholderText("中文或英文逗号分隔，如：金额，合计，余额，预算")
        self.edt_amt_exclude_kws = QLineEdit()
        self.edt_amt_exclude_kws.setPlaceholderText("排除不按金额检查的表头关键词，如：序号，年度，数量")

        # 5. 页面设置
        self.cmb_paper = _make_choice_combo(PAPER_CHOICES)
        self.cmb_orient = _make_choice_combo(ORIENT_CHOICES)

        self._editable_widgets = [
            self.edt_name,
            self.edt_version,
            self.cmb_rt_ea,
            self.cmb_body_ea,
            self.cmb_body_latin,
            self.spn_body_size,
            self.chk_body_bold,
            self.cmb_body_align,
            self.spn_body_indent,
            self.cmb_h1_ea,
            self.spn_h1_size,
            self.chk_h1_bold,
            self.cmb_h1_align,
            self.cmb_h2_ea,
            self.cmb_h3_ea,
            self.cmb_tbl_header_ea,
            self.cmb_tbl_header_align,
            self.cmb_tbl_text_ea,
            self.cmb_tbl_text_align,
            self.cmb_amt_ea,
            self.cmb_amt_latin,
            self.cmb_amt_align,
            self.spn_amt_decimals,
            self.chk_amt_comma,
            self.cmb_amt_suspected_policy,
            self.edt_amt_header_kws,
            self.edt_amt_exclude_kws,
            self.cmb_paper,
            self.cmb_orient,
        ]

        form.addRow(_section_header("一、基本规范信息"))
        form.addRow("规范名称：", self.edt_name)
        form.addRow("版本号：", self.edt_version)

        form.addRow(_section_header("二、正文与标题格式"))
        form.addRow("报告标题字体：", self.cmb_rt_ea)
        form.addRow("正文中文字体：", self.cmb_body_ea)
        form.addRow("正文英文/数字字体：", self.cmb_body_latin)
        form.addRow("正文字号（磅）：", self.spn_body_size)
        form.addRow("", self.chk_body_bold)
        form.addRow("正文对齐方式：", self.cmb_body_align)
        form.addRow("正文首行缩进（字符）：", self.spn_body_indent)
        form.addRow("一级标题字体：", self.cmb_h1_ea)
        form.addRow("一级标题字号（磅）：", self.spn_h1_size)
        form.addRow("", self.chk_h1_bold)
        form.addRow("一级标题对齐方式：", self.cmb_h1_align)
        form.addRow("二级标题字体：", self.cmb_h2_ea)
        form.addRow("三级标题字体：", self.cmb_h3_ea)

        form.addRow(_section_header("三、表格与金额列格式"))
        form.addRow("表格表头字体：", self.cmb_tbl_header_ea)
        form.addRow("表格表头对齐方式：", self.cmb_tbl_header_align)
        form.addRow("表格文字字体：", self.cmb_tbl_text_ea)
        form.addRow("表格文字对齐方式：", self.cmb_tbl_text_align)
        form.addRow("金额列中文字体：", self.cmb_amt_ea)
        form.addRow("金额列数字字体：", self.cmb_amt_latin)
        form.addRow("金额列对齐方式：", self.cmb_amt_align)
        form.addRow("金额小数位数：", self.spn_amt_decimals)
        form.addRow("", self.chk_amt_comma)

        form.addRow(_section_header("四、疑似金额列识别配置"))
        form.addRow("疑似金额列处理策略：", self.cmb_amt_suspected_policy)
        form.addRow("金额列表头关键词：", self.edt_amt_header_kws)
        form.addRow("排除的表头关键词：", self.edt_amt_exclude_kws)

        form.addRow(_section_header("五、页面版式设置"))
        form.addRow("纸张规格：", self.cmb_paper)
        form.addRow("页面方向：", self.cmb_orient)

        # 6. 检查项启用配置（细粒度：按子项开关，持久化到规范 check_items 节）
        form.addRow(_section_header("六、检查项启用配置"))
        items_hint = QLabel(
            "按子项控制本次规范要检查的内容。取消勾选后，文档检查页将按此配置过滤对应问题；"
            "检查页也可临时勾选覆盖（不写回规范）。"
        )
        items_hint.setWordWrap(True)
        items_hint.setStyleSheet("color: #64748B; font-size: 12px;")
        form.addRow(items_hint)

        self._item_checkboxes: Dict[str, QCheckBox] = {}
        self._item_value_labels: Dict[str, QLabel] = {}
        for module_id, module_label in CHECK_MODULES:
            mod_row = QHBoxLayout()
            mod_chk = QCheckBox(module_label)
            mod_chk.setStyleSheet("font-weight: 600;")
            mod_chk.setChecked(True)
            mod_row.addWidget(mod_chk)
            mod_row.addStretch()
            form.addRow(mod_row)
            self._module_checkbox[module_id] = mod_chk
            for it in ITEMS_BY_MODULE.get(module_id, []):
                cb = QCheckBox(it.label)
                cb.setChecked(True)
                cb.setMinimumWidth(220)
                cb.setToolTip(f"子项 ID：{it.item_id}")
                val_lbl = QLabel("—")
                val_lbl.setStyleSheet("color: #475569; font-size: 12px;")
                val_lbl.setWordWrap(True)
                val_lbl.setToolTip("该子项在当前规范中的值（随上方表单实时变化）")
                indented = QHBoxLayout()
                indented.setContentsMargins(22, 0, 0, 0)
                indented.setSpacing(12)
                indented.addWidget(cb)
                indented.addWidget(val_lbl, 1)
                form.addRow(indented)
                self._item_checkboxes[it.item_id] = cb
                self._item_value_labels[it.item_id] = val_lbl
                self._editable_widgets.append(cb)
                # 子项 -> 父节点三态联动
                cb.toggled.connect(self._make_child_toggled(module_id))
            mod_chk.toggled.connect(self._make_module_toggled(module_id))
            self._editable_widgets.append(mod_chk)

        form_v.addLayout(form)

        self.btn_save = QPushButton("保存规范修改")
        self.btn_save.setProperty("primary", True)
        self.btn_save.clicked.connect(self._on_save_profile)
        form_v.addWidget(self.btn_save)
        form_v.addStretch()

        scroll.setWidget(form_card)
        body.addWidget(scroll, 2)
        root.addLayout(body, 1)

        self._connect_live_value_refresh()
        self.reload_list()

    def reload_list(self, select_profile_id: Optional[str] = None) -> None:
        target_id = select_profile_id or self._current_profile_id
        self._profiles_meta = self.rule_manager.list_profiles()
        self.profile_list.blockSignals(True)
        self.profile_list.clear()
        target_row = 0
        for idx, item in enumerate(self._profiles_meta):
            tag = "[参考]" if item["is_reference_template"] else "[自定义]"
            self.profile_list.addItem(QListWidgetItem(f"{tag} {item['name']}"))
            if target_id and item["id"] == target_id:
                target_row = idx
        self.profile_list.blockSignals(False)
        if self._profiles_meta:
            self.profile_list.setCurrentRow(target_row)
            self._on_select_profile(target_row)

    def _make_module_toggled(self, module_id: str):
        def _handler(checked: bool) -> None:
            if self._syncing_items:
                return
            for it in ITEMS_BY_MODULE.get(module_id, []):
                cb = self._item_checkboxes.get(it.item_id)
                if cb:
                    cb.blockSignals(True)
                    cb.setChecked(checked)
                    cb.blockSignals(False)
        return _handler

    def _make_child_toggled(self, module_id: str):
        def _handler(_checked: bool) -> None:
            if self._syncing_items:
                return
            mod_cb = self._module_checkbox.get(module_id)
            if not mod_cb:
                return
            states = [
                self._item_checkboxes[it.item_id].isChecked()
                for it in ITEMS_BY_MODULE.get(module_id, [])
                if it.item_id in self._item_checkboxes
            ]
            mod_cb.blockSignals(True)
            if all(states):
                mod_cb.setChecked(True)
            elif not any(states):
                mod_cb.setChecked(False)
            else:
                # 半选状态：显示为选中但禁止再点（避免误导）
                mod_cb.setChecked(False)
            mod_cb.blockSignals(False)
        return _handler

    def _load_item_states(self, config: Dict[str, Any]) -> None:
        enabled = extract_enabled_map(config)
        self._syncing_items = True
        try:
            for it in CHECK_ITEMS:
                cb = self._item_checkboxes.get(it.item_id)
                if cb:
                    cb.setChecked(enabled.get(it.item_id, True))
            for module_id, mod_cb in self._module_checkbox.items():
                states = [
                    self._item_checkboxes[it.item_id].isChecked()
                    for it in ITEMS_BY_MODULE.get(module_id, [])
                    if it.item_id in self._item_checkboxes
                ]
                mod_cb.setChecked(all(states))
        finally:
            self._syncing_items = False
        self._refresh_item_values(config)

    def _refresh_item_values(self, config: Optional[Dict[str, Any]] = None) -> None:
        """按当前表单内容（而非磁盘上的规范）刷新各子项旁的值标签。"""
        try:
            cfg = config if config is not None else apply_form_dict_to_rule_config(
                self._current_config, self._collect_form()
            )
        except Exception:
            cfg = self._current_config
        values = describe_all_values(cfg)
        for item_id, lbl in self._item_value_labels.items():
            text = values.get(item_id, "—")
            lbl.setText(text)
            lbl.setToolTip(text)
            lbl.setStyleSheet(
                "color: #475569; font-size: 12px;" if not text.startswith("—")
                else "color: #94A3B8; font-size: 12px;"
            )

    def _connect_live_value_refresh(self) -> None:
        """表单任一控件变化 → 实时刷新子项值标签。"""
        for w in self._editable_widgets:
            if isinstance(w, QCheckBox):
                w.toggled.connect(lambda _=False: self._refresh_item_values())
            elif isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda _: self._refresh_item_values())
                w.editTextChanged.connect(lambda _: self._refresh_item_values())
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.valueChanged.connect(lambda _: self._refresh_item_values())
            elif isinstance(w, QLineEdit):
                w.textChanged.connect(lambda _: self._refresh_item_values())

    def _collect_item_states(self) -> Dict[str, bool]:
        return {
            it.item_id: (self._item_checkboxes[it.item_id].isChecked() if it.item_id in self._item_checkboxes else True)
            for it in CHECK_ITEMS
        }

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
        _set_font_combo_text(self.cmb_rt_ea, data["report_title_ea_font"])
        _set_font_combo_text(self.cmb_body_ea, data["body_ea_font"])
        _set_font_combo_text(self.cmb_body_latin, data["body_latin_font"])
        self.spn_body_size.setValue(data["body_size_pt"])
        self.chk_body_bold.setChecked(data["body_bold"])
        _set_combo_by_data(self.cmb_body_align, data["body_alignment"])
        self.spn_body_indent.setValue(data["body_indent_chars"])

        _set_font_combo_text(self.cmb_h1_ea, data["h1_ea_font"])
        self.spn_h1_size.setValue(data["h1_size_pt"])
        self.chk_h1_bold.setChecked(data["h1_bold"])
        _set_combo_by_data(self.cmb_h1_align, data["h1_alignment"])
        _set_font_combo_text(self.cmb_h2_ea, data["h2_ea_font"])
        _set_font_combo_text(self.cmb_h3_ea, data["h3_ea_font"])

        _set_font_combo_text(self.cmb_tbl_header_ea, data["table_header_ea_font"])
        _set_combo_by_data(self.cmb_tbl_header_align, data["table_header_alignment"])
        _set_font_combo_text(self.cmb_tbl_text_ea, data["table_text_ea_font"])
        _set_combo_by_data(self.cmb_tbl_text_align, data["table_text_alignment"])
        _set_font_combo_text(self.cmb_amt_ea, data["table_amount_ea_font"])
        _set_font_combo_text(self.cmb_amt_latin, data["table_amount_latin_font"])
        _set_combo_by_data(self.cmb_amt_align, data["table_amount_alignment"])
        self.spn_amt_decimals.setValue(data["table_amount_decimals"])
        self.chk_amt_comma.setChecked(data["table_amount_thousand_sep"])

        _set_combo_by_data(self.cmb_amt_suspected_policy, data["table_amount_suspected_policy"])
        self.edt_amt_header_kws.setText(data["table_amount_header_keywords"])
        self.edt_amt_exclude_kws.setText(data["table_amount_exclude_keywords"])

        _set_combo_by_data(self.cmb_paper, data["page_paper_size"])
        _set_combo_by_data(self.cmb_orient, data["page_orientation"])

        self._load_item_states(self._current_config)

        is_editable = not self._current_is_builtin
        self.readonly_banner.setVisible(self._current_is_builtin)
        self.btn_save.setEnabled(is_editable)
        for widget in self._editable_widgets:
            widget.setEnabled(is_editable)

    def _collect_form(self) -> Dict[str, Any]:
        return {
            "profile_name": self.edt_name.text().strip(),
            "profile_version": self.edt_version.text().strip() or "1.0",
            "report_title_ea_font": self.cmb_rt_ea.currentText().strip(),
            "body_ea_font": self.cmb_body_ea.currentText().strip(),
            "body_latin_font": self.cmb_body_latin.currentText().strip(),
            "body_size_pt": self.spn_body_size.value(),
            "body_bold": self.chk_body_bold.isChecked(),
            "body_alignment": _get_combo_data(self.cmb_body_align),
            "body_indent_chars": self.spn_body_indent.value(),
            "h1_ea_font": self.cmb_h1_ea.currentText().strip(),
            "h1_size_pt": self.spn_h1_size.value(),
            "h1_bold": self.chk_h1_bold.isChecked(),
            "h1_alignment": _get_combo_data(self.cmb_h1_align),
            "h2_ea_font": self.cmb_h2_ea.currentText().strip(),
            "h3_ea_font": self.cmb_h3_ea.currentText().strip(),
            "table_header_ea_font": self.cmb_tbl_header_ea.currentText().strip(),
            "table_header_alignment": _get_combo_data(self.cmb_tbl_header_align),
            "table_text_ea_font": self.cmb_tbl_text_ea.currentText().strip(),
            "table_text_alignment": _get_combo_data(self.cmb_tbl_text_align),
            "table_amount_ea_font": self.cmb_amt_ea.currentText().strip(),
            "table_amount_latin_font": self.cmb_amt_latin.currentText().strip(),
            "table_amount_alignment": _get_combo_data(self.cmb_amt_align),
            "table_amount_decimals": self.spn_amt_decimals.value(),
            "table_amount_thousand_sep": self.chk_amt_comma.isChecked(),
            "table_amount_suspected_policy": _get_combo_data(self.cmb_amt_suspected_policy),
            "table_amount_header_keywords": self.edt_amt_header_kws.text().strip(),
            "table_amount_exclude_keywords": self.edt_amt_exclude_kws.text().strip(),
            "page_paper_size": _get_combo_data(self.cmb_paper),
            "page_orientation": _get_combo_data(self.cmb_orient),
        }

    def _on_save_profile(self) -> None:
        if not self._current_profile_id or self._current_is_builtin:
            return
        saved_id = self._current_profile_id
        try:
            updated = apply_form_dict_to_rule_config(self._current_config, self._collect_form())
            # 细粒度检查项启用状态写回规范（并同步旧布尔键保持一致）
            apply_enabled_map_to_config(updated, self._collect_item_states())
            sync_legacy_bool_keys(updated)
            self.rule_manager.save_custom_profile(saved_id, updated)
            QMessageBox.information(
                self,
                "保存成功",
                "自定义检查规范已保存，文档检查页已自动同步选用该规范。",
            )
            self.reload_list(select_profile_id=saved_id)
            self.profiles_changed.emit(saved_id)
        except RuleProfileError as exc:
            QMessageBox.warning(self, "保存失败", str(exc))

    def _on_copy_profile(self) -> None:
        if not self._current_profile_id:
            return
        name, ok = QInputDialog.getText(self, "复制规范", "请输入新规范名称：", text="本单位审计规范")
        if not ok or not name.strip():
            return
        existing_ids = {item["id"] for item in self._profiles_meta}
        seq = len(self._profiles_meta) + 1
        while f"custom_{seq}" in existing_ids:
            seq += 1
        new_id = f"custom_{seq}"
        try:
            self.rule_manager.copy_profile(self._current_profile_id, new_id, name.strip())
            self.reload_list(select_profile_id=new_id)
            self.profiles_changed.emit(new_id)
        except RuleProfileError as exc:
            QMessageBox.warning(self, "复制失败", str(exc))

    def _on_import_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入 YAML 规范", "", "YAML 文件 (*.yaml *.yml)")
        if not path:
            return
        try:
            saved_path = self.rule_manager.import_profile(path)
            imported_id = saved_path.stem
            self.reload_list(select_profile_id=imported_id)
            self.profiles_changed.emit(imported_id)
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
            self._current_profile_id = None
            self.reload_list()
            self.profiles_changed.emit("")
        except RuleProfileError as exc:
            QMessageBox.warning(self, "无法删除", str(exc))
