"""样式继承解析器（SRS 5.4 / 16.4）。

严格区分字符属性（Run）与段落属性（Paragraph）的 OOXML 继承机制：
1. 字符属性继承链：
   Run 直接格式 -> 字符样式（及 basedOn 链）-> 段落样式 rPr（及 basedOn 链）
   -> 表格样式 rPr（若在表格中）-> 默认段落样式 rPr -> 文档默认 docDefaults/rPrDefault
   -> 主题字体映射（theme1.xml）
2. 段落属性继承链：
   段落直接 pPr -> 段落样式 pPr（及 basedOn 链）-> 表格样式 pPr（若在表格中）
   -> 默认段落样式 pPr -> 文档默认 docDefaults/pPrDefault -> OOXML 默认规则

无法确定最终有效格式时，返回 ResolutionStatus.INDETERMINATE，不得武断判错。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.models import (
    AlignmentType,
    EffectiveParagraphFormat,
    EffectiveRunFormat,
    ResolutionStatus,
    ResolvedValue,
)
from core.ooxml_parser import StyleDefinition, StylesCatalog, ThemeFonts

# 中文字号与磅值（pt）对照表（WPS/Word 常用标准映射）
PT_TO_CN_SIZE: Dict[float, str] = {
    42.0: "初号",
    36.0: "小初",
    26.0: "一号",
    24.0: "小一",
    22.0: "二号",
    18.0: "小二",
    16.0: "三号",
    15.0: "小三",
    14.0: "四号",
    12.0: "小四",
    10.5: "五号",
    9.0: "小五",
    7.5: "六号",
    6.5: "小六",
    5.5: "七号",
    5.0: "八号",
}

JC_TO_ALIGNMENT: Dict[str, AlignmentType] = {
    "left": AlignmentType.LEFT,
    "start": AlignmentType.LEFT,
    "center": AlignmentType.CENTER,
    "right": AlignmentType.RIGHT,
    "end": AlignmentType.RIGHT,
    "both": AlignmentType.JUSTIFY,
    "justify": AlignmentType.JUSTIFY,
    "distribute": AlignmentType.DISTRIBUTE,
    "thaiDistribute": AlignmentType.DISTRIBUTE,
}


def pt_to_chinese_size_name(pt: Optional[float]) -> Optional[str]:
    if pt is None:
        return None
    return PT_TO_CN_SIZE.get(round(pt, 1))


class StyleResolver:
    """统一有效格式解析引擎。"""

    def __init__(self, catalog: StylesCatalog, theme_fonts: ThemeFonts):
        self.catalog = catalog
        self.theme_fonts = theme_fonts

    def get_style_name(self, style_id: Optional[str]) -> Optional[str]:
        if not style_id:
            return None
        sdef = self.catalog.styles.get(style_id)
        return sdef.name if sdef is not None else None

    def _walk_based_on_chain(self, style_id: Optional[str]) -> List[StyleDefinition]:
        """沿 basedOn 链收集样式定义（含循环引用保护）。"""
        chain: List[StyleDefinition] = []
        visited = set()
        curr = style_id
        while curr and curr not in visited:
            visited.add(curr)
            sdef = self.catalog.styles.get(curr)
            if sdef is None:
                break
            chain.append(sdef)
            curr = sdef.based_on
        return chain

    def _build_rpr_layers(
        self,
        raw_rpr: Dict[str, Any],
        char_style_id: Optional[str],
        para_style_id: Optional[str],
        table_style_id: Optional[str] = None,
    ) -> List[Tuple[str, Dict[str, Any]]]:
        """按 OOXML 字符属性优先级构造覆盖层列表（高优先级在前）。"""
        layers: List[Tuple[str, Dict[str, Any]]] = []

        if raw_rpr:
            layers.append(("direct", raw_rpr))

        eff_char_style = char_style_id or raw_rpr.get("rStyle")
        for sdef in self._walk_based_on_chain(eff_char_style):
            if sdef.rpr:
                layers.append((f"char_style:{sdef.style_id}", sdef.rpr))

        eff_para_style = para_style_id or self.catalog.default_paragraph_style_id
        for sdef in self._walk_based_on_chain(eff_para_style):
            if sdef.rpr:
                layers.append((f"para_style:{sdef.style_id}", sdef.rpr))

        if table_style_id:
            for sdef in self._walk_based_on_chain(table_style_id):
                if sdef.rpr:
                    layers.append((f"tbl_style:{sdef.style_id}", sdef.rpr))

        # 若段落显式指定了样式但未继承到默认段落样式，补充默认段落样式作为兜底参考前层
        if para_style_id and self.catalog.default_paragraph_style_id:
            para_chain_ids = {s.style_id for s in self._walk_based_on_chain(para_style_id)}
            if self.catalog.default_paragraph_style_id not in para_chain_ids:
                default_sdef = self.catalog.styles.get(self.catalog.default_paragraph_style_id)
                if default_sdef and default_sdef.rpr:
                    layers.append((f"default_para_style:{default_sdef.style_id}", default_sdef.rpr))

        if self.catalog.doc_default_rpr:
            layers.append(("doc_default", self.catalog.doc_default_rpr))

        return layers

    def _build_ppr_layers(
        self,
        raw_ppr: Dict[str, Any],
        para_style_id: Optional[str],
        table_style_id: Optional[str] = None,
    ) -> List[Tuple[str, Dict[str, Any]]]:
        """按 OOXML 段落属性优先级构造覆盖层列表（高优先级在前）。"""
        layers: List[Tuple[str, Dict[str, Any]]] = []

        if raw_ppr:
            layers.append(("direct", raw_ppr))

        eff_para_style = para_style_id or self.catalog.default_paragraph_style_id
        for sdef in self._walk_based_on_chain(eff_para_style):
            if sdef.ppr:
                layers.append((f"para_style:{sdef.style_id}", sdef.ppr))

        if table_style_id:
            for sdef in self._walk_based_on_chain(table_style_id):
                if sdef.ppr:
                    layers.append((f"tbl_style:{sdef.style_id}", sdef.ppr))

        if self.catalog.doc_default_ppr:
            layers.append(("doc_default", self.catalog.doc_default_ppr))

        return layers

    def _resolve_font_slot(
        self,
        layers: List[Tuple[str, Dict[str, Any]]],
        direct_keys: Tuple[str, ...],
        theme_keys: Tuple[str, ...],
    ) -> ResolvedValue:
        """按层级解析东亚字体、西文字体或复杂脚本字体（含 theme 映射）。"""
        for source, rpr in layers:
            r_fonts = rpr.get("rFonts")
            if not r_fonts:
                continue

            # 1. 优先查直接字体名
            for dk in direct_keys:
                if r_fonts.get(dk):
                    return ResolvedValue(
                        value=r_fonts[dk],
                        status=ResolutionStatus.RESOLVED,
                        source=source,
                    )

            # 2. 查主题字体键
            for tk in theme_keys:
                theme_ref = r_fonts.get(tk)
                if theme_ref:
                    mapped = self.theme_fonts.resolve_theme_key(theme_ref)
                    if mapped:
                        return ResolvedValue(
                            value=mapped,
                            status=ResolutionStatus.RESOLVED,
                            source=f"{source}->theme({theme_ref})",
                        )
                    # 声明了主题字体但文档缺少 theme1.xml 或对应脚本定义 -> 标记为无法判断
                    return ResolvedValue(
                        value=None,
                        status=ResolutionStatus.INDETERMINATE,
                        source=f"{source}->unresolved_theme({theme_ref})",
                    )

        return ResolvedValue(value=None, status=ResolutionStatus.INDETERMINATE, source="unknown")

    def _resolve_simple_prop(
        self,
        layers: List[Tuple[str, Dict[str, Any]]],
        key: str,
        default_value: Any = None,
        default_when_missing: bool = False,
    ) -> ResolvedValue:
        for source, props in layers:
            if key in props and props[key] is not None:
                return ResolvedValue(
                    value=props[key],
                    status=ResolutionStatus.RESOLVED,
                    source=source,
                )
        if default_when_missing:
            return ResolvedValue(
                value=default_value,
                status=ResolutionStatus.RESOLVED,
                source="ooxml_default",
            )
        return ResolvedValue(value=None, status=ResolutionStatus.INDETERMINATE, source="unknown")

    def resolve_run_format(
        self,
        raw_rpr: Dict[str, Any],
        char_style_id: Optional[str],
        para_style_id: Optional[str],
        table_style_id: Optional[str] = None,
    ) -> EffectiveRunFormat:
        """解析单个 Run 的完整有效格式。"""
        layers = self._build_rpr_layers(raw_rpr, char_style_id, para_style_id, table_style_id)

        ea_font = self._resolve_font_slot(layers, ("eastAsia",), ("eastAsiaTheme",))
        latin_font = self._resolve_font_slot(
            layers, ("ascii", "hAnsi"), ("asciiTheme", "hAnsiTheme")
        )
        cs_font = self._resolve_font_slot(layers, ("cs",), ("csTheme",))

        sz_half = self._resolve_simple_prop(layers, "sz_half_pt")
        if sz_half.status == ResolutionStatus.RESOLVED and isinstance(sz_half.value, int):
            pt_val = sz_half.value / 2.0
            size_pt = ResolvedValue(
                value=pt_val, status=ResolutionStatus.RESOLVED, source=sz_half.source
            )
            cn_name = pt_to_chinese_size_name(pt_val)
        else:
            size_pt = ResolvedValue(
                value=None, status=ResolutionStatus.INDETERMINATE, source="unknown"
            )
            cn_name = None

        bold = self._resolve_simple_prop(layers, "bold", default_value=False, default_when_missing=True)
        italic = self._resolve_simple_prop(layers, "italic", default_value=False, default_when_missing=True)
        underline = self._resolve_simple_prop(layers, "underline", default_value=False, default_when_missing=True)
        color_rgb = self._resolve_simple_prop(layers, "color", default_value="auto", default_when_missing=True)
        strike = self._resolve_simple_prop(layers, "strike", default_value=False, default_when_missing=True)
        hidden = self._resolve_simple_prop(layers, "hidden", default_value=False, default_when_missing=True)

        spacing_twips = self._resolve_simple_prop(layers, "char_spacing_twips")
        if spacing_twips.status == ResolutionStatus.RESOLVED and isinstance(spacing_twips.value, int):
            char_spacing_pt = ResolvedValue(
                value=spacing_twips.value / 20.0,
                status=ResolutionStatus.RESOLVED,
                source=spacing_twips.source,
            )
        else:
            char_spacing_pt = ResolvedValue(
                value=0.0, status=ResolutionStatus.RESOLVED, source="ooxml_default"
            )

        return EffectiveRunFormat(
            east_asia_font=ea_font,
            latin_font=latin_font,
            cs_font=cs_font,
            size_pt=size_pt,
            size_cn_name=cn_name,
            bold=bold,
            italic=italic,
            underline=underline,
            color_rgb=color_rgb,
            strike=strike,
            char_spacing_pt=char_spacing_pt,
            hidden=hidden,
        )

    def resolve_paragraph_format(
        self,
        raw_ppr: Dict[str, Any],
        para_style_id: Optional[str],
        table_style_id: Optional[str] = None,
    ) -> EffectiveParagraphFormat:
        """解析单个段落的完整有效格式（遵循段落级 OOXML 继承）。"""
        layers = self._build_ppr_layers(raw_ppr, para_style_id, table_style_id)

        # 1. 对齐方式
        jc_res = self._resolve_simple_prop(layers, "jc")
        if jc_res.status == ResolutionStatus.RESOLVED and isinstance(jc_res.value, str):
            mapped = JC_TO_ALIGNMENT.get(jc_res.value)
            if mapped is not None:
                alignment = ResolvedValue(
                    value=mapped, status=ResolutionStatus.RESOLVED, source=jc_res.source
                )
            else:
                alignment = ResolvedValue(
                    value=AlignmentType.INDETERMINATE,
                    status=ResolutionStatus.INDETERMINATE,
                    source=f"unrecognized_jc:{jc_res.value}",
                )
        else:
            # 检查 bidi；在无显式 jc 时，OOXML 默认左对齐（LTR）
            bidi_res = self._resolve_simple_prop(layers, "bidi", default_value=False, default_when_missing=True)
            default_align = AlignmentType.RIGHT if bidi_res.value else AlignmentType.LEFT
            alignment = ResolvedValue(
                value=default_align,
                status=ResolutionStatus.RESOLVED,
                source="ooxml_default",
            )

        # 2. 缩进（ind）
        def _resolve_ind(sub_keys: Tuple[str, ...]) -> ResolvedValue:
            for source, props in layers:
                ind = props.get("ind")
                if not ind:
                    continue
                for sk in sub_keys:
                    if sk in ind:
                        return ResolvedValue(
                            value=ind[sk], status=ResolutionStatus.RESOLVED, source=source
                        )
            return ResolvedValue(value=0, status=ResolutionStatus.RESOLVED, source="ooxml_default")

        first_line_twips = _resolve_ind(("firstLine",))
        first_line_chars_raw = _resolve_ind(("firstLineChars",))
        if first_line_chars_raw.source != "ooxml_default" and isinstance(first_line_chars_raw.value, int):
            first_line_chars = ResolvedValue(
                value=first_line_chars_raw.value / 100.0,
                status=ResolutionStatus.RESOLVED,
                source=first_line_chars_raw.source,
            )
        else:
            first_line_chars = ResolvedValue(
                value=0.0, status=ResolutionStatus.RESOLVED, source="ooxml_default"
            )

        left_indent = _resolve_ind(("left", "start"))
        right_indent = _resolve_ind(("right", "end"))

        # 3. 间距与行距（spacing）
        def _resolve_spacing(sub_key: str) -> ResolvedValue:
            for source, props in layers:
                sp = props.get("spacing")
                if sp and sub_key in sp:
                    return ResolvedValue(
                        value=sp[sub_key], status=ResolutionStatus.RESOLVED, source=source
                    )
            return ResolvedValue(value=None, status=ResolutionStatus.INDETERMINATE, source="unknown")

        before_raw = _resolve_spacing("before")
        space_before_pt = (
            ResolvedValue(value=before_raw.value / 20.0, status=ResolutionStatus.RESOLVED, source=before_raw.source)
            if before_raw.status == ResolutionStatus.RESOLVED
            else ResolvedValue(value=0.0, status=ResolutionStatus.RESOLVED, source="ooxml_default")
        )

        after_raw = _resolve_spacing("after")
        space_after_pt = (
            ResolvedValue(value=after_raw.value / 20.0, status=ResolutionStatus.RESOLVED, source=after_raw.source)
            if after_raw.status == ResolutionStatus.RESOLVED
            else ResolvedValue(value=0.0, status=ResolutionStatus.RESOLVED, source="ooxml_default")
        )

        line_raw = _resolve_spacing("line")
        line_rule_raw = _resolve_spacing("lineRule")

        # 4. 分页控制
        keep_with_next = self._resolve_simple_prop(layers, "keep_with_next", False, True)
        keep_lines_together = self._resolve_simple_prop(layers, "keep_lines_together", False, True)
        page_break_before = self._resolve_simple_prop(layers, "page_break_before", False, True)
        widow_control = self._resolve_simple_prop(layers, "widow_control", True, True)

        return EffectiveParagraphFormat(
            alignment=alignment,
            first_line_indent_twips=first_line_twips,
            first_line_indent_chars=first_line_chars,
            left_indent_twips=left_indent,
            right_indent_twips=right_indent,
            space_before_pt=space_before_pt,
            space_after_pt=space_after_pt,
            line_spacing=line_raw,
            line_spacing_rule=line_rule_raw,
            keep_with_next=keep_with_next,
            keep_lines_together=keep_lines_together,
            page_break_before=page_break_before,
            widow_control=widow_control,
        )
