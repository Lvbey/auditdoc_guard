"""阶段三单元测试：SQLite 本地历史记录、配置持久化、UI 筛选与表单映射、全量 GUI 源码编译校验。"""

import py_compile
import tempfile
import unittest
from pathlib import Path

from app.settings import AppSettings
from core.check_engine import CheckEngine
from core.models import IssueCategory, Severity
from database.history import HistoryRepository
from rules.rule_manager import RuleManager
from rules.rule_validator import RuleValidator
from tests.generate_samples import SAMPLES_DIR, generate_all_samples
from ui.state import (
    aggregate_statistics,
    apply_form_dict_to_rule_config,
    collect_all_issues,
    filter_issues,
    rule_config_to_form_dict,
)


class TestStage3HistoryAndUIState(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()
        cls.engine = CheckEngine()

    def test_sqlite_history_crud_and_search(self):
        res1 = self.engine.check_file(SAMPLES_DIR / "sample_audit_full.docx")
        res2 = self.engine.check_file(SAMPLES_DIR / "sample_tables.docx")

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "history.db"
            repo = HistoryRepository(db_path)

            id1 = repo.add_result(res1)
            id2 = repo.add_result(res2, report_path="C:/reports/tables_report.xlsx")
            self.assertGreater(id2, id1)

            records = repo.list_records()
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0].file_name, "sample_tables.docx")
            self.assertEqual(records[0].report_path, "C:/reports/tables_report.xlsx")

            # 更新报告保存路径
            repo.update_report_path(id1, "C:/reports/audit_full.html")
            rec1 = repo.get_record(id1)
            self.assertIsNotNone(rec1)
            self.assertEqual(rec1.report_path, "C:/reports/audit_full.html")
            self.assertEqual(rec1.sha256, res1.sha256)

            # 关键词搜索（按文件名与 SHA-256 前缀）
            by_name = repo.list_records(keyword="audit_full")
            self.assertEqual(len(by_name), 1)
            by_sha = repo.list_records(keyword=res2.sha256[:12])
            self.assertEqual(len(by_sha), 1)

            # 删除单条与清空
            self.assertTrue(repo.delete_record(id1))
            self.assertEqual(len(repo.list_records()), 1)
            cleared = repo.clear_all()
            self.assertEqual(cleared, 1)
            self.assertEqual(len(repo.list_records()), 0)

    def test_ui_state_aggregation_and_filtering(self):
        results = self.engine.check_batch(
            [SAMPLES_DIR / "sample_audit_full.docx", SAMPLES_DIR / "sample_invisible_chars.docx"]
        )
        stats = aggregate_statistics(results)
        self.assertEqual(stats.file_count, 2)
        self.assertGreater(stats.error_count, 0)

        all_issues = collect_all_issues(results)
        only_amt = filter_issues(all_issues, category=IssueCategory.AMOUNT.value)
        self.assertGreater(len(only_amt), 0)
        self.assertTrue(all(i.category == IssueCategory.AMOUNT for i in only_amt))

        only_confirm = filter_issues(all_issues, severity=Severity.NEEDS_CONFIRMATION.value)
        self.assertGreater(len(only_confirm), 0)
        self.assertTrue(all(i.severity == Severity.NEEDS_CONFIRMATION for i in only_confirm))

        by_kw = filter_issues(all_issues, file_name="sample_audit_full.docx", keyword="AMT-DECIMAL")
        self.assertEqual(len(by_kw), 1)

    def test_rule_form_roundtrip_passes_validator(self):
        rm = RuleManager()
        base_cfg = rm.load_profile("audit_report_reference")
        form = rule_config_to_form_dict(base_cfg)
        form["profile_name"] = "单位自定义测试规范"
        form["body_ea_font"] = "仿宋"
        form["body_size_pt"] = 14.0
        form["table_amount_alignment"] = "CENTER"
        form["table_amount_decimals"] = 2

        updated = apply_form_dict_to_rule_config(base_cfg, form)
        vres = RuleValidator().validate(updated)
        self.assertTrue(vres.valid, f"表单回写规范校验失败：{vres.errors}")
        self.assertEqual(updated["body"]["font"]["east_asia"], "仿宋")
        self.assertEqual(updated["table"]["amount"]["alignment"], "CENTER")

    def test_app_settings_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            sf = Path(td) / "settings.json"
            s = AppSettings(max_file_size_mb=80, default_profile="general_word_reference")
            s.save(sf)
            loaded = AppSettings.load(sf)
            self.assertEqual(loaded.max_file_size_mb, 80)
            self.assertEqual(loaded.default_profile, "general_word_reference")
            self.assertTrue(loaded.remember_last_profile)

    def test_settings_load_rejects_temp_paths(self):
        """load() 时指向系统临时目录的失效路径必须回退到默认数据目录。

        回归背景：此前 offscreen 冒烟脚本把 Temp 路径写进了用户真实
        settings.json，导致正式运行时历史库和自定义规范指向随时会被
        系统清理的临时目录。
        """
        import json
        import tempfile as _tf
        base = AppSettings().db_path  # 触发 __post_init__ 得到默认目录
        default_db = Path(base)
        default_profiles = Path(AppSettings().custom_profiles_dir)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            sf = td / "settings.json"
            poisoned = {
                "max_file_size_mb": 50,
                "default_profile": "general_word_reference",
                "remember_last_profile": True,
                "db_path": str(Path(_tf.gettempdir()) / "tmpeka04mwx" / "h.db"),
                "custom_profiles_dir": str(Path(_tf.gettempdir()) / "tmpeka04mwx" / "custom"),
                "sidebar_collapsed": True,
            }
            sf.write_text(json.dumps(poisoned), encoding="utf-8")

            loaded = AppSettings.load(sf)
            self.assertFalse(AppSettings.is_temp_path(loaded.db_path))
            self.assertFalse(AppSettings.is_temp_path(loaded.custom_profiles_dir))
            self.assertEqual(Path(loaded.db_path), default_db)
            self.assertEqual(Path(loaded.custom_profiles_dir), default_profiles)
            # 用户偏好字段不受路径回退影响
            self.assertEqual(loaded.default_profile, "general_word_reference")
            self.assertTrue(loaded.sidebar_collapsed)
            # 显式构造实例不走回退，保证测试/临时运行可继续使用独立目录
            explicit = AppSettings(db_path=str(td / "h.db"))
            self.assertEqual(Path(explicit.db_path), Path(td / "h.db"))

    def test_settings_page_and_check_page_share_default_profile(self):
        """设置页的默认规范应带到检查页；检查页切换规范（记住开启）应写回设置。"""
        import json
        import ui.pages.settings_page as sp
        from PySide6.QtWidgets import QApplication
        from rules.rule_manager import RuleManager
        from core.check_engine import CheckEngine
        from ui.pages.check_page import CheckPage
        sp.QMessageBox.information = staticmethod(lambda *a, **k: None)
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            sf = td / "settings.json"
            s = AppSettings(
                default_profile="general_word_reference",
                remember_last_profile=True,
                db_path=str(td / "h.db"),
                custom_profiles_dir=str(td / "custom"),
                _settings_file=str(sf),
            )
            s.save()
            rm = RuleManager(custom_dir=td / "custom")

            settings_page = sp.SettingsPage(s, rule_manager=rm)
            self.assertEqual(settings_page.cmb_default_profile.currentData(), "general_word_reference")

            check_page = CheckPage(CheckEngine(rm), rm, settings=s)
            self.assertEqual(check_page.profile_combo.currentData(), "general_word_reference")

            # 检查页切换规范 -> 写回设置（记住开启）
            target = check_page.profile_combo.findData("audit_report_reference")
            check_page.profile_combo.setCurrentIndex(target)
            self.assertEqual(json.loads(sf.read_text(encoding="utf-8"))["default_profile"], "audit_report_reference")

            # 设置页改默认 -> 检查页同步
            settings_page.cmb_default_profile.setCurrentIndex(settings_page.cmb_default_profile.findData("general_word_reference"))
            settings_page._on_save()
            check_page.refresh_profiles()
            self.assertEqual(check_page.profile_combo.currentData(), "general_word_reference")

            # 关闭记住后切换规范不再写回
            check_page.chk_remember_profile.setChecked(False)
            check_page.profile_combo.setCurrentIndex(check_page.profile_combo.findData("audit_report_reference"))
            self.assertEqual(s.default_profile, "general_word_reference")
            self.assertFalse(s.remember_last_profile)

    def test_all_gui_python_modules_compile_cleanly(self):
        root = Path(__file__).resolve().parents[1]
        gui_files = list((root / "app").rglob("*.py")) + list((root / "ui").rglob("*.py"))
        self.assertGreaterEqual(len(gui_files), 12)
        for py_file in gui_files:
            py_compile.compile(str(py_file), doraise=True)


if __name__ == "__main__":
    unittest.main()
