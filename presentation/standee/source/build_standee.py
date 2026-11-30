"""
Builds the AegisOne roll-up standee, 2 x 5 ft (609.6 x 1524 mm), from standee.template.html.

  python presentation/standee/source/build_standee.py
  python presentation/standee/source/build_standee.py --url https://...          # change the QR link
  python presentation/standee/source/build_standee.py --size 850x2000 --dpi 100   # another size in mm (85 x 200 cm)

Writes next to the source folder:
  AegisOne_Standee_2x5ft.pdf   vector, real size, for the printer
  AegisOne_Standee_2x5ft.png   raster of the same artwork (default 150 dpi: 3600 x 9000 px)
The stage is 850 px wide; the height follows the chosen aspect ratio and content flows from the top.
Logos in logos/ are Devicon's original-colour set (MIT). Needs: pip install qrcode pillow playwright, Google Chrome.
"""
import argparse
import base64
import io
import pathlib
import re

import qrcode
import qrcode.image.svg
from PIL import Image
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent
ROOT = HERE.parent.parent.parent
TECH = ("python", "pytorch", "fastapi", "react", "nextjs", "supabase", "docker", "chrome")   # drawn left to right


def logo_data_uri() -> str:
    im = Image.open(ROOT / "frontend" / "landing" / "public" / "logo.png").convert("RGBA")
    box = im.split()[3].point(lambda a: 255 if a > 40 else 0).getbbox()      # crop the transparent margin around the shield
    buf = io.BytesIO()
    im.crop(box).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def qr_svg(url: str) -> str:
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_Q, border=0, box_size=10)
    q.add_data(url)
    q.make(fit=True)
    svg = q.make_image(image_factory=qrcode.image.svg.SvgPathImage, fill_color="#0a1931").to_string().decode()
    return svg[svg.index("<svg"):]


def tech_svgs() -> str:
    """The logos in their own brand colours (Devicon 'original' set, MIT). Gradient ids are made unique per logo."""
    out = []
    for name in TECH:
        s = (HERE / "logos" / f"{name}.svg").read_text(encoding="utf-8")
        for old in sorted(set(re.findall(r'[\s]id="([^"]+)"', s)), key=len, reverse=True):
            new_id = f"{name}_{old}"
            s = s.replace(f'id="{old}"', f'id="{new_id}"').replace(f"url(#{old})", f"url(#{new_id})").replace(f'href="#{old}"', f'href="#{new_id}"')
        out.append(s.replace("<svg ", f'<svg role="img" aria-label="{name}" ', 1))
    return "".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="https://aegis-one-n6y9.vercel.app/")
    ap.add_argument("--size", default="609.6x1524", help="banner size in mm, WxH (default 2 x 5 ft)")
    ap.add_argument("--dpi", type=float, default=150, help="resolution of the PNG")
    a = ap.parse_args()
    w_mm, h_mm = (float(x) for x in a.size.lower().split("x"))
    stage_h = int(850 * h_mm / w_mm)                      # floor: never taller than the page (no spill onto a 2nd page)
    scale = w_mm * 96 / 25.4 / 850                        # CSS px per mm = 96 / 25.4
    fmt = lambda v: f"{v:g}"
    stem = "AegisOne_Standee_2x5ft" if (round(w_mm), round(h_mm)) == (610, 1524) else f"AegisOne_Standee_{fmt(w_mm)}x{fmt(h_mm)}mm"

    html = (HERE / "standee.template.html").read_text(encoding="utf-8")
    html = (html.replace("{{LOGO}}", logo_data_uri()).replace("{{QR}}", qr_svg(a.url)).replace("{{TECH}}", tech_svgs())
                .replace("{{H}}", str(stage_h)).replace("{{W}}", fmt(w_mm)).replace("{{HMM}}", fmt(h_mm))
                .replace("{{SCALE}}", f"{scale:.10f}"))
    build = HERE / "_build.html"
    build.write_text(html, encoding="utf-8")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")
        except Exception:
            browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 850, "height": stage_h}, device_scale_factor=a.dpi * w_mm / 25.4 / 850)
        pg.goto(build.as_uri(), wait_until="networkidle")
        pg.wait_for_selector("body[data-ready='1']")
        pg.locator("#stage").screenshot(path=str(OUT / f"{stem}.png"))
        pg.close()
        pg = browser.new_page()
        pg.goto(build.as_uri(), wait_until="networkidle")
        pg.wait_for_selector("body[data-ready='1']")
        pg.pdf(path=str(OUT / f"{stem}.pdf"), width=f"{fmt(w_mm)}mm", height=f"{fmt(h_mm)}mm", print_background=True,
               margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}, prefer_css_page_size=True)
        browser.close()
    print(stem, "| QR ->", a.url, "| stage px", 850, "x", stage_h)


if __name__ == "__main__":
    main()
