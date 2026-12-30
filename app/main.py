"""审计文档卫士（AuditDoc Guard）Windows 桌面程序启动入口（SRS 阶段三）。

启动方式：
    python app/main.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def launch() -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        print(
            "未检测到 PySide6，请先执行：pip install PySide6\n"
            f"原始错误：{exc}",
            file=sys.stderr,
        )
        return 1

    from app.window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("AuditDoc Guard")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(launch())
