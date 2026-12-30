"""不可见字符扫描器与命令行工具单元测试（覆盖 SRS 第八章 & 第十九章 19.4）。"""

import io
import json
import unittest
from contextlib import redirect_stdout

import cli
from checks.invisible_char_checker import InvisibleCharChecker
from core.document_parser import DocumentParser
from core.models import ContentArea
from tests.generate_samples import SAMPLES_DIR, generate_all_samples


class TestInvisibleCharCheckerAndCLI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()
        cls.parser = DocumentParser()
        cls.checker = InvisibleCharChecker()

    def test_all_srs_8_2_chars_detected_and_no_false_positives(self):
        doc = self.parser.parse(SAMPLES_DIR / "sample_invisible_chars.docx")
        findings = self.checker.scan_document(doc)

        p1_findings = [
            f for f in findings
            if f.location.area == ContentArea.BODY and f.location.paragraph_index == 1
        ]
        self.assertEqual(p1_findings, [], "正常汉字与标点不应被误判为不可见字符")

        detected_codes = {f.unicode_code for f in findings}
        required_codes = {
            "U+200B", "U+200C", "U+200D", "U+FEFF",
            "U+00A0", "U+202F", "U+3000", "U+0009",
            "U+00AD", "U+200E", "U+200F",
            "U+202A", "U+202B", "U+202C", "U+202D", "U+202E",
            "U+2066", "U+2067", "U+2068", "U+2069",
            "U+2003",
            "U+0020×3",
        }
        missing = required_codes - detected_codes
        self.assertEqual(missing, set(), f"漏检字符编码：{missing}")

        detected_areas = {f.location.area for f in findings}
        for area in (
            ContentArea.BODY,
            ContentArea.TABLE,
            ContentArea.HEADER,
            ContentArea.FOOTER,
            ContentArea.FOOTNOTE,
            ContentArea.TEXTBOX,
        ):
            self.assertIn(area, detected_areas, f"未覆盖区域：{area.value}")

        tb_findings = [f for f in findings if f.location.area == ContentArea.TEXTBOX]
        self.assertEqual(len(tb_findings), 1, "mc:AlternateContent 文本框不应重复统计")

        zwsp_body = [
            f for f in findings
            if f.location.area == ContentArea.BODY and f.unicode_code == "U+200B"
        ]
        self.assertTrue(any("[U+200B]" in f.highlighted_context for f in zwsp_body))

    def test_check_issue_snippet_has_locatable_info(self):
        """统一 CheckIssue 的 text_snippet 应包含字符偏移与前后文，便于定位连续空格。"""
        doc = self.parser.parse(SAMPLES_DIR / "sample_invisible_chars.docx")
        issues, _ = self.checker.check(doc, {})
        space_issues = [
            i for i in issues if i.rule_id == "INV-U+0020×3"
        ]
        self.assertTrue(space_issues, "连续空格应产生 CheckIssue")
        for iss in space_issues:
            self.assertIn("字符位置：段内第", iss.text_snippet)
            self.assertTrue(
                "前文：" in iss.text_snippet or "后文：" in iss.text_snippet,
                f"snippet 缺少前后文：{iss.text_snippet}",
            )

    def test_locate_hint_by_area(self):
        """locate_hint 应按区域给出可操作的 Word 定位指引。"""
        from core.models import LocationRef

        body_loc = LocationRef(area=ContentArea.BODY, paragraph_index=2)
        self.assertIn("正文第 2 个段落", body_loc.locate_hint())
        self.assertIn("Ctrl+H", body_loc.locate_hint())

        tbl_loc = LocationRef(
            area=ContentArea.TABLE, table_index=1, row_index=2, col_index=3
        )
        self.assertIn("第 1 个表格", tbl_loc.locate_hint())
        self.assertIn("第 2 行第 3 列", tbl_loc.locate_hint())

        hdr_loc = LocationRef(area=ContentArea.HEADER, part_name="word/header1.xml")
        self.assertIn("页眉", hdr_loc.locate_hint())
        self.assertIn("header1.xml", hdr_loc.locate_hint())

    def test_cli_inspect_single_and_batch_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["inspect", str(SAMPLES_DIR / "sample_invisible_chars.docx"), "--json", "--invisible-only"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["status"], "ok")
        self.assertGreaterEqual(data["invisible_char_count"], 25)

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = cli.main(["inspect", str(SAMPLES_DIR), "--json"])
        self.assertEqual(rc2, 0)
        batch = json.loads(buf2.getvalue())
        self.assertGreaterEqual(len(batch), 6)
        self.assertTrue(all(item["status"] == "ok" for item in batch))


if __name__ == "__main__":
    unittest.main()
