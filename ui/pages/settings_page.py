"""软件设置与数据安全/解析限制说明页面（SRS 第三章 / 第十七章 / 第 23.12 条）。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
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

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings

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

        form.addRow("软件版本：", QLabel(f"{APP_NAME} v{APP_VERSION}"))
        form.addRow("运行模式：", QLabel("完全离线本地运行（不联网、不调用云端 AI、不上传文档）"))
        form.addRow("单文件大小上限：", self.spn_max_mb)
        form.addRow("历史数据库路径：", QLabel(self.settings.db_path))
        form.addRow("自定义规范目录：", QLabel(self.settings.custom_profiles_dir))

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

    def _on_save(self) -> None:
        self.settings.max_file_size_mb = self.spn_max_mb.value()
        self.settings.save()
        QMessageBox.information(self, "已保存", "本地设置已保存。")
