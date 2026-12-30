"""PySide6 主窗口与左侧导航栏（SRS 3.2 + 阶段五窗口图标与 PyInstaller 资源路径适配）。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.settings import APP_NAME, APP_VERSION, AppSettings, get_resource_root
from core.check_engine import CheckEngine
from core.models import DocumentCheckResult
from database.history import HistoryRepository
from rules.rule_manager import RuleManager
from ui.pages.check_page import CheckPage
from ui.pages.history_page import HistoryPage
from ui.pages.home_page import HomePage
from ui.pages.invisible_page import InvisiblePage
from ui.pages.results_page import ResultsPage
from ui.pages.rules_page import RulesPage
from ui.pages.settings_page import SettingsPage
from ui.theme import APP_STYLESHEET


class MainWindow(QMainWindow):
    """审计文档卫士主窗口。"""

    NAV_ITEMS = [
        ("home", "首页"),
        ("check", "文档检查"),
        ("results", "检查结果"),
        ("invisible", "不可见字符"),
        ("rules", "检查规范"),
        ("history", "历史记录"),
        ("settings", "软件设置"),
    ]

    def __init__(self, settings: AppSettings | None = None) -> None:
        super().__init__()
        self.settings = settings or AppSettings.load()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(1220, 780)
        self.setStyleSheet(APP_STYLESHEET)

        icon_path = get_resource_root() / "assets" / "auditdoc_guard.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        builtin_profiles = get_resource_root() / "rules" / "profiles"
        self.rule_manager = RuleManager(
            builtin_dir=builtin_profiles,
            custom_dir=Path(self.settings.custom_profiles_dir),
        )
        self.engine = CheckEngine(rule_manager=self.rule_manager)
        self.history_repo = HistoryRepository(self.settings.db_path)
        self._latest_history_ids: List[int] = []

        container = QWidget()
        self.setCentralWidget(container)
        root_layout = QHBoxLayout(container)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(210)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 20, 14, 16)
        sb_layout.setSpacing(6)

        logo_title = QLabel("审计文档卫士")
        logo_title.setObjectName("AppLogoTitle")
        logo_sub = QLabel(f"AuditDoc Guard v{APP_VERSION}")
        logo_sub.setObjectName("AppLogoSub")
        sb_layout.addWidget(logo_title)
        sb_layout.addWidget(logo_sub)
        sb_layout.addSpacing(14)

        self._nav_buttons: Dict[str, QPushButton] = {}
        for key, label in self.NAV_ITEMS:
            btn = QPushButton(label)
            btn.setProperty("nav", True)
            btn.clicked.connect(lambda _checked=False, k=key: self.switch_page(k))
            sb_layout.addWidget(btn)
            self._nav_buttons[key] = btn
        sb_layout.addStretch()

        self.stack = QStackedWidget()
        self.home_page = HomePage()
        self.check_page = CheckPage(self.engine, self.rule_manager)
        self.results_page = ResultsPage()
        self.invisible_page = InvisiblePage()
        self.rules_page = RulesPage(self.rule_manager)
        self.history_page = HistoryPage(self.history_repo)
        self.settings_page = SettingsPage(self.settings)

        self._page_map = {
            "home": self.home_page,
            "check": self.check_page,
            "results": self.results_page,
            "invisible": self.invisible_page,
            "rules": self.rules_page,
            "history": self.history_page,
            "settings": self.settings_page,
        }
        for page in self._page_map.values():
            self.stack.addWidget(page)

        self.home_page.navigate_requested.connect(self.switch_page)
        self.check_page.check_finished.connect(self._on_check_finished)
        self.results_page.report_exported.connect(self._on_report_exported)
        self.rules_page.profiles_changed.connect(self.check_page.refresh_profiles)
        self.history_page.history_changed.connect(self.home_page.update_history_count)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(self.stack, 1)

        self.home_page.update_history_count(len(self.history_repo.list_records()))
        self.switch_page("home")

    def switch_page(self, key: str) -> None:
        if key not in self._page_map:
            return
        self.stack.setCurrentWidget(self._page_map[key])
        for nav_key, btn in self._nav_buttons.items():
            btn.setProperty("active", nav_key == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _on_check_finished(self, results: List[DocumentCheckResult]) -> None:
        self._latest_history_ids = [self.history_repo.add_result(res) for res in results]
        self.results_page.set_results(results)
        self.invisible_page.set_results(results)
        self.history_page.refresh()
        self.switch_page("results")

    def _on_report_exported(self, report_path: str) -> None:
        for rec_id in self._latest_history_ids:
            self.history_repo.update_report_path(rec_id, report_path)
        self.history_page.refresh()
