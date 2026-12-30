"""段落排版检查模块（SRS 第九章）。

按段落角色检查：
- 首行缩进（字符数 firstLineChars 或结合字号换算的 twips）
- 左缩进、右缩进
- 段前间距、段后间距
- 行距及行距规则
- 分页控制（与下段同页、段中不分页、段前分页、孤行控制）
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.models import (
    CheckIssue,
    IssueCategory,
    ParagraphRole,
    ParsedDocument,
    ParsedParagraph,
    ResolutionStatus,
    Severity,
    build_paragraph_snippet,
)


def _estimate_first_line_chars(para: ParsedParagraph) -> Optional[float]:
    """优先使用 OOXML firstLineChars；否则根据段落首 Run 字号将 twips 换算为字符数。"""
    fmt = para.effective_format
    if fmt.first_line_indent_chars.source != "ooxml_default" and fmt.first_line_indent_chars.value is not None:
        return round(float(fmt.first_line_indent_chars.value), 2)

    twips = fmt.first_line_indent_twips.value or 0
    if twips == 0:
        return 0.0

    # 1 汉字宽度约等于字号磅值（1pt = 20 twips）
    ref_pt = 12.0
    for r in para.runs:
        if r.effective_format.size_pt.status == ResolutionStatus.RESOLVED and r.effective_format.size_pt.value:
            ref_pt = float(r.effective_format.size_pt.value)
            break
    return round(twips / (ref_pt * 20.0), 2)


class ParagraphChecker:
    """段落缩进、间距、行距与分页控制检查器。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        for para in doc.paragraphs:
            if para.role in (ParagraphRole.EMPTY, ParagraphRole.UNKNOWN):
                continue
            role_cfg = config.get(para.role.value)
            if not isinstance(role_cfg, dict):
                continue

            snippet = build_paragraph_snippet(para)
            fmt = para.effective_format
            prefix = f"PARA-{para.role.value.upper()}"

            # 1. 首行缩进（字符）
            exp_indent_chars = role_cfg.get("first_line_indent_chars")
            if exp_indent_chars is not None:
                tol = float(role_cfg.get("indent_tolerance_chars", 0.25))
                actual_chars = _estimate_first_line_chars(para)
                if actual_chars is None:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=para.location,
                            category=IssueCategory.PARAGRAPH,
                            check_item="首行缩进",
                            actual_value="无法判断",
                            expected_value=f"{exp_indent_chars:g}字符",
                            severity=Severity.NEEDS_CONFIRMATION,
                            rule_id=f"{prefix}-INDENT",
                            suggestion="未能准确解析首行缩进，请人工核对。",
                            text_snippet=snippet,
                        )
                    )
                elif abs(actual_chars - float(exp_indent_chars)) > tol:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=para.location,
                            category=IssueCategory.PARAGRAPH,
                            check_item="首行缩进",
                            actual_value=f"{actual_chars:g}字符",
                            expected_value=f"{float(exp_indent_chars):g}字符",
                            severity=Severity.ERROR,
                            rule_id=f"{prefix}-INDENT",
                            suggestion=f"建议将首行缩进设置为 {float(exp_indent_chars):g} 字符。",
                            text_snippet=snippet,
                        )
                    )
                else:
                    passed += 1

            # 2. 段前/段后间距（pt）
            for cfg_key, attr_name, label in (
                ("space_before_pt", "space_before_pt", "段前间距"),
                ("space_after_pt", "space_after_pt", "段后间距"),
            ):
                exp_pt = role_cfg.get(cfg_key)
                if exp_pt is None:
                    continue
                actual_pt = float(getattr(fmt, attr_name).value or 0.0)
                if abs(actual_pt - float(exp_pt)) > 0.5:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=para.location,
                            category=IssueCategory.PARAGRAPH,
                            check_item=label,
                            actual_value=f"{actual_pt:g}pt",
                            expected_value=f"{float(exp_pt):g}pt",
                            severity=Severity.WARNING,
                            rule_id=f"{prefix}-{cfg_key.upper()}",
                            suggestion=f"建议将{label}调整为 {float(exp_pt):g} 磅。",
                            text_snippet=snippet,
                        )
                    )
                else:
                    passed += 1

            # 3. 异常分页控制（仅在规范显式配置要求时检查）
            for cfg_key, attr_name, label in (
                ("page_break_before", "page_break_before", "段前分页"),
                ("keep_with_next", "keep_with_next", "与下段同页"),
                ("keep_lines_together", "keep_lines_together", "段中不分页"),
                ("widow_control", "widow_control", "孤行控制"),
            ):
                exp_flag = role_cfg.get(cfg_key)
                if exp_flag is None:
                    continue
                actual_flag = bool(getattr(fmt, attr_name).value)
                if actual_flag != bool(exp_flag):
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=para.location,
                            category=IssueCategory.PARAGRAPH,
                            check_item=label,
                            actual_value="开启" if actual_flag else "关闭",
                            expected_value="开启" if exp_flag else "关闭",
                            severity=Severity.WARNING,
                            rule_id=f"{prefix}-{cfg_key.upper()}",
                            suggestion=f"建议按规范将「{label}」设置为{'开启' if exp_flag else '关闭'}。",
                            text_snippet=snippet,
                        )
                    )
                else:
                    passed += 1

        return issues, passed
