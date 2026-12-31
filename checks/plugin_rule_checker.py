"""声明式插件规则引擎（执行 ``*.rules.yaml`` 中的规则）。

规则文件由 ``rules.plugins`` 加载为 ``LoadedPlugin``（kind == "rules"），本引擎把所有
已加载规则插件的规则汇总执行。每条规则：

    item:       <目录项 id>            对应 plugin.items 中的 id，决定启用状态与配置路径
    scope:      paragraph | cell | body   扫描范围
    pattern:    <正则>                  匹配文本（Python re 语法）
    severity:   error | warning | info   缺省 warning
    label:      <问题名称>              缺省用目录项 label
    expected:   <期望值文案>
    suggestion: <建议文案>              可用 {m} 占位（匹配到的文本）

scope 说明：
    paragraph  — 全文段落（含表格单元格、页眉页脚、脚注）
    cell       — 仅表格单元格段落
    body       — 仅正文段落（不含表格 / 页眉页脚 / 脚注）

规则只在对应目录项被启用时执行；配置路径若存在则读取为开关（真值启用）。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.models import (
    CheckIssue,
    IssueCategory,
    ParsedDocument,
    ParsedParagraph,
    Severity,
)
from rules.plugins import PLUGIN_GROUP, LoadedPlugin

_SEV_MAP = {
    "error": Severity.ERROR,
    "warning": Severity.WARNING,
    "warn": Severity.WARNING,
    "info": Severity.INFO,
    "needs_confirmation": Severity.NEEDS_CONFIRMATION,
}
_CAT_MAP = {
    "paragraph": IssueCategory.PARAGRAPH,
    "cell": IssueCategory.TABLE,
    "body": IssueCategory.PARAGRAPH,
}


class _Compiled:
    __slots__ = ("item_id", "rule_id", "label", "scope", "regex", "severity", "expected", "suggestion", "path")

    def __init__(self, plugin: LoadedPlugin, raw: Dict[str, Any]):
        self.item_id = str(raw.get("item", "")).strip()
        self.scope = str(raw.get("scope", "paragraph")).strip().lower()
        if self.scope not in _CAT_MAP:
            raise ValueError(f"规则「{self.item_id}」scope 无效：{self.scope}")
        pat = raw.get("pattern")
        if not pat:
            raise ValueError(f"规则「{self.item_id}」缺少 pattern")
        self.regex = re.compile(str(pat))
        sev = str(raw.get("severity", "warning")).strip().lower()
        self.severity = _SEV_MAP.get(sev, Severity.WARNING)
        item = next((it for it in plugin.items if it.item_id == self.item_id), None)
        if item is None:
            raise ValueError(f"规则引用的 item「{self.item_id}」不在 plugin.items 中")
        self.rule_id = item.rule_patterns[0]
        self.label = str(raw.get("label") or item.label)
        self.expected = str(raw.get("expected", "符合规范要求"))
        self.suggestion = str(raw.get("suggestion", "请按规范修改。"))
        self.path = item.path


def _iter_paragraphs(doc: ParsedDocument, scope: str):
    if scope == "paragraph":
        yield from doc.iter_all_paragraphs()
    elif scope == "cell":
        for tbl in doc.iter_all_tables():
            for row in tbl.rows:
                for cell in row.cells:
                    if cell.is_merged_continuation:
                        continue
                    yield from cell.paragraphs
    else:  # body
        yield from doc.paragraphs


def _dig(cfg: Dict[str, Any], path: Tuple[str, ...]) -> Any:
    node: Any = cfg
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _enabled(item_id: str, compiled: _Compiled, config: Dict[str, Any], enabled_items: Optional[Dict[str, bool]]) -> bool:
    # 1. 规范 checks 节 / 引擎细粒度开关优先
    if enabled_items is not None and item_id in enabled_items:
        return bool(enabled_items[item_id])
    # 2. 配置路径开关（若插件声明了 path）
    if compiled.path:
        return bool(_dig(config, compiled.path))
    # 3. 无 path 且未被 checks 显式管理：不执行（保守，避免误报）
    checks = config.get("checks") if isinstance(config, dict) else None
    if isinstance(checks, list):
        for entry in checks:
            if isinstance(entry, dict) and entry.get("id") == item_id:
                return bool(entry.get("enabled", False))
    if isinstance(checks, dict):
        st = checks.get(item_id)
        if isinstance(st, dict):
            return bool(st.get("enabled", False))
    return False


class PluginRuleChecker:
    """执行所有声明式规则插件的检查器。"""

    def __init__(self, plugins: Optional[List[LoadedPlugin]] = None):
        self._compiled: List[Tuple[LoadedPlugin, _Compiled]] = []
        self._errors: List[str] = []
        self.set_plugins(plugins or [])

    def set_plugins(self, plugins: List[LoadedPlugin]) -> None:
        self._compiled = []
        self._errors = []
        for plugin in plugins:
            if plugin.kind != "rules":
                continue
            for idx, raw in enumerate(plugin.rules):
                try:
                    if not isinstance(raw, dict):
                        raise ValueError("规则必须为映射")
                    self._compiled.append((plugin, _Compiled(plugin, raw)))
                except Exception as exc:  # noqa: BLE001
                    self._errors.append(f"[{plugin.source.name}] rules[{idx}] {exc}")

    @property
    def errors(self) -> List[str]:
        return list(self._errors)

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        # 引擎会在调用后按 enabled_items 过滤；这里按 checks 节 / 配置路径判断是否执行
        return self._run(doc, config, None)

    def check_with_items(self, doc: ParsedDocument, config: Dict[str, Any], enabled_items: Dict[str, bool]) -> Tuple[List[CheckIssue], int]:
        return self._run(doc, config, enabled_items)

    def _run(
        self,
        doc: ParsedDocument,
        config: Dict[str, Any],
        enabled_items: Optional[Dict[str, bool]],
    ) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0
        for plugin, c in self._compiled:
            if not _enabled(c.item_id, c, config, enabled_items):
                continue
            for para in _iter_paragraphs(doc, c.scope):
                text = para.text
                if not text:
                    continue
                m = c.regex.search(text)
                if not m:
                    continue
                hit = m.group(0)
                pos = m.start()
                ctx_start = max(0, pos - 12)
                ctx_end = min(len(text), pos + len(hit) + 12)
                suggestion = c.suggestion.replace("{m}", hit)
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=para.location,
                        category=_CAT_MAP[c.scope],
                        check_item=c.label,
                        actual_value=f"命中「{hit[:30]}」",
                        expected_value=c.expected,
                        severity=c.severity,
                        rule_id=c.rule_id,
                        suggestion=suggestion,
                        text_snippet=text[ctx_start:ctx_end][:48],
                    )
                )
        return issues, passed
