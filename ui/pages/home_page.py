"""首页工作台（SRS 3.2：简洁清晰、三次点击内完成核心操作）。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class HomePage(QWidget):
    """主界面首页。"""

    navigate_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        header = QLabel("欢迎使用审计文档卫士（AuditDoc Guard）")
        header.setStyleSheet("font-size: 22px; font-weight: 700; color: #0F172A;")
        sub = QLabel(
            "纯本地确定性 Word（.docx）格式检查工具 · 无需联网 · 不调用云端 AI · 绝不修改原始文档"
        )
        sub.setStyleSheet("font-size: 13px; color: #475569;")

        layout.addWidget(header)
        layout.addWidget(sub)

        # 三张快捷入口卡片
        cards_row = QHBoxLayout()
        cards_row.setSpacing(16)
        cards_row.addWidget(
            self._build_action_card(
                "开始文档检查",
                "拖拽或批量导入 .docx 文件，一键检查字体、对齐、金额列、不可见字符与隐藏信息。",
                "进入文档检查",
                "check",
                primary=True,
            )
        )
        cards_row.addWidget(
            self._build_action_card(
                "配置检查规范",
                "通过可视化表单自定义正文/标题字体、字号、首行缩进、金额列对齐与小数位数。",
                "管理检查规范",
                "rules",
                primary=False,
            )
        )
        cards_row.addWidget(
            self._build_action_card(
                "查看历史记录",
                "追溯历次本地检查任务的文件指纹（SHA-256）、问题统计与导出报告路径。",
                "查看历史记录",
                "history",
                primary=False,
            )
        )
        layout.addLayout(cards_row)

        # 最近统计摘要卡片
        self.summary_card = QFrame()
        self.summary_card.setProperty("card", True)
        sum_layout = QVBoxLayout(self.summary_card)
        sum_layout.setContentsMargins(20, 16, 20, 16)
        sum_title = QLabel("本地运行状态")
        sum_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.summary_label = QLabel("已保存历史检查记录：0 条 · 当前处于完全离线本地模式。")
        self.summary_label.setStyleSheet("color: #475569;")
        sum_layout.addWidget(sum_title)
        sum_layout.addWidget(self.summary_label)
        layout.addWidget(self.summary_card)

        layout.addStretch()

    def update_history_count(self, count: int) -> None:
        self.summary_label.setText(
            f"已保存本地历史检查记录：{count} 条 · 当前处于完全离线只读模式。"
        )

    def _build_action_card(
        self, title: str, desc: str, btn_text: str, target_key: str, primary: bool
    ) -> QFrame:
        card = QFrame()
        card.setProperty("card", True)
        v = QVBoxLayout(card)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)

        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A;")
        lbl_d = QLabel(desc)
        lbl_d.setWordWrap(True)
        lbl_d.setStyleSheet("color: #475569; line-height: 1.4;")

        btn = QPushButton(btn_text)
        if primary:
            btn.setProperty("primary", True)
        btn.clicked.connect(lambda: self.navigate_requested.emit(target_key))

        v.addWidget(lbl_t)
        v.addWidget(lbl_d)
        v.addStretch()
        v.addWidget(btn)
        return card
