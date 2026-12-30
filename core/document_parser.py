"""DOCX 高层只读解析引擎（SRS 4.1 / 第十章 / 16.3 / 17 / 23）。"""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from typing import List, Optional, Tuple

from lxml import etree

from core.models import (
    ContentArea,
    HiddenInfoSummary,
    LocationRef,
    ParsedCell,
    ParsedDocument,
    ParsedParagraph,
    ParsedRow,
    ParsedRun,
    ParsedSection,
    ParsedTable,
)
from core.ooxml_parser import (
    OOXMLPackage,
    W,
    extract_ppr_dict,
    extract_rpr_dict,
    extract_run_text,
    extract_textbox_paragraphs_elements,
    iter_paragraph_runs_and_revisions,
    parse_int_attr,
)
from core.style_resolver import StyleResolver

OLE2_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
UNSUPPORTED_EXT_REASONS = {
    ".doc": "暂不支持旧版 Word (.doc) 格式，请先另存为 .docx 后再检查。",
    ".docm": "暂不支持含宏文档 (.docm)，为保障安全禁止处理宏文档。",
    ".dotx": "暂不支持 Word 模板 (.dotx) 格式，请使用 .docx 文档。",
    ".pdf": "第一版本暂不支持 PDF 格式，仅支持 .docx 文档。",
}
DEFAULT_MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB

# 1 twip = 1/1440 inch = 25.4/1440 mm
TWIPS_TO_MM = 25.4 / 1440.0

STANDARD_PAPERS_MM = [
    ("A4", 210.0, 297.0),
    ("A3", 297.0, 420.0),
    ("A5", 148.0, 210.0),
    ("B5", 176.0, 250.0),
    ("Letter", 215.9, 279.4),
    ("Legal", 215.9, 355.6),
]


def _twips_to_mm(val: Optional[int]) -> Optional[float]:
    if val is None:
        return None
    return round(val * TWIPS_TO_MM, 2)


def _identify_paper_size(w_mm: Optional[float], h_mm: Optional[float], tol_mm: float = 2.5) -> str:
    if w_mm is None or h_mm is None:
        return "UNKNOWN"
    short_side, long_side = sorted((w_mm, h_mm))
    for name, std_short, std_long in STANDARD_PAPERS_MM:
        if abs(short_side - std_short) <= tol_mm and abs(long_side - std_long) <= tol_mm:
            return name
    return f"CUSTOM({w_mm:.1f}x{h_mm:.1f}mm)"


def _parse_sect_pr(sect_pr: etree._Element, section_index: int) -> ParsedSection:
    pg_sz = sect_pr.find(f"{W}pgSz")
    w_mm = _twips_to_mm(parse_int_attr(pg_sz, "w"))
    h_mm = _twips_to_mm(parse_int_attr(pg_sz, "h"))
    orient_raw = pg_sz.get(f"{W}orient") if pg_sz is not None else None
    if orient_raw == "landscape" or (w_mm and h_mm and w_mm > h_mm):
        orientation = "LANDSCAPE"
    else:
        orientation = "PORTRAIT"

    pg_mar = sect_pr.find(f"{W}pgMar")
    top_mm = _twips_to_mm(parse_int_attr(pg_mar, "top"))
    bottom_mm = _twips_to_mm(parse_int_attr(pg_mar, "bottom"))
    left_mm = _twips_to_mm(parse_int_attr(pg_mar, "left"))
    right_mm = _twips_to_mm(parse_int_attr(pg_mar, "right"))
    header_mm = _twips_to_mm(parse_int_attr(pg_mar, "header"))
    footer_mm = _twips_to_mm(parse_int_attr(pg_mar, "footer"))

    type_el = sect_pr.find(f"{W}type")
    break_type = type_el.get(f"{W}val") if type_el is not None else None

    return ParsedSection(
        section_index=section_index,
        page_width_mm=w_mm,
        page_height_mm=h_mm,
        paper_size_name=_identify_paper_size(w_mm, h_mm),
        orientation=orientation,
        margin_top_mm=top_mm,
        margin_bottom_mm=bottom_mm,
        margin_left_mm=left_mm,
        margin_right_mm=right_mm,
        header_distance_mm=header_mm,
        footer_distance_mm=footer_mm,
        section_break_type=break_type,
    )


class DocumentValidationError(Exception):
    """文档校验失败基类（明确给出不可检查原因，不导致程序崩溃）。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_docx_file(
    file_path: Path, max_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES
) -> Tuple[int, str]:
    """执行 SRS 4.1 规定的五项导入校验：格式、大小、加密、损坏、可解析性。"""
    if not file_path.exists() or not file_path.is_file():
        raise DocumentValidationError("FILE_NOT_FOUND", f"文件不存在：{file_path.name}")

    ext = file_path.suffix.lower()
    if ext in UNSUPPORTED_EXT_REASONS:
        raise DocumentValidationError("UNSUPPORTED_FORMAT", UNSUPPORTED_EXT_REASONS[ext])
    if ext != ".docx":
        raise DocumentValidationError(
            "UNSUPPORTED_FORMAT", f"不支持的文件类型 ({ext or '无扩展名'})，仅支持 .docx。"
        )

    size = file_path.stat().st_size
    if size == 0:
        raise DocumentValidationError("CORRUPT_FILE", "文件为空（0 字节），无法解析。")
    if size > max_size_bytes:
        raise DocumentValidationError(
            "FILE_TOO_LARGE",
            f"文件大小（{size / (1024 * 1024):.1f} MB）超过限制（{max_size_bytes / (1024 * 1024):.0f} MB）。",
        )

    with file_path.open("rb") as f:
        header = f.read(8)
    if header.startswith(OLE2_MAGIC):
        raise DocumentValidationError(
            "ENCRYPTED_OR_LEGACY_OLE",
            "文件已加密或为旧版 OLE 二进制格式（非标准未加密 DOCX），请解密或另存为标准 .docx 后重试。",
        )

    if not zipfile.is_zipfile(file_path):
        raise DocumentValidationError(
            "CORRUPT_FILE", "文件不是有效的 ZIP/OOXML 容器，可能已损坏。"
        )

    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                raise DocumentValidationError(
                    "INVALID_DOCX_STRUCTURE",
                    "缺少核心部件 word/document.xml，不是有效的 Word (.docx) 文档。",
                )
            _ = zf.read("word/document.xml")
    except DocumentValidationError:
        raise
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise DocumentValidationError("CORRUPT_FILE", f"DOCX 压缩包损坏或无法读取：{exc}") from exc

    return size, compute_sha256(file_path)


class DocumentParser:
    """AuditDoc Guard 核心只读 DOCX 解析器。"""

    def __init__(self, max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES):
        self.max_file_size_bytes = max_file_size_bytes

    def parse(self, file_path: str | Path) -> ParsedDocument:
        path = Path(file_path)
        size, sha256 = validate_docx_file(path, self.max_file_size_bytes)

        hidden_info = HiddenInfoSummary()
        limitations: List[str] = []

        try:
            with OOXMLPackage(path) as pkg:
                catalog = pkg.parse_styles()
                theme_fonts = pkg.parse_theme_fonts()
                resolver = StyleResolver(catalog, theme_fonts)

                doc_root = pkg.read_xml("word/document.xml")
                if doc_root is None:
                    raise DocumentValidationError("INVALID_DOCX_STRUCTURE", "无法解析 word/document.xml。")

                body_el = doc_root.find(f"{W}body")
                if body_el is None:
                    raise DocumentValidationError("INVALID_DOCX_STRUCTURE", "word/document.xml 缺少 <w:body>。")

                hidden_info.core_properties = pkg.parse_core_properties()
                hidden_info.comment_count = pkg.count_comments()
                hidden_info.external_hyperlink_count = pkg.count_external_hyperlinks()
                hidden_info.embedded_object_count = len(
                    doc_root.findall(f".//{W}object")
                ) + len(pkg.list_matching_parts("word/embeddings/", ""))

                key_parts = [
                    p for p in pkg.namelist if p.startswith("word/") and p.endswith(".xml")
                ]

                body_paragraphs: List[ParsedParagraph] = []
                body_tables: List[ParsedTable] = []
                sections: List[ParsedSection] = []
                p_idx = 0
                t_idx = 0
                for child in body_el:
                    if child.tag == f"{W}p":
                        p_idx += 1
                        loc = LocationRef(
                            area=ContentArea.BODY,
                            paragraph_index=p_idx,
                            part_name="word/document.xml",
                        )
                        body_paragraphs.append(
                            self._parse_paragraph(child, loc, resolver, hidden_info)
                        )
                        # 检查段落内的分节符 <w:pPr>/<w:sectPr>
                        p_sect = child.find(f"{W}pPr/{W}sectPr")
                        if p_sect is not None:
                            sections.append(_parse_sect_pr(p_sect, len(sections) + 1))
                    elif child.tag == f"{W}tbl":
                        t_idx += 1
                        body_tables.append(
                            self._parse_table(
                                child,
                                table_index=t_idx,
                                area=ContentArea.BODY,
                                part_name="word/document.xml",
                                resolver=resolver,
                                hidden_info=hidden_info,
                            )
                        )
                    elif child.tag == f"{W}sectPr":
                        sections.append(_parse_sect_pr(child, len(sections) + 1))
                    elif child.tag == f"{W}sdt":
                        sdt_content = child.find(f"{W}sdtContent")
                        if sdt_content is not None:
                            for sc in sdt_content:
                                if sc.tag == f"{W}p":
                                    p_idx += 1
                                    loc = LocationRef(
                                        area=ContentArea.BODY,
                                        paragraph_index=p_idx,
                                        part_name="word/document.xml",
                                    )
                                    body_paragraphs.append(
                                        self._parse_paragraph(sc, loc, resolver, hidden_info)
                                    )
                                elif sc.tag == f"{W}tbl":
                                    t_idx += 1
                                    body_tables.append(
                                        self._parse_table(
                                            sc,
                                            table_index=t_idx,
                                            area=ContentArea.BODY,
                                            part_name="word/document.xml",
                                            resolver=resolver,
                                            hidden_info=hidden_info,
                                        )
                                    )

                textbox_paragraphs: List[ParsedParagraph] = []
                tb_idx = 0
                for tb_p in extract_textbox_paragraphs_elements(body_el):
                    tb_idx += 1
                    loc = LocationRef(
                        area=ContentArea.TEXTBOX,
                        paragraph_index=tb_idx,
                        part_name="word/document.xml",
                    )
                    textbox_paragraphs.append(
                        self._parse_paragraph(tb_p, loc, resolver, hidden_info)
                    )

                header_paragraphs: List[ParsedParagraph] = []
                header_tables: List[ParsedTable] = []
                for h_part in pkg.list_matching_parts("word/header", ".xml"):
                    h_root = pkg.read_xml(h_part)
                    if h_root is not None:
                        hp, ht = self._parse_container_elements(
                            h_root, ContentArea.HEADER, h_part, resolver, hidden_info
                        )
                        header_paragraphs.extend(hp)
                        header_tables.extend(ht)

                footer_paragraphs: List[ParsedParagraph] = []
                footer_tables: List[ParsedTable] = []
                for f_part in pkg.list_matching_parts("word/footer", ".xml"):
                    f_root = pkg.read_xml(f_part)
                    if f_root is not None:
                        fp, ft = self._parse_container_elements(
                            f_root, ContentArea.FOOTER, f_part, resolver, hidden_info
                        )
                        footer_paragraphs.extend(fp)
                        footer_tables.extend(ft)

                footnote_paragraphs = self._parse_notes(
                    pkg.read_xml("word/footnotes.xml"),
                    "footnote",
                    ContentArea.FOOTNOTE,
                    "word/footnotes.xml",
                    resolver,
                    hidden_info,
                )
                endnote_paragraphs = self._parse_notes(
                    pkg.read_xml("word/endnotes.xml"),
                    "endnote",
                    ContentArea.ENDNOTE,
                    "word/endnotes.xml",
                    resolver,
                    hidden_info,
                )

                if pkg.list_matching_parts("word/charts/", ".xml"):
                    limitations.append("文档包含嵌入式图表（word/charts/*.xml），图表内部文字暂未纳入检查范围。")
                if pkg.list_matching_parts("word/diagrams/", ".xml"):
                    limitations.append("文档包含 SmartArt 图形（word/diagrams/*.xml），图形内部文字暂未纳入检查范围。")
                if doc_root.find(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath") is not None:
                    limitations.append("文档包含 OMML 数学公式（m:oMath），公式内部符号暂未纳入字体与不可见字符检查。")
                if not pkg.list_matching_parts("word/theme/theme", ".xml"):
                    limitations.append("文档缺少主题定义（word/theme/theme*.xml），引用主题字体的文本将标记为无法判断。")
                limitations.append("当前仅提供段落/表格/节结构化定位，暂不包含真实页码映射（将在阶段四结合渲染引擎实现）。")

                return ParsedDocument(
                    file_path=str(path),
                    file_name=path.name,
                    file_size_bytes=size,
                    sha256=sha256,
                    paragraphs=body_paragraphs,
                    tables=body_tables,
                    sections=sections,
                    header_paragraphs=header_paragraphs,
                    header_tables=header_tables,
                    footer_paragraphs=footer_paragraphs,
                    footer_tables=footer_tables,
                    footnote_paragraphs=footnote_paragraphs,
                    endnote_paragraphs=endnote_paragraphs,
                    textbox_paragraphs=textbox_paragraphs,
                    present_ooxml_parts=sorted(key_parts),
                    hidden_info=hidden_info,
                    parse_limitations=limitations,
                )
        except DocumentValidationError:
            raise
        except etree.XMLSyntaxError as exc:
            raise DocumentValidationError("XML_PARSE_ERROR", f"DOCX 内部 XML 语法损坏：{exc}") from exc

    def _parse_container_elements(
        self,
        container: etree._Element,
        area: ContentArea,
        part_name: str,
        resolver: StyleResolver,
        hidden_info: HiddenInfoSummary,
    ) -> Tuple[List[ParsedParagraph], List[ParsedTable]]:
        paragraphs: List[ParsedParagraph] = []
        tables: List[ParsedTable] = []
        p_idx = 0
        t_idx = 0
        for child in container:
            if child.tag == f"{W}p":
                p_idx += 1
                loc = LocationRef(area=area, paragraph_index=p_idx, part_name=part_name)
                paragraphs.append(self._parse_paragraph(child, loc, resolver, hidden_info))
            elif child.tag == f"{W}tbl":
                t_idx += 1
                tables.append(
                    self._parse_table(
                        child,
                        table_index=t_idx,
                        area=area,
                        part_name=part_name,
                        resolver=resolver,
                        hidden_info=hidden_info,
                    )
                )
        return paragraphs, tables

    def _parse_notes(
        self,
        root: Optional[etree._Element],
        note_tag: str,
        area: ContentArea,
        part_name: str,
        resolver: StyleResolver,
        hidden_info: HiddenInfoSummary,
    ) -> List[ParsedParagraph]:
        if root is None:
            return []
        result: List[ParsedParagraph] = []
        for note_el in root.findall(f"{W}{note_tag}"):
            note_type = note_el.get(f"{W}type")
            if note_type in ("separator", "continuationSeparator"):
                continue
            note_id = note_el.get(f"{W}id")
            p_idx = 0
            for child in note_el:
                if child.tag == f"{W}p":
                    p_idx += 1
                    loc = LocationRef(
                        area=area,
                        paragraph_index=p_idx,
                        part_name=part_name,
                        note_id=note_id,
                    )
                    result.append(self._parse_paragraph(child, loc, resolver, hidden_info))
        return result

    def _parse_paragraph(
        self,
        p_el: etree._Element,
        location: LocationRef,
        resolver: StyleResolver,
        hidden_info: HiddenInfoSummary,
        table_style_id: Optional[str] = None,
    ) -> ParsedParagraph:
        raw_ppr = extract_ppr_dict(p_el.find(f"{W}pPr"))
        style_id = raw_ppr.get("pStyle")
        style_name = resolver.get_style_name(style_id)
        eff_p_fmt = resolver.resolve_paragraph_format(raw_ppr, style_id, table_style_id)

        raw_runs, ins_cnt, del_cnt = iter_paragraph_runs_and_revisions(p_el)
        hidden_info.tracked_insertion_count += ins_cnt
        hidden_info.tracked_deletion_count += del_cnt

        parsed_runs: List[ParsedRun] = []
        text_parts: List[str] = []
        for idx, (r_el, is_ins, is_del) in enumerate(raw_runs, start=1):
            r_text = extract_run_text(r_el)
            raw_rpr = extract_rpr_dict(r_el.find(f"{W}rPr"))
            char_style_id = raw_rpr.get("rStyle")
            eff_r_fmt = resolver.resolve_run_format(
                raw_rpr, char_style_id, style_id, table_style_id
            )
            if eff_r_fmt.hidden.value is True and r_text:
                hidden_info.hidden_text_run_count += 1
            parsed_runs.append(
                ParsedRun(
                    run_index=idx,
                    text=r_text,
                    char_style_id=char_style_id,
                    raw_rpr=raw_rpr,
                    effective_format=eff_r_fmt,
                    is_tracked_insertion=is_ins,
                    is_tracked_deletion=is_del,
                )
            )
            if not is_del:
                text_parts.append(r_text)

        return ParsedParagraph(
            location=location,
            text="".join(text_parts),
            style_id=style_id,
            style_name=style_name,
            num_id=raw_ppr.get("numId"),
            ilvl=raw_ppr.get("ilvl"),
            raw_ppr=raw_ppr,
            effective_format=eff_p_fmt,
            runs=parsed_runs,
            table_style_id=table_style_id,
        )

    def _parse_table(
        self,
        tbl_el: etree._Element,
        table_index: int,
        area: ContentArea,
        part_name: str,
        resolver: StyleResolver,
        hidden_info: HiddenInfoSummary,
        nested_path: Optional[str] = None,
    ) -> ParsedTable:
        tbl_pr = tbl_el.find(f"{W}tblPr")
        tbl_style_id: Optional[str] = None
        if tbl_pr is not None:
            ts = tbl_pr.find(f"{W}tblStyle")
            if ts is not None and ts.get(f"{W}val"):
                tbl_style_id = ts.get(f"{W}val")

        rows: List[ParsedRow] = []
        for r_idx, tr_el in enumerate(tbl_el.findall(f"{W}tr"), start=1):
            tr_pr = tr_el.find(f"{W}trPr")
            is_header = tr_pr is not None and tr_pr.find(f"{W}tblHeader") is not None

            cells: List[ParsedCell] = []
            logical_col = 1
            for tc_el in tr_el.findall(f"{W}tc"):
                tc_pr = tc_el.find(f"{W}tcPr")
                grid_span = 1
                v_merge: Optional[str] = None
                v_align: Optional[str] = None
                shading_fill: Optional[str] = None

                if tc_pr is not None:
                    gs = parse_int_attr(tc_pr.find(f"{W}gridSpan"), "val")
                    if gs and gs > 1:
                        grid_span = gs
                    vm_el = tc_pr.find(f"{W}vMerge")
                    if vm_el is not None:
                        v_merge = vm_el.get(f"{W}val") or "continue"
                    va_el = tc_pr.find(f"{W}vAlign")
                    if va_el is not None:
                        v_align = va_el.get(f"{W}val")
                    shd_el = tc_pr.find(f"{W}shd")
                    if shd_el is not None:
                        shading_fill = shd_el.get(f"{W}fill")

                cell_paragraphs: List[ParsedParagraph] = []
                nested_tables: List[ParsedTable] = []
                cp_idx = 0
                nt_idx = 0
                for tc_child in tc_el:
                    if tc_child.tag == f"{W}p":
                        cp_idx += 1
                        loc = LocationRef(
                            area=ContentArea.TABLE if area == ContentArea.BODY else area,
                            paragraph_index=cp_idx,
                            table_index=table_index,
                            row_index=r_idx,
                            col_index=logical_col,
                            part_name=part_name,
                            nested_table_path=nested_path,
                        )
                        cell_paragraphs.append(
                            self._parse_paragraph(
                                tc_child, loc, resolver, hidden_info, table_style_id=tbl_style_id
                            )
                        )
                    elif tc_child.tag == f"{W}tbl":
                        nt_idx += 1
                        parent_label = nested_path or f"表格{table_index}"
                        child_path = f"{parent_label}[R{r_idx},C{logical_col}]/嵌套表格{nt_idx}"
                        nested_tables.append(
                            self._parse_table(
                                tc_child,
                                table_index=nt_idx,
                                area=area,
                                part_name=part_name,
                                resolver=resolver,
                                hidden_info=hidden_info,
                                nested_path=child_path,
                            )
                        )

                cells.append(
                    ParsedCell(
                        row_index=r_idx,
                        col_index=logical_col,
                        grid_span=grid_span,
                        v_merge=v_merge,
                        is_merged_continuation=(v_merge == "continue"),
                        vertical_alignment=v_align,
                        shading_fill=shading_fill,
                        paragraphs=cell_paragraphs,
                        nested_tables=nested_tables,
                    )
                )
                logical_col += grid_span

            rows.append(ParsedRow(row_index=r_idx, is_header=is_header, cells=cells))

        return ParsedTable(
            table_index=table_index,
            area=area,
            part_name=part_name,
            style_id=tbl_style_id,
            nested_path=nested_path,
            rows=rows,
        )
