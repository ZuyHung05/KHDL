"""Screenshots and the demo GIF used by README.md, plus the link-preview image.

Needs the app running (uvicorn src.skillgap.api:app --port 8000) and Playwright with Chrome:
    python scripts/readme_screens.py [base_url]
Writes docs/assets/*.png, docs/assets/demo.gif and src/skillgap/static/og-image.png.
"""
import io
import sys
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path("docs/assets"); OUT.mkdir(parents=True, exist_ok=True)
STATIC = Path("src/skillgap/static")


def png(page, path, **kw):
    Image.open(io.BytesIO(page.screenshot(**kw))).convert("RGB").save(path, optimize=True)
    print("ok", path)


def frame(page, width=960):
    im = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    return im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)


STILL = "*{transition:none!important;animation:none!important}.site{position:static!important}"


def gallery(hi):
    """Landing page, skill network, salary and trend cards."""
    hi.goto(BASE + "/"); hi.wait_for_load_state("networkidle"); hi.add_style_tag(content=STILL); time.sleep(1.5)
    png(hi, OUT / "landing.png")
    hi.goto(BASE + "/research"); hi.wait_for_selector("[data-pane=graph]"); hi.add_style_tag(content=STILL)
    hi.click("[data-pane=graph]"); hi.wait_for_selector("#graphCard svg", timeout=60000); time.sleep(1)
    crop(hi.locator("#graphCard svg"), OUT / "network.png")
    hi.goto(BASE + "/story"); hi.wait_for_selector("#xuhuong", timeout=60000); hi.add_style_tag(content=STILL); time.sleep(2)
    crop(hi.locator("#xuhuong"), OUT / "trend.png")
    crop(hi.locator("#luong"), OUT / "salary.png")
    crop(hi.locator("#nhiet"), OUT / "heatmap.png")


def crop(loc, path):
    im = Image.open(io.BytesIO(loc.screenshot())).convert("RGB")
    im.thumbnail((1400, 1400), Image.LANCZOS); im.save(path, optimize=True); print("ok", path, im.size)


with sync_playwright() as p:
    br = p.chromium.launch(channel="chrome")
    pg = br.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1, color_scheme="light")
    pg.goto(BASE + "/app"); pg.wait_for_selector("#samples .btn", timeout=180000)
    pg.add_style_tag(content="*{transition:none!important;animation:none!important}.site{position:static!important}")
    frames = [frame(pg)]
    pg.click("#samples .btn >> nth=0"); pg.wait_for_selector("#planList *", timeout=60000); time.sleep(2)
    pg.evaluate("scrollTo(0,0)"); time.sleep(.3); frames.append(frame(pg))
    for sel in ("#covSec", "#gapSec", "#planSec", "#nextBox"):
        loc = pg.locator(sel)
        if loc.count():
            loc.first.scroll_into_view_if_needed(); pg.evaluate(f"document.querySelector('{sel}').scrollIntoView({{block:'start'}}); scrollBy(0,-16)")
            time.sleep(.4); frames.append(frame(pg))
    pal = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(OUT / "demo.gif", save_all=True, append_images=pal[1:], duration=[1600] + [2200] * (len(pal) - 1),
                loop=0, optimize=True)
    print("ok demo.gif", len(pal), "frames")

    hi = br.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=2, color_scheme="light")
    hi.goto(BASE + "/app"); hi.wait_for_selector("#samples .btn", timeout=60000)
    hi.add_style_tag(content="*{transition:none!important;animation:none!important}.site{position:static!important}")
    hi.click("#samples .btn >> nth=0"); hi.wait_for_selector("#planList *", timeout=60000); time.sleep(2)
    hi.evaluate("scrollTo(0,0)"); time.sleep(.3)
    png(hi, OUT / "home.png")
    # link preview 1200x630
    og = Image.open(io.BytesIO(hi.screenshot(clip={"x": 40, "y": 0, "width": 1200, "height": 630}))).convert("RGB")
    og.resize((1200, 630), Image.LANCZOS).save(STATIC / "og-image.png", optimize=True); print("ok og-image")

    gallery(hi)

    dk = br.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=2)
    dk.add_init_script("localStorage.setItem('skg.theme.v2','dark')")
    dk.goto(BASE + "/story"); dk.wait_for_selector("#story > *", timeout=60000); time.sleep(3)
    dk.evaluate("document.getElementById('xuhuong').scrollIntoView({block:'start'}); scrollBy(0,-20)"); time.sleep(.5)
    png(dk, OUT / "story-dark.png")

    mb = br.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    mb.goto(BASE + "/app"); mb.wait_for_selector("#samples .btn", timeout=60000)
    mb.click("#samples .btn >> nth=0"); mb.wait_for_selector("#planList *", timeout=60000); time.sleep(2)
    mb.evaluate("document.getElementById('gapSec').scrollIntoView({block:'start'})"); time.sleep(.4)
    png(mb, OUT / "mobile.png")
    br.close()
