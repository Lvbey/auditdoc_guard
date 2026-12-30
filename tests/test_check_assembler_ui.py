"""检查项自由组装（UI 层）回归测试。

覆盖：
1. 规范管理页只有「检查项组装」区（无一～五快捷表单），按分组渲染全部目录项；
2. 复制/新建规范默认不勾选任何检查项；
3. 关键词类检查项为纯文本框，字体类为可编辑下拉；
4. 勾选/改值 → 保存 → 重新加载后 checks 节与角色配置节一致，检查结果确实生效；
5. 文档检查页按组只读展示，不再有复选框。
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from app.settings import AppSettings
from core.check_engine import CheckEngine
from rules.check_catalog import CATALOG, read_checks
from rules.rule_manager import RuleManager
from tests.generate_samples import generate_all_samples

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _make_docx(path: Path) -> Path:
    doc = Document()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r = p.add_run("这是一段用于验证组装检查项是否生效的宋体正文内容，含数字 2025。")
    r.font.name = "宋体"
    r.font.size = Pt(12)

    tbl = doc.add_table(rows=3, cols=2)
    for idx, h in enumerate(["事项", "金额"]):
        cp = tbl.rows[0].cells[idx].paragraphs[0]
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cr = cp.add_run(h)
        cr.font.name = "宋体"
        cr.font.size = Pt(10.5)
    for r_idx, (label, val) in enumerate([("主营业务", "1,234.56"), ("其他业务", "2,345.67")], start=1):
        p0 = tbl.rows[r_idx].cells[0].paragraphs[0]
        p0.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p0.add_run(label).font.name = "宋体"
        p1 = tbl.rows[r_idx].cells[1].paragraphs[0]
        p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p1.add_run(val).font.name = "宋体"
    doc.save(str(path))
    return path


class _Offscreen:
    def __enter__(self):
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication([])
        return self.app

    def __exit__(self, *a):
        return False


class TestCheckAssemblerUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()

    def _pages(self, td: Path):
        import ui.pages.rules_page as rp_mod
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information = staticmethod(lambda *a, **k: None)
        QMessageBox.warning = staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError(a[2])))
        rp_mod.QInputDialog.getText = staticmethod(lambda *a, **k: ("组装测试规范", True))  # type: ignore

        s = AppSettings(
            db_path=str(td / "h.db"),
            custom_profiles_dir=str(td / "custom"),
            _settings_file=str(td / "s.json"),
        )
        rm = RuleManager(custom_dir=td / "custom")
        from ui.pages.check_page import CheckPage
        from ui.pages.rules_page import RulesPage

        rules_page = RulesPage(rm)
        check_page = CheckPage(CheckEngine(rm), rm, settings=s)
        return rm, rules_page, check_page

    def test_rules_page_only_has_assembler(self) -> None:
        """规范页无快捷表单：一～五区的控件与同步逻辑全部移除，仅保留组装区。"""
        with _Offscreen(), tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm, rules_page, _ = self._pages(td)
            for attr in (
                "cmb_body_ea",
                "spn_body_size",
                "cmb_amt_suspected_policy",
                "edt_amt_header_kws",
                "cmb_paper",
                "_editable_widgets",
            ):
                self.assertFalse(hasattr(rules_page, attr), attr)
            self.assertFalse(hasattr(rules_page, "_collect_form"))
            self.assertFalse(hasattr(rules_page, "_sync_assembler_from_form"))
            # 组装区渲染的项数 == 目录项数
            rendered = sum(len(b._checks) for b in rules_page.assembler._blocks.values())
            self.assertEqual(rendered, len(CATALOG))

    def test_new_profile_starts_with_nothing_selected(self) -> None:
        """复制为自定义规范后默认全不选，但各项保留模板参考值便于勾选后直接采用。"""
        with _Offscreen(), tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm, rules_page, _ = self._pages(td)
            rules_page._on_copy_profile()
            custom_id = rules_page._current_profile_id
            self.assertTrue(rules_page.assembler.isEnabled())
            self.assertEqual(rules_page.assembler.enabled_count(), 0)
            saved = rm.load_profile(custom_id)
            checks = read_checks(saved)
            self.assertFalse(any(s["enabled"] for s in checks.values()))
            # 参考值保留在 checks 节：勾选时控件立即显示模板值
            self.assertTrue(checks["body.font.east_asia"]["value"])
            self.assertEqual(checks["body.font.east_asia"]["enabled"], False)

    def test_keyword_items_are_plain_text_inputs(self) -> None:
        """关键词类检查项是 QLineEdit（不是字体下拉）；字体类仍是可编辑下拉。"""
        from PySide6.QtWidgets import QComboBox, QLineEdit

        with _Offscreen(), tempfile.TemporaryDirectory() as td:
            td = Path(td)
            _, rules_page, _ = self._pages(td)
            editors = {}
            for blk in rules_page.assembler._blocks.values():
                editors.update(blk._editors)

            kw = editors["table.amount.header_keywords"]
            self.assertIsInstance(kw._text, QLineEdit)
            self.assertIsNone(kw._font)
            self.assertIsNone(kw._combo)
            ex = editors["table.amount.exclude_keywords"]
            self.assertIsInstance(ex._text, QLineEdit)

            font = editors["body.font.east_asia"]
            self.assertIsInstance(font._font, QComboBox)
            self.assertTrue(font._font.isEditable())
            self.assertIsNone(font._text)

    def test_assembler_saves_and_drives_check_results(self) -> None:
        with _Offscreen(), tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rm, rules_page, check_page = self._pages(td)
            rules_page._on_copy_profile()
            custom_id = rules_page._current_profile_id

            # 组装：仅保留「正文中文字体 + 金额列中文字体 + 金额列对齐」
            # （勾选时保留控件里的模板参考值，仅覆盖其中两项）
            for iid in ("body.font.east_asia", "table.amount.font.east_asia", "table.amount.alignment"):
                for blk in rules_page.assembler._blocks.values():
                    if iid in blk._checks:
                        cur = blk._editors[iid].value()
                        blk.set_state(iid, True, cur)
            self.assertTrue(rules_page.assembler.collect()["body.font.east_asia"]["value"])
            rules_page.assembler.update_value("body.font.east_asia", "仿宋")
            rules_page.assembler.update_value("table.amount.font.east_asia", "楷体")
            self.assertEqual(rules_page.assembler.enabled_count(), 3)

            rules_page._on_save_profile()
            saved = rm.load_profile(custom_id)
            checks = read_checks(saved)
            self.assertEqual(sum(1 for s in checks.values() if s["enabled"]), 3)
            self.assertEqual(saved["body"]["font"]["east_asia"], "仿宋")
            self.assertEqual(saved["table"]["amount"]["font"]["east_asia"], "楷体")
            # 未勾选的项从角色配置节移除
            self.assertFalse(saved.get("heading1", {}).get("font", {}).get("size_pt"))
            # 禁用的扫描项显式写 False（检查器默认开启）
            self.assertFalse(saved["invisible_chars"]["check_tabs"])

            # 重新选中 -> 组装区回显
            rules_page.reload_list(select_profile_id=custom_id)
            self.assertEqual(rules_page.assembler.enabled_count(), 3)
            self.assertEqual(rules_page.assembler.collect()["body.font.east_asia"]["value"], "仿宋")

            # 检查页按组只读展示：没有复选框树，且摘要来自 checks 节
            check_page.refresh_profiles(preferred_profile_id=custom_id)
            self.assertFalse(hasattr(check_page, "item_tree"))
            self.assertIn("3 项检查", check_page.group_view.lbl_summary.text())

            # 实际检查结果：正文字体按「仿宋」报错，表头字体不再检查
            docx = _make_docx(td / "asm.docx")
            res = CheckEngine(rm).check_file(docx, profile=custom_id, options=_opts_from(check_page))
            body_ea = [i for i in res.issues if i.rule_id == "FONT-BODY-EA"]
            self.assertEqual(len(body_ea), 1)
            self.assertEqual(body_ea[0].expected_value, "仿宋")
            self.assertFalse(any(i.rule_id.startswith("TBL-HEADER") for i in res.issues))
            self.assertFalse(any(i.rule_id == "FONT-BODY-SIZE" for i in res.issues))

    def test_check_page_has_no_checkbox_tree(self) -> None:
        check_src = (PROJECT_ROOT / "ui" / "pages" / "check_page.py").read_text(encoding="utf-8")
        rules_src = (PROJECT_ROOT / "ui" / "pages" / "rules_page.py").read_text(encoding="utf-8")
        ast.parse(check_src)
        ast.parse(rules_src)
        self.assertNotIn("CheckItemTree", check_src)
        self.assertIn("CheckGroupView", check_src)
        self.assertIn("CheckAssembler", rules_src)
        self.assertIn("检查项组装", rules_src)
        self.assertNotIn("apply_form_dict_to_rule_config", rules_src)
        self.assertFalse((PROJECT_ROOT / "ui" / "widgets" / "check_item_tree.py").exists())


def _opts_from(check_page):
    from core.check_engine import CheckOptions

    en = {iid: bool(st.get("enabled")) for iid, st in check_page._current_checks.items()}
    return CheckOptions(enabled_items=en)


if __name__ == "__main__":
    unittest.main()
