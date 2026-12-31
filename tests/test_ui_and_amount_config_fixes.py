"""针对用户反馈 5 项交互与配置优化的专项回归测试。

验证内容：
1. 规范配置表单禁用滚轮误触、字体改为下拉框、全中文枚举展示；
2. 修改自定义规范字体并保存后，重新检查真实 DOCX 结果确实按新字体生效（含 digit_font 同步）；
3. 检查结果页包含「对应文本」列；
4. 疑似金额列识别策略（needs_confirmation / treat_as_amount / ignore）、自定义金额列表头关键词与排除关键词均生效。
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from core.check_engine import CheckEngine
from core.models import Severity
from rules.rule_manager import RuleManager
from ui.state import (
    ALIGN_CHOICES,
    COMMON_CN_FONTS,
    COMMON_LATIN_FONTS,
    ORIENT_CHOICES,
    PAPER_CHOICES,
    SUSPECTED_AMOUNT_CHOICES,
    apply_form_dict_to_rule_config,
    rule_config_to_form_dict,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _make_suspected_amount_docx(path: Path) -> Path:
    doc = Document()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r = p.add_run("这是一段用于验证字体规则变更是否生效的宋体正文内容，含数字 2025。")
    r.font.name = "宋体"
    r.font.size = Pt(12)

    tbl = doc.add_table(rows=3, cols=2)
    headers = ["事项", "本期数"]
    for idx, h in enumerate(headers):
        cp = tbl.rows[0].cells[idx].paragraphs[0]
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cr = cp.add_run(h)
        cr.font.name = "宋体"
        cr.font.size = Pt(10.5)

    rows = [
        ("主营业务", "1,234.56"),
        ("其他业务", "2,345.67"),
    ]
    for r_idx, (label, val) in enumerate(rows, start=1):
        p0 = tbl.rows[r_idx].cells[0].paragraphs[0]
        p0.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p0.add_run(label).font.name = "宋体"

        p1 = tbl.rows[r_idx].cells[1].paragraphs[0]
        p1.alignment = WD_ALIGN_PARAGRAPH.LEFT  # 故意左对齐，用于验证按金额列检查时会报 AMT-ALIGN
        p1.add_run(val).font.name = "宋体"

    doc.save(str(path))
    return path


class TestUIAndAmountConfigFixes(unittest.TestCase):
    """5 项优化回归测试。"""

    def test_chinese_choices_and_font_lists(self) -> None:
        for _, label in ALIGN_CHOICES + ORIENT_CHOICES + SUSPECTED_AMOUNT_CHOICES:
            self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in label), f"非中文选项：{label}")
        self.assertIn("宋体", COMMON_CN_FONTS)
        self.assertIn("仿宋_GB2312", COMMON_CN_FONTS)
        self.assertIn("Times New Roman", COMMON_LATIN_FONTS)
        self.assertEqual(dict(ORIENT_CHOICES)["PORTRAIT"], "纵向")
        self.assertEqual(dict(ORIENT_CHOICES)["LANDSCAPE"], "横向")
        self.assertEqual(dict(ALIGN_CHOICES)["JUSTIFY"], "两端对齐")
        self.assertIn("信纸", dict(PAPER_CHOICES)["Letter"])

    def test_modified_font_takes_effect_on_recheck(self) -> None:
        """修改自定义规范的正文字体后重新检查，检查结果必须按新字体变化。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            docx_path = _make_suspected_amount_docx(tmp_dir / "font_recheck.docx")
            rm = RuleManager(custom_dir=tmp_dir / "custom_profiles")
            rm.copy_profile("audit_report_reference", "custom_font_test", "自定义仿宋规范")

            cfg = rm.load_profile("custom_font_test")
            form = rule_config_to_form_dict(cfg)
            form["body_ea_font"] = "仿宋"
            form["body_latin_font"] = "Arial"
            updated = apply_form_dict_to_rule_config(cfg, form)
            self.assertEqual(updated["body"]["font"]["east_asia"], "仿宋")
            self.assertEqual(updated["body"]["font"]["latin"], "Arial")
            self.assertEqual(updated["body"]["font"]["digit_font"], "Arial")
            rm.save_custom_profile("custom_font_test", updated)

            engine = CheckEngine(rule_manager=rm)
            res_default = engine.check_file(docx_path, profile="audit_report_reference")
            res_custom = engine.check_file(docx_path, profile="custom_font_test")

            default_ea_errs = [i for i in res_default.issues if i.rule_id == "FONT-BODY-EA"]
            custom_ea_errs = [i for i in res_custom.issues if i.rule_id == "FONT-BODY-EA"]
            self.assertEqual(len(default_ea_errs), 0)
            self.assertGreaterEqual(len(custom_ea_errs), 1)
            self.assertEqual(custom_ea_errs[0].expected_value, "仿宋")

    def test_suspected_amount_column_policies_and_keywords(self) -> None:
        """验证疑似金额列策略（待确认 / 直接检查 / 忽略）与自定义/排除关键词。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            docx_path = _make_suspected_amount_docx(tmp_dir / "suspected_amt.docx")
            rm = RuleManager(custom_dir=tmp_dir / "custom_profiles")
            engine = CheckEngine(rule_manager=rm)
            base_cfg = rm.load_profile("audit_report_reference")

            # 1. 默认策略 needs_confirmation -> 报 AMT-COL-CONFIRM 且含对应文本
            res_confirm = engine.check_file(docx_path, profile=base_cfg)
            confirm_issues = [i for i in res_confirm.issues if i.rule_id == "AMT-COL-CONFIRM"]
            self.assertEqual(len(confirm_issues), 1)
            self.assertEqual(confirm_issues[0].severity, Severity.NEEDS_CONFIRMATION)
            self.assertIn("本期数", confirm_issues[0].text_snippet)

            # 2. 策略 treat_as_amount -> 直接按金额列检查，报 AMT-ALIGN 错误
            form_treat = rule_config_to_form_dict(base_cfg)
            form_treat["table_amount_suspected_policy"] = "treat_as_amount"
            cfg_treat = apply_form_dict_to_rule_config(base_cfg, form_treat)
            res_treat = engine.check_file(docx_path, profile=cfg_treat)
            self.assertFalse(any(i.rule_id == "AMT-COL-CONFIRM" for i in res_treat.issues))
            self.assertTrue(any(i.rule_id == "AMT-ALIGN" for i in res_treat.issues))

            # 3. 策略 ignore -> 不报待确认也不报金额对齐错误
            form_ign = rule_config_to_form_dict(base_cfg)
            form_ign["table_amount_suspected_policy"] = "ignore"
            cfg_ign = apply_form_dict_to_rule_config(base_cfg, form_ign)
            res_ign = engine.check_file(docx_path, profile=cfg_ign)
            self.assertFalse(any(i.rule_id in ("AMT-COL-CONFIRM", "AMT-ALIGN") for i in res_ign.issues))

            # 4. 将「本期数」加入金额列表头关键词 -> 直接识别为金额列
            form_kw = rule_config_to_form_dict(base_cfg)
            form_kw["table_amount_header_keywords"] = "金额，本期数"
            cfg_kw = apply_form_dict_to_rule_config(base_cfg, form_kw)
            res_kw = engine.check_file(docx_path, profile=cfg_kw)
            self.assertTrue(any(i.rule_id == "AMT-ALIGN" for i in res_kw.issues))

            # 5. 将「本期数」加入排除关键词 -> 即使策略为 treat_as_amount 也跳过
            form_ex = rule_config_to_form_dict(base_cfg)
            form_ex["table_amount_suspected_policy"] = "treat_as_amount"
            form_ex["table_amount_exclude_keywords"] = "本期数"
            cfg_ex = apply_form_dict_to_rule_config(base_cfg, form_ex)
            res_ex = engine.check_file(docx_path, profile=cfg_ex)
            self.assertFalse(any(i.rule_id in ("AMT-COL-CONFIRM", "AMT-ALIGN") for i in res_ex.issues))

    def test_ui_source_has_wheel_guard_chinese_labels_and_text_column(self) -> None:
        """静态校验 UI 源码中的滚轮防护、对应文本列与规范同步逻辑。"""
        rules_src = (PROJECT_ROOT / "ui" / "pages" / "rules_page.py").read_text(encoding="utf-8")
        assembler_src = (PROJECT_ROOT / "ui" / "widgets" / "check_assembler.py").read_text(encoding="utf-8")
        results_src = (PROJECT_ROOT / "ui" / "pages" / "results_page.py").read_text(encoding="utf-8")
        check_src = (PROJECT_ROOT / "ui" / "pages" / "check_page.py").read_text(encoding="utf-8")

        for src in (rules_src, assembler_src, results_src, check_src):
            ast.parse(src)

        # 规范页已精简为纯组装区：滚轮防护与中文标签位于组装器与目录
        self.assertIn("class _NoWheelCombo", assembler_src)
        self.assertIn("event.ignore()", assembler_src)
        catalog_src = (PROJECT_ROOT / "rules" / "check_catalog.py").read_text(encoding="utf-8")
        self.assertIn("疑似金额列识别策略", catalog_src)
        self.assertIn("金额列表头关键词", catalog_src)
        # 关键词项为纯文本框，不是字体下拉
        self.assertIn("path_is_keywords(item.path)", assembler_src)
        self.assertIn("QLineEdit()", assembler_src)
        # 规范页不再有一～五快捷表单
        self.assertNotIn("apply_form_dict_to_rule_config", rules_src)
        self.assertIn("CheckAssembler", rules_src)

        self.assertIn('"对应文本"', results_src)
        self.assertIn("QTableWidget(0, 10)", results_src)
        # 规则编号列已移除；对应文本等列支持右键复制
        self.assertNotIn('"规则编号"', results_src)
        self.assertIn("CustomContextMenu", results_src)
        self.assertIn("复制对应文本", results_src)
        self.assertIn("preferred_profile_id", check_src)


if __name__ == "__main__":
    unittest.main()
