"""检查项只读分组展示组件（文档检查页用）。

按分组（字体与字号 / 段落对齐 / …）以标签流的形式展示当前规范**已组装启用**
的检查项及其值，例如「正文中文字体：宋体」「金额列对齐方式：右对齐」。
不提供勾选框——规范检查什么由「检查规范」页统一组装，检查页只负责按组展示。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPolygonF
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from rules.check_catalog import CHECK_GROUPS, checks_summary, merge_checks_with_config


class _ArrowLinkLabel(QLabel):
    """带自绘右箭头的文字链接：文字后画一个「›」形小箭头，不依赖字体字形。

    鼠标悬停时文字加下划线、箭头加深，提示可点击。
    """

    clicked = Signal()
    _ARROW_W = 12

    def __init__(self, text: str, parent=None) -> None:
        super().__init__(text, parent)
        self._hover = False
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._apply_style()

    def _apply_style(self) -> None:
        deco = "underline" if self._hover else "none"
        self.setStyleSheet(f"color: #2563EB; font-size: 12px; text-decoration: {deco};")

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self._apply_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self._apply_style()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def sizeHint(self):  # noqa: N802
        s = super().sizeHint()
        s.setWidth(s.width() + self._ARROW_W + 4)
        return s

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        # 悬停时箭头加深；与文字同色系
        p.setBrush(QColor("#1D4ED8" if self._hover else "#2563EB"))
        cx = self.width() - self._ARROW_W
        cy = self.height() // 2
        # 「›」形实心尖角，宽 5 高 9
        poly = QPolygonF(
            [
                QPointF(cx, cy - 4.5),
                QPointF(cx + 1.2, cy - 4.5),
                QPointF(cx + 5.2, cy),
                QPointF(cx + 1.2, cy + 4.5),
                QPointF(cx, cy + 4.5),
                QPointF(cx + 4.0, cy),
            ]
        )
        p.drawPolygon(poly)
        p.end()


class _Pill(QLabel):
    """单个检查项标签：名称 + 值。"""

    def __init__(self, label: str, value: str, parent=None) -> None:
        text = f"{label}：{value}" if value and value != "—" else label
        super().__init__(text)
        self.setToolTip(text)
        self.setStyleSheet(
            "QLabel { background: #F1F5F9; color: #334155; border-radius: 10px; "
            "padding: 3px 10px; font-size: 12px; }"
        )


class _GroupRow(QWidget):
    """一个分组行：左侧分组名，右侧换行排列的检查项标签。"""

    WRAP_LIMIT = 5  # 每行最多放几个标签，超出自动换行

    def __init__(self, group_label: str, entries: List[Tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(12)

        name = QLabel(group_label)
        name.setFixedWidth(150)
        name.setStyleSheet("font-weight: 600; color: #0F172A;")
        name.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(name, 0)

        # 标签按近似宽度换行，避免窄窗口下溢出
        vbox = QVBoxLayout()
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(6)
        row: Optional[QHBoxLayout] = None
        used = 0
        budget = 620  # 右侧可用宽度（px，按常见 1220 窗口估算）
        for label, value in entries:
            pill = _Pill(label, value)
            approx = 14 * len(pill.text()) + 24
            if row is None or used + approx > budget:
                if row is not None:
                    row.addStretch()
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)
                vbox.addLayout(row)
                used = 0
            row.addWidget(pill)
            used += approx + 6
        if row is not None:
            row.addStretch()
        layout.addLayout(vbox, 1)


class CheckGroupView(QWidget):
    """按组只读展示当前规范启用的检查项。"""

    link_to_rules = Signal()  # 用户点击「去组装」时发出

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        head = QHBoxLayout()
        self.lbl_summary = QLabel("尚未选择检查规范。")
        self.lbl_summary.setStyleSheet("color: #475569; font-size: 12px;")
        head.addWidget(self.lbl_summary, 1)
        # 「去组装」链接：文字 + 自绘小箭头（不依赖字体里的 › 字形）
        self.btn_go_rules = _ArrowLinkLabel("在「检查规范」页组装检查项")
        self.btn_go_rules.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_go_rules.setStyleSheet("color: #2563EB; font-size: 12px;")
        self.btn_go_rules.clicked.connect(self.link_to_rules.emit)
        head.addWidget(self.btn_go_rules)
        outer.addLayout(head)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setMinimumHeight(160)
        self._scroll.setMaximumHeight(260)
        self._body = QWidget()
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._body_layout.setSpacing(2)
        self._body_layout.addStretch()
        self._scroll.setWidget(self._body)
        outer.addWidget(self._scroll, 1)

    def set_config(self, config: Optional[Dict[str, Any]]) -> None:
        """按规范刷新展示（仅显示已启用的检查项）。"""
        checks = merge_checks_with_config(config or {})
        summary = checks_summary(checks)
        enabled_count = sum(1 for st in checks.values() if st.get("enabled"))
        total = len(checks)

        # 清空旧内容（保留末尾 stretch）
        while self._body_layout.count() > 1:
            item = self._body_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for group_id, group_label in CHECK_GROUPS:
            entries = summary.get(group_id, [])
            if not entries:
                continue
            self._body_layout.insertWidget(self._body_layout.count() - 1, _GroupRow(group_label, entries))

        if enabled_count == 0:
            self.lbl_summary.setText("当前规范未启用任何检查项，请先在「检查规范」页组装。")
        else:
            self.lbl_summary.setText(f"当前规范已组装 {enabled_count} 项检查（共 {total} 项可选），按组展示如下：")
