"""Exercise the JavaScript engine and its browser and Node entry points."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import play_tidelock as game
import promptc_browser

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

CHROMIUM = os.getenv("CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class JavaScriptTests(unittest.TestCase):
    def test_module(self):
        script = """
            import assert from 'node:assert/strict';
            import * as battle from './battle.js';

            assert.deepEqual(Object.keys(battle), ['advance', 'compute_influence']);
            const terrain = [[0,1,2],[0,0,0]];
            assert.deepEqual(battle.compute_influence(terrain, [[0,0,0],[1,2,1]]),
                             [[[4,1,0],[3,2,1]],[[1,1,0],[2,3,4]]]);
            assert.deepEqual(battle.compute_influence([[0,1,0]], [[1,0,0],[1,2,0]]),
                             [[[0,0,0]],[[6,3,6]]]);

            const frame = Object.freeze(battle.advance([], [], 0));
            const orders = Object.freeze([3,24,16, 0,12,6, 1,15,2, 2,48,0]);
            assert.deepEqual(battle.advance(frame, orders, 0), frame);
            const next = battle.advance(frame, orders, 4);
            assert.deepEqual(next.slice(10,16), [12,6,24,16,24,16]);
            assert.equal(next[0], 4);
            assert.deepEqual(battle.advance(battle.advance(frame, orders, 2), [], 2), next);
            const tied = frame.slice();
            tied.splice(2, 6, 449,449, 0,30, 1,-30);
            const won = battle.advance(tied, [], 4);
            assert.deepEqual(won.slice(0,4), [1,0,450,450]);
            assert.deepEqual(battle.advance(won, orders, 1), won);
        """
        subprocess.run(["node", "--input-type=module", "-e", script], check=True,
                       cwd=game.ROOT / "generated/tidelock/javascript", timeout=15)

    def test_live_node_protocol(self):
        argv = game.command("javascript")
        start = game.step(argv, {"state": None, "orders": [], "steps": 0})
        self.assertEqual(len(game.pack(start)), 922)
        result = game.step(argv, {"state": start, "orders": [[3,24,16]], "steps": 2})
        self.assertEqual(result["tick"], 2)
        self.assertEqual(result["rally"][:3], [[24,16]] * 3)


@unittest.skipUnless(CHROMIUM and sync_playwright, "needs Playwright and Chromium")
class TidelockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page_text = game.page().decode("utf-8")
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        export = Path(folder.name) / "Tidelock.html"
        export.write_text(cls.page_text, encoding="utf-8")
        cls.url = export.as_uri() + "?live=1"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=CHROMIUM)
        cls.addClassCleanup(cls.browser.close)

    def open_page(self, *, mobile=False, server=None, engine=None):
        page = self.browser.new_page(
            viewport={"width": 390 if mobile else 1280, "height": 844 if mobile else 800},
            is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
        errors = []
        self.addCleanup(self.assertFalse, errors)
        self.addCleanup(page.close)
        page.on("pageerror", lambda error: errors.append(str(error)))
        if engine is not None:
            page.set_content(promptc_browser.page(game.ROOT, engine, "Test engine").decode())
            return page
        if server:
            page.route("http://tidelock.test/**", server)
            page.goto("http://tidelock.test/?live=1")
        else:
            try:
                page.goto(self.url)
            except PlaywrightError as error:
                if "net::ERR_BLOCKED_BY_ADMINISTRATOR" not in str(error):
                    raise
                url = "http://tidelock.test/Tidelock.html"
                page.route(url, lambda route: route.fulfill(body=self.page_text, content_type="text/html"))
                page.goto(url)
        page.wait_for_function("ready")
        return page

    def test_selected_engine_owns_ticks_and_overlay(self):
        start = self.open_page().evaluate("async () => (await promptcEngine).advance([],[],0)")
        page = self.open_page(engine="globalThis.promptcEngine = new Promise(r => globalThis.attach = r)")
        self.assertFalse(page.evaluate("ready"))
        self.assertTrue(page.locator("main").evaluate("m => m.inert"))
        page.evaluate("""frame => {
            globalThis.calls = [];
            attach({
                advance(words, orders, steps) {
                    calls.push([words.length, orders, steps]);
                    if (!steps) return frame;
                    words[0]++;
                    words[2] = 17;
                    return words;
                },
                compute_influence(terrain, units) {
                    calls.push([units.length, units[0].length]);
                    return [0,1].map(() => terrain.map(row => row.map(() => 0)));
                }
            });
        }""", start)
        page.wait_for_function("ready")
        self.assertIn("Test engine", page.locator("#engine").text_content())
        page.keyboard.press("b")
        page.evaluate("async () => { running = true; await tick(); running = false; }")
        self.assertEqual(page.evaluate("[state.tick, state.score]"), [1, [17, 0]])
        page.locator("#layer").click()
        self.assertEqual(page.evaluate("calls.slice(0,3)"),
                         [[0, [], 0], [922, [0,24,16], 1], [150, 3]])

    def test_failed_engine_stays_unavailable(self):
        page = self.open_page(engine="globalThis.promptcEngine = Promise.reject(Error('Module missing'))")
        page.wait_for_function("document.querySelector('#phase').textContent === 'Unavailable'")
        self.assertFalse(page.evaluate("ready"))
        self.assertIn("Module missing", page.locator("#notice").text_content())
        page.keyboard.press("Space")
        self.assertFalse(page.evaluate("running"))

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
