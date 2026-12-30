"""YAML 规则管理与校验器单元测试（覆盖 SRS 第十二章）。"""

import tempfile
import unittest
from pathlib import Path

from rules.rule_manager import RuleManager, RuleProfileError
from rules.rule_validator import RuleValidator


class TestRules(unittest.TestCase):
    def test_validator_rejects_invalid_profiles(self):
        v = RuleValidator()

        res_empty = v.validate({})
        self.assertFalse(res_empty.valid)

        bad_cfg = {
            "profile": {"name": "错误规范", "version": "1.0"},
            "body": {
                "font": {"size_pt": -5, "bold": "not_bool"},
                "alignment": "DIAGONAL",
                "first_line_indent_chars": -2,
            },
            "table": {"amount": {"decimal_places": 9}},
            "page": {"orientation": "UPSIDE_DOWN", "margin_top_mm": -10},
        }
        res = v.validate(bad_cfg)
        self.assertFalse(res.valid)
        self.assertGreaterEqual(len(res.errors), 5)

    def test_rule_manager_builtin_and_custom_lifecycle(self):
        with tempfile.TemporaryDirectory() as td:
            custom_dir = Path(td) / "custom"
            export_path = Path(td) / "exported.yaml"
            rm = RuleManager(custom_dir=custom_dir)

            # 1. 预置规范列表存在且标注为参考模板
            profiles = rm.list_profiles()
            ids = {p["id"] for p in profiles}
            self.assertIn("audit_report_reference", ids)
            self.assertIn("general_word_reference", ids)
            for p in profiles:
                if p["is_builtin"]:
                    self.assertTrue(p["is_reference_template"])

            # 2. 禁止删除内置参考规范
            with self.assertRaises(RuleProfileError):
                rm.delete_custom_profile("audit_report_reference")

            # 3. 复制为自定义规范并修改、导出、导入、删除
            copied = rm.copy_profile("audit_report_reference", "unit_custom_v1", "本单位审计规范")
            self.assertTrue(copied.exists())
            loaded = rm.load_profile("unit_custom_v1")
            self.assertEqual(loaded["profile"]["name"], "本单位审计规范")
            self.assertFalse(loaded["profile"]["is_reference_template"])

            rm.export_profile("unit_custom_v1", export_path)
            self.assertTrue(export_path.exists())

            imported = rm.import_profile(export_path, new_profile_id="unit_imported")
            self.assertTrue(imported.exists())

            rm.delete_custom_profile("unit_custom_v1")
            rm.delete_custom_profile("unit_imported")
            self.assertFalse(copied.exists())


if __name__ == "__main__":
    unittest.main()
