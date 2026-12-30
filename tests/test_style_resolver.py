"""样式继承解析器单元测试（覆盖 SRS 5.4 / 16.4）。"""

import unittest

from core.models import AlignmentType, ResolutionStatus
from core.ooxml_parser import StyleDefinition, StylesCatalog, ThemeFonts
from core.style_resolver import StyleResolver


class TestStyleResolver(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = StylesCatalog(
            doc_default_rpr={"rFonts": {"eastAsia": "宋体", "ascii": "Times New Roman"}, "sz_half_pt": 24},
            doc_default_ppr={"jc": "both"},
            default_paragraph_style_id="Normal",
            styles={
                "Normal": StyleDefinition(
                    style_id="Normal",
                    style_type="paragraph",
                    name="Normal",
                    is_default=True,
                    ppr={"ind": {"firstLineChars": 200}},
                    rpr={"rFonts": {"eastAsia": "宋体", "ascii": "Times New Roman"}, "sz_half_pt": 24},
                ),
                "BaseHeading": StyleDefinition(
                    style_id="BaseHeading",
                    style_type="paragraph",
                    name="Base Heading",
                    based_on="Normal",
                    ppr={"jc": "left"},
                    rpr={"rFonts": {"eastAsia": "黑体"}, "sz_half_pt": 32, "bold": True},
                ),
                "SubHeading": StyleDefinition(
                    style_id="SubHeading",
                    style_type="paragraph",
                    name="Sub Heading",
                    based_on="BaseHeading",
                    rpr={"sz_half_pt": 28},
                ),
                "EmphasisChar": StyleDefinition(
                    style_id="EmphasisChar",
                    style_type="character",
                    name="Emphasis Char",
                    rpr={"rFonts": {"eastAsia": "仿宋"}, "italic": True},
                ),
                "CyclicA": StyleDefinition(
                    style_id="CyclicA",
                    style_type="paragraph",
                    based_on="CyclicB",
                ),
                "CyclicB": StyleDefinition(
                    style_id="CyclicB",
                    style_type="paragraph",
                    based_on="CyclicA",
                ),
            },
        )
        self.theme = ThemeFonts(
            major_latin="Arial",
            major_east_asia="黑体",
            minor_latin="Times New Roman",
            minor_east_asia="宋体",
        )
        self.resolver = StyleResolver(self.catalog, self.theme)

    def test_multilevel_inheritance_and_precedence(self):
        # SubHeading 继承 BaseHeading 的黑体与加粗，覆盖字号为 14pt（四号）
        fmt = self.resolver.resolve_run_format({}, None, "SubHeading")
        self.assertEqual(fmt.east_asia_font.value, "黑体")
        self.assertEqual(fmt.size_pt.value, 14.0)
        self.assertEqual(fmt.size_cn_name, "四号")
        self.assertTrue(fmt.bold.value)

        # 字符样式优先于段落样式，直接格式优先于字符样式
        fmt_char = self.resolver.resolve_run_format({}, "EmphasisChar", "SubHeading")
        self.assertEqual(fmt_char.east_asia_font.value, "仿宋")
        self.assertTrue(fmt_char.italic.value)

        fmt_direct = self.resolver.resolve_run_format(
            {"rFonts": {"eastAsia": "楷体"}, "bold": False}, "EmphasisChar", "SubHeading"
        )
        self.assertEqual(fmt_direct.east_asia_font.value, "楷体")
        self.assertFalse(fmt_direct.bold.value)

    def test_paragraph_alignment_inheritance_and_indent(self):
        p_norm = self.resolver.resolve_paragraph_format({}, "Normal")
        self.assertEqual(p_norm.alignment.value, AlignmentType.JUSTIFY)
        self.assertEqual(p_norm.first_line_indent_chars.value, 2.0)

        p_sub = self.resolver.resolve_paragraph_format({}, "SubHeading")
        self.assertEqual(p_sub.alignment.value, AlignmentType.LEFT)

        p_direct = self.resolver.resolve_paragraph_format({"jc": "center"}, "SubHeading")
        self.assertEqual(p_direct.alignment.value, AlignmentType.CENTER)
        self.assertEqual(p_direct.alignment.source, "direct")

    def test_theme_font_and_indeterminate_when_theme_missing(self):
        rpr = {"rFonts": {"eastAsiaTheme": "majorEastAsia", "asciiTheme": "majorHAnsi"}}
        fmt = self.resolver.resolve_run_format(rpr, None, "Normal")
        self.assertEqual(fmt.east_asia_font.value, "黑体")
        self.assertEqual(fmt.east_asia_font.status, ResolutionStatus.RESOLVED)
        self.assertEqual(fmt.latin_font.value, "Arial")

        # 缺少 theme1.xml 时，必须标记为 INDETERMINATE，不得武断判错
        resolver_no_theme = StyleResolver(StylesCatalog(), ThemeFonts())
        fmt_unknown = resolver_no_theme.resolve_run_format(rpr, None, None)
        self.assertEqual(fmt_unknown.east_asia_font.status, ResolutionStatus.INDETERMINATE)
        self.assertIsNone(fmt_unknown.east_asia_font.value)

    def test_cyclic_based_on_does_not_hang(self):
        fmt = self.resolver.resolve_run_format({}, None, "CyclicA")
        self.assertEqual(fmt.east_asia_font.value, "宋体")


if __name__ == "__main__":
    unittest.main()
