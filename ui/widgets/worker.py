"""后台批量检查线程（SRS 4.3：进度反馈、支持取消、单文件异常不中断）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Sequence

from PySide6.QtCore import QThread, Signal

from core.check_engine import CheckEngine, CheckOptions
from core.models import DocumentCheckResult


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
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.file_paths = list(file_paths)
        self.profile_config = profile_config
        self.options = options
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        results: List[DocumentCheckResult] = []
        total = len(self.file_paths)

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
            results.append(res)
            self.file_completed.emit(res)
            self.progress_changed.emit(idx, total, path.name, "已完成")

        self.all_finished.emit(results, False)
