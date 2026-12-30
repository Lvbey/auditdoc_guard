"""阶段二统一检查引擎、段落分类器与全部专项检查器单元测试。"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import cli
from core.check_engine import CheckEngine, CheckOptions
from core.models import IssueCategory, ParagraphRole, Severity
from tests.generate_samples import SAMPLES_DIR, generate_all_samples


class TestCheckEngineStage2(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()
        cls.engine = CheckEngine()

    def test_full_audit_report_check_end_to_end(self):
        res = self.engine.check_file(
            SAMPLES_DIR / "sample_audit_full.docx",
            profile="audit_report_reference",
        )
        self.assertEqual(res.status, "ok")
        self.assertGreater(res.statistics.error_count, 0)
        self.assertGreater(res.statistics.needs_confirmation_count, 0)
        self.assertGreater(res.statistics.passed_check_count, 0)

        # 验证问题序号连续且无伪造页码
        self.assertEqual([i.issue_id for i in res.issues], list(range(1, len(res.issues) + 1)))
        self.assertTrue(all(i.page_number is None for i in res.issues))

        rule_ids = {i.rule_id for i in res.issues}

        # 1. 违规正文段（第4段）应检出中文字体、字号、加粗、对齐、首行缩进与不可见字符
        self.assertIn("FONT-BODY-EA", rule_ids)
        self.assertIn("FONT-BODY-SIZE", rule_ids)
        self.assertIn("FONT-BODY-BOLD", rule_ids)
        self.assertIn("ALIGN-BODY", rule_ids)
        self.assertIn("PARA-BODY-INDENT", rule_ids)
        self.assertIn("INV-U+200B", rule_ids)

        # 2. 短段落“内部核对标记”不应强行识别为正文，应触发待确认
        unknown_issues = [i for i in res.issues if i.rule_id == "ALIGN-UNKNOWN-ROLE"]
        self.assertEqual(len(unknown_issues), 1)
        self.assertEqual(unknown_issues[0].severity, Severity.NEEDS_CONFIRMATION)

        # 3. 金额列专项检查（对齐、小数位数、千分位分别独立检出）
        self.assertIn("AMT-ALIGN", rule_ids)
        self.assertIn("AMT-DECIMAL", rule_ids)
        self.assertIn("AMT-THOUSAND-SEP", rule_ids)

        # 4. 疑似金额列（表2“参考值”）应触发待确认而非直接判错
        confirm_amt = [i for i in res.issues if i.rule_id == "AMT-COL-CONFIRM"]
        self.assertEqual(len(confirm_amt), 1)
        self.assertEqual(confirm_amt[0].severity, Severity.NEEDS_CONFIRMATION)

        # 5. 第 2 节横向页面应触发页面方向错误与分节差异提示
        self.assertIn("PAGE-ORIENTATION", rule_ids)
        self.assertIn("PAGE-SECTION-DIFF", rule_ids)

    def test_hidden_info_checker_risk_classification(self):
        res = self.engine.check_file(
            SAMPLES_DIR / "sample_edge_cases.docx",
            profile="audit_report_reference",
            options=CheckOptions(
                check_font=False,
                check_alignment=False,
                check_paragraph=False,
                check_table=False,
                check_amount=False,
                check_invisible_chars=False,
                check_page=False,
                check_hidden_info=True,
            ),
        )
        self.assertEqual(res.status, "ok")
        by_rule = {i.rule_id: i for i in res.issues}
        self.assertIn("HID-REVISIONS", by_rule)
        self.assertIn("HID-COMMENTS", by_rule)
        self.assertIn("HID-VANISH-TEXT", by_rule)
        self.assertIn("HID-METADATA", by_rule)

        # SRS 11：绝不将所有隐藏信息一概判定为错误，并必须明确区分风险类别
        self.assertTrue(all(i.severity != Severity.ERROR for i in res.issues))
        self.assertEqual(by_rule["HID-REVISIONS"].risk_type, "文档结构风险")
        self.assertEqual(by_rule["HID-COMMENTS"].risk_type, "隐私风险")
        self.assertEqual(by_rule["HID-METADATA"].severity, Severity.INFO)

    def test_batch_check_resilience_with_corrupt_file(self):
        with tempfile.TemporaryDirectory() as td:
            bad_file = Path(td) / "broken.docx"
            bad_file.write_bytes(b"corrupt data")
            results = self.engine.check_batch(
                [SAMPLES_DIR / "sample_audit_full.docx", bad_file, SAMPLES_DIR / "sample_tables.docx"],
                profile="general_word_reference",
            )
            self.assertEqual(len(results), 3)
            self.assertEqual(results[0].status, "ok")
            self.assertEqual(results[1].status, "error")
            self.assertEqual(results[1].error_code, "CORRUPT_FILE")
            self.assertEqual(results[2].status, "ok")

    def test_cli_check_and_profiles(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["profiles"])
        self.assertEqual(rc, 0)
        self.assertIn("audit_report_reference", buf.getvalue())

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = cli.main(["check", str(SAMPLES_DIR / "sample_audit_full.docx"), "--json"])
        self.assertEqual(rc2, 0)
        data = json.loads(buf2.getvalue())
        self.assertEqual(data["status"], "ok")
        self.assertGreater(len(data["issues"]), 5)


if __name__ == "__main__":
    unittest.main()
