"""检查项组装器（规范管理页用）。

把 ``check_catalog`` 中的全部可组装项按分组渲染：每行 = 复选框（启用）+ 中文名 + 值控件。
用户勾选即把该项加入规范，取消勾选即移除；值控件随项类型（文本 / 数值 / 单选 / 布尔 /
开关）自动生成。组装结果通过 :meth:`CheckAssembler.collect` 导出为
``{item_id: {"enabled": bool, "value": Any}}``，写入规范 YAML 的 ``checks`` 节。

设计要点：
- 两百余个目录项一次性全部建控件会卡顿且难以浏览，因此采用「分组折叠 + 可搜索」：
  每个分组一个可折叠区块，顶部搜索框按中文标签 / ID 过滤。
- 值控件按项类型生成：字体为可编辑下拉（预置常用中英文字体）；关键词为纯文本框
  （中英文逗号分隔）；对齐 / 方向 / 纸张 / 策略为中文单选；数值项带单位后缀。
- 值控件占满标签列右侧的全部宽度，便于查看和编辑较长内容。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from rules.check_catalog import (
    CATALOG_BY_GROUP,
    CHECK_GROUPS,
    VK_BOOL,
    VK_CHOICE,
    VK_INT,
    VK_NUMBER,
    VK_TEXT,
    CatalogItem,
    path_is_keywords,
)
from ui.state import COMMON_CN_FONTS, COMMON_LATIN_FONTS


class _NoWheelMixin:
    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


class _NoWheelCombo(_NoWheelMixin, QComboBox):
    pass


class _NoWheelDouble(_NoWheelMixin, QDoubleSpinBox):
    pass


class _NoWheelInt(_NoWheelMixin, QSpinBox):
    pass


def _font_hints(item: CatalogItem) -> List[str]:
    if "latin" in item.path or "digit_font" in item.path:
        return list(COMMON_LATIN_FONTS)
    return list(COMMON_CN_FONTS)


class _ItemEditor(QWidget):
    """单个目录项的值控件（按 value_kind 生成）；对外提供 value()/set_value()。"""

    def __init__(self, item: CatalogItem, parent=None) -> None:
        super().__init__(parent)
        self._item = item
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self._combo: Optional[QComboBox] = None
        self._num: Optional[QDoubleSpinBox] = None
        self._int: Optional[QSpinBox] = None
        self._text: Optional[QLineEdit] = None
        self._font: Optional[QComboBox] = None
        self._bool: Optional[QCheckBox] = None
        self._label: Optional[QLabel] = None

        kind = item.value_kind
        if kind == VK_CHOICE:
            self._combo = _NoWheelCombo()
            for code, label in item.choices:
                self._combo.addItem(label, code)
            lay.addWidget(self._combo, 1)
        elif kind == VK_NUMBER:
            self._num = _NoWheelDouble()
            self._num.setDecimals(2)
            self._num.setRange(0.0, 100000.0)
            self._num.setSingleStep(0.5)
            lay.addWidget(self._num, 1)
            if item.unit:
                lay.addWidget(QLabel(item.unit))
        elif kind == VK_INT:
            self._int = _NoWheelInt()
            self._int.setRange(0, 6)
            lay.addWidget(self._int, 1)
            if item.unit:
                lay.addWidget(QLabel(item.unit))
        elif kind == VK_BOOL:
            # 布尔值用复选框表示「是/否」，与行首的启用复选框通过列位置区分
            self._bool = QCheckBox("是")
            lay.addWidget(self._bool, 1)
        elif kind == VK_TEXT and path_is_keywords(item.path):
            # 关键词类：纯文本输入框（中英文逗号分隔），不是下拉
            self._text = QLineEdit()
            self._text.setPlaceholderText("多个关键词用中文或英文逗号分隔，如：金额，合计，余额")
            self._text.setMinimumWidth(320)
            lay.addWidget(self._text, 1)
        elif kind == VK_TEXT:
            # 字体类：可编辑下拉框（预置常用字体，亦可手动输入）
            self._font = _NoWheelCombo()
            self._font.setEditable(True)
            self._font.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            self._font.addItems(_font_hints(item))
            self._font.lineEdit().setPlaceholderText("可输入任意字体名")
            self._font.setMinimumWidth(320)
            lay.addWidget(self._font, 1)
        else:  # VK_FLAG
            self._label = QLabel("开关项")
            self._label.setStyleSheet("color: #94A3B8; font-size: 12px;")
            lay.addWidget(self._label, 1)

    def value(self) -> Any:
        if self._combo is not None:
            return self._combo.currentData()
        if self._num is not None:
            return float(self._num.value())
        if self._int is not None:
            return int(self._int.value())
        if self._bool is not None:
            return self._bool.isChecked()
        if self._font is not None:
            return self._font.currentText().strip()
        if self._text is not None:
            return self._text.text().strip()
        return None

    def set_value(self, value: Any) -> None:
        if self._combo is not None:
            idx = self._combo.findData(value)
            if idx >= 0:
                self._combo.setCurrentIndex(idx)
            elif self._combo.count():
                self._combo.setCurrentIndex(0)
        elif self._num is not None:
            try:
                self._num.setValue(float(value))
            except (TypeError, ValueError):
                self._num.setValue(float(self._item.default_value or 0))
        elif self._int is not None:
            try:
                self._int.setValue(int(value))
            except (TypeError, ValueError):
                self._int.setValue(int(self._item.default_value or 0))
        elif self._bool is not None:
            self._bool.setChecked(bool(value))
        elif self._font is not None:
            txt = (value if isinstance(value, str) else "，".join(str(v) for v in (value or []))).strip()
            idx = self._font.findText(txt)
            if idx >= 0:
                self._font.setCurrentIndex(idx)
            else:
                self._font.setEditText(txt)
        elif self._text is not None:
            txt = value if isinstance(value, str) else "，".join(str(v) for v in (value or []))
            self._text.setText(txt.strip())

    def set_enabled(self, on: bool) -> None:
        for w in (self._combo, self._num, self._int, self._bool, self._text, self._font, self._label):
            if w is not None:
                w.setEnabled(on)


class _FoldArrow(QAbstractButton):
    """分组折叠箭头按钮：用 QPainter 自绘三角形，不依赖字体字形（避免 ▾/▸ 显示为方块或空白）。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(True)
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("折叠 / 展开本组")
        self.toggled.connect(self.update)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 悬停时画一个淡色圆底，提示可点击
        if self.underMouse() or self.isChecked():
            bg = QColor(15, 23, 42, 18 if self.underMouse() else 8)
            p.setBrush(bg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        color = self.palette().color(QPalette.ColorRole.WindowText)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.save()
        p.translate(self.rect().center())
        # 展开（checked）朝下；折叠（unchecked）朝右
        p.rotate(0 if self.isChecked() else -90)
        tri = QPolygonF([QPointF(-5, -2.5), QPointF(5, -2.5), QPointF(0, 3.5)])
        p.drawPolygon(tri)
        p.restore()
        p.end()


class _GroupBlock(QWidget):
    """一个分组的折叠区块：标题行（分组名 + 全选/全不选 + 已选计数）+ 若干项行。"""

    toggle_all = Signal(str, bool)  # group_id, checked

    def __init__(self, group_id: str, group_label: str, items: List[CatalogItem], parent=None) -> None:
        super().__init__(parent)
        self.group_id = group_id
        self._items = items
        self._rows: Dict[str, QWidget] = {}
        self._checks: Dict[str, QCheckBox] = {}
        self._editors: Dict[str, _ItemEditor] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        head = QHBoxLayout()
        self.btn_fold = _FoldArrow()
        self.btn_fold.toggled.connect(self._on_fold)
        head.addWidget(self.btn_fold)
        name = QLabel(group_label)
        name.setStyleSheet("font-weight: 700; color: #0F172A;")
        head.addWidget(name)
        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet("color: #64748B; font-size: 12px;")
        head.addWidget(self.lbl_count)
        head.addStretch()
        self.chk_all = QCheckBox("本组全选")
        self.chk_all.toggled.connect(self._on_toggle_all)
        head.addWidget(self.chk_all)
        lay.addLayout(head)

        self._body = QWidget()
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(22, 0, 0, 0)
        self._body_lay.setSpacing(4)
        for item in items:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(10)
            cb = QCheckBox(item.label)
            cb.setMinimumWidth(260)
            cb.setToolTip(f"ID：{item.item_id}" + (f"\n{item.description}" if item.description else ""))
            editor = _ItemEditor(item)
            editor.set_enabled(False)
            cb.toggled.connect(editor.set_enabled)
            cb.toggled.connect(self._refresh_count)
            rl.addWidget(cb)
            rl.addWidget(editor, 1)
            self._body_lay.addWidget(row)
            self._rows[item.item_id] = row
            self._checks[item.item_id] = cb
            self._editors[item.item_id] = editor
        lay.addWidget(self._body)
        self._refresh_count()

    def _on_fold(self, checked: bool) -> None:
        self._body.setVisible(checked)

    def _on_toggle_all(self, checked: bool) -> None:
        self.toggle_all.emit(self.group_id, checked)

    def set_all(self, checked: bool) -> None:
        for iid, cb in self._checks.items():
            cb.blockSignals(True)
            cb.setChecked(checked)
            self._editors[iid].set_enabled(checked)
            cb.blockSignals(False)
        self._refresh_count()

    def set_state(self, item_id: str, enabled: bool, value: Any) -> None:
        cb = self._checks.get(item_id)
        ed = self._editors.get(item_id)
        if cb is None or ed is None:
            return
        cb.blockSignals(True)
        cb.setChecked(enabled)
        cb.blockSignals(False)
        ed.set_value(value)
        ed.set_enabled(enabled)
        self._refresh_count()

    def collect(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for item in self._items:
            cb = self._checks[item.item_id]
            out[item.item_id] = {
                "enabled": cb.isChecked(),
                "value": self._editors[item.item_id].value() if cb.isChecked() else None,
            }
        return out

    def _refresh_count(self) -> None:
        on = sum(1 for cb in self._checks.values() if cb.isChecked())
        total = len(self._checks)
        self.lbl_count.setText(f"已选 {on}/{total}")
        self.chk_all.blockSignals(True)
        self.chk_all.setChecked(on == total and total > 0)
        self.chk_all.blockSignals(False)

    def filter(self, keyword: str) -> int:
        """按关键字过滤行；返回匹配行数（0 时整块隐藏）。"""
        kw = keyword.strip().lower()
        matched = 0
        for item in self._items:
            row = self._rows[item.item_id]
            hit = (not kw) or kw in item.label.lower() or kw in item.item_id.lower()
            row.setVisible(hit)
            matched += 1 if hit else 0
        self.setVisible(matched > 0)
        if kw and matched:
            self._body.setVisible(True)
            self.btn_fold.setChecked(True)
        return matched


class CheckAssembler(QWidget):
    """规范管理页「检查项组装」区：按分组勾选并编辑检查项的值。"""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        head = QHBoxLayout()
        self.edt_search = QLineEdit()
        self.edt_search.setPlaceholderText("搜索检查项（如：正文字体、金额列、表头）")
        self.edt_search.setClearButtonEnabled(True)
        self.edt_search.textChanged.connect(self._on_search)
        head.addWidget(self.edt_search, 1)
        self.btn_enable_all = QPushButton("全部启用")
        self.btn_disable_all = QPushButton("全部停用")
        self.btn_enable_all.clicked.connect(lambda: self.set_all(True))
        self.btn_disable_all.clicked.connect(lambda: self.set_all(False))
        head.addWidget(self.btn_enable_all)
        head.addWidget(self.btn_disable_all)
        lay.addLayout(head)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setStyleSheet("color: #64748B; font-size: 12px;")
        lay.addWidget(self.lbl_summary)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setMinimumHeight(320)
        self._body = QWidget()
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(10)
        self._blocks: Dict[str, _GroupBlock] = {}
        for gid, glabel in CHECK_GROUPS:
            blk = _GroupBlock(gid, glabel, CATALOG_BY_GROUP.get(gid, []))
            blk.toggle_all.connect(self._on_group_toggle)
            for cb in blk._checks.values():
                cb.toggled.connect(lambda _=False: self._on_any_toggle())
            self._body_lay.addWidget(blk)
            self._blocks[gid] = blk
        self._body_lay.addStretch()
        self._scroll.setWidget(self._body)
        lay.addWidget(self._scroll, 1)
        self._refresh_summary()

    # ── 事件 ──

    def _on_search(self, text: str) -> None:
        for blk in self._blocks.values():
            blk.filter(text)

    def _on_group_toggle(self, group_id: str, checked: bool) -> None:
        self._blocks[group_id].set_all(checked)
        self._refresh_summary()
        self.changed.emit()

    def _on_any_toggle(self) -> None:
        for blk in self._blocks.values():
            blk._refresh_count()
        self._refresh_summary()
        self.changed.emit()

    # ── 对外接口 ──

    def set_all(self, checked: bool) -> None:
        for blk in self._blocks.values():
            blk.set_all(checked)
        self._refresh_summary()
        self.changed.emit()

    def set_checks(self, checks: Dict[str, Dict[str, Any]]) -> None:
        for iid, st in checks.items():
            for blk in self._blocks.values():
                if iid in blk._checks:
                    blk.set_state(iid, bool(st.get("enabled")), st.get("value"))
                    break
        self._refresh_summary()

    def update_value(self, item_id: str, value: Any) -> None:
        """仅更新某项的值控件（不改变勾选状态），用于与快捷表单实时同步。"""
        for blk in self._blocks.values():
            if item_id in blk._editors:
                blk._editors[item_id].set_value(value)
                return

    def collect(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for blk in self._blocks.values():
            out.update(blk.collect())
        return out

    def enabled_count(self) -> int:
        return sum(1 for st in self.collect().values() if st["enabled"])

    def _refresh_summary(self) -> None:
        total = sum(len(b._checks) for b in self._blocks.values())
        on = sum(1 for blk in self._blocks.values() for cb in blk._checks.values() if cb.isChecked())
        self.lbl_summary.setText(f"已组装 {on} 项 / 共 {total} 项可选。勾选即加入规范，取消即移除；值随项自动保存。")
