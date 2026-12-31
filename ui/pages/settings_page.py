"""软件设置与数据安全/解析限制说明页面（SRS 第三章 / 第十七章 / 第 23.12 条）。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.settings import APP_NAME, APP_VERSION, AppSettings, get_resource_root


class SettingsPage(QWidget):
    """本地软件设置与隐私安全声明页。"""

    settings_changed = Signal()  # 保存后通知检查页等刷新默认规范

    def __init__(self, settings: AppSettings, rule_manager=None, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.rule_manager = rule_manager

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel("软件设置")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(title)

        card = QFrame()
        card.setProperty("card", True)
        form = QFormLayout(card)
        form.setContentsMargins(18, 16, 18, 16)
        form.setSpacing(10)

        self.spn_max_mb = QSpinBox()
        self.spn_max_mb.setRange(5, 500)
        self.spn_max_mb.setValue(self.settings.max_file_size_mb)
        self.spn_max_mb.setSuffix(" MB")

        # 默认检查规范（从规范管理器实时取列表）
        self.cmb_default_profile = QComboBox()
        self.cmb_default_profile.setMinimumWidth(260)
        self._load_profiles()

        self.chk_remember_profile = QCheckBox("切换规范时自动更新为默认")
        self.chk_remember_profile.setToolTip(
            "勾选后，在「文档检查」页切换规范会自动写回此处；取消则只以下拉框选择为准。"
        )
        self.chk_remember_profile.setChecked(bool(self.settings.remember_last_profile))

        remember_row = QHBoxLayout()
        remember_row.setContentsMargins(0, 0, 0, 0)
        remember_row.addWidget(self.cmb_default_profile, 1)
        remember_row.addWidget(self.chk_remember_profile)

        form.addRow("软件版本：", QLabel(f"{APP_NAME} v{APP_VERSION}"))
        form.addRow("运行模式：", QLabel("完全离线本地运行（不联网、不调用云端 AI、不上传文档）"))
        form.addRow("单文件大小上限：", self.spn_max_mb)
        form.addRow("默认检查规范：", remember_row)
        form.addRow("历史数据库路径：", QLabel(self.settings.db_path))
        form.addRow("自定义规范目录：", QLabel(self.settings.custom_profiles_dir))
        from rules.plugins import get_plugins_dir

        form.addRow("检查插件目录：", QLabel(str(get_plugins_dir()) + "（放入 .py 或 .rules.yaml，重启生效）"))

        btn_save = QPushButton("保存设置")
        btn_save.setProperty("primary", True)
        btn_save.clicked.connect(self._on_save)
        form.addRow("", btn_save)
        layout.addWidget(card)

        lim_label = QLabel("OOXML 解析范围与已知限制（SRS 第 23.12 条公开说明）")
        lim_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.lim_view = QTextEdit()
        self.lim_view.setReadOnly(True)
        lim_path = get_resource_root() / "LIMITATIONS.md"
        if lim_path.exists():
            self.lim_view.setPlainText(lim_path.read_text(encoding="utf-8"))
        else:
            self.lim_view.setPlainText("请查阅安装目录下的 LIMITATIONS.md 了解当前解析范围限制。")

        layout.addWidget(lim_label)
        layout.addWidget(self.lim_view, 1)

    def _load_profiles(self) -> None:
        """用规范管理器的最新列表填充默认规范下拉框，并选中当前设置值。"""
        current = str(self.settings.default_profile or "")
        self.cmb_default_profile.blockSignals(True)
        self.cmb_default_profile.clear()
        items = []
        if self.rule_manager is not None:
            try:
                items = self.rule_manager.list_profiles()
            except Exception:
                items = []
        target_index = 0
        for idx, item in enumerate(items):
            tag = " [参考模板]" if item.get("is_reference_template") else " [自定义]"
            self.cmb_default_profile.addItem(f"{item['name']}{tag}", item["id"])
            if current and item["id"] == current:
                target_index = idx
        if self.cmb_default_profile.count() == 0:
            # 规范列表暂不可用时至少保证设置值可见、可保存
            self.cmb_default_profile.addItem(current or "audit_report_reference", current or "audit_report_reference")
        self.cmb_default_profile.setCurrentIndex(target_index)
        self.cmb_default_profile.blockSignals(False)

    def refresh_profiles(self) -> None:
        """规范列表变化（新增/删除/改名）后由主窗口调用刷新下拉框。"""
        self._load_profiles()

    def _on_save(self) -> None:
        self.settings.max_file_size_mb = self.spn_max_mb.value()
        self.settings.default_profile = str(self.cmb_default_profile.currentData() or "")
        self.settings.remember_last_profile = self.chk_remember_profile.isChecked()
        self.settings.save()
        QMessageBox.information(self, "已保存", "本地设置已保存。")
        self.settings_changed.emit()
