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
prs = Presentation(str(TEMPLATE))
S = list(prs.slides)                       # 11 template slides
LOGO = logo_png()

# ---- 1. Title ---------------------------------------------------------------------------------------------------
s = S[0]
strip(s, keep_photo=True)
rect(s, 0, 1.125, 20, 8.93, fill=WHITE).fill.fore_color.rgb = WHITE
s.shapes[-1].fill.solid()
s.shapes[-1].fill.fore_color.rgb = WHITE
# soften: semi-white veil over the photo
veil = s.shapes[-1]
veil_fill = veil.fill._xPr.find(qn("a:solidFill"))
clr = veil_fill.find(qn("a:srgbClr"))
clr.append(clr.makeelement(qn("a:alpha"), {"val": "82000"}))
picture(s, LOGO, 0.95, 1.75, h=1.65)
tb(s, 3.05, 1.78, 9, 1.0, "AegisOne", size=66, color=TITLE, font=FX)
tb(s, 3.1, 2.85, 9, 0.5, "AI PHISHING DEFENCE", size=17, color=BLUE, font=FB)
tb(s, 0.95, 3.95, 9.4, 1.6, [[("Stops phishing ", {}), ("before anyone clicks", {"color": ORANGE}),
                              (", on the company's own server.", {})]], size=34, color=NAVY, font=FX, spacing=0.95)
tb(s, 0.95, 5.6, 9.2, 0.9, "For Pakistan's offices, banks and aerospace suppliers. E-mail, WhatsApp, web links and QR "
                          "codes, in English, Urdu and Roman Urdu.", size=17, color=GREY)
# team + supervisors
rect(s, 0.95, 6.75, 9.3, 2.55, fill=WHITE, line=LINE, radius=0.06)
tb(s, 1.25, 6.95, 4.2, 0.3, "TEAM · AIR UNIVERSITY, ISLAMABAD", size=11, color=BLUE, font=FB)
tb(s, 1.25, 7.3, 4.2, 1.4, [[("Ahmed Raza", {"font": FB})], [("M. Muhid", {"font": FB})], [("Ali Bin Mohsin", {"font": FB})]],
   size=18, color=NAVY, spacing=1.15)
line(s, 5.15, 7.0, 5.15, 9.05)
tb(s, 5.4, 6.95, 4.7, 0.3, "SUPERVISED AND MENTORED BY", size=11, color=BLUE, font=FB)
sup = [("Dr. Ashfaq Hussain Farooqi", "HOD Computer Science, Air University"),
       ("M. Nadeem Ashraf", "CISO, U Bank"),
       ("Ms. Maryam Tauheed", "Manager SE, INARA Technologies")]
tb(s, 5.4, 7.3, 4.75, 2.4, [p for n, r in sup for p in ([(n, {"font": FB, "size": 15})], [(r, {"size": 12, "color": GREY})])],
   size=15, color=NAVY, spacing=1.0)
# real prototype screenshot
shot = SHOTS / "phish_explain.png"
rect(s, 10.95, 1.95, 8.35, 5.1, fill=NAVY, radius=0.04)
picture(s, shot, 11.1, 2.1, w=8.05)
tb(s, 10.95, 7.2, 8.35, 0.6, [[("Real prototype: ", {"font": FB, "color": NAVY}),
                                ("AegisOne blocks a fake bank page and explains why, in plain words.", {})]],
   size=14, color=GREY)
label(s, 10.95, 8.15, 2.6, 0.62, "15 modules built", PALE_B, color=TITLE, size=15)
label(s, 13.82, 8.15, 2.6, 0.62, "Tested on live attacks", PALE_B, color=TITLE, size=15)
label(s, 16.69, 8.15, 2.6, 0.62, "Ready for pilots", PALE_B, color=TITLE, size=15)

# ---- 2. Problem -------------------------------------------------------------------------------------------------
s = S[1]
strip(s)
head(s, "1 · The problem", "One click on a fake link. Money gone, data gone.")
stats = [("150,542", "cybercrime complaints in Pakistan in 2025, and 81,996 of them were financial fraud"),
         ("+35%", "more cybercrime in one year"),
         ("PKR 134 crore", "average cost of one phishing breach to a company (USD 4.8M)")]
yy = 3.05
for big, small in stats:
    rect(s, 0.9, yy, 0.12, 1.15, fill=ORANGE)
    tb(s, 1.25, yy - 0.05, 8.6, 0.7, big, size=40, color=NAVY, font=FX)
    tb(s, 1.27, yy + 0.68, 8.4, 0.5, small, size=15, color=GREY)
    yy += 1.55
# who has it / why tools fail
tb(s, 0.9, 7.85, 9, 0.35, "WHO HAS THE PROBLEM", size=12, color=BLUE, font=FB)
tb(s, 0.9, 8.2, 9.1, 0.9, "Every office whose staff read e-mail and WhatsApp: banks, fintech, IT exporters, and "
                          "the aerospace and defence suppliers around NASTP.", size=16, color=NAVY)
tb(s, 0.9, 9.15, 9.1, 0.35, "WHY TODAY'S TOOLS FALL SHORT", size=12, color=BLUE, font=FB)
for i, t in enumerate(["Foreign cloud", "Priced in dollars", "Miss WhatsApp & QR", "No Urdu"]):
    label(s, 0.9 + i * 2.28, 9.5, 2.13, 0.5, t, PALE_O, color=RED, size=13)
# aerospace evidence: the cloned SUPARCO login
rect(s, 10.6, 3.0, 8.5, 6.95, fill=PALE, line=LINE, radius=0.03)
tb(s, 10.95, 3.2, 7.9, 0.4, "EVEN AEROSPACE IS A TARGET", size=13, color=RED, font=FB)
rect(s, 10.95, 3.75, 7.8, 4.25, fill=WHITE, line=LINE, radius=0.03)
rect(s, 10.95, 3.75, 7.8, 0.55, fill=RGBColor(0xEE, 0xF1, 0xF5), radius=0.1)
for i, c in enumerate([RED, ORANGE, GREEN]):
    circle(s, 11.15 + i * 0.27, 3.93, 0.17, c)
label(s, 12.05, 3.85, 6.5, 0.36, [[("⚠  owa-suparco-gov-pk-owa-autho", {"color": RED, "font": FB}),
                                   (".pages.dev", {"color": RED})]], WHITE, size=12, align=PP_ALIGN.LEFT,
      radius=0.5, line=RGBColor(0xF3, 0xC4, 0xBF))
tb(s, 11.4, 4.6, 7, 0.5, "Outlook Web App", size=22, color=RGBColor(0x0F, 0x5C, 0xB8), font=FB)
tb(s, 11.4, 5.1, 7, 0.4, "Sign in to continue to SUPARCO mail", size=14, color=GREY)
for i, ph in enumerate(["name@suparco.gov.pk", "Password"]):
    rect(s, 11.4, 5.65 + i * 0.68, 6.9, 0.52, fill=WHITE, line=LINE)
    tb(s, 11.55, 5.75 + i * 0.68, 6, 0.4, ph, size=13, color=GREY_L)
label(s, 11.4, 7.1, 2.2, 0.55, "Sign in", RGBColor(0x0F, 0x5C, 0xB8), size=14, radius=0.08)
tb(s, 13.85, 7.18, 4.7, 0.5, "A copy, not the real site", size=13, color=RED, font=FB)
tb(s, 10.95, 8.2, 7.85, 1.6, [[("2025: ", {"font": FB, "color": NAVY}),
                                ("hackers built fake mail logins for SUPARCO and the Pakistan Airports Authority "
                                 "to steal staff passwords. One password can open a whole organisation.", {})]],
   size=15, color=GREY, spacing=1.05)
foot(s, [("Sources: ", {}), ("NCCIA to National Assembly, Jan 2026", {"link": "https://profit.pakistantoday.com.pk/2026/01/17/nccia-received-over-150000-complaints-last-year-including-81000-linked-to-financial-fraud-na-told"}),
         (" · ", {}), ("Business Recorder (+35%)", {"link": "https://www.brecorder.com/news/amp/40388687"}),
         (" · ", {}), ("IBM Cost of a Data Breach 2025", {"link": "https://www.ibm.com/reports/data-breach"}),
         (" · ", {}), ("Hunt.io, Operation SouthNet", {"link": "https://hunt.io/blog/operation-southnet-sidewinder-south-asia-maritime-phishing"}),
         (" · PKR 280 = USD 1", {})])

# ---- 3. Solution ------------------------------------------------------------------------------------------------
s = S[2]
strip(s)
head(s, "2 · The solution", "AegisOne checks every link before anyone clicks.")
steps = [("1", "A scam arrives", "E-mail, WhatsApp,\nweb link or QR code", ORANGE),
         ("2", "Chrome shield", "In every employee's\nbrowser, before the\npage opens", BLUE),
         ("3", "Private AI", "On the company's own\nserver: link, page,\nwording, image", NAVY),
         ("4", "Blocked + why", "Staff see the reason\nin plain words", GREEN)]
x0, bw, gap = 0.9, 3.05, 0.6
for i, (n, t, d, c) in enumerate(steps):
    x = x0 + i * (bw + gap)
    rect(s, x, 3.05, bw, 2.35, fill=WHITE, line=c, lw=2.25, radius=0.08)
    circle(s, x + 0.25, 3.27, 0.62, c)
    tb(s, x + 0.25, 3.28, 0.62, 0.6, n, size=22, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, x + 1.0, 3.33, bw - 1.1, 0.55, t, size=19, color=NAVY, font=FX)
    tb(s, x + 0.25, 4.08, bw - 0.4, 1.3, d, size=14, color=GREY, spacing=1.0)
    if i < 3:
        arrow(s, x + bw + 0.08, 4.22, x + bw + gap - 0.08, 4.22, color=GREY_L, w=3)
# control room under the private AI
rect(s, 0.9, 5.75, 14.0, 0.85, fill=PALE_B, radius=0.12)
tb(s, 1.2, 5.85, 13.5, 0.65, [[("Control room  ", {"font": FX, "color": TITLE}),
                               ("Admin and manager dashboards, incident log, phishing drills and staff training.", {})]],
   size=16, color=NAVY, anchor=MSO_ANCHOR.MIDDLE)
arrow(s, 9.18, 5.42, 9.18, 5.72, color=NAVY, w=2.5)
# the "built" card at the right of the flow
rect(s, 15.25, 3.05, 3.85, 3.55, fill=NAVY, radius=0.06)
tb(s, 15.55, 3.25, 3.3, 0.35, "WHY IT'S DIFFERENT", size=12, color=SKY, font=FB)
tb(s, 15.55, 3.65, 3.35, 2.9, [[("Nothing leaves the building", {"font": FB})], [("Understands Urdu and Roman Urdu", {"font": FB, "space": 8})],
                                [("Explains every block", {"font": FB, "space": 8})], [("One tool for the whole office", {"font": FB, "space": 8})]],
   size=15, color=WHITE, spacing=1.0)
# proof row
tb(s, 0.9, 6.95, 9, 0.35, "BUILT AND TESTED", size=12, color=BLUE, font=FB)
proof = [("93.8%", "of 599 fresh, live phishing sites\nblocked or warned"),
         ("96.3%", "of real Pakistani scam messages\ncaught, only 2.4% false alarms"),
         ("15", "modules working, installed\nwith one command")]
for i, (big, small) in enumerate(proof):
    x = 0.9 + i * 3.05
    tb(s, x, 7.3, 2.9, 0.75, big, size=38, color=GREEN, font=FX)
    tb(s, x, 8.1, 2.9, 0.9, small, size=13, color=GREY, spacing=1.0)
rect(s, 10.25, 6.95, 8.85, 3.35, fill=NAVY, radius=0.03)
picture(s, SHOTS / "feat_analytics.png", 10.38, 7.08, w=5.75)
tb(s, 16.3, 7.15, 2.7, 3.0, [[("Admin view", {"font": FB, "color": WHITE, "size": 15})],
                              [("Every department's scans, threats and risk, live.", {"size": 13, "color": SKY, "space": 6})]],
   size=13, color=WHITE)
foot(s, [("Results from docs/TEST_REPORT.md: live OpenPhish feed (Nov 2026); Siddiq 2026 Pakistani SMS set, never used "
          "in training. Screens are from the working prototype.", {})])

# ---- 4. Market --------------------------------------------------------------------------------------------------
s = S[4]
strip(s)
head(s, "3 · Market", "A PKR 750 billion market. We start with Pakistan's offices.")
cx, base = 5.0, 10.15
for d, fill, lab, val, note, ty in [(7.0, PALE_B, "TAM · World", "PKR 750 B", "phishing protection, 2024;\n+14.5% a year to 2030", 3.35),
                                    (4.6, RGBColor(0xC4, 0xDE, 0xF6), "SAM · Pakistan", "PKR 700 crore", "1.5M desk workers\n× PKR 4,800 a year", 5.85),
                                    (2.35, BLUE, "SOM · 3 years", "PKR 2.5 crore", "a year: 50 companies,\n6,000 staff", 8.1)]:
    circle(s, cx - d / 2, base - d, d, fill)
for lab, val, note, ty, col in [("TAM · WORLD", "PKR 750 B", "phishing protection, 2024; growing 14.5% a year", 3.55, TITLE),
                                ("SAM · PAKISTAN", "PKR 700 crore", "1.5M desk workers × PKR 4,800 a year", 6.0, TITLE),
                                ("SOM · 3 YEARS", "PKR 2.5 cr", "a year · 50 companies", 8.3, WHITE)]:
    tb(s, cx - 2.3, ty, 4.6, 0.3, lab, size=11, color=BLUE if col != WHITE else SKY, font=FB, align=PP_ALIGN.CENTER)
    tb(s, cx - 2.3, ty + 0.3, 4.6, 0.6, val, size=24 if col != WHITE else 21, color=col, font=FX, align=PP_ALIGN.CENTER)
    tb(s, cx - 2.3, ty + 0.92, 4.6, 0.5, note, size=12, color=GREY if col != WHITE else WHITE, align=PP_ALIGN.CENTER)
tb(s, 10.0, 3.05, 9, 0.35, "WHO BUYS, IN ORDER", size=12, color=BLUE, font=FB)
ladder = [("1", "START", "IT & BPO exporters, software houses, fintech", "Fast buyers. Their clients ask for proof of security."),
          ("2", "NEXT", "Banks, microfinance, telecom", "State Bank cyber rules; fraud hits them daily."),
          ("3", "THEN", "Aerospace & defence (NASTP), hospitals, universities", "Air-gapped: data can never leave.")]
for i, (n, tag, who, why) in enumerate(ladder):
    y = 3.5 + i * 1.45
    rect(s, 10.0, y, 9.1, 1.25, fill=WHITE, line=LINE, radius=0.08)
    circle(s, 10.2, y + 0.3, 0.65, NAVY)
    tb(s, 10.2, y + 0.3, 0.65, 0.65, n, size=20, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, 11.1, y + 0.15, 7.9, 0.45, [[(tag + "  ", {"color": ORANGE, "font": FB, "size": 12}), (who, {"font": FB})]], size=16, color=NAVY)
    tb(s, 11.1, y + 0.66, 7.9, 0.45, why, size=13, color=GREY)
rect(s, 10.0, 7.95, 9.1, 1.95, fill=NAVY, radius=0.06)
tb(s, 10.35, 8.12, 8.5, 0.35, "A TYPICAL FIRST CUSTOMER", size=12, color=SKY, font=FB)
tb(s, 10.35, 8.5, 8.5, 0.5, "120-person software house in Lahore, no security team", size=17, color=WHITE, font=FB)
tb(s, 10.35, 9.05, 8.5, 0.6, [[("120 staff × PKR 400 = ", {}), ("PKR 48,000 a month", {"font": FX, "color": SKY})]], size=17, color=WHITE)
foot(s, [("TAM: ", {}), ("TechSci Research 2025 (USD 2.68B in 2024 to 6.04B in 2030)", {"link": "https://www.techsciresearch.com/report/phishing-protection-market/30330.html"}),
         (" · SAM: desk workers × our average price · example customer is illustrative · PKR 280 = USD 1", {})])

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
tx, cw0, ry0, rh = 0.9, 4.35, 3.0, 0.8
widths = [1.6] * 7 + [2.0]
xs = [tx + cw0 + sum(widths[:j]) for j in range(len(widths))]
total_w = cw0 + sum(widths)
rect(s, tx, ry0, total_w, 0.85, fill=NAVY, radius=0.08)
tb(s, tx + 0.25, ry0 + 0.05, cw0, 0.75, "Main competitors", size=14, color=WHITE, font=FB, anchor=MSO_ANCHOR.MIDDLE)
for j, c in enumerate(cols):
    tb(s, xs[j], ry0 + 0.05, widths[j], 0.75, c, size=11, color=WHITE, font=FB, align=PP_ALIGN.CENTER,
       anchor=MSO_ANCHOR.MIDDLE, spacing=0.95)
for i, (name, what, link, vals) in enumerate(rows):
    y = ry0 + 0.92 + i * rh
    us = name == "AegisOne"
    if us:
        rect(s, tx - 0.05, y - 0.02, total_w + 0.1, rh + 0.02, fill=GREEN_L, line=GREEN, lw=2, radius=0.14)
    else:
        line(s, tx, y + rh, tx + total_w, y + rh)
    r1 = (name, {"font": FX if us else FB, "color": GREEN if us else NAVY, "size": 15})
    if link:
        r1[1]["link"] = link
    tb(s, tx + 0.25, y + 0.07, cw0 - 0.3, rh - 0.1, [[r1], [(what, {"size": 11, "color": GREY})]], size=15, spacing=0.95)
    for j, v in enumerate(vals):
        xc = xs[j] + widths[j] / 2
        if j == len(vals) - 1:
            tb(s, xs[j], y + 0.1, widths[j], rh - 0.2, v, size=14, color=GREEN if us else NAVY, font=FX if us else FB,
               align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        elif isinstance(v, str):
            tb(s, xs[j], y + 0.1, widths[j], rh - 0.2, v, size=11, color=GREY, font=FB, align=PP_ALIGN.CENTER,
               anchor=MSO_ANCHOR.MIDDLE, spacing=0.9)
        else:
            check(s, xc - 0.18, y + 0.21, v)
# bottom: where we win, what a 100-person office pays, the honest gap and our plan
yb = ry0 + 0.92 + len(rows) * rh + 0.3
bh = 10.25 - yb
rect(s, 0.9, yb, 5.0, bh, fill=WHITE, line=GREEN, lw=2, radius=0.05)
tb(s, 1.15, yb + 0.15, 4.6, 0.35, "WHERE WE WIN", size=12, color=GREEN, font=FB)
tb(s, 1.15, yb + 0.52, 4.6, bh - 0.6, [[("✓  Data never leaves the office", {})], [("✓  E-mail, web and WhatsApp in one", {"space": 4})],
                                       [("✓  Understands Urdu & Roman Urdu", {"space": 4})], [("✓  Training included, priced in rupees", {"space": 4})]],
   size=14, color=NAVY)
cx0, cwid = 6.15, 7.45
rect(s, cx0, yb, cwid, bh, fill=PALE, radius=0.05)
tb(s, cx0 + 0.25, yb + 0.15, cwid - 0.5, 0.35, "LIST PRICE FOR A 100-PERSON OFFICE, PER YEAR (PKR LAKH)", size=12, color=BLUE, font=FB)
bars = [("E-mail + training + browser\n(IRONSCALES top plan + Push)", 41.3, GREY_L),
        ("Check Point Harmony, e-mail only", 15.4, GREY_L),
        ("Proofpoint Essentials, e-mail only", 13.2, GREY_L),
        ("AegisOne Business plan", 4.8, GREEN)]
lab_w, bar_x = 2.85, cx0 + 0.25 + 2.95
bar_max = cx0 + cwid - 0.95 - bar_x
row_h = (bh - 0.65) / len(bars)
for i, (nm, v, col) in enumerate(bars):
    y = yb + 0.58 + i * row_h
    us = nm.startswith("AegisOne")
    tb(s, cx0 + 0.25, y, lab_w, row_h - 0.05, nm, size=11, color=GREEN if us else NAVY,
       font=FX if us else FB, anchor=MSO_ANCHOR.MIDDLE, spacing=0.9)
    w = max(0.12, bar_max * v / 41.3)
    rect(s, bar_x, y + 0.1, w, row_h - 0.25, fill=col, radius=0.25)
    tb(s, bar_x + w + 0.1, y, 0.9, row_h - 0.05, f"{v:g}", size=14 if us else 13, color=GREEN if us else NAVY,
       font=FX, anchor=MSO_ANCHOR.MIDDLE)
rect(s, 13.85, yb, 5.25, bh, fill=NAVY, radius=0.05)
tb(s, 14.1, yb + 0.15, 4.8, 0.35, "WHERE THEY ARE AHEAD, AND OUR PLAN", size=12, color=SKY, font=FB)
tb(s, 14.1, yb + 0.52, 4.85, bh - 0.6, [[("They are proven at large scale and filter mail on the server, before it arrives.", {})],
                                       [("Our plan: Microsoft 365 and Google mail connectors, and 3 NASTP pilots in 2027.", {"font": FB, "color": SKY, "space": 8})]],
   size=13, color=WHITE, spacing=1.05)
foot(s, [("Features from each vendor's documentation (Check Point admin guide, Proofpoint packages, Push product pages). Lowest list prices, Nov 2026, "
          "vendors quote privately: Harmony £43/user/yr (UK G-Cloud, Jan 2026); IRONSCALES $3.89, $7.29 with training (Capterra); Proofpoint $3.93 (authorised "
          "reseller); Push $5 (official). PKR 280 = USD 1. Microsoft Defender comes inside Microsoft 365, so it is not bought separately.", {})], y=10.35)

# ---- 6. Business model ------------------------------------------------------------------------------------------
s = S[6]
strip(s)
head(s, "5 · Business model", "Companies pay per employee, per month, in rupees.")
plans = [("Starter", "PKR 250", "10–50 staff, sets up alone", ["All channels protected", "Chrome extension for everyone", "Admin dashboard"], False),
         ("Business", "PKR 400", "Most chosen", ["Everything in Starter", "Phishing drills and training", "Manager dashboards"], True),
         ("Enterprise", "PKR 600+", "Banks, defence, aerospace", ["Runs with no internet", "On-site setup from PKR 5 lakh", "Named engineer"], False)]
for i, (n, price, who, feats, hot) in enumerate(plans):
    x = 0.9 + i * 3.95
    rect(s, x, 3.05, 3.7, 4.55, fill=NAVY if hot else WHITE, line=None if hot else LINE, radius=0.06)
    c1 = WHITE if hot else NAVY
    tb(s, x + 0.3, 3.25, 3.2, 0.4, n.upper(), size=13, color=SKY if hot else BLUE, font=FB)
    tb(s, x + 0.3, 3.65, 3.2, 0.75, price, size=34, color=c1, font=FX)
    tb(s, x + 0.3, 4.4, 3.2, 0.4, "per person / month", size=13, color=SKY if hot else GREY)
    tb(s, x + 0.3, 4.85, 3.2, 0.4, who, size=14, color=ORANGE if hot else GREY, font=FB)
    tb(s, x + 0.3, 5.4, 3.2, 2.0, [[("✓  " + f, {"space": 5 if k else 0})] for k, f in enumerate(feats)], size=14, color=c1)
# how a customer joins
tb(s, 12.95, 3.05, 6, 0.35, "HOW A CUSTOMER JOINS", size=12, color=BLUE, font=FB)
journey = [("Free 2-month pilot", "No risk, real results", ORANGE), ("Yearly licence", "Paid per person (monthly +20%)", BLUE),
           ("Grow & renew", "More staff, more offices", GREEN)]
for i, (t, d, c) in enumerate(journey):
    y = 3.5 + i * 1.38
    rect(s, 12.95, y, 6.15, 1.1, fill=WHITE, line=c, lw=2, radius=0.12)
    tb(s, 13.25, y + 0.12, 5.7, 0.45, t, size=17, color=NAVY, font=FX)
    tb(s, 13.25, y + 0.6, 5.7, 0.4, d, size=13, color=GREY)
    if i < 2:
        arrow(s, 16.0, y + 1.12, 16.0, y + 1.36, color=GREY_L, w=2.5)
# revenue streams + channels
rect(s, 0.9, 7.95, 11.6, 2.0, fill=PALE, radius=0.06)
tb(s, 1.2, 8.1, 6, 0.35, "WHERE THE MONEY COMES FROM (YEAR 3)", size=12, color=BLUE, font=FB)
bx, bwid = 1.2, 11.0
rect(s, bx, 8.6, bwid * 0.71, 0.62, fill=NAVY)
rect(s, bx + bwid * 0.71, 8.6, bwid * 0.29, 0.62, fill=ORANGE)
tb(s, bx + 0.2, 8.6, 7, 0.62, "71%  yearly licences (recurring)", size=15, color=WHITE, font=FB, anchor=MSO_ANCHOR.MIDDLE)
tb(s, bx + bwid * 0.71 + 0.15, 8.6, 3.1, 0.62, "29%  setup", size=15, color=WHITE, font=FB, anchor=MSO_ANCHOR.MIDDLE)
tb(s, 1.2, 9.35, 11.2, 0.5, "Sold through NASTP, P@SHA, chambers of commerce, resellers and managed-security firms.", size=14, color=GREY)
rect(s, 12.95, 7.95, 6.15, 2.0, fill=NAVY, radius=0.06)
tb(s, 13.25, 8.1, 5.7, 0.35, "EXAMPLE", size=12, color=SKY, font=FB)
tb(s, 13.25, 8.45, 5.7, 1.4, [[("120 staff on Business", {"font": FB})], [("= PKR 48,000 a month", {"font": FX, "color": SKY, "size": 22})],
                              [("PKR 5.8 lakh a year from one customer", {"size": 13})]], size=16, color=WHITE)
foot(s, [("Full price list and plan contents: docs/BUSINESS_MODEL.md. The licence counts seats; every feature is in the product today.", {})])

# ---- 7. Financials ----------------------------------------------------------------------------------------------
s = S[8]
strip(s)
head(s, "6 · Financials", "93% gross margin. Profitable in year three.")
# unit economics
rect(s, 0.9, 3.05, 7.4, 3.6, fill=NAVY, radius=0.05)
tb(s, 1.2, 3.22, 6.9, 0.35, "EACH EMPLOYEE WE PROTECT, EACH YEAR", size=12, color=SKY, font=FB)
tb(s, 1.2, 3.65, 3.3, 1.2, [[("Earns", {"size": 14, "color": SKY})], [("PKR 4,200", {"font": FX, "size": 30})]], color=WHITE)
tb(s, 4.6, 3.65, 3.4, 1.2, [[("Costs to serve", {"size": 14, "color": SKY})], [("PKR 300", {"font": FX, "size": 30})]], color=WHITE)
rect(s, 1.2, 5.05, 6.8, 0.06, fill=RGBColor(0x2F, 0x4A, 0x70))
tb(s, 1.2, 5.25, 6.9, 1.3, [[("Why so cheap to run: ", {"font": FB, "color": SKY}),
                             ("the customer hosts the server, the AI runs on normal CPUs, and there is no cloud bill per scan.", {})]],
   size=14, color=WHITE, spacing=1.05)
rect(s, 0.9, 6.95, 7.4, 1.55, fill=PALE, radius=0.06)
tb(s, 1.2, 7.08, 6.9, 0.35, "COST TO BUILD SO FAR", size=12, color=BLUE, font=FB)
tb(s, 1.2, 7.45, 6.9, 1.0, "Built by our team of three on free cloud GPUs (Kaggle) and free tiers: no money spent on the prototype.",
   size=14, color=NAVY)
# funding need
rect(s, 0.9, 8.75, 7.4, 1.55, fill=WHITE, line=ORANGE, lw=2, radius=0.06)
tb(s, 1.2, 8.88, 6.9, 0.4, [[("We need ", {}), ("PKR 80 lakh seed", {"font": FX, "color": ORANGE})]], size=17, color=NAVY)
tb(s, 1.2, 9.35, 6.9, 0.9, "It covers the lowest cash point (PKR 67 lakh, March 2029) plus a buffer. "
                          "74% people · 13% sales & pilots · 13% servers, AI & compliance.", size=13, color=GREY)
# chart: revenue vs costs
cd = CategoryChartData()
cd.categories = ["2027", "2028", "2029"]
cd.add_series("Revenue", (16, 67, 208))
cd.add_series("Costs", (50, 96, 163))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(8.8), Inches(3.4), Inches(10.3), Inches(5.4), cd)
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
    ser.data_labels.font.size = Pt(14)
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
tb(s, 8.8, 3.05, 10.3, 0.35, "REVENUE VS COSTS, PKR LAKH", size=12, color=BLUE, font=FB)
for i, (cust, net) in enumerate([("5 customers", "−34"), ("17 customers", "−29"), ("50 customers", "+45")]):
    x = 9.35 + i * 3.32
    tb(s, x, 8.85, 2.9, 0.4, cust, size=14, color=NAVY, font=FB, align=PP_ALIGN.CENTER)
    tb(s, x, 9.25, 2.9, 0.45, [[("net ", {"size": 13, "color": GREY}), (net, {"font": FX, "color": GREEN if net.startswith("+") else RED})]],
       size=17, align=PP_ALIGN.CENTER)
foot(s, [("3-year plan, docs/BUSINESS_MODEL.md and the pitch appendix: customers join through the year, pay after the free pilot; "
          "team grows 3 → 8. 1 crore = 100 lakh.", {})])

# ---- 8. Spinoff -------------------------------------------------------------------------------------------------
s = S[5]
strip(s)
head(s, "7 · Spinoff", "One engine, many markets beyond aerospace.")
cxh, cyh = 10.0, 6.95
spokes = [("Aerospace & defence", "Air-gapped gate for staff mail and links", -150),
          ("Banks & telecom", "Screen fraud messages before customers see them", -90),
          ("Government", "Find fake NADRA / FBR sites; share with National CERT", -30),
          ("Security firms", "Feed of brand-new scam sites, by API", 30),
          ("Hospitals & universities", "Awareness drills and training", 90),
          ("Families (later)", "Phone app for parents and elders", 150)]
import math
R = 3.55
for t, d, ang in spokes:
    a = math.radians(ang)
    ex, ey = cxh + R * 1.55 * math.cos(a), cyh + R * math.sin(a) * 0.88
    line(s, cxh, cyh, ex, ey, color=LINE, w=2.5)
circle(s, cxh - 1.6, cyh - 1.6, 3.2, NAVY)
picture(s, LOGO, cxh - 0.5, cyh - 1.25, h=0.95)
tb(s, cxh - 1.45, cyh - 0.2, 2.9, 1.3, [[("AegisOne engine", {"font": FX, "size": 16})], [("reads links, pages and messages, in Urdu too", {"size": 11, "color": SKY})]],
   color=WHITE, align=PP_ALIGN.CENTER)
for t, d, ang in spokes:
    a = math.radians(ang)
    ex, ey = cxh + R * 1.55 * math.cos(a), cyh + R * math.sin(a) * 0.88
    bw2, bh2 = 4.2, 1.2
    first = t.startswith("Aerospace")
    rect(s, ex - bw2 / 2, ey - bh2 / 2, bw2, bh2, fill=ORANGE if first else WHITE, line=None if first else LINE, radius=0.12)
    tb(s, ex - bw2 / 2 + 0.2, ey - bh2 / 2 + 0.12, bw2 - 0.4, 0.45, t, size=16, color=WHITE if first else NAVY, font=FX)
    tb(s, ex - bw2 / 2 + 0.2, ey - bh2 / 2 + 0.58, bw2 - 0.4, 0.55, d, size=12, color=WHITE if first else GREY)

# ---- 9. Team & ask ----------------------------------------------------------------------------------------------
s = S[10]
strip(s)
head(s, "8 · Team & ask", "Built and tested. Ready for pilots.")
tb(s, 0.9, 3.05, 8, 0.35, "THE TEAM · AIR UNIVERSITY, ISLAMABAD", size=12, color=BLUE, font=FB)
for i, (ini, nm) in enumerate([("AR", "Ahmed Raza"), ("MM", "M. Muhid"), ("AM", "Ali Bin Mohsin")]):
    x = 0.9 + i * 2.75
    circle(s, x + 0.55, 3.55, 1.35, NAVY)
    tb(s, x + 0.55, 3.55, 1.35, 1.35, ini, size=28, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, x, 5.0, 2.45, 0.4, nm, size=16, color=NAVY, font=FX, align=PP_ALIGN.CENTER)
    tb(s, x, 5.38, 2.45, 0.35, "Co-founder", size=13, color=GREY, align=PP_ALIGN.CENTER)
rect(s, 0.9, 6.0, 8.1, 2.0, fill=PALE, radius=0.06)
tb(s, 1.15, 6.12, 7.6, 0.35, "SUPERVISED AND MENTORED BY", size=12, color=BLUE, font=FB)
tb(s, 1.15, 6.5, 7.7, 1.45, [[(n + "  ", {"font": FB, "color": NAVY}), (r, {"color": GREY, "size": 13})] for n, r in sup],
   size=15, spacing=1.15)
tb(s, 0.9, 8.25, 8, 0.35, "WHAT WE HAVE DONE", size=12, color=BLUE, font=FB)
tb(s, 0.9, 8.6, 8.2, 1.6, [[("✓  15 modules built; 126 automated tests pass; security review done", {})],
                           [("✓  One-command install; tested on live phishing attacks", {"space": 4})],
                           [("✓  INARA Technologies co-supervises: our first pilot partner", {"space": 4})]], size=14, color=NAVY)
# ask
rect(s, 9.6, 3.05, 9.5, 4.25, fill=NAVY, radius=0.05)
tb(s, 9.95, 3.25, 8.9, 0.35, "OUR ASK", size=12, color=SKY, font=FB)
asks = [("NICAT Cohort 9", "incubation, mentors and network"), ("3 pilots inside NASTP", "aerospace and defence firms, free for 2 months"),
        ("PKR 80 lakh seed", "to reach 50 customers and profit")]
for i, (a1, a2) in enumerate(asks):
    y = 3.7 + i * 1.15
    circle(s, 9.95, y + 0.1, 0.62, ORANGE)
    tb(s, 9.95, y + 0.1, 0.62, 0.62, str(i + 1), size=20, color=WHITE, font=FX, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, 10.85, y, 8, 0.5, a1, size=21, color=WHITE, font=FX)
    tb(s, 10.85, y + 0.5, 8, 0.4, a2, size=14, color=SKY)
# roadmap
tb(s, 9.6, 7.6, 9, 0.35, "ROADMAP", size=12, color=BLUE, font=FB)
line(s, 9.9, 8.35, 18.8, 8.35, color=LINE, w=3)
for i, (when, what) in enumerate([("Q1 2027", "3 paid pilots"), ("End 2027", "5 customers"), ("End 2028", "17 customers,\nISO 27001"), ("2029", "50 customers,\nprofit")]):
    x = 9.9 + i * 2.95
    circle(s, x - 0.14, 8.21, 0.28, GREEN if i == 3 else BLUE)
    tb(s, x - 0.5, 8.6, 2.7, 0.4, when, size=15, color=NAVY, font=FX)
    tb(s, x - 0.5, 9.0, 2.7, 0.8, what, size=13, color=GREY)
tb(s, 9.6, 9.85, 9.5, 0.5, "One click should never cost a company.", size=18, color=ORANGE, font=FX)

# ---- order, drop unused template slides -------------------------------------------------------------------------
order = [0, 1, 2, 4, 7, 6, 8, 5, 10]           # template indices in final order
lst = prs.slides._sldIdLst
ids = list(lst)
for el in ids:
    lst.remove(el)
for i in order:
    lst.append(ids[i])
for i, el in enumerate(ids):
    if i not in order:
        prs.part.drop_rel(el.get(qn("r:id")))
prs.save(OUT)
(HERE / "_logo.png").unlink(missing_ok=True)
print("saved", OUT)
