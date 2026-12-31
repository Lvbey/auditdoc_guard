"""示例：Python 插件（需要自定义逻辑时使用）。

使用方法：把本文件复制到插件目录（默认 ~/.auditdoc_guard/plugins/），重启软件。

与声明式规则的区别：Python 插件可以访问完整的 ParsedDocument 结构（段落、表格、
run 级字体等），适合声明式正则表达不了的检查。

必须定义：
    PLUGIN  — 元数据字典（见下方注释）
可选定义：
    check(doc, config) -> (issues: List[CheckIssue], passed: int)

可用 API：
    from core.models import CheckIssue, IssueCategory, LocationRef, Severity, ContentArea
    doc.paragraphs            正文段落列表（每个有 .text / .location）
    doc.iter_all_paragraphs() 全文段落（含表格、页眉页脚、脚注）
    doc.iter_all_tables()     全部表格（含嵌套）
    config                    当前规范 YAML（dict），可读自己声明的 path 开关
"""

from __future__ import annotations

from typing import Any, Dict, Tuple

from core.models import CheckIssue, IssueCategory, ParsedDocument, Severity

PLUGIN = {
    "id": "example.pylen",
    "name": "示例·超长段落（Python）",
    "version": "1.0",
    "description": "演示 Python 插件写法：正文段落超过 N 字即提示。阈值在规范 YAML example.max_paragraph_chars 中配置。",
    "module": "paragraph",
    "items": [
        {
            "id": "example.pylen.long_para",
            "label": "示例·超长段落",
            "group": "plugin",
            "rule_id": "EX-LONG-PARA",
            "path": ["example", "max_paragraph_chars"],
            "value_kind": "number",   # flag(仅开关) | bool | number | int | text | choice
            "unit": "字",
            "default": 800,
            "description": "正文段落超过阈值字数时提示拆分。启用后在规范页填入阈值。",
        }
    ],
}


def check(doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[list, int]:
    issues = []
    passed = 0
    cfg = config.get("example") if isinstance(config, dict) else None
    limit = cfg.get("max_paragraph_chars") if isinstance(cfg, dict) else None
    # path 有值即视为启用；无值则不执行（保守）
    if not isinstance(limit, (int, float)) or limit <= 0:
        return issues, 0
    checks = config.get("checks")
    enabled = True
    if isinstance(checks, list):
        for e in checks:
            if isinstance(e, dict) and e.get("id") == "example.pylen.long_para":
                enabled = bool(e.get("enabled", False))
    if not enabled:
        return issues, 0

    for para in doc.paragraphs:
        n = len(para.text.strip())
        if not n:
            continue
        if n > limit:
            issues.append(
                CheckIssue(
                    issue_id=0,
                    file_name=doc.file_name,
                    location=para.location,
                    category=IssueCategory.PARAGRAPH,
                    check_item="示例·超长段落",
                    actual_value=f"段落长度 {n} 字",
                    expected_value=f"不超过 {limit} 字",
                    severity=Severity.INFO,
                    rule_id="EX-LONG-PARA",
                    suggestion="段落过长，建议拆分或改用列表 / 表格呈现。",
                    text_snippet=para.text[:40],
                )
            )
        else:
            passed += 1
    return issues, passed
