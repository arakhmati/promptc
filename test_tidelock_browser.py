"""Play the local chart with desktop and touch input, including a simulated server outage."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from play_tidelock import page as exported_page

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

CHROMIUM = os.getenv("CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM and sync_playwright, "needs Playwright and Chromium")
class TidelockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page_text = exported_page().decode("utf-8")
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        export = Path(folder.name) / "Tidelock.html"
        export.write_text(cls.page_text, encoding="utf-8")
        cls.url = export.as_uri() + "?live=1"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=CHROMIUM)
        cls.addClassCleanup(cls.browser.close)

    def open_page(self, *, mobile=False, server=None):
        page = self.browser.new_page(
            viewport={"width": 390 if mobile else 1280, "height": 844 if mobile else 800},
            is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
        errors = []
        self.addCleanup(self.assertFalse, errors)
        self.addCleanup(page.close)
        page.on("pageerror", lambda error: errors.append(str(error)))
        if server:
            page.route("http://tidelock.test/**", server)
        page.goto("http://tidelock.test/?live=1" if server else self.url)
        page.wait_for_function("ready")
        return page

    def test_orders_score_and_replay(self):
        page = self.open_page()
        self.assertFalse(page.evaluate("live"))
        self.assertEqual(page.evaluate("state.units.length"), 300)
        page.keyboard.press("4")
        page.keyboard.press("b")
        self.assertEqual(page.evaluate("planned()"), [[24, 16]] * 3)
        page.keyboard.press("1")
        page.keyboard.press("a")
        page.locator("#speed").click()
        page.locator("#speed").click()
        page.locator("#launch").click()
        page.wait_for_function("state.tick >= 2")
        page.keyboard.press("Space")
        self.assertFalse(page.evaluate("running"))
        self.assertEqual(page.evaluate("state.rally.slice(0,3)"), [[12, 6], [24, 16], [24, 16]])
        page.locator("#guide").click()
        page.locator("#close").click()
        self.assertFalse(page.evaluate("running"))
        before = page.evaluate("state")
        page.locator("#watch").click()
        page.wait_for_function("!replay && !running")
        self.assertEqual(page.evaluate("state"), before)
        # Advance without wall-clock delays through the win and loss screens.
        finish = "async()=>{ running=true; while (running && state.tick<500) await tick(); }"
        page.evaluate(finish)
        self.assertEqual(page.evaluate("state.winner"), 0)
        self.assertGreaterEqual(page.evaluate("state.score[0]"), 450)
        page.locator("#again").click()
        self.assertEqual(page.evaluate("state.tick"), 0)
        page.evaluate(finish)
        self.assertEqual(page.evaluate("state.winner"), 1)
        self.assertGreaterEqual(page.evaluate("state.score[1]"), 450)

    def test_touch_controls_and_water(self):
        page = self.open_page(mobile=True)
        self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
        page.locator(".wing").nth(1).tap()
        rect = page.locator("#board").bounding_box()

        def tap(x, y):
            page.touchscreen.tap(rect["x"] + (x + .5) * rect["width"] / 48,
                                 rect["y"] + (y + .5) * rect["height"] / 32)

        tap(15, 10)
        self.assertEqual(page.evaluate("orders"), [])
        tap(24, 16)
        self.assertEqual(page.evaluate("orders"), [[1, 24, 16]])
        page.locator("#layer").tap()
        page.wait_for_function("!layer.hidden")
        page.locator("#layer").tap()
        self.assertTrue(page.evaluate("layer.hidden"))
        page.locator("#restart").tap()
        self.assertEqual(page.evaluate("orders"), [])

    def test_live_failure_retries_the_same_order(self):
        requests = []

        def handler(route):
            if route.request.method == "GET":
                route.fulfill(content_type="text/html", body=self.page_text)
                return
            self.assertTrue(route.request.url.endswith("/step"))
            payload = route.request.post_data_json
            requests.append(payload)
            if len(requests) == 2:
                route.fulfill(status=503, body="Offline")
                return
            result = payload["state"] or start
            if payload["steps"]:
                result = dict(result, tick=result["tick"] + 1, score=[19, 11])
            route.fulfill(json=result)

        offline = self.open_page()
        start = offline.evaluate("state")
        page = self.open_page(server=handler)
        self.assertEqual(requests, [{"state": None, "orders": [], "steps": 0}])
        page.locator("#nodes button").nth(0).click()
        page.locator("#launch").click()
        page.wait_for_function("!running && !busy")
        self.assertEqual(page.evaluate("[state.tick,orders]"), [0, [[0, 12, 6]]])
        page.locator("#play").click()
        page.wait_for_function("state.tick>=1")
        self.assertEqual(requests[1], requests[2])
        self.assertEqual(page.evaluate("[state.score,orders]"), [[19, 11], []])
