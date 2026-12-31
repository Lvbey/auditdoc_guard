"""插件扩展机制回归测试。

覆盖：
1. Python 插件 / YAML 规则插件的加载与元数据校验；
2. 目录项动态注入：进入全局目录、组装器可见、与内置冲突被拒；
3. 引擎执行：勾选即报、未勾选不报、坏插件不影响内置检查；
4. 规范保存 / 重载往返含插件项（含数值型 value_kind）。
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

from docx import Document

from core.check_engine import CheckEngine
from rules.check_catalog import (
    CATALOG_BY_GROUP,
    CATALOG_BY_ID,
    plugin_items,
    register_plugin_items,
    unregister_plugin_items,
)
from rules.check_items import ITEMS_BY_MODULE
from rules.rule_manager import RuleManager
from tests.generate_samples import generate_all_samples

RULES_YAML = dedent(
    """
    plugin:
      id: t.rules
      name: 测试规则包
      items:
        - id: t.rules.todo
          label: 测试·待办
          group: plugin
          rule_id: T-TODO
          path: [t, check_todo]
          default: false
        - id: t.rules.old
          label: 测试·旧年份
          group: paragraph
          rule_id: T-OLD
          path: [t, check_old]
          default: false
    rules:
      - item: t.rules.todo
        scope: body
        pattern: 'TODO|待补充'
        severity: warning
        suggestion: 发现「{m}」请处理
      - item: t.rules.old
        scope: body
        pattern: '2020年'
        severity: info
    """
)

PY_PLUGIN = dedent(
    '''
    from core.models import CheckIssue, IssueCategory, Severity
    PLUGIN = {
        "id": "t.py",
        "name": "测试Python插件",
        "items": [{
            "id": "t.py.limit", "label": "测试·阈值", "group": "plugin",
            "rule_id": "T-LIMIT", "path": ["t", "limit"],
            "value_kind": "number", "unit": "字", "default": 10,
        }],
    }
    def check(doc, config):
        cfg = config.get("t") or {}
        limit = cfg.get("limit")
        checks = config.get("checks") or []
        enabled = next((bool(e.get("enabled")) for e in checks if isinstance(e, dict) and e.get("id") == "t.py.limit"), False)
        if not enabled or not isinstance(limit, (int, float)):
            return [], 0
        out = []
        for p in doc.paragraphs:
            if len(p.text) > limit:
                out.append(CheckIssue(issue_id=0, file_name=doc.file_name, location=p.location,
                    category=IssueCategory.PARAGRAPH, check_item="测试·阈值", actual_value=f"{len(p.text)} 字",
                    expected_value=f"<={limit}", severity=Severity.INFO, rule_id="T-LIMIT",
                    suggestion="拆分", text_snippet=p.text[:20]))
        return out, 0
    '''
)

BAD_PLUGIN = "PLUGIN = {'id': 'bad', 'items': [{'id': 'wrong.prefix', 'label': 'x', 'rule_id': 'B'}]}\n"


def _fresh_engine(td: Path, plugins_dir: Path) -> CheckEngine:
    """每次用干净的全局目录状态构建引擎。"""
    unregister_plugin_items()
    import rules.plugins as P

    orig = P.get_plugins_dir
    P.get_plugins_dir = lambda: plugins_dir
    try:
        rm = RuleManager(custom_dir=td / "custom")
        return CheckEngine(rm)
    finally:
        P.get_plugins_dir = orig


class TestPluginLoading(unittest.TestCase):
    def setUp(self) -> None:
        unregister_plugin_items()

    def tearDown(self) -> None:
        unregister_plugin_items()

    def test_load_python_and_rules(self) -> None:
        from rules.plugins import load_plugins

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "a.rules.yaml").write_text(RULES_YAML, encoding="utf-8")
            (td / "b.py").write_text(PY_PLUGIN, encoding="utf-8")
            plugins, errors = load_plugins(td)
            self.assertEqual(errors, [])
            by_id = {p.plugin_id: p for p in plugins}
            self.assertEqual(set(by_id), {"t.rules", "t.py"})
            self.assertEqual(by_id["t.rules"].kind, "rules")
            self.assertEqual(by_id["t.py"].kind, "python")
            self.assertTrue(callable(by_id["t.py"].check))
            self.assertEqual(by_id["t.py"].items[0].value_kind, "number")
            self.assertEqual(by_id["t.py"].items[0].default_value, 10)

    def test_bad_plugins_report_errors_without_crashing(self) -> None:
        from rules.plugins import load_plugins

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "bad1.py").write_text(BAD_PLUGIN, encoding="utf-8")  # id 前缀不匹配
            (td / "bad2.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")  # 执行即抛
            (td / "bad3.rules.yaml").write_text("plugin: {id: x}\nrules: []\n", encoding="utf-8")  # 缺 items
            (td / "good.rules.yaml").write_text(RULES_YAML, encoding="utf-8")
            plugins, errors = load_plugins(td)
            self.assertEqual([p.plugin_id for p in plugins], ["t.rules"])
            self.assertEqual(len(errors), 3)
            self.assertTrue(any("前缀" in e or "开头" in e for e in errors))
            self.assertTrue(any("boom" in e for e in errors))

    def test_value_kind_validation(self) -> None:
        from rules.plugins import load_plugins

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bad = dedent(
                """
                plugin:
                  id: t.rules
                  items:
                    - id: t.rules.todo
                      label: x
                      rule_id: T
                      value_kind: weird
                rules:
                  - item: t.rules.todo
                    scope: body
                    pattern: 'a'
                """
            )
            (td / "x.rules.yaml").write_text(bad, encoding="utf-8")
            _, errors = load_plugins(td)
            self.assertEqual(len(errors), 1)
            self.assertIn("value_kind", errors[0])


class TestCatalogInjection(unittest.TestCase):
    def tearDown(self) -> None:
        unregister_plugin_items()

    def test_register_and_conflict(self) -> None:
        from rules.check_catalog import CATALOG
        from rules.plugins import load_plugins

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "r.rules.yaml").write_text(RULES_YAML, encoding="utf-8")
            plugins, _ = load_plugins(td)
            items = [it for p in plugins for it in p.items]
            rejected = register_plugin_items(items)
            self.assertEqual(rejected, [])
            self.assertIn("t.rules.todo", CATALOG_BY_ID)
            self.assertIn("t.rules.old", CATALOG_BY_ID)
            self.assertTrue(any(i.item_id == "t.rules.todo" for i in CATALOG_BY_GROUP["plugin"]))
            self.assertTrue(any(i.item_id == "t.rules.old" for i in CATALOG_BY_GROUP["paragraph"]))
            # 兼容层镜像同步
            self.assertTrue(any(i.item_id == "t.rules.todo" for i in ITEMS_BY_MODULE["plugin"]))
            # 与内置冲突被拒
            builtin = CATALOG[0]
            self.assertEqual(register_plugin_items([builtin]), [builtin.item_id])
            # 二次注册同 ID 被拒
            self.assertEqual(register_plugin_items(items), ["t.rules.todo", "t.rules.old"])
            unregister_plugin_items()
            self.assertNotIn("t.rules.todo", CATALOG_BY_ID)
            self.assertEqual(plugin_items(), [])


class TestEngineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate_all_samples()

    def tearDown(self) -> None:
        unregister_plugin_items()

    def _docx(self, path: Path, paragraphs) -> Path:
        doc = Document()
        for text in paragraphs:
            doc.add_paragraph(text)
        doc.save(str(path))
        return path

    def test_plugin_items_follow_profile_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pdir = td / "plugins"
            pdir.mkdir()
            (pdir / "r.rules.yaml").write_text(RULES_YAML, encoding="utf-8")
            (pdir / "p.py").write_text(PY_PLUGIN, encoding="utf-8")
            eng = _fresh_engine(td, pdir)
            self.assertEqual(eng.plugin_errors, [])

            rm = eng.rule_manager
            rm.copy_profile("audit_report_reference", "c_plug", "插件规范")
            cfg = rm.load_profile("c_plug")
            from rules.check_catalog import read_checks, write_checks

            checks = read_checks(cfg)
            self.assertIn("t.rules.todo", checks)
            self.assertIn("t.py.limit", checks)

            # 未勾选：不报
            docx = self._docx(td / "a.docx", ["TODO 待补充", "2020年 旧数据", "超过十个字的一个段落"])
            res = eng.check_file(docx, profile="c_plug")
            self.assertFalse(any(i.rule_id.startswith(("T-", "PLUGIN")) for i in res.issues))

            # 勾选 todo + limit（阈值 5）；old 不勾
            checks["t.rules.todo"] = {"enabled": True, "value": True}
            checks["t.py.limit"] = {"enabled": True, "value": 5}
            write_checks(cfg, checks)
            rm.save_custom_profile("c_plug", cfg)
            self.assertTrue(cfg["t"]["check_todo"])
            self.assertFalse(cfg["t"]["check_old"])
            self.assertEqual(cfg["t"]["limit"], 5)

            res = eng.check_file(docx, profile="c_plug")
            ids = {i.rule_id for i in res.issues}
            self.assertIn("T-TODO", ids)
            self.assertIn("T-LIMIT", ids)
            self.assertNotIn("T-OLD", ids)  # 未勾选不报
            todo = next(i for i in res.issues if i.rule_id == "T-TODO")
            self.assertIn("TODO", todo.suggestion)

    def test_broken_python_plugin_does_not_break_builtin_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pdir = td / "plugins"
            pdir.mkdir()
            (pdir / "boom.py").write_text(
                "from core.models import CheckIssue\n"
                "PLUGIN = {'id': 'boom', 'items': [{'id': 'boom.x', 'label': '爆炸', 'rule_id': 'BOOM', 'path': ['boom', 'on']}]}\n"
                "def check(doc, config):\n    raise RuntimeError('插件内部炸了')\n",
                encoding="utf-8",
            )
            eng = _fresh_engine(td, pdir)
            docx = self._docx(td / "b.docx", ["宋体正文" * 5])
            # 启用爆炸插件（path 写 True）
            rm = eng.rule_manager
            rm.copy_profile("audit_report_reference", "c_boom", "爆炸规范")
            cfg = rm.load_profile("c_boom")
            cfg["boom"] = {"on": True}
            checks = cfg.setdefault("checks", [])
            if isinstance(checks, list):
                checks.append({"id": "boom.x", "enabled": True})
            rm.save_custom_profile("c_boom", cfg)
            res = eng.check_file(docx, profile="c_boom")
            self.assertTrue(any(i.rule_id == "PLUGIN-ERROR" for i in res.issues))
            # 内置检查照常产出
            self.assertTrue(any(not i.rule_id.startswith(("T-", "PLUGIN", "BOOM")) for i in res.issues))


if __name__ == "__main__":
    unittest.main()
