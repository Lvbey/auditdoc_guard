"""真实 DOCX 测试样本生成器（SRS 第十九章 & 第 23 章第 9 条）。

生成 6 个真实可被 Word / WPS / LibreOffice 打开的 .docx 测试样本：
1. sample_fonts.docx
2. sample_alignment.docx
3. sample_tables.docx
4. sample_invisible_chars.docx
5. sample_edge_cases.docx
6. sample_audit_full.docx  （阶段二综合审计报告样本：含合规/违规正文、金额列、疑似金额列、多节横纵向页面、日期落款与不可见字符）
"""

from __future__ import annotations

import zipfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt

SAMPLES_DIR = Path(__file__).resolve().parent / "samples"

THEME_XML = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="AuditDocTheme">
  <a:themeElements>
    <a:fontScheme name="AuditDocFonts">
      <a:majorFont>
        <a:latin typeface="Arial"/>
        <a:ea typeface=""/>
        <a:cs typeface=""/>
        <a:font script="Hans" typeface="\xe9\xbb\x91\xe4\xbd\x93"/>
      </a:majorFont>
      <a:minorFont>
        <a:latin typeface="Times New Roman"/>
        <a:ea typeface=""/>
        <a:cs typeface=""/>
        <a:font script="Hans" typeface="\xe5\xae\x8b\xe4\xbd\x93"/>
      </a:minorFont>
    </a:fontScheme>
  </a:themeElements>
</a:theme>
"""


def _set_run_fonts(run, ea: str | None = None, latin: str | None = None) -> None:
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    if ea:
        rFonts.set(qn("w:eastAsia"), ea)
    if latin:
        rFonts.set(qn("w:ascii"), latin)
        rFonts.set(qn("w:hAnsi"), latin)


def _inject_zip_parts(docx_path: Path, extra_parts: dict[str, bytes]) -> None:
    tmp_path = docx_path.with_suffix(".tmp.docx")
    with zipfile.ZipFile(docx_path, "r") as zin, zipfile.ZipFile(
        tmp_path, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            if item.filename not in extra_parts:
                zout.writestr(item, zin.read(item.filename))
        for name, data in extra_parts.items():
            zout.writestr(name, data)
    tmp_path.replace(docx_path)


def build_sample_fonts() -> Path:
    doc = Document()

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    rPr = normal.element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:eastAsia"), "宋体")
    rFonts.set(qn("w:ascii"), "Times New Roman")
    rFonts.set(qn("w:hAnsi"), "Times New Roman")

    styles_el = doc.styles.element
    styles_el.append(
        parse_xml(
            f"""
            <w:style {nsdecls('w')} w:type="paragraph" w:styleId="AuditBase">
              <w:name w:val="Audit Base"/>
              <w:basedOn w:val="Normal"/>
              <w:rPr>
                <w:rFonts w:eastAsia="仿宋" w:ascii="Arial" w:hAnsi="Arial"/>
                <w:sz w:val="28"/>
              </w:rPr>
            </w:style>
            """
        )
    )
    styles_el.append(
        parse_xml(
            f"""
            <w:style {nsdecls('w')} w:type="paragraph" w:styleId="AuditChild">
              <w:name w:val="Audit Child"/>
              <w:basedOn w:val="AuditBase"/>
              <w:rPr>
                <w:b/>
              </w:rPr>
            </w:style>
            """
        )
    )
    styles_el.append(
        parse_xml(
            f"""
            <w:style {nsdecls('w')} w:type="character" w:styleId="HighlightChar">
              <w:name w:val="Highlight Char"/>
              <w:rPr>
                <w:rFonts w:eastAsia="黑体"/>
                <w:color w:val="FF0000"/>
              </w:rPr>
            </w:style>
            """
        )
    )
    styles_el.append(
        parse_xml(
            f"""
            <w:style {nsdecls('w')} w:type="paragraph" w:styleId="ThemeHeading">
              <w:name w:val="Theme Heading"/>
              <w:rPr>
                <w:rFonts w:eastAsiaTheme="majorEastAsia" w:asciiTheme="majorHAnsi" w:hAnsiTheme="majorHAnsi"/>
                <w:sz w:val="32"/>
              </w:rPr>
            </w:style>
            """
        )
    )

    doc.add_paragraph("第一段：继承默认正文样式，包含中英文混排 Audit Report 2026。")

    p2 = doc.add_paragraph()
    r2 = p2.add_run("第二段：直接设置为仿宋与五号字。")
    _set_run_fonts(r2, ea="仿宋", latin="Times New Roman")
    r2.font.size = Pt(10.5)

    p3 = doc.add_paragraph()
    p3.add_run("第三段前半部分使用默认宋体，")
    r3_mid = p3.add_run("中间部分局部异常加粗并套用黑体字符样式")
    r3_mid.bold = True
    r3_mid._r.get_or_add_rPr().append(parse_xml(f'<w:rStyle {nsdecls("w")} w:val="HighlightChar"/>'))
    p3.add_run("，后半部分恢复默认。")

    p4 = doc.add_paragraph("第四段：通过多层样式继承获得仿宋、Arial、四号与加粗。")
    p4._p.get_or_add_pPr().append(parse_xml(f'<w:pStyle {nsdecls("w")} w:val="AuditChild"/>'))

    p5 = doc.add_paragraph("第五段：主题字体解析测试 Theme Title。")
    p5._p.get_or_add_pPr().append(parse_xml(f'<w:pStyle {nsdecls("w")} w:val="ThemeHeading"/>'))

    out = SAMPLES_DIR / "sample_fonts.docx"
    doc.save(out)
    _inject_zip_parts(out, {"word/theme/theme1.xml": THEME_XML})
    return out


def build_sample_alignment() -> Path:
    doc = Document()
    doc.styles.element.append(
        parse_xml(
            f"""
            <w:style {nsdecls('w')} w:type="paragraph" w:styleId="CenterTitleStyle">
              <w:name w:val="Center Title Style"/>
              <w:pPr>
                <w:jc w:val="center"/>
              </w:pPr>
            </w:style>
            """
        )
    )

    p1 = doc.add_paragraph("左对齐段落")
    p1.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p2 = doc.add_paragraph("居中对齐段落")
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p3 = doc.add_paragraph("右对齐段落（如落款日期：2026年12月29日）")
    p3.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p4 = doc.add_paragraph("两端对齐段落，用于正式审计报告正文排版检查。")
    p4.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p5 = doc.add_paragraph("分散对齐段落")
    p5._p.get_or_add_pPr().append(parse_xml(f'<w:jc {nsdecls("w")} w:val="distribute"/>'))
    p6 = doc.add_paragraph("通过样式继承获得居中对齐的标题")
    p6._p.get_or_add_pPr().append(parse_xml(f'<w:pStyle {nsdecls("w")} w:val="CenterTitleStyle"/>'))

    out = SAMPLES_DIR / "sample_alignment.docx"
    doc.save(out)
    return out


def build_sample_tables() -> Path:
    doc = Document()
    doc.add_paragraph("表1：金额明细表（含表头行与不同列对齐）")

    t1 = doc.add_table(rows=4, cols=3)
    t1.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))

    headers = ["序号", "项目名称", "金额（元）"]
    for idx, h in enumerate(headers):
        p = t1.cell(0, idx).paragraphs[0]
        p.text = h
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    rows_data = [
        ("1", "审计咨询费", "100,000.00", WD_ALIGN_PARAGRAPH.RIGHT),
        ("2", "差旅费", "25,500.00", WD_ALIGN_PARAGRAPH.LEFT),
        ("3", "", "0.00", WD_ALIGN_PARAGRAPH.RIGHT),
    ]
    for r_i, (seq, name, amt, amt_align) in enumerate(rows_data, start=1):
        t1.cell(r_i, 0).paragraphs[0].text = seq
        t1.cell(r_i, 0).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        t1.cell(r_i, 1).paragraphs[0].text = name
        t1.cell(r_i, 1).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
        p_amt = t1.cell(r_i, 2).paragraphs[0]
        p_amt.text = amt
        p_amt.alignment = amt_align

    doc.add_paragraph("表2：合并单元格与嵌套表格测试")

    t2 = doc.add_table(rows=3, cols=3)
    merged_top = t2.cell(0, 0).merge(t2.cell(0, 2))
    merged_top.paragraphs[0].text = "跨三列合并标题"
    merged_left = t2.cell(1, 0).merge(t2.cell(2, 0))
    merged_left.paragraphs[0].text = "垂直合并类别"
    t2.cell(1, 1).paragraphs[0].text = "子项A"
    t2.cell(1, 2).paragraphs[0].text = "500.00"
    t2.cell(2, 1).paragraphs[0].text = "含嵌套表格单元格"

    nested = t2.cell(2, 2).add_table(rows=1, cols=2)
    nested.cell(0, 0).paragraphs[0].text = "内层项"
    nested.cell(0, 1).paragraphs[0].text = "88.88"

    out = SAMPLES_DIR / "sample_tables.docx"
    doc.save(out)
    return out


def build_sample_invisible_chars() -> Path:
    doc = Document()

    doc.add_paragraph("正常审计结论：2026年度财务报表在所有重大方面按照企业会计准则编制，公允反映了财务状况。")
    doc.add_paragraph("零宽空格测试：审计发现\u200B该项目存在问题。")
    doc.add_paragraph("零宽非连接与连接：\u200C中间\u200D文本。")
    doc.add_paragraph("BOM与不换行空格：\uFEFF金额\u00A0为\u202F100元。")
    doc.add_paragraph("全角空格与制表符：\u3000缩进\t对齐。")
    doc.add_paragraph("软连字符与方向标记：soft\u00ADhyphen\u200E和\u200F方向。")
    doc.add_paragraph("双向控制字符：\u202A控制\u202B字符\u202C测试\u202D范围\u202E结束。")
    doc.add_paragraph("双向隔离字符：\u2066隔离\u2067字符\u2068测试\u2069结束。")
    doc.add_paragraph("连续空格与特殊空白：这里有   三个空格和\u2003全角EM空格。")

    tbl = doc.add_table(rows=1, cols=2)
    tbl.cell(0, 0).paragraphs[0].text = "表格项目"
    tbl.cell(0, 1).paragraphs[0].text = "表格\u200B金额"

    sec = doc.sections[0]
    sec.header.paragraphs[0].text = "机密审计页眉\u00A0第1节"
    sec.footer.paragraphs[0].text = "内部审核页脚\u200B请勿外传"

    tb_p = doc.add_paragraph()
    alt_content_xml = parse_xml(
        """
        <w:r
          xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
          xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
          xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
          xmlns:v="urn:schemas-microsoft-com:vml">
          <mc:AlternateContent>
            <mc:Choice Requires="wps">
              <w:drawing>
                <wps:txbx>
                  <w:txbxContent>
                    <w:p><w:r><w:t>文本框内容\u200B单次计数验证</w:t></w:r></w:p>
                  </w:txbxContent>
                </wps:txbx>
              </w:drawing>
            </mc:Choice>
            <mc:Fallback>
              <w:pict>
                <v:textbox>
                  <w:txbxContent>
                    <w:p><w:r><w:t>文本框内容\u200B单次计数验证</w:t></w:r></w:p>
                  </w:txbxContent>
                </v:textbox>
              </w:pict>
            </mc:Fallback>
          </mc:AlternateContent>
        </w:r>
        """
    )
    tb_p._p.append(alt_content_xml)

    out = SAMPLES_DIR / "sample_invisible_chars.docx"
    doc.save(out)

    footnotes_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:footnotes {nsdecls('w')}>
      <w:footnote w:type="separator" w:id="-1">
        <w:p><w:r><w:separator/></w:r></w:p>
      </w:footnote>
      <w:footnote w:id="1">
        <w:p><w:r><w:t>脚注说明\u200B含零宽空格</w:t></w:r></w:p>
      </w:footnote>
    </w:footnotes>
    """.encode("utf-8")
    _inject_zip_parts(out, {"word/footnotes.xml": footnotes_xml})
    return out


def build_sample_edge_cases() -> Path:
    doc = Document()
    doc.core_properties.author = "审计测试员"
    doc.core_properties.last_modified_by = "复核人"

    p = doc.add_paragraph("包含修订记录与隐藏文字的测试段落。")
    r_hid = p.add_run("这是隐藏内部备注文字")
    r_hid._r.get_or_add_rPr().append(OxmlElement("w:vanish"))

    p._p.append(
        parse_xml(
            f'<w:ins {nsdecls("w")} w:id="1" w:author="Tester"><w:r><w:t>【新增修订内容】</w:t></w:r></w:ins>'
        )
    )
    p._p.append(
        parse_xml(
            f'<w:del {nsdecls("w")} w:id="2" w:author="Tester"><w:r><w:delText>【已删除内容】</w:delText></w:r></w:del>'
        )
    )

    out = SAMPLES_DIR / "sample_edge_cases.docx"
    doc.save(out)

    comments_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:comments {nsdecls('w')}>
      <w:comment w:id="0" w:author="复核人">
        <w:p><w:r><w:t>请核实此处金额口径。</w:t></w:r></w:p>
      </w:comment>
    </w:comments>
    """.encode("utf-8")
    _inject_zip_parts(out, {"word/comments.xml": comments_xml})
    return out


def build_sample_audit_full() -> Path:
    """阶段二综合审计报告测试样本。"""
    doc = Document()

    # 设置第 1 节为标准 A4 纵向
    s1 = doc.sections[0]
    s1.page_width = Mm(210)
    s1.page_height = Mm(297)
    s1.orientation = WD_ORIENT.PORTRAIT
    s1.top_margin = Mm(25.4)
    s1.bottom_margin = Mm(25.4)
    s1.left_margin = Mm(31.8)
    s1.right_margin = Mm(31.8)

    # Normal 默认：宋体 / Times New Roman / 12pt
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    rPr = normal.element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:eastAsia"), "宋体")
    rFonts.set(qn("w:ascii"), "Times New Roman")
    rFonts.set(qn("w:hAnsi"), "Times New Roman")

    # 1. 报告主标题（合规：居中、黑体、22pt、加粗）
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rt = p_title.add_run("2026年度财务收支审计报告")
    _set_run_fonts(rt, ea="黑体", latin="Times New Roman")
    rt.font.size = Pt(22)
    rt.bold = True

    # 2. 一级标题（合规：左对齐、黑体、16pt、加粗）
    p_h1 = doc.add_paragraph()
    p_h1.alignment = WD_ALIGN_PARAGRAPH.LEFT
    rh1 = p_h1.add_run("一、审计基本情况")
    _set_run_fonts(rh1, ea="黑体", latin="Times New Roman")
    rh1.font.size = Pt(16)
    rh1.bold = True

    # 3. 合规正文段（两端对齐、首行缩进2字符、宋体小四）
    p_ok = doc.add_paragraph("我们审计了某单位2026年度财务报表，相关财务数据核对无误，格式完全符合审计规范要求。")
    p_ok.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_ok._p.get_or_add_pPr().append(parse_xml(f'<w:ind {nsdecls("w")} w:firstLineChars="200"/>'))

    # 4. 违规正文段（仿宋、五号、异常加粗、左对齐、无首行缩进、含零宽空格）
    p_bad = doc.add_paragraph()
    p_bad.alignment = WD_ALIGN_PARAGRAPH.LEFT
    rb = p_bad.add_run("经核查，该项目存在\u200B格式不统一及未按规范缩进等典型问题，应由检查引擎准确识别。")
    _set_run_fonts(rb, ea="仿宋", latin="Arial")
    rb.font.size = Pt(10.5)
    rb.bold = True

    # 5. 无法自动归类的短段落（应标为 UNKNOWN -> 待确认）
    doc.add_paragraph("内部核对标记")

    # 6. 表格标题 + 金额明细表
    p_tt = doc.add_paragraph()
    p_tt.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rtt = p_tt.add_run("表1：重点费用审定金额明细表")
    _set_run_fonts(rtt, ea="黑体")
    rtt.font.size = Pt(12)
    rtt.bold = True

    t1 = doc.add_table(rows=3, cols=3)
    t1.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for i, h in enumerate(["序号", "项目名称", "审定金额（元）"]):
        p = t1.cell(0, i).paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(h)
        _set_run_fonts(r, ea="宋体", latin="Times New Roman")
        r.font.size = Pt(10.5)
        r.bold = True

    # Row 1 合规金额
    for i, (txt, al) in enumerate([
        ("1", WD_ALIGN_PARAGRAPH.CENTER),
        ("营业收入", WD_ALIGN_PARAGRAPH.LEFT),
        ("1,250,000.00", WD_ALIGN_PARAGRAPH.RIGHT),
    ]):
        p = t1.cell(1, i).paragraphs[0]
        p.alignment = al
        r = p.add_run(txt)
        _set_run_fonts(r, ea="宋体", latin="Times New Roman")
        r.font.size = Pt(10.5)

    # Row 2 违规金额（左对齐 + 1位小数 + 缺千分位）
    for i, (txt, al) in enumerate([
        ("2", WD_ALIGN_PARAGRAPH.CENTER),
        ("管理费用", WD_ALIGN_PARAGRAPH.LEFT),
        ("85000.5", WD_ALIGN_PARAGRAPH.LEFT),
    ]):
        p = t1.cell(2, i).paragraphs[0]
        p.alignment = al
        r = p.add_run(txt)
        _set_run_fonts(r, ea="宋体", latin="Times New Roman")
        r.font.size = Pt(10.5)

    # 7. 疑似金额列（无金额关键词表头但全为财务数字 -> 触发待确认）
    t2 = doc.add_table(rows=3, cols=2)
    t2.cell(0, 0).paragraphs[0].text = "编码"
    t2.cell(0, 1).paragraphs[0].text = "参考值"
    t2.cell(1, 0).paragraphs[0].text = "A01"
    t2.cell(1, 1).paragraphs[0].text = "1,200.00"
    t2.cell(2, 0).paragraphs[0].text = "A02"
    t2.cell(2, 1).paragraphs[0].text = "3,400.00"

    # 8. 新增第 2 节（横向 A4 -> 触发页面方向违规与分节差异提示）
    s2 = doc.add_section()
    s2.orientation = WD_ORIENT.LANDSCAPE
    s2.page_width = Mm(297)
    s2.page_height = Mm(210)
    s2.top_margin = Mm(25.4)
    s2.bottom_margin = Mm(25.4)
    s2.left_margin = Mm(31.8)
    s2.right_margin = Mm(31.8)

    p_sig = doc.add_paragraph("华审会计师事务所")
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_date = doc.add_paragraph("2026年12月29日")
    p_date.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    out = SAMPLES_DIR / "sample_audit_full.docx"
    doc.save(out)
    return out


def generate_all_samples() -> list[Path]:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    return [
        build_sample_fonts(),
        build_sample_alignment(),
        build_sample_tables(),
        build_sample_invisible_chars(),
        build_sample_edge_cases(),
        build_sample_audit_full(),
    ]


if __name__ == "__main__":
    paths = generate_all_samples()
    for p in paths:
        print(f"Generated: {p.name} ({p.stat().st_size} bytes)")
