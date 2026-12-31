"""检查项目录（可自由组装）注册表、迁移与引擎过滤单元测试。"""

import copy
import tempfile
import unittest
from pathlib import Path

from core.check_engine import CheckEngine, CheckOptions
from rules.check_catalog import (
    CATALOG,
    CATALOG_BY_GROUP,
    LEGACY_TO_CATALOG,
    checks_summary,
    default_checks,
    empty_checks,
    enabled_rule_filter,
    format_item_value,
    legacy_enabled_map_to_checks,
    merge_checks_with_config,
    read_checks,
    sync_checks_from_config,
    validate_checks,
    write_checks,
)
from rules.check_items import (
    CHECK_ITEMS,
    CHECK_MODULES,
    ITEMS_BY_MODULE,
    apply_enabled_map_to_config,
    default_enabled_map,
    describe_all_values,
    describe_item_value,
    extract_enabled_map,
    filter_issues_by_enabled,
    find_item_for_rule,
    item_matches_rule,
    module_enabled,
    set_module_enabled,
    sync_legacy_bool_keys,
)
from rules.rule_manager import RuleManager
from rules.rule_validator import RuleValidator
from tests.generate_samples import SAMPLES_DIR, generate_all_samples


def _ids(prefix: str):
    return [it.item_id for it in CATALOG if it.item_id.startswith(prefix)]


class TestCatalogRegistry(unittest.TestCase):
    def test_catalog_is_complete_and_grouped(self):
        self.assertGreater(len(CATALOG), 150)
        self.assertEqual(len(CATALOG_BY_GROUP), len(CHECK_MODULES))
        for group, items in CATALOG_BY_GROUP.items():
            if group == "plugin":
                continue  # 插件组动态注入，无插件时为空
            self.assertTrue(items, f"分组 {group} 为空")
        ids = [it.item_id for it in CATALOG]
        self.assertEqual(len(ids), len(set(ids)), "目录项 ID 必须唯一")
        # 用户提到的典型组装项均存在
        for iid in (
            "body.font.east_asia",
            "table.header.font.east_asia",
            "table.amount.font.east_asia",
            "table.amount.alignment",
            "body.alignment",
            "page.paper_size",
        ):
            self.assertIn(iid, ids)

    def test_every_rule_id_has_exactly_one_owner(self):
        engine = CheckEngine()
        all_rids = set()
        for name in (
            "sample_audit_full",
            "sample_invisible_chars",
            "sample_edge_cases",
            "sample_tables",
        ):
            res = engine.check_file(SAMPLES_DIR / f"{name}.docx", profile="audit_report_reference")
            all_rids |= {i.rule_id for i in res.issues}
        self.assertGreater(len(all_rids), 20)
        for rid in all_rids:
            owners = [it.item_id for it in CHECK_ITEMS if item_matches_rule(it, rid)]
            # AMT-FONT-* 同时属于金额列多个字体属性以外的项不会重叠；要求唯一归属
            self.assertEqual(len(owners), 1, f"rule_id {rid} 归属应为唯一，实际：{owners}")

    def test_no_ambiguity_between_font_suffix_and_page_rules(self):
        page_paper = next(it for it in CHECK_ITEMS if it.item_id == "page.paper_size")
        body_size = next(it for it in CHECK_ITEMS if it.item_id == "body.font.size_pt")
        tbl_header_size = next(it for it in CHECK_ITEMS if it.item_id == "table.header.font.size_pt")
        self.assertTrue(item_matches_rule(page_paper, "PAGE-PAPER-SIZE"))
        self.assertFalse(item_matches_rule(body_size, "PAGE-PAPER-SIZE"))
        self.assertTrue(item_matches_rule(tbl_header_size, "TBL-HEADER-FONT-SIZE"))
        self.assertFalse(item_matches_rule(body_size, "TBL-HEADER-FONT-SIZE"))
        amt_size = next(it for it in CHECK_ITEMS if it.item_id == "table.amount.font.size_pt")
        self.assertTrue(item_matches_rule(amt_size, "AMT-FONT-SIZE"))
        self.assertTrue(item_matches_rule(body_size, "FONT-BODY-SIZE"))

    def test_consecutive_space_prefix_match(self):
        inv = next(it for it in CHECK_ITEMS if it.item_id == "inv.consecutive")
        self.assertTrue(item_matches_rule(inv, "INV-U+0020×3"))
        self.assertTrue(item_matches_rule(inv, "INV-U+0020×23"))
        self.assertFalse(item_matches_rule(inv, "INV-U+002F"))
        self.assertEqual(find_item_for_rule("INV-U+0020×3").item_id, "inv.consecutive")

    def test_module_toggle_helpers(self):
        en = default_enabled_map()
        for m in ITEMS_BY_MODULE:
            if m == "plugin":
                continue  # 插件组动态，无插件时为空
            self.assertTrue(module_enabled(en, m), m)
        set_module_enabled(en, "font", False)
        self.assertFalse(module_enabled(en, "font"))
        self.assertTrue(module_enabled(en, "page"))

    def test_legacy_to_catalog_mapping_covers_every_item(self):
        covered = {iid for ids in LEGACY_TO_CATALOG.values() for iid in ids}
        # 仅关键词与容差项无旧子项对应（旧版不可单独配置）
        uncovered = {it.item_id for it in CATALOG} - covered
        self.assertEqual(
            uncovered,
            {"table.amount.header_keywords", "table.amount.exclude_keywords", "page.margin_tolerance_mm"},
        )


class TestChecksRoundTrip(unittest.TestCase):
    """checks 节读写、旧规范迁移与底层配置同步。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = RuleManager().load_profile("audit_report_reference")

    def test_builtin_profile_migrates_to_checks(self):
        checks = merge_checks_with_config(self.cfg)
        enabled = {iid for iid, st in checks.items() if st.get("enabled")}
        # 内置参考模板的核心组装项全部识别为启用
        for iid in (
            "body.font.east_asia",
            "body.font.size_pt",
            "heading1.font.east_asia",
            "table.header.font.east_asia",
            "table.amount.font.east_asia",
            "table.amount.alignment",
            "table.amount.decimal_places",
            "body.alignment",
            "body.first_line_indent_chars",
            "page.paper_size",
            "inv.listed",
            "inv.tabs",
            "hidden.revisions",
        ):
            self.assertIn(iid, enabled, f"{iid} 应从内置规范迁移为启用")
        # 未在规范中配置的项应为禁用
        self.assertNotIn("signature.font.size_pt", enabled)
        self.assertNotIn("heading3.font.italic", enabled)
        # 检查器默认开启的扫描项（无显式键）迁移后也应启用
        self.assertIn("align.unknown_role", enabled)

    def test_write_then_read_round_trip(self):
        cfg = {"profile": {"name": "t", "version": "1"}}
        checks = empty_checks()
        checks["body.font.east_asia"] = {"enabled": True, "value": "仿宋"}
        checks["body.font.size_pt"] = {"enabled": True, "value": 14}
        checks["table.header.font.east_asia"] = {"enabled": True, "value": "黑体"}
        checks["table.amount.font.east_asia"] = {"enabled": True, "value": "楷体"}
        checks["inv.tabs"] = {"enabled": False, "value": None}
        checks["table.amount.header_keywords"] = {"enabled": True, "value": "金额，合计"}
        write_checks(cfg, checks)

        self.assertEqual(cfg["body"]["font"]["east_asia"], "仿宋")
        self.assertEqual(cfg["body"]["font"]["size_pt"], 14)
        self.assertEqual(cfg["table"]["header"]["font"]["east_asia"], "黑体")
        self.assertEqual(cfg["table"]["amount"]["font"]["east_asia"], "楷体")
        self.assertFalse(cfg["invisible_chars"]["check_tabs"])
        self.assertEqual(cfg["table"]["amount"]["header_keywords"], ["金额", "合计"])
        self.assertTrue(RuleValidator().validate(cfg).valid)

        back = read_checks(cfg)
        self.assertTrue(back["body.font.east_asia"]["enabled"])
        self.assertEqual(back["body.font.east_asia"]["value"], "仿宋")
        self.assertFalse(back["inv.tabs"]["enabled"])
        self.assertEqual(back["table.amount.header_keywords"]["value"], ["金额", "合计"])

    def test_disabling_removes_value_from_role_config(self):
        cfg = copy.deepcopy(self.cfg)
        checks = merge_checks_with_config(cfg)
        self.assertTrue(checks["body.font.size_pt"]["enabled"])
        checks["body.font.size_pt"] = {"enabled": False, "value": None}
        write_checks(cfg, checks)
        self.assertNotIn("size_pt", cfg["body"]["font"])
        self.assertFalse(read_checks(cfg)["body.font.size_pt"]["enabled"])

    def test_legacy_check_items_section_migrates(self):
        cfg = copy.deepcopy(self.cfg)
        cfg.pop("checks", None)
        cfg["check_items"] = {"font_size": False, "inv_tabs": False}
        en = extract_enabled_map(cfg)
        self.assertFalse(en["body.font.size_pt"])
        self.assertFalse(en["heading1.font.size_pt"])
        self.assertFalse(en["table.amount.font.size_pt"])
        self.assertTrue(en["body.font.east_asia"])
        self.assertFalse(en["inv.tabs"])
        self.assertTrue(en["inv.fullwidth"])

    def test_sync_legacy_bool_keys_writes_flags(self):
        cfg = {"invisible_chars": {}, "hidden_info": {}, "page": {}}
        checks = sync_checks_from_config(cfg)
        checks["inv.tabs"] = {"enabled": False, "value": None}
        checks["hidden.comments"] = {"enabled": False, "value": None}
        checks["page.section_diff"] = {"enabled": False, "value": None}
        checks["hidden.revisions"] = {"enabled": True, "value": None}
        apply_enabled_map_to_config(cfg, {k: v["enabled"] for k, v in checks.items()})
        sync_legacy_bool_keys(cfg)
        self.assertFalse(cfg["invisible_chars"]["check_tabs"])
        self.assertTrue(cfg["hidden_info"]["check_revisions"])
        self.assertFalse(cfg["hidden_info"]["check_comments"])
        self.assertFalse(cfg["page"]["check_section_differences"])

    def test_apply_enabled_map_preserves_values(self):
        cfg = copy.deepcopy(self.cfg)
        before = cfg["body"]["font"]["east_asia"]
        en = extract_enabled_map(cfg)
        en["inv.tabs"] = False
        apply_enabled_map_to_config(cfg, en)
        self.assertEqual(cfg["body"]["font"]["east_asia"], before)
        self.assertFalse(cfg["invisible_chars"]["check_tabs"])

    def test_validate_checks(self):
        checks = empty_checks()
        checks["body.font.size_pt"] = {"enabled": True, "value": 12}
        checks["table.amount.decimal_places"] = {"enabled": True, "value": 2}
        checks["body.alignment"] = {"enabled": True, "value": "JUSTIFY"}
        self.assertEqual(validate_checks(checks), [])
        checks["body.font.size_pt"] = {"enabled": True, "value": "abc"}
        checks["table.amount.decimal_places"] = {"enabled": True, "value": 9}
        checks["body.alignment"] = {"enabled": True, "value": "DIAGONAL"}
        errs = validate_checks(checks)
        self.assertEqual(len(errs), 3)

    def test_enabled_rule_filter_and_summary(self):
        checks = default_checks()
        self.assertIsNone(enabled_rule_filter(checks))  # 全部启用无需过滤
        checks["body.font.size_pt"] = {"enabled": False, "value": None}
        f = enabled_rule_filter(checks)
        self.assertTrue(f("FONT-BODY-SIZE"))
        self.assertFalse(f("FONT-BODY-EA"))
        self.assertFalse(f("FONT-HEADING1-SIZE"))

        summary = checks_summary(checks)
        group_label = dict(CHECK_MODULES)["font"]
        self.assertIn(group_label, [dict(CHECK_MODULES)[g] for g in summary])
        labels = [lbl for lbl, _ in summary["font"]]
        self.assertIn("正文中文字体", labels)
        self.assertNotIn("正文字号", labels)
        # 禁用项不出现在汇总中
        checks["body.font.east_asia"] = {"enabled": False, "value": None}
        self.assertNotIn("正文中文字体", [lbl for lbl, _ in checks_summary(checks)["font"]])

    def test_format_item_value(self):
        it = next(x for x in CATALOG if x.item_id == "body.alignment")
        self.assertEqual(format_item_value(it, "JUSTIFY"), "两端对齐")
        size = next(x for x in CATALOG if x.item_id == "body.font.size_pt")
        self.assertEqual(format_item_value(size, 12), "12pt")
        bold = next(x for x in CATALOG if x.item_id == "body.font.bold")
        self.assertEqual(format_item_value(bold, True), "加粗")
        inv = next(x for x in CATALOG if x.item_id == "inv.tabs")
        self.assertEqual(format_item_value(inv, None), "检查")

    def test_describe_values_from_profile(self):
        vals = describe_all_values(self.cfg)
        for it in CHECK_ITEMS:
            self.assertIn(it.item_id, vals)
        self.assertEqual(vals["body.font.size_pt"], "12pt")
        self.assertEqual(vals["body.font.east_asia"], "宋体")
        self.assertEqual(vals["table.amount.alignment"], "右对齐")
        self.assertEqual(vals["page.paper_size"], "A4（210×297mm）")
        self.assertEqual(describe_item_value({}, "body.font.size_pt"), "—")
        self.assertEqual(describe_item_value(self.cfg, "not_exist"), "—")


class TestEngineFineGrainedFiltering(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()
        cls.engine = CheckEngine()

    def test_disabling_item_removes_only_its_issues(self):
        base = self.engine.check_file(SAMPLES_DIR / "sample_audit_full.docx", profile="audit_report_reference")
        checks = merge_checks_from_profile("audit_report_reference")
        checks["body.font.size_pt"] = {"enabled": False, "value": None}
        en = {k: v["enabled"] for k, v in checks.items()}
        res = self.engine.check_file(
            SAMPLES_DIR / "sample_audit_full.docx",
            profile="audit_report_reference",
            options=CheckOptions(enabled_items=en),
        )
        self.assertFalse(any(i.rule_id == "FONT-BODY-SIZE" for i in res.issues))
        self.assertTrue(any(i.rule_id == "FONT-BODY-BOLD" or i.rule_id.endswith("-BOLD") for i in res.issues))
        self.assertLess(len(res.issues), len(base.issues))
        self.assertTrue(any("跳过" in p for p in res.parse_limitations))
        self.assertEqual([i.issue_id for i in res.issues], list(range(1, len(res.issues) + 1)))

    def test_disabling_all_sizes_via_group(self):
        checks = merge_checks_from_profile("audit_report_reference")
        for iid in _ids("body.font.size_pt") + _ids("heading1.font.size_pt") + _ids("table."):
            if iid.endswith(".size_pt"):
                checks[iid] = {"enabled": False, "value": None}
        en = {k: v["enabled"] for k, v in checks.items()}
        res = self.engine.check_file(
            SAMPLES_DIR / "sample_audit_full.docx",
            profile="audit_report_reference",
            options=CheckOptions(enabled_items=en),
        )
        self.assertFalse(any(i.rule_id.endswith("-SIZE") for i in res.issues))

    def test_all_items_disabled_yields_no_issues(self):
        en = {k: False for k in default_enabled_map()}
        res = self.engine.check_file(
            SAMPLES_DIR / "sample_audit_full.docx",
            profile="audit_report_reference",
            options=CheckOptions(enabled_items=en),
        )
        self.assertEqual(res.issues, [])
        self.assertEqual(res.statistics.passed_check_count, 0)

    def test_legacy_module_switch_still_works(self):
        res = self.engine.check_file(
            SAMPLES_DIR / "sample_audit_full.docx",
            profile="audit_report_reference",
            options=CheckOptions(check_font=False),
        )
        self.assertFalse(any(i.rule_id.startswith("FONT-") for i in res.issues))

    def test_profile_persisted_checks_respected(self):
        with tempfile.TemporaryDirectory() as td:
            rm = RuleManager(custom_dir=Path(td))
            rm.copy_profile("audit_report_reference", "custom_no_size", "无字号检查")
            cfg = rm.load_profile("custom_no_size")
            checks = merge_checks_with_config(cfg)
            checks["body.font.size_pt"] = {"enabled": False, "value": None}
            write_checks(cfg, checks)
            rm.save_custom_profile("custom_no_size", cfg)

            self.assertFalse(extract_enabled_map(rm.load_profile("custom_no_size"))["body.font.size_pt"])

            res = CheckEngine(rm).check_file(
                SAMPLES_DIR / "sample_audit_full.docx",
                profile="custom_no_size",
                options=CheckOptions(enabled_items=extract_enabled_map(rm.load_profile("custom_no_size"))),
            )
            self.assertFalse(any(i.rule_id == "FONT-BODY-SIZE" for i in res.issues))

    def test_disabling_inv_listed_hides_zero_width(self):
        checks = merge_checks_from_profile("audit_report_reference")
        checks["inv.listed"] = {"enabled": False, "value": None}
        en = {k: v["enabled"] for k, v in checks.items()}
        res = self.engine.check_file(
            SAMPLES_DIR / "sample_invisible_chars.docx",
            profile="audit_report_reference",
            options=CheckOptions(enabled_items=en),
        )
        self.assertFalse(any(i.rule_id.startswith("INV-U+200B") for i in res.issues))


def merge_checks_from_profile(profile_id: str):
    from rules.rule_manager import RuleManager as _RM

    return merge_checks_with_config(_RM().load_profile(profile_id))


if __name__ == "__main__":
    unittest.main()
