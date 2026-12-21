"""Compact UI captures for the report's screenshot grid (current UI, Vietnamese number format).
Usage: python reports/final/shots_paper.py [base_url]   (server must be running)"""
import sys, time
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = "reports/final/shots/"
with sync_playwright() as p:
    br = p.chromium.launch(channel="chrome")
    pg = br.new_page(viewport={"width": 860, "height": 1000}, device_scale_factor=3, color_scheme="light")
    pg.goto(BASE + "/app"); pg.wait_for_selector("#samples .btn", timeout=180000)
    pg.add_style_tag(content="*{transition:none!important;animation:none!important}.site{position:static!important}")
    pg.click("#samples .btn >> nth=0"); pg.wait_for_selector("#planList *", timeout=60000); time.sleep(2.5)
    def grab(sel, name, max_h=None):
        loc = pg.locator(sel).first; loc.scroll_into_view_if_needed(); b = loc.bounding_box()
        clip = {"x": b["x"], "y": b["y"], "width": b["width"], "height": min(b["height"], max_h or b["height"])}
        pg.screenshot(path=OUT + name + ".png", clip={**clip, "y": clip["y"] + pg.evaluate("scrollY")}, full_page=True)
        print("ok", name, round(clip["width"]), round(clip["height"]))
    grab("#covSec", "p_coverage")
    top = pg.locator("#gapSec").first.bounding_box()["y"]; why = pg.locator("#whyBox").first.bounding_box()
    grab("#gapSec", "p_gap", why["y"] + why["height"] - top + 2)
    pg.evaluate("document.querySelector('#gapTableWrap').closest('details').open = true"); time.sleep(.5)
    grab("#gapTableWrap", "p_evidence", 420)
    pg.evaluate("document.querySelector('#gapTableWrap').closest('details').open = false"); time.sleep(.3)
    grab("#planSec", "p_plan", 694)
    grab("#nextBox", "p_next")
    br.close()
