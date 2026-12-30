"""检查规范可视化表单管理页面（SRS 12.4：普通用户无需直接编辑 YAML）。

页面结构：左侧规范列表与操作按钮；右侧「规范名称 / 版本号」+「检查项组装区」。
检查项组装区（见 ``ui.widgets.check_assembler``）把全部内置检查能力按分组列出，
用户自由勾选本规范要检查的内容并设置每项的值；文档检查页按组只读展示组装结果。

交互优化：
1. 组装区内所有下拉框与数字输入框禁用鼠标滚轮误触改值（滚轮事件透传给外层滚动区域）。
2. 字体类检查项为可编辑下拉框（预置常见中英文字体，亦支持手动输入）；
   关键词类检查项为纯文本输入框（中英文逗号分隔）。
3. 对齐方式、页面方向、纸张规格、疑似金额列策略全部以中文展示。
4. 内置只读模板锁定表单控件，防止误以为已修改；保存/复制后自动保持选中并通知文档检查页同步选中。
5. 新建（复制）/ 导入的规范默认不勾选任何检查项，由用户自行组装。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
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
    QVBoxLayout,
    QWidget,
)

from rules.check_catalog import CATALOG, merge_checks_with_config, validate_checks, write_checks
from rules.rule_manager import RuleManager, RuleProfileError
from ui.widgets.check_assembler import CheckAssembler


def _section_header(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        "font-size: 13px; font-weight: 700; color: #0F172A; "
        "padding-top: 8px; padding-bottom: 2px;"
    )
    return lbl


class RulesPage(QWidget):
    """检查规范列表与组装配置页。"""

    profiles_changed = Signal(str)  # 传出刚保存或复制的规范 ID，供文档检查页自动同步选中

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

        # 右侧组装编辑器
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_card = QFrame()
        form_card.setProperty("card", True)
        form_v = QVBoxLayout(form_card)
        form_v.setContentsMargins(20, 16, 20, 16)

        self.readonly_banner = QLabel(
            "当前为内置参考模板（只读）。请先点击左侧「复制为自定义规范」，再勾选检查项并保存，保存后文档检查页将自动切换至该自定义规范。"
        )
        self.readonly_banner.setWordWrap(True)
        self.readonly_banner.setStyleSheet(
            "color: #1D4ED8; background-color: #EFF6FF; padding: 8px 10px; border-radius: 6px;"
        )
        form_v.addWidget(self.readonly_banner)

        form = QFormLayout()
        form.setSpacing(10)
        form.addRow(_section_header("检查项组装（自由勾选本规范要检查的内容）"))
        items_hint = QLabel(
            "下方列出全部内置检查能力，勾选即加入本规范，取消即移除，右侧可直接修改该项的值。"
            "文档检查页将按组只读展示这里组装的结果。"
        )
        items_hint.setWordWrap(True)
        items_hint.setStyleSheet("color: #64748B; font-size: 12px;")
        form.addRow(items_hint)

        self.edt_name = QLineEdit()
        self.edt_name.setPlaceholderText("如：本单位审计规范")
        self.edt_version = QLineEdit()
        self.edt_version.setPlaceholderText("如：1.0")
        self.edt_version.setFixedWidth(120)
        form.addRow("规范名称：", self.edt_name)
        form.addRow("版本号：", self.edt_version)

        self.assembler = CheckAssembler()
        self.assembler.changed.connect(self._on_assembler_changed)
        form.addRow(self.assembler)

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

    # ── 事件 ──

    def _on_assembler_changed(self) -> None:
        """组装区变化：仅刷新保存按钮状态（值在保存时统一写回规范）。"""
        self.btn_save.setEnabled(not self._current_is_builtin)

    def _on_select_profile(self, row: int) -> None:
        if row < 0 or row >= len(self._profiles_meta):
            return
        meta = self._profiles_meta[row]
        self._current_profile_id = meta["id"]
        self._current_is_builtin = bool(meta["is_builtin"])
        self._current_config = self.rule_manager.load_profile(meta["id"])

        self.edt_name.setText(str(self._current_config.get("profile", {}).get("name", "")))
        self.edt_version.setText(str(self._current_config.get("profile", {}).get("version", "")))

        # 组装区按规范 checks 节（无则按角色配置迁移）回显
        self.assembler.set_checks(merge_checks_with_config(self._current_config))

        is_editable = not self._current_is_builtin
        self.readonly_banner.setVisible(self._current_is_builtin)
        self.btn_save.setEnabled(is_editable)
        self.edt_name.setEnabled(is_editable)
        self.edt_version.setEnabled(is_editable)
        self.assembler.setEnabled(is_editable)

    # ── 保存 / 复制 / 导入 / 导出 / 删除 ──

    def _on_save_profile(self) -> None:
        if not self._current_profile_id or self._current_is_builtin:
            return
        saved_id = self._current_profile_id
        try:
            name = self.edt_name.text().strip()
            if not name:
                QMessageBox.warning(self, "保存失败", "规范名称不能为空。")
                return
            version = self.edt_version.text().strip() or "1.0"

            # 以组装区结果为准：勾选 + 值同步到底层角色配置节与 checks 节
            updated = dict(self._current_config)
            updated["profile"] = dict(updated.get("profile") or {})
            updated["profile"]["name"] = name
            updated["profile"]["version"] = version
            checks = self.assembler.collect()
            errors = validate_checks(checks)
            if errors:
                QMessageBox.warning(self, "保存失败", "检查项取值有误：\n" + "\n".join(errors[:8]))
                return
            write_checks(updated, checks)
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
            # 新建规范默认不勾选任何检查项，但保留源规范各项的参考值：
            # 用户勾选某项时控件立即显示模板值，可直接采用或修改。
            new_cfg = self.rule_manager.load_profile(new_id)
            src_checks = merge_checks_with_config(new_cfg)
            write_checks(
                new_cfg,
                {it.item_id: {"enabled": False, "value": src_checks.get(it.item_id, {}).get("value")} for it in CATALOG},
            )
            self.rule_manager.save_custom_profile(new_id, new_cfg)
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
