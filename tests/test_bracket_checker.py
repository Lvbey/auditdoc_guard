"""中英文括号混用包裹检测（BRK-MIXED-PAIR）回归测试。

覆盖：
1. ``find_mismatched_brackets`` 的栈匹配：同族中英文混配判混用，正常配对 / 跨族嵌套 /
   孤立右括号不报；
2. 检查器默认关闭：规范未显式启用时不产出任何 BRK 问题；
3. 在规范中勾选「中英文括号混用包裹」后，引擎真实检查产出 BRK-MIXED-PAIR，
   且文档检查页能只读展示该项。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from docx import Document

from checks.bracket_checker import find_mismatched_brackets
from core.check_engine import CheckEngine
from rules.check_catalog import CATALOG_BY_ID, read_checks, write_checks
from rules.rule_manager import RuleManager
from tests.generate_samples import generate_all_samples

BRACKET_ITEM = "bracket.mixed_pair"


class TestFindMismatchedBrackets(unittest.TestCase):
    def test_mixed_pairs_are_reported(self) -> None:
        # 中文左 + 英文右
        self.assertEqual(find_mismatched_brackets("（2024 年度)"), [(0, 8, "（", ")")])
        # 英文左 + 中文右
        self.assertEqual(find_mismatched_brackets("(见附注）"), [(0, 4, "(", "）")])
        # 方括号 / 花括号同样适用
        self.assertEqual(len(find_mismatched_brackets("［注1]")), 1)
        self.assertEqual(len(find_mismatched_brackets("{甲}")), 0)
        self.assertEqual(len(find_mismatched_brackets("｛甲}")), 1)

    def test_normal_pairs_and_cross_family_nesting_are_legal(self) -> None:
        self.assertEqual(find_mismatched_brackets("（2024 年度）"), [])
        self.assertEqual(find_mismatched_brackets("(2024)"), [])
        # 跨族嵌套：外层中文圆括号，内层英文方括号，各自闭合正确
        self.assertEqual(find_mismatched_brackets("（详见[注1]）"), [])
        # 同族嵌套且全部同形
        self.assertEqual(find_mismatched_brackets("（外（内）外）"), [])
        # 书名号
        self.assertEqual(find_mismatched_brackets("《审计准则》"), [])

    def test_unmatched_right_bracket_is_ignored(self) -> None:
        # 孤立右括号属于配对完整性问题，不在本检查范围
        self.assertEqual(find_mismatched_brackets("尾随)括号"), [])
        self.assertEqual(find_mismatched_brackets(")"), [])

    def test_multiple_mixed_pairs(self) -> None:
        text = "（甲) 和 (乙）"
        found = find_mismatched_brackets(text)
        self.assertEqual([(l, r) for _, _, l, r in found], [("（", ")"), ("(", "）")])


class TestBracketCheckerEngineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()

    def _docx(self, path: Path) -> Path:
        doc = Document()
        doc.add_paragraph("本期收入（2024 年度)较上年增长。")  # 混用
        doc.add_paragraph("详见附注（三）。")  # 正常
        doc.add_paragraph("(见附注）")  # 混用
        doc.save(str(path))
        return path

    def test_catalog_item_is_flag_and_off_by_default(self) -> None:
        item = CATALOG_BY_ID[BRACKET_ITEM]
        self.assertEqual(item.value_kind, "flag")
        self.assertFalse(bool(item.default_value))
        self.assertEqual(item.rule_patterns, ("BRK-MIXED-PAIR",))
        self.assertEqual(tuple(item.path), ("bracket_check", "check_mixed_brackets"))

    def test_disabled_by_default_produces_no_bracket_issues(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            docx = self._docx(td / "brk.docx")
            res = CheckEngine(rm).check_file(docx, profile="audit_report_reference")
            self.assertFalse(any(i.rule_id == "BRK-MIXED-PAIR" for i in res.issues))

    def test_enabled_in_profile_reports_mixed_pairs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            rm.copy_profile("audit_report_reference", "custom_brk", "括号测试规范")
            cfg = rm.load_profile("custom_brk")
            checks = read_checks(cfg)
            checks[BRACKET_ITEM] = {"enabled": True, "value": True}
            write_checks(cfg, checks)
            rm.save_custom_profile("custom_brk", cfg)

            self.assertTrue(cfg["bracket_check"]["check_mixed_brackets"])

            docx = self._docx(td / "brk.docx")
            res = CheckEngine(rm).check_file(docx, profile="custom_brk")
            brk = [i for i in res.issues if i.rule_id == "BRK-MIXED-PAIR"]
            self.assertEqual(len(brk), 2)
            texts = sorted(i.actual_value for i in brk)
            self.assertTrue(any("中文（" in t and "英文)" in t for t in texts))
            self.assertTrue(any("英文(" in t and "中文）" in t for t in texts))
            for issue in brk:
                self.assertEqual(issue.check_item, "括号混用")
                self.assertIn("统一为同一种括号", issue.suggestion)

    def test_filter_respects_enabled_items(self) -> None:
        """引擎细粒度过滤：即便配置键为 True，目录项未启用时也不产出。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            rm.copy_profile("audit_report_reference", "custom_brk2", "括号过滤规范")
            cfg = rm.load_profile("custom_brk2")
            cfg["bracket_check"] = {"check_mixed_brackets": True}
            checks = read_checks(cfg)
            checks[BRACKET_ITEM] = {"enabled": False, "value": None}
            write_checks(cfg, checks)
            # write_checks 对 flag 禁用会显式回写 False，这里手工还原为 True 以验证过滤器
            cfg["bracket_check"]["check_mixed_brackets"] = True
            rm.save_custom_profile("custom_brk2", cfg)

            docx = self._docx(td / "brk2.docx")
            from core.check_engine import CheckOptions

            en = {iid: bool(st.get("enabled")) for iid, st in read_checks(cfg).items()}
            res = CheckEngine(rm).check_file(docx, profile="custom_brk2", options=CheckOptions(enabled_items=en))
            self.assertFalse(any(i.rule_id == "BRK-MIXED-PAIR" for i in res.issues))


if __name__ == "__main__":
    unittest.main()
