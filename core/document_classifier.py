"""段落类型分类器（SRS 6.3）。

按以下确定性优先级识别段落类型，绝不将所有普通段落无条件识别为正文：
1. 所在内容区域（页眉、页脚、脚注、尾注、文本框、表格内部）。
2. Word 内置/自定义样式名称（Title、Heading 1-3、Caption 等）。
3. 标题编号、表格标题、日期与落款等显式文本结构特征。
4. 段落在文档中的位置（首段居中短标题、末尾日期/落款）。
5. 无法明确归类的短段落标记为 ParagraphRole.UNKNOWN（待确认），由规则决定是否提示。
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

from core.models import AlignmentType, ParagraphRole, ParsedDocument, ParsedParagraph

RE_TABLE_TITLE = re.compile(r"^(表|附表|明细表|汇总表)\s*[\d一二三四五六七八九十]+[\s：:.、-]")
RE_HEADING1 = re.compile(r"^(第[一二三四五六七八九十百\d]+[章节部分]|[一二三四五六七八九十]+、)\s*\S+")
RE_HEADING2 = re.compile(r"^(（[一二三四五六七八九十]+）|\([一二三四五六七八九十]+\)|\d+\.\d+(?!\.\d))\s*\S+")
RE_HEADING3 = re.compile(r"^(\d+\.\d+\.\d+|\d+[、.])\s*\S+")
RE_DATE = re.compile(
    r"^(二[〇零○oO0-9]{3}年[一二三四五六七八九十\d]{1,2}月[一二三四五六七八九十\d]{1,3}日|"
    r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?)$"
)
RE_SIGNATURE = re.compile(
    r".*(会计师事务所|审计局|审计部|审计委员会|财务部|有限公司|有限责任公司|审计组)(?:[（(]盖章[）)])?$"
)

STYLE_NAME_TO_ROLE = {
    "title": ParagraphRole.REPORT_TITLE,
    "标题": ParagraphRole.REPORT_TITLE,
    "heading 1": ParagraphRole.HEADING1,
    "heading1": ParagraphRole.HEADING1,
    "标题 1": ParagraphRole.HEADING1,
    "一级标题": ParagraphRole.HEADING1,
    "heading 2": ParagraphRole.HEADING2,
    "heading2": ParagraphRole.HEADING2,
    "标题 2": ParagraphRole.HEADING2,
    "二级标题": ParagraphRole.HEADING2,
    "heading 3": ParagraphRole.HEADING3,
    "heading3": ParagraphRole.HEADING3,
    "标题 3": ParagraphRole.HEADING3,
    "三级标题": ParagraphRole.HEADING3,
    "caption": ParagraphRole.TABLE_TITLE,
    "题注": ParagraphRole.TABLE_TITLE,
    "header": ParagraphRole.HEADER,
    "页眉": ParagraphRole.HEADER,
    "footer": ParagraphRole.FOOTER,
    "页脚": ParagraphRole.FOOTER,
}


class DocumentClassifier:
    """确定性段落角色分类器。"""

    def classify_document(
        self, doc: ParsedDocument, config: Optional[Dict[str, Any]] = None
    ) -> None:
        cls_cfg = (config or {}).get("classification", {})
        unknown_policy = cls_cfg.get("unknown_paragraph_policy", "needs_confirmation")

        total_body = len(doc.paragraphs)
        for idx, para in enumerate(doc.paragraphs):
            para.role = self.classify_body_paragraph(
                para, index=idx, total=total_body, unknown_policy=unknown_policy
            )

        for para in doc.header_paragraphs:
            para.role = ParagraphRole.EMPTY if not para.text.strip() else ParagraphRole.HEADER
        for para in doc.footer_paragraphs:
            para.role = ParagraphRole.EMPTY if not para.text.strip() else ParagraphRole.FOOTER
        for para in doc.footnote_paragraphs:
            para.role = ParagraphRole.EMPTY if not para.text.strip() else ParagraphRole.FOOTNOTE
        for para in doc.endnote_paragraphs:
            para.role = ParagraphRole.EMPTY if not para.text.strip() else ParagraphRole.ENDNOTE
        for para in doc.textbox_paragraphs:
            para.role = ParagraphRole.EMPTY if not para.text.strip() else ParagraphRole.TEXTBOX

        for tbl in doc.iter_all_tables():
            for row in tbl.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        if not para.text.strip():
                            para.role = ParagraphRole.EMPTY
                        elif row.is_header or row.row_index == 1:
                            para.role = ParagraphRole.TABLE_HEADER
                        else:
                            para.role = ParagraphRole.TABLE_TEXT

    def classify_body_paragraph(
        self,
        para: ParsedParagraph,
        index: int = 0,
        total: int = 1,
        unknown_policy: str = "needs_confirmation",
    ) -> ParagraphRole:
        text = para.text.strip()
        if not text:
            return ParagraphRole.EMPTY

        for raw_name in (para.style_name, para.style_id):
            if raw_name:
                key = raw_name.strip().lower()
                if key in STYLE_NAME_TO_ROLE:
                    return STYLE_NAME_TO_ROLE[key]
                compact = key.replace(" ", "")
                if compact in STYLE_NAME_TO_ROLE:
                    return STYLE_NAME_TO_ROLE[compact]

        if RE_TABLE_TITLE.match(text) and len(text) <= 60:
            return ParagraphRole.TABLE_TITLE

        if index <= 2 and len(text) <= 40:
            if (
                any(k in text for k in ("审计报告", "财务报告", "专项报告", "工作报告"))
                and not text.endswith(("。", "；", "："))
            ):
                return ParagraphRole.REPORT_TITLE

        if len(text) <= 30 and RE_DATE.match(text):
            return ParagraphRole.DATE
        if len(text) <= 40 and index >= max(0, total - 5) and RE_SIGNATURE.match(text):
            return ParagraphRole.SIGNATURE

        if len(text) <= 45 and not text.endswith("。"):
            if RE_HEADING1.match(text):
                return ParagraphRole.HEADING1
            if RE_HEADING2.match(text):
                return ParagraphRole.HEADING2
            if RE_HEADING3.match(text):
                return ParagraphRole.HEADING3

        has_sentence_punct = any(p in text for p in ("。", "，", "；", "：", ".", ","))
        has_body_layout = (
            para.effective_format.alignment.value == AlignmentType.JUSTIFY
            or (para.effective_format.first_line_indent_chars.value or 0) > 0
            or (para.effective_format.first_line_indent_twips.value or 0) > 0
        )
        if len(text) >= 20 or has_sentence_punct or has_body_layout:
            return ParagraphRole.BODY

        if unknown_policy == "body":
            return ParagraphRole.BODY
        return ParagraphRole.UNKNOWN
