"""AuditDoc Guard 核心数据模型（阶段一 + 阶段二）。

定义：
1. DOCX/OOXML 解析结果（段落、表格、节/页面设置、样式继承、不可见字符）。
2. 统一检查结果数据结构（CheckIssue、CheckStatistics、DocumentCheckResult），
   严格对齐 SRS 第 13 章字段要求，所有结果均可追溯至具体结构位置且不伪造页码。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class ResolutionStatus(str, Enum):
    """有效格式属性的解析确定性状态（遵循 SRS 5.4 / 16.4 / 21.14）。"""

    RESOLVED = "resolved"
    INDETERMINATE = "indeterminate"


class AlignmentType(str, Enum):
    """段落对齐方式枚举（SRS 6.1）。"""

    LEFT = "LEFT"
    CENTER = "CENTER"
    RIGHT = "RIGHT"
    JUSTIFY = "JUSTIFY"
    DISTRIBUTE = "DISTRIBUTE"
    INDETERMINATE = "INDETERMINATE"


class ContentArea(str, Enum):
    """文档内容区域枚举（用于精确定位与追溯）。"""

    BODY = "正文"
    TABLE = "表格"
    HEADER = "页眉"
    FOOTER = "页脚"
    FOOTNOTE = "脚注"
    ENDNOTE = "尾注"
    TEXTBOX = "文本框"
    PAGE = "页面设置"
    DOCUMENT = "文档全局"


class ParagraphRole(str, Enum):
    """段落语义/版式角色分类（SRS 6.2 / 6.3）。"""

    REPORT_TITLE = "report_title"
    HEADING1 = "heading1"
    HEADING2 = "heading2"
    HEADING3 = "heading3"
    BODY = "body"
    DATE = "date"
    SIGNATURE = "signature"
    TABLE_TITLE = "table_title"
    TABLE_HEADER = "table_header"
    TABLE_TEXT = "table_text"
    TABLE_AMOUNT = "table_amount"
    HEADER = "header"
    FOOTER = "footer"
    FOOTNOTE = "footnote"
    ENDNOTE = "endnote"
    TEXTBOX = "textbox"
    EMPTY = "empty"
    UNKNOWN = "unknown"


class TableColumnType(str, Enum):
    """表格列类型识别枚举（SRS 7.3）。"""

    SERIAL = "serial"
    TEXT = "text"
    AMOUNT = "amount"
    QUANTITY = "quantity"
    DATE = "date"
    RATIO = "ratio"
    UNKNOWN = "unknown"


class Severity(str, Enum):
    """检查问题严重程度（SRS 13.1 / 13.2 / 21.14）。"""

    ERROR = "错误"
    WARNING = "警告"
    NEEDS_CONFIRMATION = "待确认"
    INFO = "提示"


class IssueCategory(str, Enum):
    """检查问题分类（对齐 SRS 第 14.1 报告分表与第 13.3 筛选）。"""

    FONT = "字体"
    ALIGNMENT = "对齐"
    PARAGRAPH = "段落排版"
    TABLE = "表格"
    AMOUNT = "金额列"
    INVISIBLE_CHAR = "不可见字符"
    PAGE = "页面格式"
    HIDDEN_INFO = "隐藏信息"


@dataclass
class ResolvedValue:
    """带来源与确定性状态的解析值。"""

    value: Any = None
    status: ResolutionStatus = ResolutionStatus.INDETERMINATE
    source: str = "unknown"

    def to_dict(self) -> Dict[str, Any]:
        val = self.value.value if isinstance(self.value, Enum) else self.value
        return {
            "value": val,
            "status": self.status.value,
            "source": self.source,
        }


@dataclass
class EffectiveRunFormat:
    """字符级（Run）有效格式解析结果（SRS 第五章 / 16.4）。"""

    east_asia_font: ResolvedValue = field(default_factory=ResolvedValue)
    latin_font: ResolvedValue = field(default_factory=ResolvedValue)
    cs_font: ResolvedValue = field(default_factory=ResolvedValue)
    size_pt: ResolvedValue = field(default_factory=ResolvedValue)
    size_cn_name: Optional[str] = None
    bold: ResolvedValue = field(default_factory=ResolvedValue)
    italic: ResolvedValue = field(default_factory=ResolvedValue)
    underline: ResolvedValue = field(default_factory=ResolvedValue)
    color_rgb: ResolvedValue = field(default_factory=ResolvedValue)
    strike: ResolvedValue = field(default_factory=ResolvedValue)
    char_spacing_pt: ResolvedValue = field(default_factory=ResolvedValue)
    hidden: ResolvedValue = field(default_factory=ResolvedValue)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "east_asia_font": self.east_asia_font.to_dict(),
            "latin_font": self.latin_font.to_dict(),
            "cs_font": self.cs_font.to_dict(),
            "size_pt": self.size_pt.to_dict(),
            "size_cn_name": self.size_cn_name,
            "bold": self.bold.to_dict(),
            "italic": self.italic.to_dict(),
            "underline": self.underline.to_dict(),
            "color_rgb": self.color_rgb.to_dict(),
            "strike": self.strike.to_dict(),
            "char_spacing_pt": self.char_spacing_pt.to_dict(),
            "hidden": self.hidden.to_dict(),
        }


@dataclass
class EffectiveParagraphFormat:
    """段落级有效格式解析结果（SRS 第六章 / 第九章 / 16.4）。"""

    alignment: ResolvedValue = field(default_factory=ResolvedValue)
    first_line_indent_twips: ResolvedValue = field(default_factory=ResolvedValue)
    first_line_indent_chars: ResolvedValue = field(default_factory=ResolvedValue)
    left_indent_twips: ResolvedValue = field(default_factory=ResolvedValue)
    right_indent_twips: ResolvedValue = field(default_factory=ResolvedValue)
    space_before_pt: ResolvedValue = field(default_factory=ResolvedValue)
    space_after_pt: ResolvedValue = field(default_factory=ResolvedValue)
    line_spacing: ResolvedValue = field(default_factory=ResolvedValue)
    line_spacing_rule: ResolvedValue = field(default_factory=ResolvedValue)
    keep_with_next: ResolvedValue = field(default_factory=ResolvedValue)
    keep_lines_together: ResolvedValue = field(default_factory=ResolvedValue)
    page_break_before: ResolvedValue = field(default_factory=ResolvedValue)
    widow_control: ResolvedValue = field(default_factory=ResolvedValue)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "alignment": self.alignment.to_dict(),
            "first_line_indent_twips": self.first_line_indent_twips.to_dict(),
            "first_line_indent_chars": self.first_line_indent_chars.to_dict(),
            "left_indent_twips": self.left_indent_twips.to_dict(),
            "right_indent_twips": self.right_indent_twips.to_dict(),
            "space_before_pt": self.space_before_pt.to_dict(),
            "space_after_pt": self.space_after_pt.to_dict(),
            "line_spacing": self.line_spacing.to_dict(),
            "line_spacing_rule": self.line_spacing_rule.to_dict(),
            "keep_with_next": self.keep_with_next.to_dict(),
            "keep_lines_together": self.keep_lines_together.to_dict(),
            "page_break_before": self.page_break_before.to_dict(),
            "widow_control": self.widow_control.to_dict(),
        }


@dataclass
class LocationRef:
    """可追溯的结构化定位信息（不伪造页码，SRS 2.3 / 13.4 / 23.11）。"""

    area: ContentArea
    paragraph_index: Optional[int] = None
    table_index: Optional[int] = None
    row_index: Optional[int] = None
    col_index: Optional[int] = None
    section_index: Optional[int] = None
    part_name: Optional[str] = None
    note_id: Optional[str] = None
    nested_table_path: Optional[str] = None
    page_number: Optional[int] = None

    def format_position(self) -> str:
        parts = [self.area.value]
        if self.section_index is not None:
            parts.append(f"第{self.section_index}节")
        if self.part_name and self.area in (ContentArea.HEADER, ContentArea.FOOTER):
            parts.append(f"({self.part_name.split('/')[-1]})")
        if self.note_id is not None:
            parts.append(f"编号{self.note_id}")
        if self.nested_table_path:
            parts.append(self.nested_table_path)
        elif self.table_index is not None:
            parts.append(f"表格{self.table_index}")
        if self.row_index is not None and self.col_index is not None:
            parts.append(f"第{self.row_index}行第{self.col_index}列")
        if self.paragraph_index is not None:
            parts.append(f"段落{self.paragraph_index}")
        return " ".join(parts)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "area": self.area.value,
            "position_text": self.format_position(),
            "paragraph_index": self.paragraph_index,
            "table_index": self.table_index,
            "row_index": self.row_index,
            "col_index": self.col_index,
            "section_index": self.section_index,
            "part_name": self.part_name,
            "note_id": self.note_id,
            "nested_table_path": self.nested_table_path,
            "page_number": self.page_number,
        }

    def locate_hint(self) -> str:
        """给出在 Word 中快速找到该位置的 Humans 可操作指引。"""
        a = self.area
        if a == ContentArea.BODY:
            # 表格内段落 area 可能为 BODY 但带表格坐标，此时按单元格指引，避免误报为正文段落
            if self.table_index is not None:
                hint = f"正文中第 {self.table_index} 个表格"
                if self.row_index is not None and self.col_index is not None:
                    hint += f"，第 {self.row_index} 行第 {self.col_index} 列单元格"
                return hint
            if self.paragraph_index is not None:
                return (
                    f"正文第 {self.paragraph_index} 个段落（Word 中可用 Ctrl+H 搜索下方文本定位；"
                    f"段落序号从文档第一个空行算起，含空行）"
                )
            return "正文区域"
        if a == ContentArea.TABLE:
            base = f"正文中第 {self.table_index} 个表格"
            if self.row_index is not None and self.col_index is not None:
                return f"{base}，第 {self.row_index} 行第 {self.col_index} 列单元格"
            return base
        if a in (ContentArea.HEADER, ContentArea.FOOTER):
            part = self.part_name.split("/")[-1] if self.part_name else ""
            return f"{'页眉' if a == ContentArea.HEADER else '页脚'}区域（{part}），双击页面顶部/底部进入编辑后查找"
        if a == ContentArea.FOOTNOTE:
            return f"脚注编号 {self.note_id or '?'}（页面底部注释区）"
        if a == ContentArea.ENDNOTE:
            return f"尾注编号 {self.note_id or '?'}（文档末尾注释区）"
        if a == ContentArea.TEXTBOX:
            return f"文本框内第 {self.paragraph_index} 段（需点击文本框进入编辑）"
        return a.value


@dataclass
class ParsedRun:
    """解析后的文本片段（Run）。"""

    run_index: int
    text: str
    char_style_id: Optional[str] = None
    raw_rpr: Dict[str, Any] = field(default_factory=dict)
    effective_format: EffectiveRunFormat = field(default_factory=EffectiveRunFormat)
    is_tracked_insertion: bool = False
    is_tracked_deletion: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_index": self.run_index,
            "text_length": len(self.text),
            "char_style_id": self.char_style_id,
            "effective_format": self.effective_format.to_dict(),
            "is_tracked_insertion": self.is_tracked_insertion,
            "is_tracked_deletion": self.is_tracked_deletion,
        }


@dataclass
class ParsedParagraph:
    """解析后的段落对象。"""

    location: LocationRef
    text: str
    style_id: Optional[str] = None
    style_name: Optional[str] = None
    num_id: Optional[str] = None
    ilvl: Optional[int] = None
    raw_ppr: Dict[str, Any] = field(default_factory=dict)
    effective_format: EffectiveParagraphFormat = field(default_factory=EffectiveParagraphFormat)
    runs: List[ParsedRun] = field(default_factory=list)
    table_style_id: Optional[str] = None
    role: ParagraphRole = ParagraphRole.UNKNOWN

    def to_dict(self) -> Dict[str, Any]:
        return {
            "location": self.location.to_dict(),
            "role": self.role.value,
            "text_preview": self.text[:60] + ("..." if len(self.text) > 60 else ""),
            "style_id": self.style_id,
            "style_name": self.style_name,
            "num_id": self.num_id,
            "ilvl": self.ilvl,
            "effective_format": self.effective_format.to_dict(),
            "run_count": len(self.runs),
        }


def build_paragraph_snippet(para: ParsedParagraph, max_len: int = 40) -> str:
    """构造带定位信息的段落文本片段，方便用户在原文中直接核对。"""
    preview = para.text.strip()[:max_len]
    if not preview:
        preview = "（空段落）"
    role = para.role.value if para.role else "unknown"
    return f"{preview} ｜ 角色：{role}"


@dataclass
class ParsedCell:
    """解析后的表格单元格（含合并单元格信息，SRS 7.1 / 7.4）。"""

    row_index: int
    col_index: int
    grid_span: int = 1
    v_merge: Optional[str] = None
    is_merged_continuation: bool = False
    vertical_alignment: Optional[str] = None
    shading_fill: Optional[str] = None
    paragraphs: List[ParsedParagraph] = field(default_factory=list)
    nested_tables: List["ParsedTable"] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.paragraphs)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_index": self.row_index,
            "col_index": self.col_index,
            "grid_span": self.grid_span,
            "v_merge": self.v_merge,
            "is_merged_continuation": self.is_merged_continuation,
            "vertical_alignment": self.vertical_alignment,
            "shading_fill": self.shading_fill,
            "paragraph_count": len(self.paragraphs),
            "nested_table_count": len(self.nested_tables),
        }


@dataclass
class ParsedRow:
    """解析后的表格行。"""

    row_index: int
    is_header: bool = False
    cells: List[ParsedCell] = field(default_factory=list)


@dataclass
class ParsedTable:
    """解析后的表格对象（支持嵌套表格与合并单元格）。"""

    table_index: int
    area: ContentArea = ContentArea.BODY
    part_name: Optional[str] = None
    style_id: Optional[str] = None
    nested_path: Optional[str] = None
    rows: List[ParsedRow] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def max_col_count(self) -> int:
        if not self.rows:
            return 0
        return max(
            (sum(c.grid_span for c in row.cells) for row in self.rows),
            default=0,
        )

    @property
    def has_merged_cells(self) -> bool:
        return any(
            c.grid_span > 1 or c.v_merge is not None
            for row in self.rows
            for c in row.cells
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "table_index": self.table_index,
            "area": self.area.value,
            "style_id": self.style_id,
            "nested_path": self.nested_path,
            "row_count": self.row_count,
            "max_col_count": self.max_col_count,
            "has_merged_cells": self.has_merged_cells,
            "header_rows": [r.row_index for r in self.rows if r.is_header],
        }


@dataclass
class ParsedSection:
    """文档分节页面设置（SRS 第十章）。"""

    section_index: int
    page_width_mm: Optional[float] = None
    page_height_mm: Optional[float] = None
    paper_size_name: str = "UNKNOWN"
    orientation: str = "PORTRAIT"  # PORTRAIT | LANDSCAPE
    margin_top_mm: Optional[float] = None
    margin_bottom_mm: Optional[float] = None
    margin_left_mm: Optional[float] = None
    margin_right_mm: Optional[float] = None
    header_distance_mm: Optional[float] = None
    footer_distance_mm: Optional[float] = None
    section_break_type: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "section_index": self.section_index,
            "page_width_mm": self.page_width_mm,
            "page_height_mm": self.page_height_mm,
            "paper_size_name": self.paper_size_name,
            "orientation": self.orientation,
            "margin_top_mm": self.margin_top_mm,
            "margin_bottom_mm": self.margin_bottom_mm,
            "margin_left_mm": self.margin_left_mm,
            "margin_right_mm": self.margin_right_mm,
            "header_distance_mm": self.header_distance_mm,
            "footer_distance_mm": self.footer_distance_mm,
            "section_break_type": self.section_break_type,
        }


@dataclass
class HiddenInfoSummary:
    """文档隐藏信息与修订统计（SRS 第十一章）。"""

    comment_count: int = 0
    tracked_insertion_count: int = 0
    tracked_deletion_count: int = 0
    hidden_text_run_count: int = 0
    external_hyperlink_count: int = 0
    embedded_object_count: int = 0
    core_properties: Dict[str, Optional[str]] = field(default_factory=dict)


@dataclass
class InvisibleCharFinding:
    """不可见字符扫描发现记录（SRS 8.4）。"""

    file_name: str
    location: LocationRef
    char_name: str
    unicode_code: str
    raw_char: str
    char_offset: int
    context_before: str
    context_after: str
    highlighted_context: str
    category: str
    suggestion: str = "人工确认后清理"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_name": self.file_name,
            "position": self.location.format_position(),
            "location": self.location.to_dict(),
            "char_name": self.char_name,
            "unicode_code": self.unicode_code,
            "char_offset": self.char_offset,
            "highlighted_context": self.highlighted_context,
            "category": self.category,
            "suggestion": self.suggestion,
        }


@dataclass
class CheckIssue:
    """统一检查结果问题记录（SRS 13.2）。"""

    issue_id: int
    file_name: str
    location: LocationRef
    category: IssueCategory
    check_item: str
    actual_value: str
    expected_value: str
    severity: Severity
    rule_id: str
    suggestion: str
    text_snippet: str = ""
    risk_type: Optional[str] = None  # 格式错误 | 隐私风险 | 文档结构风险 | 提醒事项

    @property
    def page_number(self) -> Optional[int]:
        return self.location.page_number

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "file_name": self.file_name,
            "page_number": self.page_number,
            "position": self.location.format_position(),
            "location": self.location.to_dict(),
            "category": self.category.value,
            "check_item": self.check_item,
            "actual_value": self.actual_value,
            "expected_value": self.expected_value,
            "severity": self.severity.value,
            "rule_id": self.rule_id,
            "suggestion": self.suggestion,
            "text_snippet": self.text_snippet,
            "risk_type": self.risk_type,
        }


@dataclass
class CheckStatistics:
    """检查结果统计数据（SRS 13.1）。"""

    file_count: int = 1
    paragraph_count: int = 0
    table_count: int = 0
    cell_count: int = 0
    char_count: int = 0
    error_count: int = 0
    warning_count: int = 0
    needs_confirmation_count: int = 0
    info_count: int = 0
    passed_check_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_count": self.file_count,
            "paragraph_count": self.paragraph_count,
            "table_count": self.table_count,
            "cell_count": self.cell_count,
            "char_count": self.char_count,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "needs_confirmation_count": self.needs_confirmation_count,
            "info_count": self.info_count,
            "passed_check_count": self.passed_check_count,
        }


@dataclass
class DocumentCheckResult:
    """单文档完整检查结果封装。"""

    file_name: str
    file_path: str
    sha256: str = ""
    profile_name: str = ""
    profile_version: str = ""
    status: str = "ok"  # ok | error
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    statistics: CheckStatistics = field(default_factory=CheckStatistics)
    issues: List[CheckIssue] = field(default_factory=list)
    parse_limitations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_name": self.file_name,
            "file_path": self.file_path,
            "sha256": self.sha256,
            "profile_name": self.profile_name,
            "profile_version": self.profile_version,
            "status": self.status,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "statistics": self.statistics.to_dict(),
            "issues": [i.to_dict() for i in self.issues],
            "parse_limitations": self.parse_limitations,
        }


@dataclass
class ParsedDocument:
    """完整的 DOCX 解析结果模型。"""

    file_path: str
    file_name: str
    file_size_bytes: int
    sha256: str
    paragraphs: List[ParsedParagraph] = field(default_factory=list)
    tables: List[ParsedTable] = field(default_factory=list)
    sections: List[ParsedSection] = field(default_factory=list)
    header_paragraphs: List[ParsedParagraph] = field(default_factory=list)
    header_tables: List[ParsedTable] = field(default_factory=list)
    footer_paragraphs: List[ParsedParagraph] = field(default_factory=list)
    footer_tables: List[ParsedTable] = field(default_factory=list)
    footnote_paragraphs: List[ParsedParagraph] = field(default_factory=list)
    endnote_paragraphs: List[ParsedParagraph] = field(default_factory=list)
    textbox_paragraphs: List[ParsedParagraph] = field(default_factory=list)
    present_ooxml_parts: List[str] = field(default_factory=list)
    hidden_info: HiddenInfoSummary = field(default_factory=HiddenInfoSummary)
    parse_limitations: List[str] = field(default_factory=list)

    def iter_all_paragraphs(self):
        """遍历文档中所有已解析区域的段落（含嵌套表格单元格段落）。"""
        yield from self.paragraphs
        for tbl in self.tables:
            yield from self._iter_table_paragraphs(tbl)
        yield from self.header_paragraphs
        for tbl in self.header_tables:
            yield from self._iter_table_paragraphs(tbl)
        yield from self.footer_paragraphs
        for tbl in self.footer_tables:
            yield from self._iter_table_paragraphs(tbl)
        yield from self.footnote_paragraphs
        yield from self.endnote_paragraphs
        yield from self.textbox_paragraphs

    def iter_all_tables(self):
        """遍历文档中所有表格（含嵌套表格）。"""
        for tbl in self.tables:
            yield from self._iter_nested_tables(tbl)
        for tbl in self.header_tables:
            yield from self._iter_nested_tables(tbl)
        for tbl in self.footer_tables:
            yield from self._iter_nested_tables(tbl)

    def _iter_nested_tables(self, table: ParsedTable):
        yield table
        for row in table.rows:
            for cell in row.cells:
                for nested in cell.nested_tables:
                    yield from self._iter_nested_tables(nested)

    def _iter_table_paragraphs(self, table: ParsedTable):
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs
                for nested in cell.nested_tables:
                    yield from self._iter_table_paragraphs(nested)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "file_name": self.file_name,
            "file_size_bytes": self.file_size_bytes,
            "sha256": self.sha256,
            "body_paragraph_count": len(self.paragraphs),
            "body_table_count": len(self.tables),
            "section_count": len(self.sections),
            "header_paragraph_count": len(self.header_paragraphs),
            "footer_paragraph_count": len(self.footer_paragraphs),
            "footnote_paragraph_count": len(self.footnote_paragraphs),
            "endnote_paragraph_count": len(self.endnote_paragraphs),
            "textbox_paragraph_count": len(self.textbox_paragraphs),
            "present_ooxml_parts": self.present_ooxml_parts,
            "hidden_info": {
                "comment_count": self.hidden_info.comment_count,
                "tracked_insertion_count": self.hidden_info.tracked_insertion_count,
                "tracked_deletion_count": self.hidden_info.tracked_deletion_count,
                "hidden_text_run_count": self.hidden_info.hidden_text_run_count,
                "external_hyperlink_count": self.hidden_info.external_hyperlink_count,
                "embedded_object_count": self.hidden_info.embedded_object_count,
            },
            "parse_limitations": self.parse_limitations,
        }
