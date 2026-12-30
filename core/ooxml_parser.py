"""OOXML 底层解析器（SRS 16.3）。

直接以只读方式打开 DOCX（ZIP 容器），使用安全配置的 lxml 解析：
- word/document.xml
- word/styles.xml
- word/numbering.xml
- word/settings.xml
- word/comments.xml
- word/footnotes.xml
- word/endnotes.xml
- word/header*.xml / word/footer*.xml
- word/theme/theme1.xml
- docProps/core.xml

同时处理文本框（含 mc:AlternateContent 防重复提取）、修订记录（w:ins / w:del）、
合并单元格（w:gridSpan / w:vMerge）及嵌套表格，并显式记录解析范围限制。
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

# OOXML 常用命名空间
NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "v": "urn:schemas-microsoft-com:vml",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

W = f"{{{NS['w']}}}"
A = f"{{{NS['a']}}}"
MC = f"{{{NS['mc']}}}"
R = f"{{{NS['r']}}}"


def _safe_xml_parser() -> etree.XMLParser:
    """禁用外部实体与网络访问的安全 XML 解析器（防 XXE / 实体扩展）。"""
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        huge_tree=False,
        recover=False,
    )


def parse_toggle(el: Optional[etree._Element]) -> Optional[bool]:
    """解析 OOXML 开关属性（如 w:b, w:i, w:strike, w:vanish）。"""
    if el is None:
        return None
    val = el.get(f"{W}val")
    if val is None:
        return True
    low = val.strip().lower()
    if low in ("0", "false", "off", "none"):
        return False
    if low in ("1", "true", "on"):
        return True
    return None


def parse_int_attr(el: Optional[etree._Element], attr: str) -> Optional[int]:
    if el is None:
        return None
    raw = el.get(f"{W}{attr}")
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def extract_rpr_dict(rpr: Optional[etree._Element]) -> Dict[str, Any]:
    """从 <w:rPr> 元素提取原始字符格式属性字典。"""
    if rpr is None:
        return {}

    result: Dict[str, Any] = {}

    r_style = rpr.find(f"{W}rStyle")
    if r_style is not None and r_style.get(f"{W}val"):
        result["rStyle"] = r_style.get(f"{W}val")

    r_fonts = rpr.find(f"{W}rFonts")
    if r_fonts is not None:
        fonts: Dict[str, str] = {}
        for attr in (
            "eastAsia",
            "ascii",
            "hAnsi",
            "cs",
            "eastAsiaTheme",
            "asciiTheme",
            "hAnsiTheme",
            "csTheme",
            "hint",
        ):
            v = r_fonts.get(f"{W}{attr}")
            if v:
                fonts[attr] = v
        if fonts:
            result["rFonts"] = fonts

    sz = rpr.find(f"{W}sz")
    sz_val = parse_int_attr(sz, "val")
    if sz_val is not None:
        result["sz_half_pt"] = sz_val

    sz_cs = rpr.find(f"{W}szCs")
    sz_cs_val = parse_int_attr(sz_cs, "val")
    if sz_cs_val is not None:
        result["szCs_half_pt"] = sz_cs_val

    b = parse_toggle(rpr.find(f"{W}b"))
    if b is not None:
        result["bold"] = b

    i = parse_toggle(rpr.find(f"{W}i"))
    if i is not None:
        result["italic"] = i

    u = rpr.find(f"{W}u")
    if u is not None:
        u_val = u.get(f"{W}val")
        if u_val is None:
            result["underline"] = "single"
        elif u_val.lower() == "none":
            result["underline"] = False
        else:
            result["underline"] = u_val

    color = rpr.find(f"{W}color")
    if color is not None:
        c_val = color.get(f"{W}val")
        if c_val:
            result["color"] = c_val

    strike = parse_toggle(rpr.find(f"{W}strike"))
    if strike is not None:
        result["strike"] = strike

    dstrike = parse_toggle(rpr.find(f"{W}dstrike"))
    if dstrike is not None and "strike" not in result:
        result["strike"] = dstrike

    spacing = parse_int_attr(rpr.find(f"{W}spacing"), "val")
    if spacing is not None:
        result["char_spacing_twips"] = spacing

    vanish = parse_toggle(rpr.find(f"{W}vanish"))
    if vanish is not None:
        result["hidden"] = vanish

    return result


def extract_ppr_dict(ppr: Optional[etree._Element]) -> Dict[str, Any]:
    """从 <w:pPr> 元素提取原始段落格式属性字典。"""
    if ppr is None:
        return {}

    result: Dict[str, Any] = {}

    p_style = ppr.find(f"{W}pStyle")
    if p_style is not None and p_style.get(f"{W}val"):
        result["pStyle"] = p_style.get(f"{W}val")

    jc = ppr.find(f"{W}jc")
    if jc is not None and jc.get(f"{W}val"):
        result["jc"] = jc.get(f"{W}val")

    bidi = parse_toggle(ppr.find(f"{W}bidi"))
    if bidi is not None:
        result["bidi"] = bidi

    ind = ppr.find(f"{W}ind")
    if ind is not None:
        ind_dict: Dict[str, int] = {}
        for attr in ("firstLine", "firstLineChars", "hanging", "hangingChars", "left", "leftChars", "start", "right", "rightChars", "end"):
            v = parse_int_attr(ind, attr)
            if v is not None:
                ind_dict[attr] = v
        if ind_dict:
            result["ind"] = ind_dict

    spacing = ppr.find(f"{W}spacing")
    if spacing is not None:
        sp_dict: Dict[str, Any] = {}
        for attr in ("before", "after", "line", "beforeLines", "afterLines"):
            v = parse_int_attr(spacing, attr)
            if v is not None:
                sp_dict[attr] = v
        if spacing.get(f"{W}lineRule"):
            sp_dict["lineRule"] = spacing.get(f"{W}lineRule")
        if sp_dict:
            result["spacing"] = sp_dict

    for tag, key in (
        ("keepNext", "keep_with_next"),
        ("keepLines", "keep_lines_together"),
        ("pageBreakBefore", "page_break_before"),
        ("widowControl", "widow_control"),
    ):
        val = parse_toggle(ppr.find(f"{W}{tag}"))
        if val is not None:
            result[key] = val

    num_pr = ppr.find(f"{W}numPr")
    if num_pr is not None:
        num_id_el = num_pr.find(f"{W}numId")
        ilvl_el = num_pr.find(f"{W}ilvl")
        if num_id_el is not None and num_id_el.get(f"{W}val"):
            result["numId"] = num_id_el.get(f"{W}val")
        if ilvl_el is not None and ilvl_el.get(f"{W}val"):
            try:
                result["ilvl"] = int(ilvl_el.get(f"{W}val"))
            except ValueError:
                pass

    # 段落标记自身的 rPr（影响空段或列表符号）
    p_rpr = ppr.find(f"{W}rPr")
    if p_rpr is not None:
        extracted_rpr = extract_rpr_dict(p_rpr)
        if extracted_rpr:
            result["para_rPr"] = extracted_rpr

    return result


@dataclass
class StyleDefinition:
    """word/styles.xml 中的单个样式定义。"""

    style_id: str
    style_type: str  # paragraph | character | table | numbering
    name: Optional[str] = None
    based_on: Optional[str] = None
    is_default: bool = False
    ppr: Dict[str, Any] = field(default_factory=dict)
    rpr: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StylesCatalog:
    """word/styles.xml 完整样式表。"""

    doc_default_rpr: Dict[str, Any] = field(default_factory=dict)
    doc_default_ppr: Dict[str, Any] = field(default_factory=dict)
    styles: Dict[str, StyleDefinition] = field(default_factory=dict)
    default_paragraph_style_id: Optional[str] = None
    default_character_style_id: Optional[str] = None
    default_table_style_id: Optional[str] = None


@dataclass
class ThemeFonts:
    """word/theme/theme1.xml 中提取的主题字体映射。"""

    major_latin: Optional[str] = None
    major_east_asia: Optional[str] = None
    major_cs: Optional[str] = None
    minor_latin: Optional[str] = None
    minor_east_asia: Optional[str] = None
    minor_cs: Optional[str] = None

    def resolve_theme_key(self, theme_key: str) -> Optional[str]:
        mapping = {
            "majorHAnsi": self.major_latin,
            "majorAscii": self.major_latin,
            "majorEastAsia": self.major_east_asia,
            "majorBidi": self.major_cs,
            "minorHAnsi": self.minor_latin,
            "minorAscii": self.minor_latin,
            "minorEastAsia": self.minor_east_asia,
            "minorBidi": self.minor_cs,
        }
        return mapping.get(theme_key)


class OOXMLPackage:
    """只读 OOXML ZIP 容器解析封装。"""

    def __init__(self, file_path: Path):
        self.file_path = file_path
        self._parser = _safe_xml_parser()
        self._zip: Optional[zipfile.ZipFile] = None
        self.namelist: List[str] = []

    def __enter__(self) -> "OOXMLPackage":
        self._zip = zipfile.ZipFile(self.file_path, mode="r")
        self.namelist = self._zip.namelist()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._zip is not None:
            self._zip.close()
            self._zip = None

    def has_part(self, part_name: str) -> bool:
        return part_name in self.namelist

    def read_xml(self, part_name: str) -> Optional[etree._Element]:
        if self._zip is None or not self.has_part(part_name):
            return None
        data = self._zip.read(part_name)
        return etree.fromstring(data, parser=self._parser)

    def list_matching_parts(self, prefix: str, suffix: str = ".xml") -> List[str]:
        return sorted(
            name for name in self.namelist if name.startswith(prefix) and name.endswith(suffix)
        )

    def parse_styles(self) -> StylesCatalog:
        catalog = StylesCatalog()
        root = self.read_xml("word/styles.xml")
        if root is None:
            return catalog

        doc_defaults = root.find(f"{W}docDefaults")
        if doc_defaults is not None:
            rpr_def = doc_defaults.find(f"{W}rPrDefault/{W}rPr")
            ppr_def = doc_defaults.find(f"{W}pPrDefault/{W}pPr")
            catalog.doc_default_rpr = extract_rpr_dict(rpr_def)
            catalog.doc_default_ppr = extract_ppr_dict(ppr_def)

        for style_el in root.findall(f"{W}style"):
            style_id = style_el.get(f"{W}styleId")
            style_type = style_el.get(f"{W}type", "paragraph")
            if not style_id:
                continue
            name_el = style_el.find(f"{W}name")
            based_on_el = style_el.find(f"{W}basedOn")
            is_default = style_el.get(f"{W}default") in ("1", "true", "True")

            sdef = StyleDefinition(
                style_id=style_id,
                style_type=style_type,
                name=name_el.get(f"{W}val") if name_el is not None else None,
                based_on=based_on_el.get(f"{W}val") if based_on_el is not None else None,
                is_default=is_default,
                ppr=extract_ppr_dict(style_el.find(f"{W}pPr")),
                rpr=extract_rpr_dict(style_el.find(f"{W}rPr")),
            )
            catalog.styles[style_id] = sdef

            if is_default:
                if style_type == "paragraph" and catalog.default_paragraph_style_id is None:
                    catalog.default_paragraph_style_id = style_id
                elif style_type == "character" and catalog.default_character_style_id is None:
                    catalog.default_character_style_id = style_id
                elif style_type == "table" and catalog.default_table_style_id is None:
                    catalog.default_table_style_id = style_id

        return catalog

    def parse_theme_fonts(self) -> ThemeFonts:
        tf = ThemeFonts()
        theme_parts = self.list_matching_parts("word/theme/theme", ".xml")
        if not theme_parts:
            return tf
        root = self.read_xml(theme_parts[0])
        if root is None:
            return tf

        font_scheme = root.find(f".//{A}fontScheme")
        if font_scheme is None:
            return tf

        def _extract_group(group_el: Optional[etree._Element]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
            if group_el is None:
                return None, None, None
            latin_el = group_el.find(f"{A}latin")
            ea_el = group_el.find(f"{A}ea")
            cs_el = group_el.find(f"{A}cs")

            latin = latin_el.get("typeface") if latin_el is not None and latin_el.get("typeface") else None
            ea = ea_el.get("typeface") if ea_el is not None and ea_el.get("typeface") else None
            cs = cs_el.get("typeface") if cs_el is not None and cs_el.get("typeface") else None

            # 中文 Word/WPS 常将东亚主题字体写在 <a:font script="Hans" typeface="宋体"/>
            if not ea:
                for script in ("Hans", "Hant"):
                    f_el = group_el.find(f"{A}font[@script='{script}']")
                    if f_el is not None and f_el.get("typeface"):
                        ea = f_el.get("typeface")
                        break
            return latin, ea, cs

        tf.major_latin, tf.major_east_asia, tf.major_cs = _extract_group(font_scheme.find(f"{A}majorFont"))
        tf.minor_latin, tf.minor_east_asia, tf.minor_cs = _extract_group(font_scheme.find(f"{A}minorFont"))
        return tf

    def parse_core_properties(self) -> Dict[str, Optional[str]]:
        root = self.read_xml("docProps/core.xml")
        if root is None:
            return {}
        props: Dict[str, Optional[str]] = {}
        fields = {
            "creator": f"{{{NS['dc']}}}creator",
            "title": f"{{{NS['dc']}}}title",
            "subject": f"{{{NS['dc']}}}subject",
            "last_modified_by": f"{{{NS['cp']}}}lastModifiedBy",
            "created": f"{{{NS['dcterms']}}}created",
            "modified": f"{{{NS['dcterms']}}}modified",
        }
        for key, tag in fields.items():
            el = root.find(tag)
            props[key] = el.text if el is not None and el.text else None
        return props

    def count_comments(self) -> int:
        root = self.read_xml("word/comments.xml")
        if root is None:
            return 0
        return len(root.findall(f"{W}comment"))

    def count_external_hyperlinks(self) -> int:
        root = self.read_xml("word/_rels/document.xml.rels")
        if root is None:
            return 0
        count = 0
        for rel in root.findall(f"{{{NS['rel']}}}Relationship"):
            if rel.get("TargetMode") == "External":
                count += 1
        return count


def extract_run_text(run_el: etree._Element) -> str:
    """从 <w:r> 中提取完整文本，保留制表符、换行符与软连字符以供不可见字符扫描。"""
    chunks: List[str] = []
    for child in run_el:
        tag = child.tag
        if tag in (f"{W}t", f"{W}delText"):
            if child.text:
                chunks.append(child.text)
        elif tag == f"{W}tab":
            chunks.append("\t")
        elif tag == f"{W}br":
            br_type = child.get(f"{W}type")
            if br_type == "page":
                chunks.append("\f")
            else:
                chunks.append("\n")
        elif tag == f"{W}cr":
            chunks.append("\r")
        elif tag == f"{W}noBreakHyphen":
            chunks.append("\u2011")
        elif tag == f"{W}softHyphen":
            chunks.append("\u00AD")
    return "".join(chunks)


def iter_paragraph_runs_and_revisions(
    p_el: etree._Element,
) -> Tuple[List[Tuple[etree._Element, bool, bool]], int, int]:
    """遍历段落直接包含的 <w:r>（含超链接、修订 w:ins / w:del 内），不深入嵌套文本框。

    返回: ([(run_el, is_ins, is_del), ...], ins_count, del_count)
    """
    runs: List[Tuple[etree._Element, bool, bool]] = []
    ins_count = 0
    del_count = 0

    def _walk(container: etree._Element, is_ins: bool, is_del: bool) -> None:
        nonlocal ins_count, del_count
        for child in container:
            tag = child.tag
            if tag == f"{W}r":
                runs.append((child, is_ins, is_del))
            elif tag == f"{W}ins":
                ins_count += 1
                _walk(child, True, is_del)
            elif tag == f"{W}del":
                del_count += 1
                _walk(child, is_ins, True)
            elif tag in (f"{W}hyperlink", f"{W}sdt", f"{W}sdtContent", f"{W}smartTag", f"{W}fldSimple"):
                _walk(child, is_ins, is_del)
            # 跳过 w:drawing / w:pict / mc:AlternateContent（文本框由专门提取函数处理，避免重复）

    _walk(p_el, False, False)
    return runs, ins_count, del_count


def extract_textbox_paragraphs_elements(root: etree._Element) -> List[etree._Element]:
    """提取文档中的文本框段落，妥善处理 mc:AlternateContent 避免 Choice 与 Fallback 重复计入。"""
    tb_paragraphs: List[etree._Element] = []

    def _walk(el: etree._Element) -> None:
        if el.tag == f"{MC}AlternateContent":
            choice = el.find(f"{MC}Choice")
            if choice is not None:
                _walk(choice)
            else:
                fallback = el.find(f"{MC}Fallback")
                if fallback is not None:
                    _walk(fallback)
            return

        if el.tag == f"{W}txbxContent":
            for child in el:
                if child.tag == f"{W}p":
                    tb_paragraphs.append(child)
            return

        for child in el:
            _walk(child)

    _walk(root)
    return tb_paragraphs
