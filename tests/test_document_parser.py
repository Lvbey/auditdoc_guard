"""核心 DOCX/OOXML 解析引擎单元测试（覆盖 SRS 4.1 / 第5-7章 / 第17章 / 第19章）。"""

import tempfile
import unittest
from pathlib import Path

from core.document_parser import DocumentParser, DocumentValidationError, OLE2_MAGIC, compute_sha256
from core.models import AlignmentType, ResolutionStatus
from tests.generate_samples import SAMPLES_DIR, generate_all_samples


class TestDocumentParser(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()
        cls.parser = DocumentParser()

    def test_font_and_inheritance_sample(self):
        path = SAMPLES_DIR / "sample_fonts.docx"
        sha_before = compute_sha256(path)
        doc = self.parser.parse(path)
        # SRS 17.6：原始文档绝不被修改
        self.assertEqual(sha_before, compute_sha256(path))
        self.assertEqual(len(doc.paragraphs), 5)

        # P1: 继承 Normal（宋体 / Times New Roman / 12pt 小四）
        p1_fmt = doc.paragraphs[0].runs[0].effective_format
        self.assertEqual(p1_fmt.east_asia_font.value, "宋体")
        self.assertEqual(p1_fmt.latin_font.value, "Times New Roman")
        self.assertEqual(p1_fmt.size_pt.value, 12.0)
        self.assertEqual(p1_fmt.size_cn_name, "小四")
        self.assertFalse(p1_fmt.bold.value)

        # P2: 直接覆盖为仿宋 + 五号 (10.5pt)
        p2_fmt = doc.paragraphs[1].runs[0].effective_format
        self.assertEqual(p2_fmt.east_asia_font.value, "仿宋")
        self.assertEqual(p2_fmt.size_pt.value, 10.5)
        self.assertEqual(p2_fmt.size_cn_name, "五号")

        # P3: 局部 Run 覆盖（中间加粗 + HighlightChar 黑体红字）
        self.assertGreaterEqual(len(doc.paragraphs[2].runs), 3)
        mid_fmt = doc.paragraphs[2].runs[1].effective_format
        self.assertEqual(mid_fmt.east_asia_font.value, "黑体")
        self.assertTrue(mid_fmt.bold.value)
        self.assertEqual(mid_fmt.color_rgb.value, "FF0000")

        # P4: 多层样式继承 AuditChild -> AuditBase -> Normal
        p4_fmt = doc.paragraphs[3].runs[0].effective_format
        self.assertEqual(p4_fmt.east_asia_font.value, "仿宋")
        self.assertEqual(p4_fmt.latin_font.value, "Arial")
        self.assertEqual(p4_fmt.size_pt.value, 14.0)
        self.assertEqual(p4_fmt.size_cn_name, "四号")
        self.assertTrue(p4_fmt.bold.value)

        # P5: 主题字体映射（majorEastAsia -> 黑体，majorHAnsi -> Arial，16pt 三号）
        p5_fmt = doc.paragraphs[4].runs[0].effective_format
        self.assertEqual(p5_fmt.east_asia_font.status, ResolutionStatus.RESOLVED)
        self.assertEqual(p5_fmt.east_asia_font.value, "黑体")
        self.assertEqual(p5_fmt.latin_font.value, "Arial")
        self.assertEqual(p5_fmt.size_pt.value, 16.0)
        self.assertEqual(p5_fmt.size_cn_name, "三号")

    def test_alignment_sample(self):
        doc = self.parser.parse(SAMPLES_DIR / "sample_alignment.docx")
        expected = [
            AlignmentType.LEFT,
            AlignmentType.CENTER,
            AlignmentType.RIGHT,
            AlignmentType.JUSTIFY,
            AlignmentType.DISTRIBUTE,
            AlignmentType.CENTER,  # 样式继承居中
        ]
        actual = [p.effective_format.alignment.value for p in doc.paragraphs]
        self.assertEqual(actual, expected)
        self.assertIn("para_style:", doc.paragraphs[5].effective_format.alignment.source)

    def test_tables_merged_and_nested_sample(self):
        doc = self.parser.parse(SAMPLES_DIR / "sample_tables.docx")
        self.assertEqual(len(doc.tables), 2)

        # 表 1：金额表格
        t1 = doc.tables[0]
        self.assertEqual(t1.row_count, 4)
        self.assertEqual(t1.max_col_count, 3)
        self.assertTrue(t1.rows[0].is_header)
        self.assertEqual(t1.rows[1].cells[2].paragraphs[0].effective_format.alignment.value, AlignmentType.RIGHT)
        self.assertEqual(t1.rows[2].cells[2].paragraphs[0].effective_format.alignment.value, AlignmentType.LEFT)
        self.assertEqual(t1.rows[3].cells[1].text, "")  # 空白单元格

        # 表 2：水平合并 + 垂直合并 + 嵌套表格
        t2 = doc.tables[1]
        self.assertTrue(t2.has_merged_cells)
        self.assertEqual(t2.rows[0].cells[0].grid_span, 3)
        self.assertEqual(t2.rows[1].cells[0].v_merge, "restart")
        self.assertTrue(t2.rows[2].cells[0].is_merged_continuation)
        # 嵌套表格检查
        nested_cell = t2.rows[2].cells[-1]
        self.assertEqual(len(nested_cell.nested_tables), 1)
        nested_tbl = nested_cell.nested_tables[0]
        self.assertEqual(nested_tbl.rows[0].cells[0].text, "内层项")
        self.assertEqual(nested_tbl.rows[0].cells[1].text, "88.88")
        self.assertIn("嵌套表格1", nested_tbl.nested_path)

    def test_edge_cases_hidden_info_and_revisions(self):
        doc = self.parser.parse(SAMPLES_DIR / "sample_edge_cases.docx")
        self.assertEqual(doc.hidden_info.comment_count, 1)
        self.assertEqual(doc.hidden_info.tracked_insertion_count, 1)
        self.assertEqual(doc.hidden_info.tracked_deletion_count, 1)
        self.assertEqual(doc.hidden_info.hidden_text_run_count, 1)
        self.assertEqual(doc.hidden_info.core_properties.get("creator"), "审计测试员")
        # 页码不得伪造
        self.assertIsNone(doc.paragraphs[0].location.page_number)

    def test_file_validation_rejections(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            # 不支持的格式 .doc / .docm
            for ext in (".doc", ".docm", ".pdf"):
                p = td_path / f"test{ext}"
                p.write_bytes(b"dummy")
                with self.assertRaises(DocumentValidationError) as ctx:
                    self.parser.parse(p)
                self.assertEqual(ctx.exception.code, "UNSUPPORTED_FORMAT")

            # 空文件
            empty = td_path / "empty.docx"
            empty.write_bytes(b"")
            with self.assertRaises(DocumentValidationError) as ctx:
                self.parser.parse(empty)
            self.assertEqual(ctx.exception.code, "CORRUPT_FILE")

            # 模拟加密 DOCX（OLE2 魔数）
            encrypted = td_path / "encrypted.docx"
            encrypted.write_bytes(OLE2_MAGIC + b"\x00" * 64)
            with self.assertRaises(DocumentValidationError) as ctx:
                self.parser.parse(encrypted)
            self.assertEqual(ctx.exception.code, "ENCRYPTED_OR_LEGACY_OLE")

            # 损坏的非 ZIP 文件
            corrupt = td_path / "corrupt.docx"
            corrupt.write_bytes(b"not a zip file at all")
            with self.assertRaises(DocumentValidationError) as ctx:
                self.parser.parse(corrupt)
            self.assertEqual(ctx.exception.code, "CORRUPT_FILE")


if __name__ == "__main__":
    unittest.main()
