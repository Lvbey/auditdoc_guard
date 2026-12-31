"""后台批量检查线程（SRS 4.3：进度反馈、支持取消、单文件异常不中断）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from PySide6.QtCore import QThread, Signal

from core.check_engine import CheckEngine, CheckOptions
from core.models import DocumentCheckResult
from core.page_mapper import PageMapper


class BatchCheckWorker(QThread):
    """在独立工作线程执行文档检查，避免界面卡顿。"""

    progress_changed = Signal(int, int, str, str)  # completed, total, current_file, stage_text
    file_completed = Signal(object)               # DocumentCheckResult
    all_finished = Signal(list, bool)             # list[DocumentCheckResult], was_cancelled

    def __init__(
        self,
        engine: CheckEngine,
        file_paths: Sequence[Path],
        profile_config: Dict[str, Any],
        options: CheckOptions,
        map_pages: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.file_paths = list(file_paths)
        self.profile_config = profile_config
        self.options = options
        self.map_pages = map_pages
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        results: List[DocumentCheckResult] = []
        total = len(self.file_paths)
        mapper = PageMapper() if self.map_pages else None

        for idx, path in enumerate(self.file_paths, start=1):
            if self._cancelled:
                self.all_finished.emit(results, True)
                return

            self.progress_changed.emit(idx - 1, total, path.name, "正在解析与执行规则检查")
            try:
                res = self.engine.check_file(
                    path, profile=self.profile_config, options=self.options
                )
            except Exception as exc:
                res = DocumentCheckResult(
                    file_name=path.name,
                    file_path=str(path),
                    status="error",
                    error_code="UNEXPECTED_ERROR",
                    error_message=str(exc),
                )

            # 可信页码映射：通过本地 Word/WPS/LibreOffice 渲染回填真实页码
            if mapper is not None and res.status == "ok":
                self.progress_changed.emit(idx - 1, total, path.name, "正在映射页码（调用本地渲染引擎）")
                try:
                    summary = mapper.map_document_pages(path, self.engine.parser.parse(path), res)
                    if summary.mapped_paragraphs:
                        res.parse_limitations.append(
                            f"页码映射：{summary.engine_used} 渲染 {summary.total_pages} 页，"
                            f"{summary.mapped_paragraphs}/{summary.total_paragraphs} 处定位成功。"
                        )
                    else:
                        res.parse_limitations.append(
                            f"页码映射未生效：{summary.reason}"
                        )
                except Exception as exc:
                    res.parse_limitations.append(f"页码映射失败：{exc}")

            results.append(res)
            self.file_completed.emit(res)
            self.progress_changed.emit(idx, total, path.name, "已完成")

        self.all_finished.emit(results, False)
