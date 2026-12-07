import io
import json
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from PIL import Image, ImageColor, ImageDraw
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as PdfImage
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import db
from .config import ROOT, SAMPLES
from .storage import read_stored
from .studies import BONES

REFERENCE = json.loads((ROOT / "arayuz/src/measurement-reference.json").read_text(encoding="utf-8"))
REFERENCE_ASSETS = {figure["path"] for section in REFERENCE["figures"] for figure in section["figures"]}
REFERENCE_FIGURES_AVAILABLE = all((SAMPLES / path).is_file() for path in REFERENCE_ASSETS)
WIDTH = 511
GREEN = colors.HexColor("#106759")
INK = colors.HexColor("#172c35")
MUTED = colors.HexColor("#4f6370")
LINE = colors.HexColor("#dce7e8")
MONTHS = "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split()

for family, filename in (("OrtoRoboto", "Roboto-Regular.ttf"), ("OrtoRobotoBold", "Roboto-Medium.ttf")):
    pdfmetrics.registerFont(TTFont(family, str(ROOT / "backend/fonts" / filename)))
pdfmetrics.registerFontFamily("OrtoRoboto", normal="OrtoRoboto", bold="OrtoRobotoBold")


def paragraph(value, *, size=10, color=INK, bold=False, right=False, after=0):
    style = ParagraphStyle(
        "report", fontName="OrtoRobotoBold" if bold else "OrtoRoboto",
        fontSize=size, leading=size * 1.24, textColor=color,
        alignment=TA_RIGHT if right else 0, spaceAfter=after,
    )
    text = escape(str(value).replace("–", "-")).replace("\n", "<br/>")
    return Paragraph(text, style)


def date_label(value):
    date = datetime.fromisoformat(value).astimezone(ZoneInfo("Europe/Istanbul"))
    return f"{date.day} {MONTHS[date.month - 1]} {date.year}"


def degree(value):
    return "—" if value is None else f"{value:.1f}°".replace(".", ",")


def draw_strokes(mask, strokes):
    pen = ImageDraw.Draw(mask)
    for stroke in strokes:
        radius = stroke["radius"]
        color = 0 if stroke["mode"] == "erase" else 255
        points = [(point["x"], point["y"]) for point in stroke["points"]]
        if len(points) > 1:
            pen.line(points, fill=color, width=round(radius * 2), joint="curve")
        for x, y in points:
            pen.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)


def overview(run):
    masks = {row["bone_code"]: row["storage_key"] for row in db.all_rows(
        "SELECT bone_code,storage_key FROM bone_masks WHERE analysis_run_id=$1", (run["id"],))}
    with Image.open(io.BytesIO(read_stored(run["image_key"])), formats=["PNG", "JPEG"]) as source:
        image = source.convert("RGB")
    if image.size != (512, 512):
        raise ValueError("Rapor görüntüsünün boyutu geçersiz.")
    for key, (code, _, color) in BONES.items():
        if code not in masks:
            continue
        with Image.open(io.BytesIO(read_stored(masks[code])), formats=["PNG", "JPEG"]) as source:
            mask = source.convert("L").point(lambda value: 255 if value >= 128 else 0)
        draw_strokes(mask, [stroke for stroke in run["annotation_strokes"] if stroke["bone"] == key])
        image.paste(ImageColor.getrgb(color), (0, 0, 512, 512), mask.point(lambda value: round(value * .4)))
    pen = ImageDraw.Draw(image)
    for point in (run["points"] or {}).values():
        x, y = point["x"], point["y"]
        pen.ellipse((x - 3.3, y - 3.3, x + 3.3, y + 3.3), fill="#f5fcff", outline="#173649")
    result = io.BytesIO()
    image.crop((25, 162, 505, 412)).save(result, format="JPEG", quality=93)
    result.seek(0)
    return result


def heading(title, detail, label):
    banner = Table([[paragraph("OrtoLab", size=17, color=GREEN, bold=True),
                     paragraph(label, size=9, right=True, color=GREEN, bold=True)]],
                   colWidths=[WIDTH / 2, WIDTH / 2])
    banner.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 9), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                ("LINEBELOW", (0, 0), (-1, -1), .6, LINE)]))
    return [banner, Spacer(1, 11), paragraph(title, size=23, bold=True, after=4),
            paragraph(detail, size=10, color=MUTED, after=11)]


def meta(report):
    side = {"left": "Sol ayak", "right": "Sağ ayak"}.get(report["side"], "Belirtilmemiş")
    fields = [("Görünüm", "Lateral"), ("Ayak tarafı", side),
              ("Analiz sürümü", report["revisionLabel"]), ("Rapor tarihi", date_label(report["createdAt"]))]
    table = Table([[[paragraph(label, size=9, color=MUTED, after=3), paragraph(value, bold=True)]
                    for label, value in fields]], colWidths=[WIDTH / 4] * 4)
    table.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return table


def measurements(report):
    name, definition, *ranges = REFERENCE["columns"]
    heading = "GT ölçümü" if report["valueSource"] == "reference" else "Analiz ölçümü"
    rows = [[paragraph(value, bold=True, color=GREEN, size=9) for value in [name, definition, heading, *ranges]]]
    for measurement in REFERENCE["measurements"]:
        code = measurement["code"]
        rows.append([
            [paragraph(code, bold=True, size=9), paragraph(measurement["name"], size=8, color=MUTED)],
            paragraph(measurement["definition"], size=9),
            paragraph(degree(report["values"].get(code)), size=9, bold=True),
            *[paragraph(measurement[key], size=9) for key in ("normal", "planus", "cavus")],
        ])
    table = Table(rows, colWidths=[86, 136, 63, 71, 92, 63], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eaf5f2")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f8f9")]),
        ("LINEBELOW", (0, 0), (-1, -1), .4, LINE),
    ]))
    return table


def reference_figures(section):
    steps = section["steps"]
    columns = []
    for figure in section["figures"]:
        path = SAMPLES / figure["path"]
        image = PdfImage(str(path))
        scale = min(249 / image.imageWidth, 163 / image.imageHeight)
        image.drawWidth, image.drawHeight = image.imageWidth * scale, image.imageHeight * scale
        image.hAlign = "LEFT"
        columns.append([paragraph(figure["label"], size=9, bold=True, after=4), image])
    table = Table([columns], colWidths=[WIDTH / 2] * 2, hAlign="LEFT")
    table.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [paragraph(section["code"], size=15, bold=True, color=GREEN, after=4),
            paragraph(steps[0], after=5), table,
            *[paragraph(step, size=9, color=MUTED, after=3) for step in steps[1:]], Spacer(1, 12)]


def render_pdf(report, run):
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=35, bottomMargin=43,
        title=report["experimentTitle"] + " - Ölçüm raporu", author="OrtoLab",
    )
    identifier = f"Vaka {REFERENCE['caseCode']}" if report["isExample"] else f"Deney {report['experimentId']}"

    def footer(canvas, _):
        canvas.setFillColor(MUTED)
        canvas.setFont("OrtoRoboto", 8)
        canvas.drawString(42, 25, f"OrtoLab / {identifier}")
        canvas.drawRightString(A4[0] - 42, 25, str(canvas.getPageNumber()))

    story = heading("Ayak röntgeni ölçüm raporu", f"{report['experimentTitle']} · {identifier}",
                    "ÖRNEK ÖLÇÜM" if report["isExample"] else "ÖLÇÜM RAPORU")
    story += [meta(report), Spacer(1, 7), paragraph("Röntgen ve ölçüm noktaları", size=12, bold=True, after=6),
              PdfImage(overview(run), width=WIDTH, height=WIDTH * 250 / 480),
              Spacer(1, 14), paragraph(REFERENCE["heading"], size=13, bold=True, after=7),
              measurements(report), Spacer(1, 8), paragraph("Kaynak görüntü   " + report["sourceName"], size=9, color=MUTED, after=3),
              paragraph("Ölçüm tanımları ve eşikler   " + REFERENCE["measurementSource"], size=9, color=MUTED)]
    if report["valueSource"] == "reference":
        story.append(paragraph("Vaka " + REFERENCE["caseCode"] + " GT değerleri   " + REFERENCE["caseSource"],
                               size=9, color=MUTED))
    if REFERENCE_FIGURES_AVAILABLE:
        for sections in (REFERENCE["figures"][:2], REFERENCE["figures"][2:]):
            story += [PageBreak(), *heading("Açı çizimleri",
                                           REFERENCE["measurementSource"] + " · Normal ve pes planus örnekleri",
                                           "ÖLÇÜM BELGESİ")]
            for section in sections:
                story += reference_figures(section)
    if report["note"]:
        story += [paragraph("Rapor notu", size=12, bold=True, after=5), paragraph(report["note"])]
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
