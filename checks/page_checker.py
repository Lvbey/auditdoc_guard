"""页面格式检查模块（SRS 第十章）。

检查：
- 纸张大小（支持 A4 等常见规格）
- 页面方向（纵向 PORTRAIT / 横向 LANDSCAPE）
- 上/下/左/右边距（支持公差）
- 页眉距离、页脚距离
- 不同节的页面设置差异（支持为不同节配置独立规范）
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from core.models import (
    CheckIssue,
    ContentArea,
    IssueCategory,
    LocationRef,
    ParsedDocument,
    ParsedSection,
    Severity,
)

ORIENT_CN = {"PORTRAIT": "纵向", "LANDSCAPE": "横向"}


class PageChecker:
    """页面设置与多节差异检查器。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        page_cfg = config.get("page")
        if not isinstance(page_cfg, dict) or not doc.sections:
            return issues, passed

        tol_mm = float(page_cfg.get("margin_tolerance_mm", 2.0))
        section_overrides = page_cfg.get("sections", {})  # 可选按节号覆盖规范，如 {2: {"orientation": "LANDSCAPE"}}

        for sec in doc.sections:
            eff_cfg = dict(page_cfg)
            if isinstance(section_overrides, dict):
                ov = section_overrides.get(sec.section_index) or section_overrides.get(str(sec.section_index))
                if isinstance(ov, dict):
                    eff_cfg.update(ov)

            loc = LocationRef(area=ContentArea.PAGE, section_index=sec.section_index)

            # 1. 纸张大小
            exp_paper = eff_cfg.get("paper_size")
            if exp_paper:
                if sec.paper_size_name == "UNKNOWN":
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=loc,
                            category=IssueCategory.PAGE,
                            check_item="纸张大小",
                            actual_value="无法判断",
                            expected_value=str(exp_paper),
                            severity=Severity.NEEDS_CONFIRMATION,
                            rule_id="PAGE-PAPER-SIZE",
                            suggestion="未能读取该节的纸张尺寸，请人工核对。",
                        )
                    )
                elif sec.paper_size_name.upper() != str(exp_paper).upper():
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=loc,
                            category=IssueCategory.PAGE,
                            check_item="纸张大小",
                            actual_value=sec.paper_size_name,
                            expected_value=str(exp_paper),
                            severity=Severity.ERROR,
                            rule_id="PAGE-PAPER-SIZE",
                            suggestion=f"建议将第 {sec.section_index} 节纸张大小调整为 {exp_paper}。",
                        )
                    )
                else:
                    passed += 1

            # 2. 页面方向
            exp_orient = eff_cfg.get("orientation")
            if exp_orient:
                exp_o = str(exp_orient).upper()
                if sec.orientation != exp_o:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=loc,
                            category=IssueCategory.PAGE,
                            check_item="页面方向",
                            actual_value=ORIENT_CN.get(sec.orientation, sec.orientation),
                            expected_value=ORIENT_CN.get(exp_o, exp_o),
                            severity=Severity.ERROR,
                            rule_id="PAGE-ORIENTATION",
                            suggestion=f"建议将第 {sec.section_index} 节页面方向调整为{ORIENT_CN.get(exp_o, exp_o)}。",
                        )
                    )
                else:
                    passed += 1

            # 3. 页边距与页眉页脚距离
            margin_fields = (
                ("margin_top_mm", "margin_top_mm", "上边距"),
                ("margin_bottom_mm", "margin_bottom_mm", "下边距"),
                ("margin_left_mm", "margin_left_mm", "左边距"),
                ("margin_right_mm", "margin_right_mm", "右边距"),
                ("header_distance_mm", "header_distance_mm", "页眉距离"),
                ("footer_distance_mm", "footer_distance_mm", "页脚距离"),
            )
            for cfg_key, attr, label in margin_fields:
                exp_val = eff_cfg.get(cfg_key)
                if exp_val is None:
                    continue
                actual_val = getattr(sec, attr)
                if actual_val is None:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=loc,
                            category=IssueCategory.PAGE,
                            check_item=label,
                            actual_value="未设置",
                            expected_value=f"{float(exp_val):.1f}mm",
                            severity=Severity.NEEDS_CONFIRMATION,
                            rule_id=f"PAGE-{cfg_key.upper()}",
                            suggestion=f"未读取到该节的{label}，请人工核对。",
                        )
                    )
                elif abs(actual_val - float(exp_val)) > tol_mm:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=loc,
                            category=IssueCategory.PAGE,
                            check_item=label,
                            actual_value=f"{actual_val:.1f}mm",
                            expected_value=f"{float(exp_val):.1f}mm（±{tol_mm:g}mm）",
                            severity=Severity.WARNING,
                            rule_id=f"PAGE-{cfg_key.upper()}",
                            suggestion=f"建议将第 {sec.section_index} 节{label}调整为 {float(exp_val):.1f}mm。",
                        )
                    )
                else:
                    passed += 1

        # 4. 检测多节页面设置差异（SRS 10）
        if page_cfg.get("check_section_differences", True) and len(doc.sections) > 1:
            base = doc.sections[0]
            for other in doc.sections[1:]:
                diffs = self._compare_sections(base, other)
                if diffs:
                    issues.append(
                        CheckIssue(
                            issue_id=0,
                            file_name=doc.file_name,
                            location=LocationRef(area=ContentArea.PAGE, section_index=other.section_index),
                            category=IssueCategory.PAGE,
                            check_item="分节页面差异",
                            actual_value="、".join(diffs),
                            expected_value="与第1节保持一致（或已确认合理分节）",
                            severity=Severity.INFO,
                            rule_id="PAGE-SECTION-DIFF",
                            suggestion="文档存在多节且页面设置不同，请确认是否为宽表横向排版等合理分节。",
                        )
                    )

        return issues, passed

    @staticmethod
    def _compare_sections(s1: ParsedSection, s2: ParsedSection) -> List[str]:
        diffs: List[str] = []
        if s1.paper_size_name != s2.paper_size_name:
            diffs.append(f"纸张({s1.paper_size_name}->{s2.paper_size_name})")
        if s1.orientation != s2.orientation:
            diffs.append(f"方向({s1.orientation}->{s2.orientation})")
        return diffs
