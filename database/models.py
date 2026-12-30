"""SQLite 本地历史记录数据模型（SRS 第十五章）。

仅保存检查元数据、统计结果与报告保存路径，绝不默认保存用户 Word 文件副本。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class HistoryRecord:
    """单条本地检查历史记录。"""

    id: Optional[int]
    checked_at: str
    file_name: str
    file_path: str
    sha256: str
    profile_name: str
    profile_version: str
    status: str
    error_message: Optional[str] = None
    paragraph_count: int = 0
    table_count: int = 0
    cell_count: int = 0
    char_count: int = 0
    error_count: int = 0
    warning_count: int = 0
    needs_confirmation_count: int = 0
    info_count: int = 0
    passed_check_count: int = 0
    report_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "checked_at": self.checked_at,
            "file_name": self.file_name,
            "file_path": self.file_path,
            "sha256": self.sha256,
            "profile_name": self.profile_name,
            "profile_version": self.profile_version,
            "status": self.status,
            "error_message": self.error_message,
            "paragraph_count": self.paragraph_count,
            "table_count": self.table_count,
            "cell_count": self.cell_count,
            "char_count": self.char_count,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "needs_confirmation_count": self.needs_confirmation_count,
            "info_count": self.info_count,
            "passed_check_count": self.passed_check_count,
            "report_path": self.report_path,
        }
