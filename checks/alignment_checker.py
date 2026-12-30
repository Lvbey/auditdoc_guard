"""段落对齐检查模块（SRS 第六章）。

根据段落分类角色（正文、各级标题、报告主标题、日期、落款、表格标题等）执行对齐规范检查；
对于无法确定类型的段落（ParagraphRole.UNKNOWN）或无法确定的对齐方式，标记为待确认而非错误。
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from core.models import (
    AlignmentType,
    CheckIssue,
    IssueCategory,
    ParagraphRole,
    ParsedDocument,
    ResolutionStatus,
    Severity,
    build_paragraph_snippet,
)

ALIGN_CN = {
    "LEFT": "左对齐",
    "CENTER": "居中",
    "RIGHT": "右对齐",
    "JUSTIFY": "两端对齐",
    "DISTRIBUTE": "分散对齐",
    "INDETERMINATE": "无法判断",
}


def normalize_expected_alignments(raw: Any) -> List[str]:
    if isinstance(raw, str):
        return [raw.upper()]
    if isinstance(raw, list):
        return [str(x).upper() for x in raw]
    return []


def format_alignment_cn(codes: List[str]) -> str:
    return "或".join(ALIGN_CN.get(c, c) for c in codes)


class AlignmentChecker:
    """段落对齐方式检查器。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        for para in doc.paragraphs:
            if para.role == ParagraphRole.EMPTY:
                continue

            snippet = build_paragraph_snippet(para)

            if para.role == ParagraphRole.UNKNOWN:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=para.location,
                        category=IssueCategory.ALIGNMENT,
                        check_item="段落类型与对齐",
                        actual_value=ALIGN_CN.get(
                            para.effective_format.alignment.value.value
                            if isinstance(para.effective_format.alignment.value, AlignmentType)
                            else str(para.effective_format.alignment.value),
                            "未知",
                        ),
                        expected_value="需确认段落类型",
                        severity=Severity.NEEDS_CONFIRMATION,
                        rule_id="ALIGN-UNKNOWN-ROLE",
                        suggestion="未能自动判定该短段落类型（标题/正文/落款），请人工确认其对齐方式是否合规。",
                        text_snippet=snippet,
                    )
                )
                continue

            role_cfg = config.get(para.role.value)
            if not isinstance(role_cfg, dict) or "alignment" not in role_cfg:
                continue

            expected_list = normalize_expected_alignments(role_cfg["alignment"])
            if not expected_list:
                continue

            align_rv = para.effective_format.alignment
            if align_rv.status == ResolutionStatus.INDETERMINATE or align_rv.value == AlignmentType.INDETERMINATE:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=para.location,
                        category=IssueCategory.ALIGNMENT,
                        check_item="段落对齐方式",
                        actual_value="无法判断",
                        expected_value=format_alignment_cn(expected_list),
                        severity=Severity.NEEDS_CONFIRMATION,
                        rule_id=f"ALIGN-{para.role.value.upper()}",
                        suggestion="未能从样式继承链可靠解析对齐方式，请人工核对。",
                        text_snippet=snippet,
                    )
                )
                continue

            actual_code = (
                align_rv.value.value
                if isinstance(align_rv.value, AlignmentType)
                else str(align_rv.value).upper()
            )
            if actual_code not in expected_list:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=para.location,
                        category=IssueCategory.ALIGNMENT,
                        check_item="段落对齐方式",
                        actual_value=ALIGN_CN.get(actual_code, actual_code),
                        expected_value=format_alignment_cn(expected_list),
                        severity=Severity.ERROR,
                        rule_id=f"ALIGN-{para.role.value.upper()}",
                        suggestion=f"建议将该段落（{para.role.value}）对齐方式调整为{format_alignment_cn(expected_list)}。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        return issues, passed
