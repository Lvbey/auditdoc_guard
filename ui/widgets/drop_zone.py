"""支持拖拽文件与文件夹的导入区域组件（SRS 4.1）。"""

from __future__ import annotations

from pathlib import Path
from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout


class FileDropZone(QFrame):
    """支持拖入单个或多个 DOCX 文件及文件夹的拖放区。"""

    files_dropped = Signal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setObjectName("FileDropZone")
        self.setMinimumHeight(110)
        self.setStyleSheet(
            """
            #FileDropZone {
                background-color: #F8FAFC;
                border: 2px dashed #94A3B8;
                border-radius: 10px;
            }
            #FileDropZone:hover {
                border-color: #2563EB;
                background-color: #EFF6FF;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("将 Word 文档（.docx）或文件夹拖拽到此处")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 15px; font-weight: 600; color: #1E293B; border: none;")

        sub = QLabel("支持单文件及批量检查 · 只读解析绝不修改原文档 · 暂不支持 .doc / .docm / .pdf")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet("font-size: 12px; color: #64748B; border: none;")

        layout.addWidget(title)
        layout.addWidget(sub)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        collected: List[Path] = []
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                collected.extend(sorted(p.rglob("*.docx")))
            elif p.is_file():
                collected.append(p)
        if collected:
            self.files_dropped.emit(collected)
        event.acceptProposedAction()
