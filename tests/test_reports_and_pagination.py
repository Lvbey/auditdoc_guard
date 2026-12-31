"""阶段四单元测试：Excel 八工作表报告、离线独立 HTML 报告与可信分页映射验证。"""

import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

import openpyxl

import cli
from core.check_engine import CheckEngine
from core.page_mapper import PageMapper
from reports.excel_report import default_report_filename, export_excel_report
from reports.html_report import export_html_report
from tests.generate_samples import SAMPLES_DIR, generate_all_samples


class TestStage4ReportsAndPagination(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()
        cls.engine = CheckEngine()
        cls.full_result = cls.engine.check_file(
            SAMPLES_DIR / "sample_audit_full.docx",
            profile="audit_report_reference",
        )

    def test_default_report_naming_convention(self):
        name_xlsx = default_report_filename([self.full_result], "xlsx", report_date=date(2026, 12, 29))
        name_html = default_report_filename([self.full_result], "html", report_date=date(2026, 12, 29))
        self.assertEqual(name_xlsx, "sample_audit_full_格式检查报告_20261229.xlsx")
        self.assertEqual(name_html, "sample_audit_full_格式检查报告_20261229.html")

    def test_excel_8_sheets_autofilter_and_freeze_panes(self):
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "report.xlsx"
            export_excel_report([self.full_result], out_path)
            self.assertTrue(out_path.exists())

            wb = openpyxl.load_workbook(out_path)
            expected_sheets = [
                "检查概况",
                "全部问题",
                "字体问题",
                "段落问题",
                "表格问题",
                "金额问题",
                "不可见字符",
                "文档隐藏信息",
            ]
            self.assertEqual(wb.sheetnames, expected_sheets)

            # 校验所有问题分表均开启冻结首行与自动筛选
            for name in expected_sheets[1:]:
                ws = wb[name]
                self.assertEqual(ws.freeze_panes, "A2", f"工作表 {name} 未冻结首行")
                self.assertTrue(ws.auto_filter.ref, f"工作表 {name} 未开启自动筛选")

            # 全部问题行数应等于 header + len(issues)
            ws_all = wb["全部问题"]
            self.assertEqual(ws_all.max_row, len(self.full_result.issues) + 1)

            # 金额问题、字体问题、不可见字符均应有数据行
            self.assertGreater(wb["金额问题"].max_row, 1)
            self.assertGreater(wb["字体问题"].max_row, 1)
            self.assertGreater(wb["不可见字符"].max_row, 1)
            self.assertGreater(wb["文档隐藏信息"].max_row, 1)

    def test_html_report_is_offline_interactive_and_printable(self):
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "report.html"
            export_html_report([self.full_result], out_path)
            html = out_path.read_text(encoding="utf-8")

            # SRS 14.2：完全离线，不得依赖任何外部 http/https 资源
            self.assertIsNone(re.search(r'(?:src|href)=["\']https?://', html, re.IGNORECASE))
            self.assertIn("applyFilter()", html)
            self.assertIn("@media print", html)
            self.assertIn("sample_audit_full.docx", html)
            self.assertIn("AMT-DECIMAL", html)
            self.assertIn("INV-U+200B", html)

    def test_page_mapper_real_libreoffice_and_no_fabrication_fallback(self):
        mapper = PageMapper()
        doc = self.engine.parser.parse(SAMPLES_DIR / "sample_audit_full.docx")
        cfg = self.engine.rule_manager.load_profile("audit_report_reference")
        res = self.engine.check_parsed_document(doc, cfg)

        # 1. 无渲染引擎时绝不伪造页码（SRS 2.3 / 23.11）
        with patch.object(mapper, "detect_available_engine", return_value="none"):
            summary_none = mapper.map_document_pages(SAMPLES_DIR / "sample_audit_full.docx", doc, res)
            self.assertEqual(summary_none.engine_used, "none")
            self.assertTrue(all(p.location.page_number is None for p in doc.paragraphs))

        # 2. 若当前环境有可用渲染引擎（Word/WPS COM 或 LibreOffice），真实渲染验证可信分页映射
        engine_name = mapper.detect_available_engine()
        if engine_name != "none":
            summary = mapper.map_document_pages(SAMPLES_DIR / "sample_audit_full.docx", doc, res)
            self.assertIn(summary.engine_used, ("word_com", "wps_com", "libreoffice"))
            self.assertGreaterEqual(summary.total_pages, 2)
            self.assertGreater(summary.mapped_paragraphs, 0)
            # 第 1 节正文应在第 1 页，第 2 节落款应在后续页
            self.assertEqual(doc.paragraphs[0].location.page_number, 1)
            # 正文段落问题与表格单元格问题都应获得页码回填
            mapped_issues = [i for i in res.issues if i.page_number is not None]
            self.assertGreaterEqual(len(mapped_issues), 5)

    def test_page_mapper_matching_logic_with_mocked_pages(self):
        """不依赖真实渲染引擎，用 mock 页面文本验证匹配规则。"""
        mapper = PageMapper()
        doc = self.engine.parser.parse(SAMPLES_DIR / "sample_audit_full.docx")
        cfg = self.engine.rule_manager.load_profile("audit_report_reference")
        res = self.engine.check_parsed_document(doc, cfg)

        # 构造两页 mock 文本：第 1 页含正文段落与表格 1 单元格，第 2 页含落款
        para4_text = doc.paragraphs[3].text.replace("\u200b", "")  # 模拟 PDF 丢弃零宽字符
        page1 = (
            "2026年度财务收支审计报告\n一、审计基本情况\n"
            "我们审计了某单位2026年度财务报表，相关财务数据核对无误，格式完全符合审计规范。\n"
            + para4_text + "\n内部核对标记\n表1：重点费用审定金额明细表\n"
            + "本期审定数 85000.5 上期审定数\n"  # 表格 1 第 3 行金额单元格（含上下文满足长度阈值）
        )
        page2 = "华审会计师事务所\n2026年12月29日"

        # 先全部清空页码，避免被此前测试或其他调用污染
        for p in doc.paragraphs:
            p.location.page_number = None
        for i in res.issues:
            i.location.page_number = None

        summary = mapper._match_paragraphs_to_pages([page1, page2], doc, res, "mock")

        self.assertEqual(summary.total_pages, 2)
        self.assertGreater(summary.mapped_paragraphs, 0)
        # 含零宽字符的段落 4 也能匹配（归一化剔除不可见字符）
        self.assertEqual(doc.paragraphs[3].location.page_number, 1)
        # 落款落在第 2 页
        self.assertEqual(doc.paragraphs[7].location.page_number, 2)
        # 表格金额单元格问题获得页码
        amt_issues = [i for i in res.issues if i.rule_id.startswith("AMT-") and i.location.table_index == 1]
        self.assertTrue(amt_issues)
        self.assertTrue(all(i.page_number == 1 for i in amt_issues))

    def test_page_mapper_short_text_not_guessed(self):
        """过短文本与多页重复文本不得猜测页码。"""
        mapper = PageMapper()
        doc = self.engine.parser.parse(SAMPLES_DIR / "sample_audit_full.docx")
        # 两页都包含同一段落文本 -> 歧义，不写入页码
        repeated = "我们审计了某单位2026年度财务报表，相关财务数据核对无误，格式完全符合审计规范。"
        for p in doc.paragraphs:
            p.location.page_number = None
        mapper._match_paragraphs_to_pages([repeated, repeated], doc, None, "mock")
        target = next(p for p in doc.paragraphs if p.text.startswith("我们审计了"))
        self.assertIsNone(target.location.page_number)

    def test_cli_export_xlsx_and_html(self):
        with tempfile.TemporaryDirectory() as td:
            xlsx_p = Path(td) / "cli_out.xlsx"
            html_p = Path(td) / "cli_out.html"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(
                    [
                        "check",
                        str(SAMPLES_DIR / "sample_audit_full.docx"),
                        "--export-xlsx",
                        str(xlsx_p),
                        "--export-html",
                        str(html_p),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertTrue(xlsx_p.exists() and xlsx_p.stat().st_size > 0)
            self.assertTrue(html_p.exists() and html_p.stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
