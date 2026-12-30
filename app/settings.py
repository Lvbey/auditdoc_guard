"""本地软件配置管理（完全离线运行，SRS 第十七章）。"""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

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
    remember_last_profile: bool = True
    db_path: str = ""
    custom_profiles_dir: str = ""
    sidebar_collapsed: bool = False
    _settings_file: Optional[str] = None  # load() 时记录来源，save() 默认写回同一路径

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
            return cls(_settings_file=str(path))
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            settings = cls(
                max_file_size_mb=int(raw.get("max_file_size_mb", 50)),
                default_profile=str(raw.get("default_profile", "audit_report_reference")),
                remember_last_profile=bool(raw.get("remember_last_profile", True)),
                db_path=str(raw.get("db_path", "")),
                custom_profiles_dir=str(raw.get("custom_profiles_dir", "")),
                sidebar_collapsed=bool(raw.get("sidebar_collapsed", False)),
                _settings_file=str(path),
            )
            settings._sanitize_persisted_paths()
            return settings
        except Exception:
            return cls(_settings_file=str(path))

    def _sanitize_persisted_paths(self) -> None:
        """从磁盘加载后，将指向系统临时目录的失效路径回退到默认目录。

        防止此前的测试/临时运行把 Temp 路径写进持久配置，导致正式运行时
        读写一个随时会被系统清理的临时目录（历史丢失、自定义规范找不到）。
        仅在 load() 时调用，不影响显式构造实例的测试场景。
        """
        base = get_app_data_dir()
        if self.is_temp_path(self.db_path):
            self.db_path = str(base / "history.db")
        if self.is_temp_path(self.custom_profiles_dir):
            self.custom_profiles_dir = str(base / "custom_profiles")

    @staticmethod
    def is_temp_path(value: str) -> bool:
        """判断路径是否位于系统临时目录下。"""
        if not value:
            return False
        try:
            resolved = Path(value).resolve()
            root = Path(tempfile.gettempdir()).resolve()
        except Exception:
            return False
        return resolved == root or root in resolved.parents

    def save(self, settings_file: Path | None = None) -> Path:
        path = settings_file or (
            Path(self._settings_file) if self._settings_file else get_app_data_dir() / "settings.json"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self)
        payload.pop("_settings_file", None)  # 内部字段不落盘
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path
