"""正文千分位数字格式检测（BODY-NUM-INNER-WS / BODY-NUM-DECIMALS）回归测试。

覆盖：
1. 千分位数字识别：只匹配含逗号的数字，无逗号纯数字不匹配；
2. 中间空格判定：逗号前后空格、数字内部被切断、无空格；
3. 小数位判定：0 / 1 / 2 / 3 位；
4. 默认关闭：规范未显式启用时不产出任何 BODY-NUM 问题；
5. 启用后引擎真实检查，只扫正文段落，不扫表格 / 页眉页脚；
6. 规范校验器对 ``body_number`` 布尔键的类型校验。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from docx import Document

from checks.body_number_checker import (
    RULE_DECIMALS,
    RULE_INNER_WS,
    _normalized,
    decimal_places,
    find_thousand_numbers,
    has_inner_space,
)
from core.check_engine import CheckEngine
from rules.check_catalog import CATALOG_BY_ID, read_checks, write_checks
from rules.rule_manager import RuleManager
from rules.rule_validator import RuleValidator
from tests.generate_samples import generate_all_samples

ITEM_WS = "body_number.inner_spaces"
ITEM_DEC = "body_number.two_decimals"
BUILTIN = "audit_report_reference"


class TestThousandNumberParsing(unittest.TestCase):
    def test_only_numbers_with_comma_match(self) -> None:
        self.assertEqual([n for _, _, n in find_thousand_numbers("收入 1,234.56 元")], ["1,234.56"])
        self.assertEqual([n for _, _, n in find_thousand_numbers("收入 1234.56 元")], [])
        self.assertEqual([n for _, _, n in find_thousand_numbers("1,234,567.89")], ["1,234,567.89"])
        self.assertEqual([n for _, _, n in find_thousand_numbers("12,34")], ["12,34"])
        # 含空格的千分位数字整体匹配
        self.assertEqual([n for _, _, n in find_thousand_numbers("1, 234.56")], ["1, 234.56"])
        self.assertEqual([n for _, _, n in find_thousand_numbers("1 ,234")], ["1 ,234"])
        # "1,23 4" 中 " 4" 前无逗号，不是千分位结构，只匹配 "1,23"
        self.assertEqual([n for _, _, n in find_thousand_numbers("1,23 4")], ["1,23"])

    def test_multiple_numbers_in_one_paragraph(self) -> None:
        text = "本期收入 1,234.56 元，上期 2,345 元，合计 3,580.56 元。"
        self.assertEqual([n for _, _, n in find_thousand_numbers(text)], ["1,234.56", "2,345", "3,580.56"])

    def test_has_inner_space(self) -> None:
        self.assertTrue(has_inner_space("1, 234.56"))
        self.assertTrue(has_inner_space("1 ,234"))
        self.assertTrue(has_inner_space("1,23 4"))
        self.assertFalse(has_inner_space("1,234.56"))
        self.assertFalse(has_inner_space("1,234,567"))

    def test_space_separated_thousands_are_recognized(self) -> None:
        """千位分隔符误用空格（含空格+逗号混用）必须整体识别为千分位数字。"""
        cases = {
            "27 855,188.99": "27,855,188.99",   # 用户实际案例
            "1 234.56": "1,234.56",
            "12 345 678": "12,345,678",
            "1,234 567": "1,234,567",
        }
        for text, norm in cases.items():
            nums = [n for _, _, n in find_thousand_numbers(text)]
            self.assertEqual(nums, [text], text)
            self.assertTrue(has_inner_space(nums[0]), text)
            self.assertEqual(_normalized(nums[0]), norm, text)
        # 带上下文
        self.assertEqual(
            [n for _, _, n in find_thousand_numbers("收入 27 855,188.99 元")], ["27 855,188.99"]
        )

    def test_ordinary_numbers_with_spaces_are_not_matched(self) -> None:
        """年份、序号、数量等普通数字不能被空格拼成千分位。"""
        for t in ("2024 年", "2024年", "第 1 2 章", "共 15 项", "3 人", "编号 123 45678", "于 2023 12 31 日"):
            self.assertEqual(find_thousand_numbers(t), [], t)
        # 左边界：更长数字串不能被截断成千分位
        self.assertEqual(find_thousand_numbers("12345,678"), [])

    def test_decimal_places(self) -> None:
        self.assertEqual(decimal_places("1,234"), 0)
        self.assertEqual(decimal_places("1,234.5"), 1)
        self.assertEqual(decimal_places("1,234.56"), 2)
        self.assertEqual(decimal_places("1,234.567"), 3)
        self.assertEqual(decimal_places("1,234,567.89"), 2)


class TestBodyNumberEngineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()

    def _docx(self, path: Path) -> Path:
        doc = Document()
        doc.add_paragraph("本期营业收入 1,234.56 元，上年同期 2,345 元。")  # 0 位小数
        doc.add_paragraph("其中主营业务收入 1, 345.67 元。")  # 逗号后空格
        doc.add_paragraph("其他业务 3,456.78 元，无逗号数字 4567.8 不检查。")
        doc.add_paragraph("合计 4,567 元整。")  # 0 位小数
        doc.add_paragraph("资产总额 27 855,188.99 元。")  # 千位分隔符误用空格（用户实际案例）
        tbl = doc.add_table(rows=1, cols=1)
        tbl.rows[0].cells[0].paragraphs[0].add_run("表格内 9, 999 不扫")  # 表格不扫
        sec = doc.sections[0]
        sec.header.paragraphs[0].add_run("页眉 8, 888 不扫")  # 页眉不扫
        doc.save(str(path))
        return path

    def test_catalog_items_are_flags_and_off_by_default(self) -> None:
        for iid, rule, path in (
            (ITEM_WS, RULE_INNER_WS, ("body_number", "check_inner_spaces")),
            (ITEM_DEC, RULE_DECIMALS, ("body_number", "check_two_decimals")),
        ):
            item = CATALOG_BY_ID[iid]
            self.assertEqual(item.value_kind, "flag")
            self.assertFalse(bool(item.default_value))
            self.assertEqual(item.rule_patterns, (rule,))
            self.assertEqual(tuple(item.path), path)

    def test_disabled_by_default_produces_no_issues(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            res = CheckEngine(rm).check_file(self._docx(td / "bn.docx"), profile=BUILTIN)
            self.assertFalse(any(i.rule_id in (RULE_INNER_WS, RULE_DECIMALS) for i in res.issues))

    def test_enabled_reports_inner_space_and_decimals(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            rm.copy_profile(BUILTIN, "custom_bn", "正文数字规范")
            cfg = rm.load_profile("custom_bn")
            checks = read_checks(cfg)
            checks[ITEM_WS] = {"enabled": True, "value": True}
            checks[ITEM_DEC] = {"enabled": True, "value": True}
            write_checks(cfg, checks)
            rm.save_custom_profile("custom_bn", cfg)
            self.assertTrue(cfg["body_number"]["check_inner_spaces"])
            self.assertTrue(cfg["body_number"]["check_two_decimals"])

            res = CheckEngine(rm).check_file(self._docx(td / "bn.docx"), profile="custom_bn")
            ws = [i for i in res.issues if i.rule_id == RULE_INNER_WS]
            dec = [i for i in res.issues if i.rule_id == RULE_DECIMALS]

            # 中间空格：正文「1, 345.67」+「27 855,188.99」；表格「9, 999」与页眉「8, 888」不扫
            self.assertEqual(len(ws), 2)
            self.assertTrue(any("1,␣345.67" in i.actual_value for i in ws))
            user_case = [i for i in ws if "27" in i.actual_value]
            self.assertEqual(len(user_case), 1)
            self.assertIn("27␣855,188.99", user_case[0].actual_value)
            self.assertIn("27,855,188.99", user_case[0].suggestion)
            self.assertTrue(all(i.location.area.value == "正文" for i in ws))

            # 小数位：「2,345」「4,567」为 0 位；「1,345.67」「3,456.78」合规；「1, 345.67」含空格但也有 2 位小数
            self.assertEqual(len(dec), 2)
            nums = sorted(i.actual_value for i in dec)
            self.assertTrue(any("2,345" in n for n in nums))
            self.assertTrue(any("4,567" in n for n in nums))
            for i in dec:
                self.assertIn("保留 0 位小数", i.actual_value)
                self.assertIn(".00", i.suggestion)

    def test_only_inner_space_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm = RuleManager(custom_dir=td / "custom")
            rm.copy_profile(BUILTIN, "custom_bn2", "仅空格规范")
            cfg = rm.load_profile("custom_bn2")
            checks = read_checks(cfg)
            checks[ITEM_WS] = {"enabled": True, "value": True}
            write_checks(cfg, checks)
            rm.save_custom_profile("custom_bn2", cfg)
            res = CheckEngine(rm).check_file(self._docx(td / "bn2.docx"), profile="custom_bn2")
            self.assertTrue(any(i.rule_id == RULE_INNER_WS for i in res.issues))
            self.assertFalse(any(i.rule_id == RULE_DECIMALS for i in res.issues))


class TestValidator(unittest.TestCase):
    def test_body_number_type_validation(self) -> None:
        base = {"profile": {"name": "x", "version": "1"}}
        ok = {**base, "body_number": {"check_inner_spaces": True, "check_two_decimals": False}}
        self.assertTrue(RuleValidator().validate(ok).valid)
        bad = {**base, "body_number": {"check_two_decimals": "yes"}}
        res = RuleValidator().validate(bad)
        self.assertFalse(res.valid)
        self.assertTrue(any("check_two_decimals" in e for e in res.errors))
        self.assertFalse(RuleValidator().validate({**base, "body_number": "all"}).valid)


if __name__ == "__main__":
    unittest.main()
