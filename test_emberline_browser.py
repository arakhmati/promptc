"""Offline browser conformance. Point CHROMIUM at an installed Chromium executable."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from promptc_trials import exercise, parse_suite

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ROOT = Path(__file__).resolve().parent
CHROMIUM = os.environ.get("CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM and sync_playwright, "needs Playwright and Chromium")
class OfflineTests(unittest.TestCase):
    def test_campaign_and_tensor_equivalence(self):
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            export = Path(temp) / "Emberline.html"
            subprocess.run([sys.executable, "-B", ROOT / "generated/emberline/python/emberline.py",
                            "--export", export], check=True, timeout=10)
            browser = pw.chromium.launch(executable_path=CHROMIUM)
            errors = []
            for mobile in (False, True):
                page = browser.new_page(viewport={"width": 390 if mobile else 1280, "height": 800},
                                        is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
                page.on("pageerror", lambda e: errors.append(str(e)))
                try:
                    page.goto(export.as_uri())
                except PlaywrightError as error:
                    if "net::ERR_BLOCKED_BY_ADMINISTRATOR" not in str(error):
                        raise
                    url = "http://emberline.test/Emberline.html"
                    page.route(url, lambda route: route.fulfill(path=export, content_type="text/html"))
                    page.goto(url)
                self.assertFalse(page.evaluate("live"))
                if not mobile:
                    path = ROOT / "src/wildfire.test.prompt"
                    suite = parse_suite(path.read_text())
                    def invoke(**data):
                        return page.evaluate("({heat,wind})=>forecast(heat,wind)", data)
                    count = exercise(suite, path, {"pure": True}, invoke)
                    self.assertGreater(count, 0)
                page.locator("#hint").click()
                page.locator("#board").focus()
                page.keyboard.press("Enter")
                self.assertEqual(page.evaluate("remaining()"), 4)
                page.locator("#undo").click()
                self.assertEqual(page.evaluate("remaining()"), 5)
                for i, solution in enumerate(page.evaluate("solutions")):
                    if i:
                        page.locator("#modal .primary").click()
                    for y, x in solution:
                        box = page.locator("#board").bounding_box()
                        point = (box["x"] + (500 + (x-y)*67)*box["width"]/1000,
                                 box["y"] + (92 + (x+y)*37)*box["height"]/740)
                        (page.touchscreen.tap if mobile else page.mouse.click)(*point)
                    self.assertEqual(page.evaluate("over"), "win")
                    self.assertEqual(page.locator("#modal .kpi").inner_text(), "450 pts" if i else "350 pts")
                page.locator("#modal .primary").click()
                page.locator("#modal .mission").first.click()
                page.locator("#restart").click()
                self.assertEqual(page.evaluate("remaining()"), 5)
                page.close()
            browser.close()
            self.assertFalse(errors, errors)
