"""The standard script and storyboard document: the same layout for every video, as an editable Word file."""
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

LOGO = Path(__file__).parents[1] / "assets" / "codencode-logo.png"
TYPES = {"NORMAL": "Normal editing", "AI_STANDARD": "AI standard", "AI_PREMIUM": "AI premium"}
WIDTHS = (1.7, 5.0, 8.3, 8.3, 2.4)  # cm: scene, picture, on screen, voiceover, seconds
MIN_ROWS = 3
GREY = RGBColor(0x5F, 0x5F, 0x5B)


def _clean(text: object) -> str:
    """Word files are XML: control characters would make the file unreadable."""
    return "".join(c for c in str(text or "") if c in "\n\t" or (ord(c) >= 32 and ord(c) not in (0xFFFE, 0xFFFF)
                                                             and not 0xD800 <= ord(c) <= 0xDFFF))


def _shade(cell, colour: str) -> None:
    shd = OxmlElement("w:shd")
    for k, v in (("val", "clear"), ("color", "auto"), ("fill", colour)):
        shd.set(qn(f"w:{k}"), v)
    cell._tc.get_or_add_tcPr().append(shd)


def _row_flag(row, name: str) -> None:
    row._tr.get_or_add_trPr().append(OxmlElement(f"w:{name}"))


def _write(cell, text: str, bold: bool = False) -> None:
    run = cell.paragraphs[0].add_run(_clean(text))
    run.bold = bold


def _widths(table, widths) -> None:
    """Word reads the cell widths, LibreOffice and Google Docs the column widths: set both."""
    for column, width in zip(table.columns, widths):
        column.width = Cm(width)
        for cell in column.cells:
            cell.width = Cm(width)


def _pairs(doc, rows: list[tuple[str, str]], blank_height: float = 0) -> None:
    table = doc.add_table(rows=0, cols=2, style="Table Grid")
    table.alignment, table.autofit = WD_TABLE_ALIGNMENT.CENTER, False
    for label, value in rows:
        row = table.add_row()
        if blank_height:
            row.height = Cm(blank_height)
        _shade(row.cells[0], "F0F0EE")
        _write(row.cells[0], label, bold=True)
        _write(row.cells[1], value)
    _widths(table, (5.2, sum(WIDTHS) - 5.2))


def build(video, creator: str, images: dict[int, bytes]) -> bytes:
    pack = video.pack or {}
    doc = Document()
    doc.core_properties.title = _clean(video.title)
    doc.core_properties.author = "codencode.my"
    s = doc.sections[0]
    s.orientation, s.page_width, s.page_height = WD_ORIENT.LANDSCAPE, Cm(29.7), Cm(21)
    s.left_margin = s.right_margin = Cm(2)
    s.top_margin, s.bottom_margin, s.header_distance = Cm(2.8), Cm(1.6), Cm(1.1)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.paragraph_format.space_after = Pt(2)
    for name, size in (("Title", 24), ("Heading 1", 14)):
        style = doc.styles[name]
        style.font.name, style.font.size, style.font.bold = "Arial", Pt(size), True
        style.font.color.rgb = RGBColor(0x1E, 0x1E, 0x1E)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for key in list(fonts.attrib):  # the theme font would win over Arial
            if "Theme" in key:
                del fonts.attrib[key]
        fonts.set(qn("w:hAnsi"), "Arial")
        for border in style.element.xpath(".//w:pBdr"):
            border.getparent().remove(border)

    s.header.paragraphs[0].add_run().add_picture(str(LOGO), width=Cm(4))
    doc.add_paragraph(_clean(video.title), style="Title")
    _pairs(doc, [("Video type", TYPES.get(video.video_type, video.video_type)), ("Made by", creator),
                 ("Due date", video.due_date.strftime("%d %b %Y") if video.due_date else "")])

    doc.add_heading("1. Script", 1)
    _pairs(doc, [("Hook (first 3 seconds)", pack.get("hook", "")), ("Main points", pack.get("points", "")),
                 ("Call to action", pack.get("cta", ""))], blank_height=1.0)
    if video.script_url:
        doc.add_paragraph(f"Script link: {_clean(video.script_url)}")

    doc.add_heading("2. Storyboard", 1)
    scenes = [x for x in pack.get("scenes", []) if x.get("visual", "").strip() or x.get("voice", "").strip()
              or x.get("image_id") or x.get("seconds")]
    table = doc.add_table(rows=1, cols=5, style="Table Grid")
    table.alignment, table.autofit = WD_TABLE_ALIGNMENT.CENTER, False
    for cell, label in zip(table.rows[0].cells, ("Scene", "Picture", "On screen", "Voiceover or text", "Seconds")):
        _shade(cell, "1E1E1E")
        _write(cell, label, bold=True)
        cell.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    _row_flag(table.rows[0], "tblHeader")
    for i in range(max(MIN_ROWS, len(scenes))):
        scene = scenes[i] if i < len(scenes) else {}
        row = table.add_row()
        _row_flag(row, "cantSplit")
        row.height = Cm(2.6)
        _write(row.cells[0], str(i + 1), bold=True)
        if data := images.get(scene.get("image_id") or 0):
            picture = row.cells[1].paragraphs[0].add_run().add_picture(BytesIO(data))
            scale = min(Cm(4.5) / picture.width, Cm(5) / picture.height)
            picture.width, picture.height = int(picture.width * scale), int(picture.height * scale)
        _write(row.cells[2], scene.get("visual", ""))
        _write(row.cells[3], scene.get("voice", ""))
        _write(row.cells[4], "" if scene.get("seconds") is None else str(scene["seconds"]))
    _widths(table, WIDTHS)
    if total := sum(x.get("seconds") or 0 for x in scenes):
        total_line = doc.add_paragraph()
        total_line.paragraph_format.space_before = Pt(6)
        total_line.add_run(f"Total length: {total // 60}:{total % 60:02d}").bold = True
    if video.storyboard_url:
        doc.add_paragraph(f"Storyboard link: {_clean(video.storyboard_url)}")

    doc.add_heading("3. Posting", 1)
    _pairs(doc, [("Caption and hashtags", pack.get("caption", "")), ("Finished video", video.video_url or "")],
           blank_height=1.0)
    foot = s.footer.paragraphs[0].add_run("Codencode video script and storyboard")
    foot.font.size, foot.font.color.rgb = Pt(8.5), GREY
    out = BytesIO()
    doc.save(out)
    return out.getvalue()
