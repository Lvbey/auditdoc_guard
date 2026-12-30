"""本地软件配置管理（完全离线运行，SRS 第十七章）。"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from app.version import APP_DISPLAY_NAME, APP_VERSION

APP_NAME = APP_DISPLAY_NAME
OFFLINE_ONLY = True


def get_resource_root() -> Path:
    """兼容源码运行与 PyInstaller 打包运行（sys._MEIPASS）的资源根目录定位。"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[1]


def get_app_data_dir() -> Path:
    data_dir = Path.home() / ".auditdoc_guard"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


@dataclass
class AppSettings:
    """本地持久化配置项。"""

    max_file_size_mb: int = 50
    default_profile: str = "audit_report_reference"
    db_path: str = ""
    custom_profiles_dir: str = ""

    def __post_init__(self) -> None:
        base = get_app_data_dir()
        if not self.db_path:
            self.db_path = str(base / "history.db")
        if not self.custom_profiles_dir:
            self.custom_profiles_dir = str(base / "custom_profiles")

    @classmethod
    def load(cls, settings_file: Path | None = None) -> "AppSettings":
        path = settings_file or (get_app_data_dir() / "settings.json")
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                max_file_size_mb=int(raw.get("max_file_size_mb", 50)),
                default_profile=str(raw.get("default_profile", "audit_report_reference")),
                db_path=str(raw.get("db_path", "")),
                custom_profiles_dir=str(raw.get("custom_profiles_dir", "")),
            )
        except Exception:
            return cls()

    def save(self, settings_file: Path | None = None) -> Path:
        path = settings_file or (get_app_data_dir() / "settings.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path
