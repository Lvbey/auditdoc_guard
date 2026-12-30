"""表格单元格内容空格检测（TBL-WS-NUMBER / TBL-WS-TEXT）回归测试。

覆盖：
1. ``find_whitespace_issues``：首尾空格、中间空格、无空格、全角空格 / 制表符；
2. 内容分类：纯数字 / 千分位 / 百分比 / 日期 / 序号判数字，含汉字判文字，
   纯英文 / 符号不判；
3. 默认关闭：规范未显式启用时不产出任何 TBL-WS 问题；
4. 启用后引擎真实检查产出对应 rule_id，且与「不可见字符」模块互不干扰；
5. 规范校验器对 ``table.cell_whitespace`` 布尔键的类型校验。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from docx import Document

from checks.table_cell_whitespace_checker import (
    RULE_NUMBER,
    RULE_TEXT,
    _is_number_content,
    _is_text_content,
    find_whitespace_issues,
)
from core.check_engine import CheckEngine
from rules.check_catalog import CATALOG_BY_ID, read_checks, write_checks
from rules.rule_manager import RuleManager, RuleProfileError
from rules.rule_validator import RuleValidator
from tests.generate_samples import generate_all_samples

ITEM_NUM = "table.cell_whitespace.number"
ITEM_TXT = "table.cell_whitespace.text"
BUILTIN = "audit_report_reference"


class TestFindWhitespaceIssues(unittest.TestCase):
    def test_leading_trailing_and_inner(self) -> None:
        self.assertEqual(find_whitespace_issues(" 1,234.56", "number"), [("leading", " ")])
        self.assertEqual(find_whitespace_issues("1,234.56 ", "number"), [("trailing", " ")])
        self.assertEqual(find_whitespace_issues("  1 ", "number"), [("leading", "  "), ("trailing", " ")])
        self.assertEqual(find_whitespace_issues("1 234.56", "number"), [("inner", " ")])
        self.assertEqual(find_whitespace_issues("应收 账款", "text"), [("inner", " ")])
        self.assertEqual(find_whitespace_issues(" 主营业务收入 ", "text"), [("leading", " "), ("trailing", " ")])

    def test_clean_text_has_no_issue(self) -> None:
        self.assertEqual(find_whitespace_issues("1,234.56", "number"), [])
        self.assertEqual(find_whitespace_issues("主营业务收入", "text"), [])
        self.assertEqual(find_whitespace_issues("", "text"), [])
        self.assertEqual(find_whitespace_issues("   ", "text"), [])

    def test_fullwidth_space_and_tab_count_as_whitespace(self) -> None:
        self.assertEqual(find_whitespace_issues("\u30001,000", "number"), [("leading", "\u3000")])
        self.assertEqual(find_whitespace_issues("1,000\t", "number"), [("trailing", "\t")])
        self.assertEqual(find_whitespace_issues("应收\u3000账款", "text"), [("inner", "\u3000")])


class TestContentClassification(unittest.TestCase):
    def test_number_content(self) -> None:
        for s in ("1", "1,234", "1,234.56", "-1,234.56", "+100", "12.5%", "100％", "2024-12-31", "2024年12月", "2024年12月31日", "1.", "2、", "(100)", "1 234.56"):
            self.assertTrue(_is_number_content(s), s)
        for s in ("RMB 100", "¥100", "100 元", "主营业务", "abc", "", "N/A", "—"):
            self.assertFalse(_is_number_content(s), s)

    def test_text_content(self) -> None:
        for s in ("主营业务", "应收账款", "100 元", "2024 年度", "合计（元）"):
            self.assertTrue(_is_text_content(s), s)
        for s in ("1,234.56", "abc", "", "N/A", "—"):
            self.assertFalse(_is_text_content(s), s)


class TestCellWhitespaceEngineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()

    def _docx(self, path: Path) -> Path:
        doc = Document()
        tbl = doc.add_table(rows=5, cols=3)
        rows = [
            ["项目", "金额", "备注"],
            [" 主营业务收入", " 1,234.56", "正常"],
            ["应收 账款", "1 234.56", "正常"],  # 文字中间空格 + 数字中间空格
            ["其他业务", "2,345.67 ", "无问题"],
            ["合计", "3,580.23", "正常"],  # 全部干净
        ]
        for r, vals in enumerate(rows):
            for c, v in enumerate(vals):
                tbl.rows[r].cells[c].paragraphs[0].add_run(v)
        doc.add_paragraph("正文段落 1,234.56 不应被表格空格检查扫描")
        doc.save(str(path))
        return path

    def test_catalog_items_are_flags_and_off_by_default(self) -> None:
        for iid, rule in ((ITEM_NUM, RULE_NUMBER), (ITEM_TXT, RULE_TEXT)):
            item = CATALOG_BY_ID[iid]
            self.assertEqual(item.value_kind, "flag")
            self.assertFalse(bool(item.default_value))
            self.assertEqual(item.rule_patterns, (rule,))
        self.assertEqual(tuple(CATALOG_BY_ID[ITEM_NUM].path), ("table", "cell_whitespace", "check_number"))
        self.assertEqual(tuple(CATALOG_BY_ID[ITEM_TXT].path), ("table", "cell_whitespace", "check_text"))

    def test_disabled_by_default_produces_no_ws_issues(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            res = CheckEngine(rm).check_file(self._docx(td / "ws.docx"), profile=BUILTIN)
            self.assertFalse(any(i.rule_id in (RULE_NUMBER, RULE_TEXT) for i in res.issues))

    def test_enabled_reports_number_and_text_separately(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            rm.copy_profile(BUILTIN, "custom_ws", "空格测试规范")
            cfg = rm.load_profile("custom_ws")
            checks = read_checks(cfg)
            checks[ITEM_NUM] = {"enabled": True, "value": True}
            checks[ITEM_TXT] = {"enabled": True, "value": True}
            write_checks(cfg, checks)
            rm.save_custom_profile("custom_ws", cfg)
            self.assertTrue(cfg["table"]["cell_whitespace"]["check_number"])
            self.assertTrue(cfg["table"]["cell_whitespace"]["check_text"])

            res = CheckEngine(rm).check_file(self._docx(td / "ws.docx"), profile="custom_ws")
            nums = [i for i in res.issues if i.rule_id == RULE_NUMBER]
            txts = [i for i in res.issues if i.rule_id == RULE_TEXT]

            # 数字：行 2 左空格、行 3 中间空格、行 4 右空格 = 3
            self.assertEqual(len(nums), 3)
            pos_set = set()
            for i in nums:
                self.assertIn("数字", i.check_item)
                self.assertIn("空格", i.actual_value)
                if "左侧" in i.actual_value:
                    pos_set.add("leading")
                elif "右侧" in i.actual_value:
                    pos_set.add("trailing")
                else:
                    pos_set.add("inner")
            self.assertEqual(pos_set, {"leading", "trailing", "inner"})

            # 文字：行 2 左空格、行 3 中间空格 = 2（表头「项目」「金额」「备注」干净）
            self.assertEqual(len(txts), 2)
            for i in txts:
                self.assertIn("文字", i.check_item)

            # 正文段落不受影响
            self.assertTrue(all(i.location.table_index is not None for i in nums + txts))

    def test_only_number_enabled_skips_text(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            rm.copy_profile(BUILTIN, "custom_ws2", "仅数字空格规范")
            cfg = rm.load_profile("custom_ws2")
            checks = read_checks(cfg)
            checks[ITEM_NUM] = {"enabled": True, "value": True}
            write_checks(cfg, checks)
            rm.save_custom_profile("custom_ws2", cfg)

            res = CheckEngine(rm).check_file(self._docx(td / "ws2.docx"), profile="custom_ws2")
            self.assertTrue(any(i.rule_id == RULE_NUMBER for i in res.issues))
            self.assertFalse(any(i.rule_id == RULE_TEXT for i in res.issues))

    def test_invisible_chars_module_not_affected(self) -> None:
        """单元格空格检查不会吞掉不可见字符模块对同一单元格的连续空格报告。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            doc = Document()
            tbl = doc.add_table(rows=1, cols=1)
            tbl.rows[0].cells[0].paragraphs[0].add_run("  1,000  ")  # 连续 2 空格
            p = td / "both.docx"
            doc.save(str(p))

            rm = RuleManager(custom_dir=td / "custom")
            rm.copy_profile(BUILTIN, "custom_ws3", "双模块规范")
            cfg = rm.load_profile("custom_ws3")
            checks = read_checks(cfg)
            checks[ITEM_NUM] = {"enabled": True, "value": True}
            write_checks(cfg, checks)
            rm.save_custom_profile("custom_ws3", cfg)

            res = CheckEngine(rm).check_file(p, profile="custom_ws3")
            self.assertTrue(any(i.rule_id == RULE_NUMBER for i in res.issues))
            self.assertTrue(any(i.rule_id.startswith("INV-U+0020") for i in res.issues))


class TestValidator(unittest.TestCase):
    def test_cell_whitespace_type_validation(self) -> None:
        base = {"profile": {"name": "x", "version": "1"}}
        ok = {**base, "table": {"cell_whitespace": {"check_number": True, "check_text": False}}}
        self.assertTrue(RuleValidator().validate(ok).valid)

        bad = {**base, "table": {"cell_whitespace": {"check_number": "yes"}}}
        res = RuleValidator().validate(bad)
        self.assertFalse(res.valid)
        self.assertTrue(any("check_number" in e for e in res.errors))

        bad2 = {**base, "table": {"cell_whitespace": "all"}}
        self.assertFalse(RuleValidator().validate(bad2).valid)


if __name__ == "__main__":
    unittest.main()
