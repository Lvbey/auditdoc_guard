"""SQLite 本地历史记录仓储（SRS 第十五章）。

遵循数据安全要求（SRS 第十七章）：
- 所有历史记录仅保存在本地 SQLite 数据库。
- 不保存原始 Word 文档副本，不记录文档正文内容。
- 支持查询、按关键词搜索、更新导出报告路径及删除单条/清空历史记录。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from core.models import DocumentCheckResult
from database.models import HistoryRecord

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS check_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    checked_at TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    profile_name TEXT NOT NULL DEFAULT '',
    profile_version TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok',
    error_message TEXT,
    paragraph_count INTEGER NOT NULL DEFAULT 0,
    table_count INTEGER NOT NULL DEFAULT 0,
    cell_count INTEGER NOT NULL DEFAULT 0,
    char_count INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    warning_count INTEGER NOT NULL DEFAULT 0,
    needs_confirmation_count INTEGER NOT NULL DEFAULT 0,
    info_count INTEGER NOT NULL DEFAULT 0,
    passed_check_count INTEGER NOT NULL DEFAULT 0,
    report_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_check_history_checked_at ON check_history(checked_at DESC);
CREATE INDEX IF NOT EXISTS idx_check_history_file_name ON check_history(file_name);
"""


class HistoryRepository:
    """本地 SQLite 历史记录管理器。"""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _connection(self):
        """打开连接并在退出时提交/回滚且真正关闭。

        sqlite3.Connection 的 with 语句只负责事务提交，不会关闭连接；
        Windows 上未关闭的连接会一直占用 history.db 文件句柄。
        """
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._connection() as conn:
            conn.executescript(SCHEMA_SQL)

    def add_result(
        self,
        result: DocumentCheckResult,
        report_path: Optional[str] = None,
        checked_at: Optional[str] = None,
    ) -> int:
        ts = checked_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        st = result.statistics
        with self._connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO check_history (
                    checked_at, file_name, file_path, sha256,
                    profile_name, profile_version, status, error_message,
                    paragraph_count, table_count, cell_count, char_count,
                    error_count, warning_count, needs_confirmation_count,
                    info_count, passed_check_count, report_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    result.file_name,
                    result.file_path,
                    result.sha256,
                    result.profile_name,
                    result.profile_version,
                    result.status,
                    result.error_message,
                    st.paragraph_count,
                    st.table_count,
                    st.cell_count,
                    st.char_count,
                    st.error_count,
                    st.warning_count,
                    st.needs_confirmation_count,
                    st.info_count,
                    st.passed_check_count,
                    report_path,
                ),
            )
            return int(cur.lastrowid)

    def list_records(self, limit: int = 200, keyword: str = "") -> List[HistoryRecord]:
        kw = keyword.strip()
        with self._connection() as conn:
            if kw:
                like = f"%{kw}%"
                rows = conn.execute(
                    """
                    SELECT * FROM check_history
                    WHERE file_name LIKE ? OR profile_name LIKE ? OR sha256 LIKE ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (like, like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM check_history ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_record(self, record_id: int) -> Optional[HistoryRecord]:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM check_history WHERE id = ?", (record_id,)
            ).fetchone()
        return self._row_to_record(row) if row else None

    def update_report_path(self, record_id: int, report_path: str) -> None:
        with self._connection() as conn:
            conn.execute(
                "UPDATE check_history SET report_path = ? WHERE id = ?",
                (report_path, record_id),
            )

    def delete_record(self, record_id: int) -> bool:
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM check_history WHERE id = ?", (record_id,))
            return cur.rowcount > 0

    def clear_all(self) -> int:
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM check_history")
            return cur.rowcount

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> HistoryRecord:
        return HistoryRecord(
            id=row["id"],
            checked_at=row["checked_at"],
            file_name=row["file_name"],
            file_path=row["file_path"],
            sha256=row["sha256"],
            profile_name=row["profile_name"],
            profile_version=row["profile_version"],
            status=row["status"],
            error_message=row["error_message"],
            paragraph_count=row["paragraph_count"],
            table_count=row["table_count"],
            cell_count=row["cell_count"],
            char_count=row["char_count"],
            error_count=row["error_count"],
            warning_count=row["warning_count"],
            needs_confirmation_count=row["needs_confirmation_count"],
            info_count=row["info_count"],
            passed_check_count=row["passed_check_count"],
            report_path=row["report_path"],
        )
