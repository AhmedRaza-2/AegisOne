"""
AegisOne final pitch deck for AeroHack (AEROFUSION 2026), built on the NICAT template ("Pitch deck.pptx" at repo root).

    python presentation/aerofusion-2026/final-deck/build_deck.py

Writes AegisOne_AeroHack_Final.pptx next to this file (then export to PDF in PowerPoint, or run export_pdf.ps1).
Slide order follows the participant guide: Problem, Solution, Market, Competition, Business model, Financials,
Spinoff, Team & ask. Every number is from docs/BUSINESS_MODEL.md, docs/TEST_REPORT.md or a linked public source.
"""
import copy
import io
import pathlib

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TEMPLATE = ROOT / "Pitch deck.pptx"
OUT = HERE / "AegisOne_AeroHack_Final.pptx"
SHOTS = ROOT / "presentation" / "demo-video" / "record" / "shots"

NAVY = RGBColor(0x0A, 0x19, 0x31)
TITLE = RGBColor(0x1D, 0x30, 0x5F)          # template title colour
BLUE = RGBColor(0x1F, 0x6F, 0xB5)
SKY = RGBColor(0x5D, 0xB8, 0xFF)
ORANGE = RGBColor(0xF2, 0x7A, 0x1A)
RED = RGBColor(0xD6, 0x3B, 0x2F)
GREEN = RGBColor(0x0F, 0x8A, 0x5A)
GREEN_L = RGBColor(0xE3, 0xF6, 0xEC)
GREY = RGBColor(0x4A, 0x5B, 0x70)
GREY_L = RGBColor(0x8A, 0x99, 0xAA)
LINE = RGBColor(0xD5, 0xDE, 0xE8)
PALE = RGBColor(0xF3, 0xF7, 0xFB)
PALE_B = RGBColor(0xE6, 0xF0, 0xFA)
PALE_O = RGBColor(0xFF, 0xF1, 0xE4)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
F = "Segoe UI"
FB = "Segoe UI Semibold"
FX = "Segoe UI Black"


# ---------------------------------------------------------------- helpers
def tb(s, x, y, w, h, parts, size=18, color=NAVY, font=F, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.0,
       wrap=True):
    """Text box. parts: str, or list of paragraphs; a paragraph is str or list of (text, {opts}) runs."""
    box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = wrap
    tf.vertical_anchor = anchor
    for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, m, 0)
    paras = parts if isinstance(parts, list) else [parts]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        runs = para if isinstance(para, list) else [(para, {})]
        for text, o in runs:
            r = p.add_run()
            r.text = text
            r.font.name = o.get("font", font)
            r.font.size = Pt(o.get("size", size))
            r.font.bold = o.get("bold", False)
            r.font.color.rgb = o.get("color", color)
            if o.get("link"):
                r.hyperlink.address = o["link"]
        if isinstance(para, list) and para and para[0][1].get("space"):
            p.space_before = Pt(para[0][1]["space"])
    return box


def rect(s, x, y, w, h, fill=None, line=None, lw=1.0, radius=None, shape=None):
    kind = shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE)
    r = s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius is not None and kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        r.adjustments[0] = radius
    if fill is None:
        r.fill.background()
    else:
        r.fill.solid()
        r.fill.fore_color.rgb = fill
    if line is None:
        r.line.fill.background()
    else:
        r.line.color.rgb = line
        r.line.width = Pt(lw)
    r.shadow.inherit = False
    return r


def label(s, x, y, w, h, text, fill, color=WHITE, size=16, font=FB, radius=0.18, align=PP_ALIGN.CENTER, line=None):
    r = rect(s, x, y, w, h, fill=fill, radius=radius, line=line)
    tf = r.text_frame
    for m in ("margin_left", "margin_right"):
        setattr(tf, m, Inches(0.12))
    tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = True
    paras = text if isinstance(text, list) else [text]
    for i, t in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        runs = t if isinstance(t, list) else [(t, {})]
        for txt, o in runs:
            run = p.add_run()
            run.text = txt
            run.font.name = o.get("font", font)
            run.font.size = Pt(o.get("size", size))
            run.font.bold = o.get("bold", False)
            run.font.color.rgb = o.get("color", color)
    return r


def arrow(s, x1, y1, x2, y2, color=BLUE, w=3.0):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


def line(s, x1, y1, x2, y2, color=LINE, w=1.25, dash=False):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(w)
    if dash:
        ln = c.line._get_or_add_ln()
        ln.append(ln.makeelement(qn("a:prstDash"), {"val": "dash"}))
    return c


def circle(s, x, y, d, fill, line_c=None, lw=0):
    c = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    c.fill.solid()
    c.fill.fore_color.rgb = fill
    if line_c is None:
        c.line.fill.background()
    else:
        c.line.color.rgb = line_c
        c.line.width = Pt(lw)
    c.shadow.inherit = False
    return c


def picture(s, path, x, y, w=None, h=None, border=None):
    pic = s.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)
    if border:
        pic.line.color.rgb = border
        pic.line.width = Pt(1.5)
    return pic


def head(s, kicker, title, sub=None, y=1.42):
    tb(s, 0.9, y, 12, 0.4, kicker.upper(), size=15, color=ORANGE, font=FB)
    tb(s, 0.9, y + 0.38, 18.2, 0.9, title, size=38, color=TITLE, font=FX)
    if sub:
        tb(s, 0.9, y + 1.22, 18.2, 0.5, sub, size=19, color=GREY)


def foot(s, runs, y=10.52):
    tb(s, 0.9, y, 18.2, 0.35, [runs], size=10, color=GREY_L)


def strip(slide, keep_photo=False):
    """Keep the template's logo header and bottom colour bar; drop the photo, the sky panel and the template text."""
    for sh in list(slide.shapes):
        keep = sh.name == "Group 3" or (sh.shape_type == 5 and sh.top > Emu(10000000)) or (keep_photo and sh.name == "Freeform 2")
        if not keep:
            sh._element.getparent().remove(sh._element)


def logo_png():
    im = Image.open(ROOT / "frontend" / "landing" / "public" / "logo.png").convert("RGBA")
    im = im.crop(im.split()[3].point(lambda a: 255 if a > 40 else 0).getbbox())
    out = HERE / "_logo.png"
    im.save(out)
    return out


def check(s, x, y, ok, size=0.36):
    if ok is True:
        c = circle(s, x, y, size, GREEN)
        tb(s, x, y - 0.02, size, size, "✓", size=15, color=WHITE, font=FB, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    elif ok is False:
        tb(s, x, y - 0.02, size, size, "—", size=15, color=GREY_L, font=FB, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    else:
        tb(s, x - 0.35, y + 0.02, size + 0.7, size, ok, size=11, color=GREY, font=FB, align=PP_ALIGN.CENTER,
           anchor=MSO_ANCHOR.MIDDLE)


# ---------------------------------------------------------------- deck
# Design rules: one idea per slide, few boxes, big type, lots of white space. Navy for structure, green for us,
# orange only for the attacker / the one number to remember.
prs = Presentation(str(TEMPLATE))
S = list(prs.slides)                       # 11 template slides
LOGO = logo_png()
sup = [("Dr. Ashfaq Hussain Farooqi", "HOD Computer Science, Air University"),
       ("M. Nadeem Ashraf", "CISO, U Bank"),
       ("Ms. Maryam Tauheed", "Manager SE, INARA Technologies")]

# ---- 1. Title ---------------------------------------------------------------------------------------------------
s = S[0]
strip(s, keep_photo=True)
veil = rect(s, 0, 1.125, 20, 8.93, fill=WHITE)
clr = veil.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
clr.append(clr.makeelement(qn("a:alpha"), {"val": "85000"}))
picture(s, LOGO, 0.95, 1.85, h=1.55)
tb(s, 2.95, 1.9, 8, 1.0, "AegisOne", size=62, color=TITLE, font=FX)
tb(s, 3.0, 2.92, 8, 0.45, "AI PHISHING DEFENCE", size=16, color=BLUE, font=FB)
tb(s, 0.95, 4.15, 9.3, 1.6, [[("Stops phishing ", {}), ("before anyone clicks", {"color": ORANGE}),
                              (", on the company's own server.", {})]], size=34, color=NAVY, font=FX, spacing=0.95)
line(s, 0.95, 6.35, 10.0, 6.35, color=LINE, w=1.5)
tb(s, 0.95, 6.6, 4.0, 0.3, "TEAM · AIR UNIVERSITY", size=11, color=BLUE, font=FB)
tb(s, 0.95, 6.95, 4.0, 1.4, [[("Ahmed Raza", {})], [("M. Muhid", {})], [("Ali Bin Mohsin", {})]], size=18, color=NAVY,
   font=FB, spacing=1.15)
tb(s, 4.75, 6.6, 5.5, 0.3, "SUPERVISED AND MENTORED BY", size=11, color=BLUE, font=FB)
tb(s, 4.75, 6.95, 5.6, 2.4, [p for n, r in sup for p in ([(n, {"font": FB, "size": 15})], [(r, {"size": 12, "color": GREY})])],
   size=15, color=NAVY, spacing=1.0)
# a clean drawn verdict instead of a busy screenshot
rect(s, 11.2, 2.3, 7.9, 4.75, fill=NAVY, radius=0.05)
label(s, 11.6, 2.75, 7.1, 0.62, [[("A message says:  ", {"color": SKY, "font": F}), ("\u201cAccount suspended. Verify now\u201d", {})]],
      RGBColor(0x12, 0x28, 0x4A), size=15, align=PP_ALIGN.LEFT, radius=0.3)
label(s, 11.6, 3.55, 7.1, 0.62, [[("Link:  ", {"color": SKY, "font": F}), ("hbl-corp-verify.info", {"color": ORANGE})]],
      RGBColor(0x12, 0x28, 0x4A), size=15, align=PP_ALIGN.LEFT, radius=0.3)
label(s, 11.6, 4.55, 2.6, 0.75, "BLOCKED", GREEN, size=22, font=FX, radius=0.2)
tb(s, 14.45, 4.5, 4.4, 1.0, "before the page opens", size=16, color=WHITE, font=FB, anchor=MSO_ANCHOR.MIDDLE)
tb(s, 11.6, 5.55, 7.1, 1.2, [[("Why: ", {"font": FB, "color": SKY}), ("it looks like HBL, but the link goes to hbl-corp-verify.info, "
                                                                       "not hbl.com.", {})]], size=15, color=WHITE, spacing=1.05)
tb(s, 11.2, 7.3, 7.9, 0.5, [[("See it live:  ", {"font": FB, "color": NAVY}),
                             ("aegis-one-n6y9.vercel.app", {"color": BLUE, "font": FB, "link": "https://aegis-one-n6y9.vercel.app/"})]],
   size=16, color=GREY)

# ---- 2. Problem -------------------------------------------------------------------------------------------------
s = S[1]
strip(s)
head(s, "1 · The problem", "One click on a fake link. Money gone, data gone.")
stats = [("150,542", "cybercrime complaints in Pakistan in 2025; 81,996 were financial fraud"),
         ("+35%", "more cybercrime than the year before"),
         ("Millions", "of rupees: what one successful phishing attack can cost a company")]
yy = 3.2
for big, small in stats:
    rect(s, 0.9, yy, 0.1, 1.2, fill=ORANGE)
    tb(s, 1.25, yy - 0.05, 8.4, 0.75, big, size=42, color=NAVY, font=FX)
    tb(s, 1.27, yy + 0.72, 8.2, 0.5, small, size=16, color=GREY)
    yy += 1.75
tb(s, 0.9, 8.6, 9.0, 0.9, [[("Who has it: ", {"font": FB, "color": NAVY}),
                            ("banks, fintech, IT exporters and the aerospace and defence suppliers around NASTP.", {})]],
   size=16, color=GREY)
# aerospace evidence: the cloned SUPARCO login
tb(s, 10.6, 3.15, 8.5, 0.4, "EVEN AEROSPACE IS A TARGET", size=13, color=RED, font=FB)
rect(s, 10.6, 3.65, 8.5, 4.4, fill=WHITE, line=LINE, radius=0.03)
rect(s, 10.6, 3.65, 8.5, 0.6, fill=RGBColor(0xEE, 0xF1, 0xF5), radius=0.1)
for i, c in enumerate([RED, ORANGE, GREEN]):
    circle(s, 10.82 + i * 0.27, 3.86, 0.17, c)
label(s, 11.75, 3.77, 7.1, 0.38, [[("⚠  owa-suparco-gov-pk-owa-autho", {"color": RED, "font": FB}), (".pages.dev", {"color": RED})]],
      WHITE, size=12, align=PP_ALIGN.LEFT, radius=0.5, line=RGBColor(0xF3, 0xC4, 0xBF))
tb(s, 11.1, 4.55, 7.5, 0.5, "Outlook Web App", size=22, color=RGBColor(0x0F, 0x5C, 0xB8), font=FB)
tb(s, 11.1, 5.05, 7.5, 0.4, "Sign in to continue to SUPARCO mail", size=14, color=GREY)
for i, ph in enumerate(["name@suparco.gov.pk", "Password"]):
    rect(s, 11.1, 5.6 + i * 0.68, 7.5, 0.52, fill=WHITE, line=LINE)
    tb(s, 11.25, 5.7 + i * 0.68, 6, 0.4, ph, size=13, color=GREY_L)
label(s, 11.1, 7.07, 2.2, 0.55, "Sign in", RGBColor(0x0F, 0x5C, 0xB8), size=14, radius=0.08)
tb(s, 10.6, 8.3, 8.5, 1.2, "In 2025, hackers built fake mail logins for SUPARCO and the Pakistan Airports Authority "
                         "to steal staff passwords.", size=16, color=NAVY, spacing=1.05)
foot(s, [("Sources: ", {}), ("NCCIA to the National Assembly, Jan 2026", {"link": "https://profit.pakistantoday.com.pk/2026/01/17/nccia-received-over-150000-complaints-last-year-including-81000-linked-to-financial-fraud-na-told"}),
         (" · ", {}), ("Business Recorder", {"link": "https://www.brecorder.com/news/amp/40388687"}),
         (" · ", {}), ("IBM Cost of a Data Breach 2025", {"link": "https://www.ibm.com/reports/data-breach"}),
         (" · ", {}), ("Hunt.io, Operation SouthNet", {"link": "https://hunt.io/blog/operation-southnet-sidewinder-south-asia-maritime-phishing"})])

# ---- 3. Solution ------------------------------------------------------------------------------------------------
s = S[2]
strip(s)
head(s, "2 · The solution", "AegisOne checks every link before anyone clicks.")
steps = [("1", "A scam arrives", "E-mail, WhatsApp, web link or QR code", ORANGE),
         ("2", "Chrome shield", "On every employee's browser", BLUE),
         ("3", "Private AI", "On the company's own server", NAVY),
         ("4", "Blocked + why", "Explained in plain words", GREEN)]
x0, bw, gap = 0.9, 3.95, 0.8
for i, (n, t, d, c) in enumerate(steps):
    x = x0 + i * (bw + gap)
    circle(s, x, 3.15, 0.75, c)
    tb(s, x, 3.15, 0.75, 0.75, n, size=24, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, x + 0.95, 3.12, bw - 0.95, 0.5, t, size=21, color=NAVY, font=FX)
    tb(s, x + 0.95, 3.6, bw - 0.95, 0.6, d, size=14, color=GREY)
    if i < 3:
        arrow(s, x + bw - 0.05, 3.53, x + bw + gap - 0.25, 3.53, color=GREY_L, w=2.5)
rect(s, 0.9, 4.75, 9.3, 5.36, fill=NAVY, radius=0.03)
picture(s, SHOTS / "phish_explain.png", 1.05, 4.9, w=9.0)
tb(s, 11.2, 4.75, 7.9, 0.35, "BUILT AND TESTED", size=12, color=BLUE, font=FB)
proof = [("93.8%", "of 599 fresh, live phishing sites blocked or warned"),
         ("96.3%", "of real Pakistani scam messages caught, 2.4% false alarms"),
         ("15", "modules working: dashboards, incident log, staff training")]
for i, (big, small) in enumerate(proof):
    y = 5.2 + i * 1.6
    tb(s, 11.2, y, 7.9, 0.75, big, size=40, color=GREEN, font=FX)
    tb(s, 11.2, y + 0.78, 7.9, 0.7, small, size=15, color=GREY)
foot(s, [("Tests: live OpenPhish feed, Nov 2026; Siddiq 2026 Pakistani message set, never used in training (docs/TEST_REPORT.md). "
          "Screen: the working prototype.", {})])

# ---- 3b. Why now -----------------------------------------------------------------------------------------------
s = S[3]
strip(s)
head(s, "Why now", "Scams got smarter and moved to WhatsApp. Old filters can't keep up.")
whys = [("AI writes the scams", "Calm, fluent messages in English and Roman Urdu. Keyword filters miss them.", ORANGE),
        ("Work moved to WhatsApp & QR", "E-mail filters never see these messages or links.", BLUE),
        ("Government is raising the alarm", "Oct 2026: National CERT warns of fake NADRA, FBR and HEC sites stealing data.", NAVY)]
for i, (h, d, c) in enumerate(whys):
    x = 0.9 + i * 6.15
    rect(s, x, 3.4, 5.85, 0.14, fill=c)
    tb(s, x, 3.85, 5.85, 1.2, h, size=28, color=NAVY, font=FX, spacing=0.95)
    tb(s, x, 5.2, 5.6, 1.6, d, size=17, color=GREY, spacing=1.1)
rect(s, 0.9, 7.6, 18.2, 1.6, fill=PALE_B, radius=0.08)
tb(s, 1.3, 7.6, 17.4, 1.6, [[("AegisOne reads the message, the link and the page, in Urdu too, ", {}),
                             ("on the company's own server.", {"font": FX, "color": GREEN})]], size=22, color=NAVY, font=FB,
   anchor=MSO_ANCHOR.MIDDLE)
foot(s, [("Sources: ", {}), ("ProPakistani, 5 Oct 2026 (National CERT advisory)", {"link": "https://propakistani.pk/2026/10/05/fake-govt-websites-are-actively-stealing-public-data/"}),
         (" · AI-rewritten scam test: docs/TEST_REPORT.md s16.4", {})])

# ---- 4. Market --------------------------------------------------------------------------------------------------
s = S[4]
strip(s)
head(s, "3 · Market", "A PKR 750 billion market. We start with Pakistan's offices.")
cx, base = 5.0, 10.15
for d, fill in [(7.0, PALE_B), (4.6, RGBColor(0xC4, 0xDE, 0xF6)), (2.35, BLUE)]:
    circle(s, cx - d / 2, base - d, d, fill)
for lab, val, note, ty, col in [("TAM · WORLD", "PKR 750 B", "phishing protection, growing 14.5% a year", 3.55, TITLE),
                                ("SAM · PAKISTAN", "PKR 700 crore", "1.5 million office workers", 6.0, TITLE),
                                ("SOM · 3 YEARS", "PKR 1.2 cr", "a year · 35 companies", 8.3, WHITE)]:
    tb(s, cx - 2.3, ty, 4.6, 0.3, lab, size=11, color=BLUE if col != WHITE else SKY, font=FB, align=PP_ALIGN.CENTER)
    tb(s, cx - 2.3, ty + 0.3, 4.6, 0.6, val, size=24 if col != WHITE else 21, color=col, font=FX, align=PP_ALIGN.CENTER)
    tb(s, cx - 2.3, ty + 0.92, 4.6, 0.5, note, size=12, color=GREY if col != WHITE else WHITE, align=PP_ALIGN.CENTER)
tb(s, 10.4, 3.2, 8.7, 0.35, "WHO BUYS, IN ORDER", size=12, color=BLUE, font=FB)
ladder = [("1", "IT & BPO exporters, software houses, fintech", "Their clients ask for proof of security."),
          ("2", "Banks, microfinance, telecom", "State Bank rules; fraud hits them daily."),
          ("3", "Aerospace & defence, hospitals, universities", "Data must never leave the building.")]
for i, (n, who, why) in enumerate(ladder):
    y = 3.75 + i * 1.85
    circle(s, 10.4, y, 0.8, NAVY)
    tb(s, 10.4, y, 0.8, 0.8, n, size=22, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, 11.5, y - 0.02, 7.6, 0.5, who, size=18, color=NAVY, font=FX)
    tb(s, 11.5, y + 0.48, 7.6, 0.45, why, size=14, color=GREY)
    if i < 2:
        line(s, 10.8, y + 0.85, 10.8, y + 1.8, color=LINE, w=2)
foot(s, [("TAM: ", {}), ("TechSci Research (USD 2.68B in 2024)", {"link": "https://www.techsciresearch.com/report/phishing-protection-market/30330.html"}),
         (" · SAM: office workers × our average price of PKR 4,200 a year · SOM: our 3-year plan · PKR 280 = USD 1", {})])

# ---- 5. Competition ---------------------------------------------------------------------------------------------
s = S[7]
strip(s)
head(s, "4 · Competition", "Others cover one part from abroad. We cover more, on your server.")
cols = ["Checks\ne-mail", "Links in\ne-mail", "Fake sites from\nany app", "Reads WhatsApp\nmessages", "Training\n& drills",
        "Data stays on\nyour server", "Proven at\nlarge scale", "Price per user\na month"]
rows = [("Check Point Harmony Email", "AI e-mail security (ex-Avanan)",
         "https://sc1.checkpoint.com/documents/Harmony_Email_and_Collaboration/Topics-Harmony-Email-Collaboration-Admin-Guide/Security_Awareness_Training.htm",
         [True, True, False, False, "add-on", False, True, "PKR 1,280+"]),
        ("IRONSCALES", "AI e-mail security + training", "https://www.capterra.com/p/201112/IRONSCALES/pricing/",
         [True, True, False, False, True, False, True, "PKR 1,090+"]),
        ("Proofpoint Essentials", "E-mail security for SMBs", "https://help.proofpoint.com/Essentials/Additional_Resources/Proofpoint_Essentials___Packages_Overview",
         [True, True, False, False, "add-on", False, True, "PKR 1,100+"]),
        ("Push Security", "Browser phishing protection", "https://pushsecurity.com/pricing",
         [False, True, True, False, "tips", False, True, "PKR 1,400"]),
        ("AegisOne", "One product, built for Pakistan", None,
         ["in browser", True, True, True, True, True, "pilots\n2027", "PKR 250–600"])]
tx, cw0, ry0, rh = 0.9, 4.35, 3.05, 0.76
widths = [1.6] * 7 + [2.0]
xs = [tx + cw0 + sum(widths[:j]) for j in range(len(widths))]
total_w = cw0 + sum(widths)
rect(s, tx, ry0, total_w, 0.85, fill=NAVY, radius=0.08)
tb(s, tx + 0.25, ry0 + 0.05, cw0, 0.75, "Main competitors", size=14, color=WHITE, font=FB, anchor=MSO_ANCHOR.MIDDLE)
for j, c in enumerate(cols):
    tb(s, xs[j], ry0 + 0.05, widths[j], 0.75, c, size=11, color=WHITE, font=FB, align=PP_ALIGN.CENTER,
       anchor=MSO_ANCHOR.MIDDLE, spacing=0.95)
for i, (name, what, link, vals) in enumerate(rows):
    y = ry0 + 0.95 + i * rh
    us = name == "AegisOne"
    if us:
        rect(s, tx - 0.05, y - 0.02, total_w + 0.1, rh + 0.02, fill=GREEN_L, line=GREEN, lw=2, radius=0.14)
    else:
        line(s, tx, y + rh, tx + total_w, y + rh)
    r1 = (name, {"font": FX if us else FB, "color": GREEN if us else NAVY, "size": 15})
    if link:
        r1[1]["link"] = link
    tb(s, tx + 0.25, y + 0.08, cw0 - 0.3, rh - 0.1, [[r1], [(what, {"size": 11, "color": GREY})]], size=15, spacing=0.95)
    for j, v in enumerate(vals):
        xc = xs[j] + widths[j] / 2
        if j == len(vals) - 1:
            tb(s, xs[j], y + 0.1, widths[j], rh - 0.2, v, size=14, color=GREEN if us else NAVY, font=FX if us else FB,
               align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        elif isinstance(v, str):
            tb(s, xs[j], y + 0.1, widths[j], rh - 0.2, v, size=11, color=GREY, font=FB, align=PP_ALIGN.CENTER,
               anchor=MSO_ANCHOR.MIDDLE, spacing=0.9)
        else:
            check(s, xc - 0.18, y + 0.19, v)
# one clean price comparison
yb = ry0 + 0.95 + len(rows) * rh + 0.3
tb(s, 0.9, yb, 12, 0.35, "LIST PRICE FOR A 100-PERSON OFFICE, PER YEAR", size=12, color=BLUE, font=FB)
bars = [("E-mail + training + browser tools together", 41.3, GREY_L), ("One e-mail tool (cheapest plan)", 13.2, GREY_L),
        ("AegisOne, everything", 4.8, GREEN)]
for i, (nm, v, col) in enumerate(bars):
    y = yb + 0.45 + i * 0.48
    us = nm.startswith("AegisOne")
    tb(s, 0.9, y, 5.2, 0.45, nm, size=14, color=GREEN if us else NAVY, font=FX if us else FB, anchor=MSO_ANCHOR.MIDDLE)
    w = 10.5 * v / 41.3
    rect(s, 6.2, y + 0.07, w, 0.33, fill=col, radius=0.3)
    tb(s, 6.2 + w + 0.15, y, 2.2, 0.45, f"PKR {v:g} lakh", size=14, color=GREEN if us else NAVY, font=FX, anchor=MSO_ANCHOR.MIDDLE)
foot(s, [("Features from vendor documentation; lowest list prices, Nov 2026 (vendors quote privately): Harmony £43/user/yr (UK G-Cloud); "
          "IRONSCALES $3.89, $7.29 with training; Proofpoint $3.93; Push $5. PKR 280 = USD 1. Microsoft Defender comes inside Microsoft 365.", {})])

# ---- 6. Business model ------------------------------------------------------------------------------------------
s = S[6]
strip(s)
head(s, "5 · Business model", "Companies pay per employee, per month, in rupees.")
plans = [("Starter", "PKR 250", "Small offices, set up alone"), ("Business", "PKR 400", "Adds drills, training, manager dashboards"),
         ("Enterprise", "PKR 600+", "Banks, defence, aerospace: no internet needed")]
for i, (n, price, who) in enumerate(plans):
    x = 0.9 + i * 6.15
    hot = n == "Business"
    rect(s, x, 3.2, 5.85, 3.3, fill=NAVY if hot else WHITE, line=None if hot else LINE, radius=0.05)
    tb(s, x + 0.4, 3.5, 5.0, 0.4, n.upper() + ("  ·  MOST CHOSEN" if hot else ""), size=13, color=SKY if hot else BLUE, font=FB)
    tb(s, x + 0.4, 3.95, 5.0, 0.9, price, size=44, color=WHITE if hot else NAVY, font=FX)
    tb(s, x + 0.4, 4.9, 5.0, 0.4, "per employee, per month", size=14, color=SKY if hot else GREY)
    tb(s, x + 0.4, 5.55, 5.1, 0.8, who, size=16, color=WHITE if hot else NAVY, font=FB)
tb(s, 0.9, 7.1, 12, 0.35, "HOW A CUSTOMER JOINS", size=12, color=BLUE, font=FB)
journey = [("Free 2-month pilot", ORANGE), ("Yearly licence", BLUE), ("More staff, more offices", GREEN)]
for i, (t, c) in enumerate(journey):
    x = 0.9 + i * 6.15
    label(s, x, 7.55, 5.3, 0.85, t, c, size=19, font=FX, radius=0.5)
    if i < 2:
        arrow(s, x + 5.4, 7.98, x + 6.05, 7.98, color=GREY_L, w=3)
tb(s, 0.9, 8.85, 18.2, 0.9, [[("Example: ", {"font": FB, "color": NAVY}), ("an 80-person software house on Business pays ", {}),
                              ("PKR 32,000 a month", {"font": FX, "color": GREEN}),
                              (". First customers: firms inside NASTP and P@SHA members, through free pilots.", {})]], size=16, color=GREY)

# ---- 7. Financials ----------------------------------------------------------------------------------------------
s = S[8]
strip(s)
head(s, "6 · Financials", "Lean to build, cheap to run, profitable in year three.")
cd = CategoryChartData()
cd.categories = ["2027", "2028", "2029"]
cd.add_series("Revenue", (10, 37, 91))
cd.add_series("Costs", (20, 44, 68))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.7), Inches(3.55), Inches(10.6), Inches(6.0), cd)
ch = gf.chart
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.TOP
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(14)
ch.legend.font.name = F
for ser, col in zip(ch.series, (GREEN, RGBColor(0xB9, 0xC6, 0xD6))):
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = col
    ser.data_labels.show_value = True
    ser.data_labels.font.size = Pt(15)
    ser.data_labels.font.bold = True
    ser.data_labels.font.name = F
    ser.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
ch.plots[0].gap_width = 70
ch.plots[0].overlap = -10
ch.value_axis.visible = False
ch.value_axis.has_major_gridlines = False
ch.category_axis.tick_labels.font.size = Pt(15)
ch.category_axis.tick_labels.font.bold = True
ch.category_axis.tick_labels.font.name = F
ch.category_axis.format.line.color.rgb = LINE
tb(s, 0.9, 3.2, 10, 0.35, "REVENUE VS COSTS, PKR LAKH  ·  5 → 15 → 35 CUSTOMERS", size=12, color=BLUE, font=FB)
facts = [("Cost to build so far", "Almost zero: free GPUs and free tools"),
         ("Each employee we protect", "Earns PKR 4,200 a year, costs about PKR 400 to serve"),
         ("Break-even", "Mid-2029, at about 22 paying companies"),
         ("We need", "PKR 25 lakh seed")]
for i, (k, v) in enumerate(facts):
    y = 3.35 + i * 1.6
    last = i == len(facts) - 1
    tb(s, 12.2, y, 6.9, 0.35, k.upper(), size=12, color=ORANGE if last else BLUE, font=FB)
    tb(s, 12.2, y + 0.38, 6.9, 1.0, v, size=22 if last else 17, color=NAVY, font=FX if last else FB, spacing=1.0)
    if not last:
        line(s, 12.2, y + 1.35, 19.1, y + 1.35, color=LINE)
foot(s, [("Plan in docs/BUSINESS_MODEL.md: 3 founders on modest stipends, 1 hire in 2028 and 2 in 2029; customers average 80 staff "
          "and pay after the free pilot. 1 crore = 100 lakh.", {})])

# ---- 8. Spinoff -------------------------------------------------------------------------------------------------
s = S[5]
strip(s)
head(s, "7 · Spinoff", "One engine, many markets beyond aerospace.")
import math
cxh, cyh, R = 10.0, 6.95, 3.55
spokes = [("Aerospace & defence", "Air-gapped protection for staff", -150),
          ("Banks & telecom", "Screen fraud messages", -90),
          ("Government", "Find fake NADRA / FBR sites", -30),
          ("Security firms", "Feed of new scam sites", 30),
          ("Hospitals & universities", "Awareness drills", 90),
          ("Families (later)", "A phone app for parents", 150)]
pts = [(cxh + R * 1.55 * math.cos(math.radians(a)), cyh + R * math.sin(math.radians(a)) * 0.88) for _, _, a in spokes]
for ex, ey in pts:
    line(s, cxh, cyh, ex, ey, color=LINE, w=2.5)
circle(s, cxh - 1.55, cyh - 1.55, 3.1, NAVY)
picture(s, LOGO, cxh - 0.5, cyh - 1.15, h=0.95)
tb(s, cxh - 1.4, cyh - 0.05, 2.8, 0.5, "AegisOne engine", size=16, color=WHITE, font=FX, align=PP_ALIGN.CENTER)
for (t, d, _), (ex, ey) in zip(spokes, pts):
    first = t.startswith("Aerospace")
    rect(s, ex - 2.1, ey - 0.6, 4.2, 1.2, fill=ORANGE if first else WHITE, line=None if first else LINE, radius=0.12)
    tb(s, ex - 1.9, ey - 0.47, 3.8, 0.45, t, size=16, color=WHITE if first else NAVY, font=FX)
    tb(s, ex - 1.9, ey + 0.02, 3.8, 0.45, d, size=13, color=WHITE if first else GREY)

# ---- 9. Team & ask ----------------------------------------------------------------------------------------------
s = S[10]
strip(s)
head(s, "8 · Team & ask", "Built and tested. Ready for pilots.")
tb(s, 0.9, 3.2, 8, 0.35, "THE TEAM · AIR UNIVERSITY, ISLAMABAD", size=12, color=BLUE, font=FB)
for i, (ini, nm) in enumerate([("AR", "Ahmed Raza"), ("MM", "M. Muhid"), ("AM", "Ali Bin Mohsin")]):
    x = 0.9 + i * 2.8
    circle(s, x + 0.55, 3.75, 1.4, NAVY)
    tb(s, x + 0.55, 3.75, 1.4, 1.4, ini, size=28, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, x, 5.3, 2.5, 0.4, nm, size=16, color=NAVY, font=FX, align=PP_ALIGN.CENTER)
    tb(s, x, 5.7, 2.5, 0.35, "Co-founder", size=13, color=GREY, align=PP_ALIGN.CENTER)
tb(s, 0.9, 6.6, 8, 0.35, "SUPERVISED AND MENTORED BY", size=12, color=BLUE, font=FB)
tb(s, 0.9, 7.0, 8.3, 2.6, [p for n, r in sup for p in ([(n, {"font": FB, "size": 17})], [(r, {"size": 13, "color": GREY})])],
   size=17, color=NAVY, spacing=1.05)
rect(s, 9.8, 3.2, 9.3, 3.9, fill=NAVY, radius=0.05)
tb(s, 10.2, 3.45, 8.6, 0.35, "OUR ASK", size=12, color=SKY, font=FB)
asks = [("NICAT Cohort 9", "incubation, mentors and network"), ("3 pilots inside NASTP", "aerospace and defence firms, free for 2 months"),
        ("PKR 25 lakh seed", "to reach break-even in 2029")]
for i, (a1, a2) in enumerate(asks):
    y = 3.95 + i * 1.0
    circle(s, 10.2, y + 0.08, 0.6, ORANGE)
    tb(s, 10.2, y + 0.08, 0.6, 0.6, str(i + 1), size=19, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, 11.05, y - 0.02, 7.8, 0.5, a1, size=20, color=WHITE, font=FX)
    tb(s, 11.05, y + 0.44, 7.8, 0.4, a2, size=13, color=SKY)
tb(s, 9.8, 7.5, 9, 0.35, "ROADMAP", size=12, color=BLUE, font=FB)
line(s, 10.1, 8.2, 18.8, 8.2, color=LINE, w=3)
for i, (when, what) in enumerate([("Now", "Product built\nand tested"), ("2027", "3 pilots,\n5 customers"), ("2028", "15 customers"),
                                  ("2029", "35 customers,\nprofitable")]):
    x = 10.1 + i * 2.9
    circle(s, x - 0.14, 8.06, 0.28, GREEN if i in (0, 3) else BLUE)
    tb(s, x - 0.4, 8.45, 2.7, 0.4, when, size=16, color=NAVY, font=FX)
    tb(s, x - 0.4, 8.85, 2.7, 0.8, what, size=13, color=GREY)
tb(s, 0.9, 9.75, 10, 0.5, "One click should never cost a company.", size=18, color=ORANGE, font=FX)
tb(s, 11.0, 9.8, 8.1, 0.45, [[("aegis-one-n6y9.vercel.app", {"link": "https://aegis-one-n6y9.vercel.app/", "font": FB, "color": BLUE})]], size=15, align=PP_ALIGN.RIGHT)

# ---- order, drop unused template slides -------------------------------------------------------------------------
order = [0, 1, 2, 3, 4, 7, 6, 8, 5, 10]           # template indices in final order
lst = prs.slides._sldIdLst
ids = list(lst)
for el in ids:
    lst.remove(el)
for i in order:
    lst.append(ids[i])
for i, el in enumerate(ids):
    if i not in order:
        prs.part.drop_rel(el.get(qn("r:id")))
try:
    prs.save(OUT)
except PermissionError:                     # the deck is open in PowerPoint: write a second copy
    OUT = OUT.with_name(OUT.stem + "_v2.pptx")
    prs.save(OUT)
(HERE / "_logo.png").unlink(missing_ok=True)
print("saved", OUT)
