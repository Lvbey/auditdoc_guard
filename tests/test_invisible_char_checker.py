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
