"""文档隐藏信息检查模块（SRS 第十一章）。

检查未接受修订、批注、隐藏文字、作者/最后修改者元数据、外部链接、嵌入对象；
严格区分：隐私风险、文档结构风险、提醒事项、格式错误，
绝不将所有隐藏信息一概判定为错误。
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from core.models import (
    CheckIssue,
    ContentArea,
    IssueCategory,
    LocationRef,
    ParsedDocument,
    Severity,
)


class HiddenInfoChecker:
    """文档隐藏信息与隐私/结构风险检查器。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        hi_cfg = config.get("hidden_info", {})
        if not isinstance(hi_cfg, dict):
            hi_cfg = {}

        hi = doc.hidden_info
        doc_loc = LocationRef(area=ContentArea.DOCUMENT)

        # 1. 未接受的修订记录（文档结构风险 -> WARNING）
        if hi_cfg.get("check_revisions", True):
            total_rev = hi.tracked_insertion_count + hi.tracked_deletion_count
            if total_rev > 0:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=doc_loc,
                        category=IssueCategory.HIDDEN_INFO,
                        check_item="未接受的修订记录",
                        actual_value=f"插入 {hi.tracked_insertion_count} 处，删除 {hi.tracked_deletion_count} 处",
                        expected_value="正式定稿无残留修订",
                        severity=Severity.WARNING,
                        rule_id="HID-REVISIONS",
                        suggestion="正式出具报告前，建议在 Word/WPS 中审阅并接受/拒绝所有修订并关闭修订模式。",
                        risk_type="文档结构风险",
                    )
                )
            else:
                passed += 1

        # 2. 文档批注（提醒事项 / 隐私风险 -> WARNING）
        if hi_cfg.get("check_comments", True):
            if hi.comment_count > 0:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=doc_loc,
                        category=IssueCategory.HIDDEN_INFO,
                        check_item="文档批注",
                        actual_value=f"存在 {hi.comment_count} 条批注",
                        expected_value="正式定稿无残留内部批注",
                        severity=Severity.WARNING,
                        rule_id="HID-COMMENTS",
                        suggestion="内部复核批注可能泄露审核过程信息，对外发送前请确认是否删除。",
                        risk_type="隐私风险",
                    )
                )
            else:
                passed += 1

        # 3. 隐藏文字（隐私风险 -> WARNING）
        if hi_cfg.get("check_hidden_text", True):
            if hi.hidden_text_run_count > 0:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=doc_loc,
                        category=IssueCategory.HIDDEN_INFO,
                        check_item="隐藏文字",
                        actual_value=f"存在 {hi.hidden_text_run_count} 处隐藏文字（w:vanish）",
                        expected_value="无非预期的隐藏文字",
                        severity=Severity.WARNING,
                        rule_id="HID-VANISH-TEXT",
                        suggestion="请确认隐藏文字是否为内部草稿或敏感备注，必要时清理。",
                        risk_type="隐私风险",
                    )
                )
            else:
                passed += 1

        # 4. 文档作者与最后修改者属性（隐私风险 -> INFO，绝不判为错误）
        if hi_cfg.get("check_author_metadata", True):
            creator = hi.core_properties.get("creator")
            modifier = hi.core_properties.get("last_modified_by")
            if creator or modifier:
                details = []
                if creator:
                    details.append(f"作者={creator}")
                if modifier:
                    details.append(f"最后修改者={modifier}")
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=doc_loc,
                        category=IssueCategory.HIDDEN_INFO,
                        check_item="文档作者元数据",
                        actual_value="，".join(details),
                        expected_value="对外分发前按需脱敏",
                        severity=Severity.INFO,
                        rule_id="HID-METADATA",
                        suggestion="如需对外发送且要求隐藏编制人员信息，可使用文档检查器清除文档属性。",
                        risk_type="隐私风险",
                    )
                )
            else:
                passed += 1

        # 5. 外部链接（提醒事项 -> INFO）
        if hi_cfg.get("check_external_links", True):
            if hi.external_hyperlink_count > 0:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=doc_loc,
                        category=IssueCategory.HIDDEN_INFO,
                        check_item="外部链接",
                        actual_value=f"存在 {hi.external_hyperlink_count} 个外部超链接",
                        expected_value="确认外部链接安全且必要",
                        severity=Severity.INFO,
                        rule_id="HID-EXTERNAL-LINKS",
                        suggestion="请核对外部超链接是否符合正式报告发布要求。",
                        risk_type="提醒事项",
                    )
                )
            else:
                passed += 1

        # 6. 嵌入对象（文档结构风险 -> INFO）
        if hi_cfg.get("check_embedded_objects", True):
            if hi.embedded_object_count > 0:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=doc_loc,
                        category=IssueCategory.HIDDEN_INFO,
                        check_item="嵌入对象",
                        actual_value=f"存在 {hi.embedded_object_count} 个嵌入对象",
                        expected_value="确认嵌入对象无敏感底稿数据",
                        severity=Severity.INFO,
                        rule_id="HID-EMBEDDED-OBJECTS",
                        suggestion="嵌入的 Excel/OLE 对象可能携带完整底稿数据，对外发送前请核查。",
                        risk_type="文档结构风险",
                    )
                )
            else:
                passed += 1

        return issues, passed
