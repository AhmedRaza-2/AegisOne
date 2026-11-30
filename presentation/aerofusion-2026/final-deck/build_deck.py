"""
AegisOne final pitch deck for AeroHack (AEROFUSION 2026), on the NICAT template ("Pitch deck.pptx" at repo root).

    python presentation/aerofusion-2026/final-deck/build_deck.py
    powershell -File presentation/aerofusion-2026/final-deck/export_pdf.ps1      # PDF, as the guide prefers

Style: white space, one accent word per headline, thin rules instead of boxes, numbered columns, one pale callout per
slide at most, dark first and last slides, one full-colour "why now" slide. The NICAT logo header and the bottom colour
bar from the template stay on every slide. Order follows the participant guide: Problem, Solution, Market, Competition,
Business model, Financials, Spinoff, Team & ask (plus "Why now").
Numbers: docs/BUSINESS_MODEL.md, docs/TEST_REPORT.md and the public sources linked on the slides.
"""
import pathlib

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TEMPLATE = ROOT / "Pitch deck.pptx"
OUT = HERE / "AegisOne_AeroHack_Final.pptx"
SHOTS = ROOT / "presentation" / "demo-video" / "record" / "shots"

INK = RGBColor(0x16, 0x16, 0x16)
GREY = RGBColor(0x6B, 0x72, 0x80)
GREY_L = RGBColor(0xA1, 0xA1, 0xAA)
RULE_L = RGBColor(0xE4, 0xE4, 0xE7)
ACCENT = RGBColor(0x25, 0x63, 0xEB)          # AegisOne blue
ACCENT_D = RGBColor(0x7D, 0xA2, 0xFF)        # the accent on dark slides
ORANGE = RGBColor(0xF2, 0x8C, 0x28)
PALE = RGBColor(0xEE, 0xF3, 0xFD)
DARK = RGBColor(0x16, 0x16, 0x16)
DARK_RULE = RGBColor(0x3F, 0x3F, 0x46)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BAR_GREY = RGBColor(0xC9, 0xCD, 0xD4)
F, FS, FB = "Segoe UI", "Segoe UI Semibold", "Segoe UI"     # FB is used with bold=True
X0, X1 = 1.3, 18.7                                         # left / right margins (inches)


# ---------------------------------------------------------------- helpers
def tb(s, x, y, w, h, parts, size=18, color=INK, font=F, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
       spacing=1.0, spc=None):
    """Text box. parts: str, or a list of paragraphs; a paragraph is a str or a list of (text, {opts}) runs."""
    box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, m, 0)
    paras = parts if isinstance(parts, list) else [parts]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        runs = para if isinstance(para, list) else [(para, {})]
        if runs and runs[0][1].get("space"):
            p.space_before = Pt(runs[0][1]["space"])
        for text, o in runs:
            r = p.add_run()
            r.text = text
            r.font.name = o.get("font", font)
            r.font.size = Pt(o.get("size", size))
            r.font.bold = o.get("bold", bold)
            r.font.color.rgb = o.get("color", color)
            sp = o.get("spc", spc)
            if sp is not None:
                r._r.get_or_add_rPr().set("spc", str(sp))
            if o.get("link"):
                r.hyperlink.address = o["link"]
    return box


def rect(s, x, y, w, h, fill, radius=None, line=None):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    r = s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        r.adjustments[0] = radius
    r.fill.solid()
    r.fill.fore_color.rgb = fill
    if line is None:
        r.line.fill.background()
    else:
        r.line.color.rgb = line
        r.line.width = Pt(0.75)
    r.shadow.inherit = False
    return r


def hline(s, x1, x2, y, color=INK, w=1.0):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y), Inches(x2), Inches(y))
    c.line.color.rgb = color
    c.line.width = Pt(w)
    return c


def arrow(s, x1, y, x2, color=ACCENT):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y), Inches(x2), Inches(y))
    c.line.color.rgb = color
    c.line.width = Pt(3)
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))


def kicker(s, text, dark=False, color=None):
    tb(s, X0, 1.72, 16, 0.4, text.upper(), size=14, font=FS, color=color or (GREY_L if dark else GREY), spc=300)


def headline(s, runs, dark=False, size=54, y=2.12, accent=None):
    """runs: list of (text, is_accent)."""
    acc = accent or (ACCENT_D if dark else ACCENT)
    tb(s, X0, y, X1 - X0, 1.3, [[(t, {"color": acc if a else (WHITE if dark else INK)}) for t, a in runs]],
       size=size, font=FB, bold=True, spc=-120, spacing=0.92)


def item(s, x, y, w, num, title, desc, dark=False, num_color=None, title_size=21, desc_size=15):
    """Numbered column under a thin rule, as in the reference deck."""
    hline(s, x, x + w, y, color=DARK_RULE if dark else INK, w=0.9)
    yy = y + 0.25
    if num:
        tb(s, x, yy, w, 0.5, num, size=24, font=FB, bold=True, color=num_color or (ACCENT_D if dark else ACCENT))
        yy += 0.58
    tb(s, x, yy, w, 0.5, title, size=title_size, font=FB, bold=True, color=WHITE if dark else INK)
    tb(s, x, yy + 0.5, w, 1.4, desc, size=desc_size, color=GREY_L if dark else GREY, spacing=1.1)


def callout(s, y, runs, h=0.95, x=X0, w=X1 - X0, icon=None):
    rect(s, x, y, w, h, PALE, radius=0.08)
    off = 0.35
    if icon:
        tb(s, x + 0.3, y, 0.5, h, icon, size=18, color=ACCENT, anchor=MSO_ANCHOR.MIDDLE)
        off = 0.85
    tb(s, x + off, y, w - off - 0.3, h, [runs], size=16, color=INK, anchor=MSO_ANCHOR.MIDDLE, spacing=1.08)


def foot(s, runs, dark=False):
    tb(s, X0, 10.55, 15.8, 0.35, [runs], size=10, color=GREY_L if not dark else RGBColor(0xC7, 0xD7, 0xFE))


def pageno(s, n, color=GREY_L):
    tb(s, X1 - 0.6, 10.55, 0.6, 0.35, str(n), size=12, color=color, align=PP_ALIGN.RIGHT)


def body_fill(s, color):
    """Colour the area between the template header (logos) and the bottom colour bar."""
    rect(s, 0, 1.125, 20, 11.05 - 1.125, color)


def strip(slide):
    """Keep the template's logo header and bottom colour bar; drop the photo, the sky panel and the template text."""
    for sh in list(slide.shapes):
        if not (sh.name == "Group 3" or (sh.shape_type == 5 and sh.top > Emu(10000000))):
            sh._element.getparent().remove(sh._element)


def logo_png():
    im = Image.open(ROOT / "frontend" / "landing" / "public" / "logo.png").convert("RGBA")
    im = im.crop(im.split()[3].point(lambda a: 255 if a > 40 else 0).getbbox())
    out = HERE / "_logo.png"
    im.save(out)
    return out


def check(s, x, y, w, v, us=False):
    if v is True:
        tb(s, x, y, w, 0.5, "✓", size=20, font=FB, bold=True, color=ACCENT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    elif v is False:
        tb(s, x, y, w, 0.5, "—", size=16, color=GREY_L, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    else:
        tb(s, x, y, w, 0.5, v, size=13, color=ACCENT if us else GREY, font=FS if us else F, align=PP_ALIGN.CENTER,
           anchor=MSO_ANCHOR.MIDDLE, spacing=0.9)


# ---------------------------------------------------------------- deck
prs = Presentation(str(TEMPLATE))
S = list(prs.slides)
for sl in S:
    strip(sl)
LOGO = logo_png()
URL = "https://aegis-one-n6y9.vercel.app/"
sup = [("Dr. Ashfaq Hussain Farooqi", "HOD Computer Science, Air University"),
       ("M. Nadeem Ashraf", "CISO, U Bank"),
       ("Ms. Maryam Tauheed", "Manager SE, INARA Technologies")]

# ---- 1. Title (dark) --------------------------------------------------------------------------------------------
s = S[0]
body_fill(s, DARK)
s.shapes.add_picture(str(LOGO), Inches(X0), Inches(1.75), height=Inches(0.72))
tb(s, X0 + 0.95, 1.8, 6, 0.6, "AegisOne", size=24, font=FB, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
tb(s, X0, 3.25, 16, 0.4, "AI PHISHING DEFENCE · BUILT IN PAKISTAN", size=14, font=FS, color=GREY_L, spc=300)
tb(s, X0, 3.7, 17.4, 2.8, [[("Stop phishing", {})], [("before", {"color": ACCENT_D}), (" anyone clicks.", {})]],
   size=80, font=FB, bold=True, color=WHITE, spc=-200, spacing=0.88)
tb(s, X0, 6.55, 16, 0.6, "AegisOne checks every link, e-mail and WhatsApp message, on the company's own server.",
   size=21, color=RGBColor(0xC4, 0xC4, 0xCC))
cols = [(X0, 4.6, "TEAM · AIR UNIVERSITY", [[("Ahmed Raza", {})], [("M. Muhid", {})], [("Ali Bin Mohsin", {})]]),
        (X0 + 5.2, 7.6, "SUPERVISED AND MENTORED BY",
         [[(n, {"color": WHITE}), ("   " + r, {"color": GREY_L, "size": 13})] for n, r in sup]),
        (X0 + 13.4, 4.0, "SEE IT LIVE", [[("aegis-one-n6y9.vercel.app", {"color": ACCENT_D})]])]
for x, w, lab, lines in cols:
    hline(s, x, x + w - 0.4, 8.05, color=DARK_RULE, w=0.9)
    tb(s, x, 8.25, w, 0.35, lab, size=12, font=FS, color=GREY_L, spc=200)
    tb(s, x, 8.7, w - 0.3, 1.6, lines, size=16, color=WHITE, font=FS, spacing=1.15)

# ---- 2. Problem -------------------------------------------------------------------------------------------------
s = S[1]
kicker(s, "01 · The problem")
headline(s, [("One click. ", False), ("Money gone", True), (", data gone.", False)])
stats = [("150,542", "cybercrime complaints in 2025", "81,996 of them were financial fraud, across Pakistan."),
         ("+35%", "in a single year", "More cybercrime than the year before, and still rising."),
         ("Millions", "of rupees per attack", "What one successful phishing attack can cost a company.")]
w = (X1 - X0 - 2 * 0.6) / 3
for i, (big, t, d) in enumerate(stats):
    x = X0 + i * (w + 0.6)
    hline(s, x, x + w, 4.0)
    tb(s, x, 4.25, w, 0.9, big, size=46, font=FB, bold=True, color=ACCENT, spc=-100)
    tb(s, x, 5.25, w, 0.5, t, size=20, font=FB, bold=True, color=INK)
    tb(s, x, 5.75, w, 1.0, d, size=15, color=GREY, spacing=1.1)
callout(s, 7.45, [("Even aerospace is a target. ", {"font": FB, "bold": True, "color": ACCENT}),
                  ("In 2025, hackers built a fake mail login, ", {}),
                  ("owa-suparco-gov-pk-owa-autho.pages.dev", {"font": "Consolas", "color": ORANGE, "size": 15}),
                  (", to steal SUPARCO and Pakistan Airports Authority passwords.", {})], h=1.25, icon="⚠")
tb(s, X0, 9.05, X1 - X0, 0.5, [[("Who has the problem: ", {"font": FB, "bold": True, "color": INK}),
                                ("banks, fintech, IT exporters, and the aerospace and defence suppliers around NASTP.", {})]],
   size=16, color=GREY)
foot(s, [("Sources: ", {}), ("NCCIA to the National Assembly, Jan 2026", {"link": "https://profit.pakistantoday.com.pk/2026/01/17/nccia-received-over-150000-complaints-last-year-including-81000-linked-to-financial-fraud-na-told"}),
         (" · ", {}), ("Business Recorder", {"link": "https://www.brecorder.com/news/amp/40388687"}),
         (" · ", {}), ("IBM Cost of a Data Breach 2025", {"link": "https://www.ibm.com/reports/data-breach"}),
         (" · ", {}), ("Hunt.io, Operation SouthNet", {"link": "https://hunt.io/blog/operation-southnet-sidewinder-south-asia-maritime-phishing"})])
pageno(s, 2)

# ---- 3. Solution ------------------------------------------------------------------------------------------------
s = S[2]
kicker(s, "02 · The solution")
headline(s, [("AegisOne checks every link ", False), ("before", True), (" anyone clicks.", False)])
tb(s, X0, 3.85, 7, 0.4, "How it works", size=16, font=FB, bold=True, color=INK)
steps = [("01", "A scam arrives", "E-mail, WhatsApp, a web link or a QR code"),
         ("02", "Chrome shield", "On every employee's browser"),
         ("03", "Private AI", "On the company's own server: link, page, wording"),
         ("04", "Blocked, with the reason", "Staff see why, in plain words")]
for i, (n, t, d) in enumerate(steps):
    y = 4.4 + i * 1.18
    hline(s, X0, X0 + 7.6, y, w=0.9)
    tb(s, X0, y + 0.22, 0.9, 0.5, n, size=22, font=FB, bold=True, color=ACCENT)
    tb(s, X0 + 1.0, y + 0.16, 6.6, 0.5, t, size=20, font=FB, bold=True, color=INK)
    tb(s, X0 + 1.0, y + 0.6, 6.6, 0.45, d, size=15, color=GREY)
pic = s.shapes.add_picture(str(SHOTS / "phish_explain.png"), Inches(9.7), Inches(3.9), width=Inches(9.0))
pic.line.color.rgb = RULE_L
pic.line.width = Pt(0.75)
tb(s, 9.7, 9.05, 9.0, 0.4, "Working prototype: a fake bank page, blocked and explained.", size=13, color=GREY)
callout(s, 9.55, [("Built and tested:  ", {"font": FB, "bold": True, "color": ACCENT}),
                  ("93.8% of 599 fresh, live phishing sites blocked or warned  ·  96.3% of real Pakistani scam "
                   "messages caught  ·  15 working modules", {})], h=0.8)
foot(s, [("Tests: live OpenPhish feed, Nov 2026; Siddiq 2026 Pakistani message set, never used in training "
          "(docs/TEST_REPORT.md).", {})])
pageno(s, 3)

# ---- 4. Why now (full accent) -----------------------------------------------------------------------------------
s = S[3]
body_fill(s, ACCENT)
tb(s, X0, 2.6, 16, 0.4, "WHY NOW", size=14, font=FS, color=RGBColor(0xC7, 0xD7, 0xFE), spc=300)
tb(s, X0, 3.1, 17.4, 3.2, [[("Scams are now written by ", {}), ("AI", {"color": RGBColor(0xFF, 0xB8, 0x6B)}),
                            (" and sent on WhatsApp.", {})]], size=70, font=FB, bold=True, color=WHITE, spc=-180,
   spacing=0.9)
tb(s, X0, 6.55, 15.5, 1.6, "Calm, fluent scams in English and Roman Urdu slip past keyword filters. E-mail filters never "
                          "see WhatsApp. In October 2026, National CERT warned of fake NADRA, FBR and HEC sites "
                          "stealing people's data.", size=21, color=WHITE, spacing=1.2)
foot(s, [("Source: ", {}), ("ProPakistani, 5 Oct 2026 (National CERT advisory)", {"link": "https://propakistani.pk/2026/10/05/fake-govt-websites-are-actively-stealing-public-data/"}),
         (" · AI-rewritten scam test: docs/TEST_REPORT.md s16.4", {})], dark=True)
pageno(s, 4, color=RGBColor(0xC7, 0xD7, 0xFE))

# ---- 5. Market --------------------------------------------------------------------------------------------------
s = S[4]
kicker(s, "03 · Market")
headline(s, [("A ", False), ("PKR 750 billion", True), (" market. We start at home.", False)])
sizes = [("TAM · World", "PKR 750 B", "Phishing protection worldwide, growing 14.5% a year."),
         ("SAM · Pakistan", "PKR 700 crore", "1.5 million office workers, at our price."),
         ("SOM · Our first 3 years", "PKR 1.2 crore a year", "35 companies, about 2,800 staff.")]
for i, (lab, val, d) in enumerate(sizes):
    y = 4.0 + i * 1.95
    hline(s, X0, X0 + 7.9, y, w=0.9)
    tb(s, X0, y + 0.22, 7.9, 0.4, lab.upper(), size=12, font=FS, color=ACCENT, spc=200)
    tb(s, X0, y + 0.6, 7.9, 0.7, val, size=32, font=FB, bold=True, color=INK, spc=-80)
    tb(s, X0, y + 1.3, 7.9, 0.45, d, size=15, color=GREY)
tb(s, 10.4, 3.62, 8, 0.4, "Who buys first", size=16, font=FB, bold=True, color=INK)
ladder = [("01", "IT & BPO exporters, software houses, fintech", "Their clients ask for proof of security."),
          ("02", "Banks, microfinance, telecom", "State Bank rules; fraud hits them every day."),
          ("03", "Aerospace & defence, hospitals, universities", "Data must never leave the building.")]
for i, (n, t, d) in enumerate(ladder):
    y = 4.2 + i * 1.6
    hline(s, 10.4, X1, y, w=0.9)
    tb(s, 10.4, y + 0.22, 0.9, 0.5, n, size=22, font=FB, bold=True, color=ACCENT)
    tb(s, 11.4, y + 0.18, 7.3, 0.5, t, size=19, font=FB, bold=True, color=INK)
    tb(s, 11.4, y + 0.66, 7.3, 0.45, d, size=15, color=GREY)
foot(s, [("TAM: ", {}), ("TechSci Research (USD 2.68B in 2024)", {"link": "https://www.techsciresearch.com/report/phishing-protection-market/30330.html"}),
         (" · SAM: office workers × our average PKR 4,200 a year · SOM: our 3-year plan · PKR 280 = USD 1", {})])
pageno(s, 5)

# ---- 6. Competition ---------------------------------------------------------------------------------------------
s = S[7]
kicker(s, "04 · Competition")
headline(s, [("Others cover ", False), ("one part", True), (", from abroad.", False)])
cols = ["Checks\ne-mail", "Fake sites\nfrom any app", "Reads\nWhatsApp", "Training\n& drills", "Data on\nyour server",
        "Proven at\nlarge scale", "Price per user\na month"]
rows = [("Check Point Harmony Email", "AI e-mail security",
         "https://sc1.checkpoint.com/documents/Harmony_Email_and_Collaboration/Topics-Harmony-Email-Collaboration-Admin-Guide/Security_Awareness_Training.htm",
         [True, False, False, "add-on", False, True, "PKR 1,280+"]),
        ("IRONSCALES", "AI e-mail security + training", "https://www.capterra.com/p/201112/IRONSCALES/pricing/",
         [True, False, False, True, False, True, "PKR 1,090+"]),
        ("Proofpoint Essentials", "E-mail security for SMBs", "https://help.proofpoint.com/Essentials/Additional_Resources/Proofpoint_Essentials___Packages_Overview",
         [True, False, False, "add-on", False, True, "PKR 1,100+"]),
        ("Push Security", "Browser phishing protection", "https://pushsecurity.com/pricing",
         [False, True, False, "tips only", False, True, "PKR 1,400"]),
        ("AegisOne", "One product, built for Pakistan", None, ["in browser", True, True, True, True, "pilots 2027", "PKR 250–600"])]
c0, cw, cl = 5.2, 1.65, 2.3
xs = [X0 + c0 + j * cw for j in range(len(cols) - 1)] + [X0 + c0 + (len(cols) - 1) * cw]
widths = [cw] * (len(cols) - 1) + [cl]
ty = 3.6
for j, c in enumerate(cols):
    tb(s, xs[j], ty, widths[j], 0.7, c, size=12, font=FS, color=GREY, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.BOTTOM,
       spacing=0.95)
hline(s, X0, X1, ty + 0.85, w=0.9)
rh = 0.7
for i, (name, what, link, vals) in enumerate(rows):
    y = ty + 0.9 + i * rh
    us = name == "AegisOne"
    if us:
        rect(s, X0 - 0.15, y + 0.04, X1 - X0 + 0.3, rh - 0.06, PALE, radius=0.12)
    else:
        hline(s, X0, X1, y + rh, color=RULE_L, w=0.75)
    r1 = (name, {"font": FB, "bold": True, "color": ACCENT if us else INK})
    if link:
        r1[1]["link"] = link
    tb(s, X0, y + 0.06, c0 - 0.2, rh - 0.1, [[r1], [(what, {"size": 12, "color": GREY})]], size=16, spacing=0.95)
    for j, v in enumerate(vals):
        if j == len(vals) - 1:
            tb(s, xs[j], y + 0.1, widths[j], 0.5, v, size=15, font=FB, bold=True, color=ACCENT if us else INK,
               align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        else:
            check(s, xs[j], y + 0.1, widths[j], v, us=us)
yb = ty + 0.9 + len(rows) * rh + 0.3
tb(s, X0, yb, 12, 0.4, "List price for a 100-person office, one year", size=15, font=FB, bold=True, color=INK)
bars = [("E-mail + training + browser tools", 41.3, BAR_GREY), ("One e-mail tool, cheapest plan", 13.2, BAR_GREY),
        ("AegisOne, everything above", 4.8, ACCENT)]
for i, (nm, v, col) in enumerate(bars):
    y = yb + 0.45 + i * 0.44
    us = col == ACCENT
    tb(s, X0, y, 4.6, 0.4, nm, size=14, color=ACCENT if us else INK, font=FB, bold=us, anchor=MSO_ANCHOR.MIDDLE)
    bw = 9.5 * v / 41.3
    rect(s, X0 + 4.8, y + 0.06, bw, 0.28, col)
    tb(s, X0 + 4.8 + bw + 0.15, y, 2.4, 0.4, f"PKR {v:g} lakh", size=14, font=FB, bold=True, color=ACCENT if us else INK,
       anchor=MSO_ANCHOR.MIDDLE)
foot(s, [("Features from vendor documentation (names link to sources). Lowest list prices, Nov 2026; vendors quote privately: "
          "Harmony £43/user/yr (UK G-Cloud), IRONSCALES $3.89 ($7.29 with training), Proofpoint $3.93, Push $5. PKR 280 = USD 1. "
          "Microsoft Defender comes inside Microsoft 365.", {})])
pageno(s, 6)

# ---- 7. Business model ------------------------------------------------------------------------------------------
s = S[6]
kicker(s, "05 · Business model")
headline(s, [("Companies pay ", False), ("per employee", True), (", in rupees.", False)])
plans = [("Starter", "PKR 250", "Small offices that set up alone."),
         ("Business · most chosen", "PKR 400", "Adds phishing drills, training and manager dashboards."),
         ("Enterprise", "PKR 600+", "Banks, defence, aerospace. Runs with no internet.")]
w = (X1 - X0 - 2 * 0.6) / 3
for i, (n, p, d) in enumerate(plans):
    x = X0 + i * (w + 0.6)
    hline(s, x, x + w, 3.95)
    tb(s, x, 4.18, w, 0.4, n.upper(), size=12, font=FS, color=ACCENT, spc=200)
    tb(s, x, 4.6, w, 0.9, p, size=44, font=FB, bold=True, color=INK, spc=-100)
    tb(s, x, 5.5, w, 0.4, "per employee, per month", size=14, color=GREY)
    tb(s, x, 5.95, w, 0.8, d, size=16, color=INK, spacing=1.1)
tb(s, X0, 7.0, 8, 0.4, "How a customer joins", size=16, font=FB, bold=True, color=INK)
flow = [("01", "Free 2-month pilot"), ("02", "Yearly licence"), ("03", "More staff, more offices")]
fw = (X1 - X0 - 2 * 0.9) / 3
for i, (n, t) in enumerate(flow):
    x = X0 + i * (fw + 0.9)
    hline(s, x, x + fw, 7.55, w=0.9)
    tb(s, x, 7.72, 0.8, 0.5, n, size=20, font=FB, bold=True, color=ACCENT)
    tb(s, x + 0.75, 7.72, fw - 0.75, 0.5, t, size=19, font=FB, bold=True, color=INK)
    if i < 2:
        arrow(s, x + fw + 0.15, 7.98, x + fw + 0.75)
callout(s, 9.0, [("Example: ", {"font": FB, "bold": True, "color": ACCENT}),
                 ("an 80-person software house on Business pays ", {}), ("PKR 32,000 a month", {"font": FB, "bold": True}),
                 (". First customers: firms inside NASTP and P@SHA members, through free pilots.", {})], h=0.95)
pageno(s, 7)

# ---- 8. Financials ----------------------------------------------------------------------------------------------
s = S[8]
kicker(s, "06 · Financials")
headline(s, [("Lean to build. ", False), ("Break-even", True), (" in year two.", False)])
cd = CategoryChartData()
cd.categories = ["2027 · 5 customers", "2028 · 15 customers", "2029 · 35 customers"]
cd.add_series("Revenue (PKR lakh)", (10, 37, 91))
cd.add_series("Costs (PKR lakh)", (12, 36, 60))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1.0), Inches(3.75), Inches(9.8), Inches(6.3), cd)
ch = gf.chart
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.TOP
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(14)
ch.legend.font.name = F
for ser, col in zip(ch.series, (ACCENT, BAR_GREY)):
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = col
    ser.data_labels.show_value = True
    ser.data_labels.font.size = Pt(16)
    ser.data_labels.font.bold = True
    ser.data_labels.font.name = F
    ser.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
ch.plots[0].gap_width = 80
ch.plots[0].overlap = -8
ch.value_axis.visible = False
ch.value_axis.has_major_gridlines = False
ch.category_axis.tick_labels.font.size = Pt(14)
ch.category_axis.tick_labels.font.name = F
ch.category_axis.format.line.color.rgb = RULE_L
facts = [("Cost to build so far", "Almost zero: free GPUs and free tools."),
         ("Each employee we protect", "Earns PKR 4,200 a year, costs about PKR 400 to serve."),
         ("Break-even", "2028. From 2029, 18 companies cover every month."),
         ("We need", "PKR 10 lakh seed.")]
for i, (k, v) in enumerate(facts):
    y = 3.95 + i * 1.5
    last = i == len(facts) - 1
    hline(s, 11.5, X1, y, w=0.9)
    tb(s, 11.5, y + 0.2, 7.2, 0.4, k.upper(), size=12, font=FS, color=ACCENT, spc=200)
    tb(s, 11.5, y + 0.58, 7.2, 0.8, v, size=24 if last else 18, font=FB, bold=True, color=INK, spacing=1.05)
foot(s, [("Plan in docs/BUSINESS_MODEL.md: 3 founders on small stipends, 1 hire in 2028 and 1 more in 2029; customers "
          "average 80 staff and pay after the free pilot. Net: −2, +1, +31 lakh.", {})])
pageno(s, 8)

# ---- 9. Spinoff -------------------------------------------------------------------------------------------------
s = S[5]
kicker(s, "07 · Spinoff")
headline(s, [("One engine, ", False), ("many markets", True), (".", False)])
spin = [("01", "Aerospace & defence", "Where we start: air-gapped protection for staff mail and links."),
        ("02", "Banks & telecom", "Screen fraud messages before customers see them."),
        ("03", "Government", "Find fake NADRA and FBR sites; share them with National CERT."),
        ("04", "Security firms", "A daily feed of brand-new scam sites."),
        ("05", "Hospitals & universities", "Awareness drills and short training."),
        ("06", "Families, later", "A phone app for parents and elders.")]
w = (X1 - X0 - 2 * 0.6) / 3
for i, (n, t, d) in enumerate(spin):
    x = X0 + (i % 3) * (w + 0.6)
    y = 3.95 + (i // 3) * 3.0
    item(s, x, y, w, n, t, d)
callout(s, 9.4, [("Same engine, same server: ", {"font": FB, "bold": True, "color": ACCENT}),
                 ("each new market needs a new price list, not a new product.", {})], h=0.85)
pageno(s, 9)

# ---- 10. Team & ask (dark) --------------------------------------------------------------------------------------
s = S[10]
body_fill(s, DARK)
kicker(s, "08 · Team & ask", dark=True)
headline(s, [("Built and tested. ", False), ("Ready for pilots.", True)], dark=True)
asks = [("01", "NICAT Cohort 9", "Incubation, mentors and a network."),
        ("02", "3 pilots inside NASTP", "Aerospace and defence firms, free for 2 months."),
        ("03", "PKR 10 lakh seed", "Carries us to break-even in 2028.")]
w = (X1 - X0 - 2 * 0.6) / 3
for i, (n, t, d) in enumerate(asks):
    item(s, X0 + i * (w + 0.6), 3.85, w, n, t, d, dark=True, title_size=22)
hline(s, X0, X0 + 5.6, 6.85, color=DARK_RULE, w=0.9)
tb(s, X0, 7.05, 5.6, 0.35, "TEAM · AIR UNIVERSITY", size=12, font=FS, color=GREY_L, spc=200)
tb(s, X0, 7.45, 5.6, 1.5, [[("Ahmed Raza", {})], [("M. Muhid", {})], [("Ali Bin Mohsin", {})]], size=17, font=FS, color=WHITE,
   spacing=1.15)
hline(s, X0 + 6.2, X1, 6.85, color=DARK_RULE, w=0.9)
tb(s, X0 + 6.2, 7.05, 10, 0.35, "SUPERVISED AND MENTORED BY", size=12, font=FS, color=GREY_L, spc=200)
tb(s, X0 + 6.2, 7.45, 11.2, 1.5, [[(n, {"color": WHITE, "font": FS}), ("   " + r, {"color": GREY_L, "size": 14})] for n, r in sup],
   size=17, spacing=1.15)
tb(s, X0, 9.45, 11, 0.5, "One click should never cost a company.", size=22, font=FB, bold=True, color=WHITE)
tb(s, X1 - 6.5, 9.5, 6.5, 0.45, "aegis-one-n6y9.vercel.app", size=16, font=FS, color=ACCENT_D,
   align=PP_ALIGN.RIGHT)
tb(s, X0, 10.1, 16, 0.4, "Roadmap:  now, built and tested  ·  2027, 3 pilots and 5 customers  ·  2028, 15 customers, break-even  ·  "
                        "2029, 35 customers and profit", size=13, color=GREY_L)
pageno(s, 10)

# ---- order --------------------------------------------------------------------------------------------------------
order = [0, 1, 2, 3, 4, 7, 6, 8, 5, 10]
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
except PermissionError:                      # the deck is open in PowerPoint: write a second copy
    OUT = OUT.with_name(OUT.stem + "_v2.pptx")
    prs.save(OUT)
(HERE / "_logo.png").unlink(missing_ok=True)
print("saved", OUT)
