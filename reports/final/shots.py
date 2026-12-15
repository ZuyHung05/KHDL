"""High-resolution UI captures (device scale 3) of the running app. Usage: python reports/final/shots.py [base_url]"""
import sys, time
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = "reports/final/shots/"
with sync_playwright() as p:
    br = p.chromium.launch(channel="chrome")
    pg = br.new_page(viewport={"width": 1180, "height": 900}, device_scale_factor=3, color_scheme="light")
    pg.goto(BASE + "/"); pg.wait_for_selector("#samples .btn", timeout=120000)
    pg.click("#samples .btn >> nth=0"); pg.wait_for_selector("#planList *", timeout=60000); time.sleep(2.5)
    for sel, name in [("#heroArea", "hero"), ("#covSec", "coverage"), ("#gapSec", "gap"), ("#nextBox", "next"),
                      ("#planSec", "plan"), ("#wiSec", "whatif")]:
        loc = pg.locator(sel)
        if loc.count() and loc.first.is_visible():
            loc.first.screenshot(path=OUT + name + ".png"); print("ok", name)
    pg.goto(BASE + "/story"); pg.wait_for_selector("#story section, #story > *", timeout=60000); time.sleep(3)
    secs = pg.locator("#story > *")
    for i in range(secs.count()):
        s = secs.nth(i); sid = s.get_attribute("id") or f"s{i}"
        s.screenshot(path=OUT + f"story_{sid}.png"); print("ok story", sid)
    br.close()
