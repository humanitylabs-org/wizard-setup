#!/usr/bin/env python3
"""wizard-setup#12: the Tailscale card's "I've done this" is kept on the Wizard, not only in the page's localStorage.

On a Mac the setup page runs twice, from two origins (the Mac app's early copy at wizard-setup://setup, then WizardOS's
at 127.0.0.1:48030), each with its own localStorage, so the card came back unfolded once WizardOS took over. Now:
- POST /api/tailscale-ready keeps the answer in setup.json (idempotent, only while setup isn't done) and the public
  state always says `tailscaleReady` (false on a fresh state: the key is how the Mac app tells the call is there);
- the route is open over the private address like /api/draft;
- the page folds the card from the state with an empty localStorage, keeps the local copy as a fallback, tells the
  Wizard on the click, and folds it while following the state.
"""
import asyncio
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "static/index.html"


def load_server():
    spec = importlib.util.spec_from_file_location("wizard_setup_server_tailscale_ready_test", ROOT / "server.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = load_server()


class TheAnswerIsKeptOnTheWizard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patches = [patch.object(server, "ROOT", self.root),
                        patch.object(server, "STATE_PATH", self.root / "setup.json"),
                        patch.object(server, "PORTRAIT_PATH", self.root / "portrait")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def calls(self, *steps):
        async def run():
            out = []
            async with TestClient(TestServer(server.build_app())) as c:
                for method, path in steps:
                    r = await (c.post(path, json={}) if method == "POST" else c.get(path))
                    out.append((r.status, await r.json()))
            return out
        return asyncio.run(run())

    def test_a_fresh_state_says_false(self):
        [(status, state)] = self.calls(("GET", "/api/state"))
        self.assertEqual(status, 200)
        self.assertIn("tailscaleReady", state, "the key is how the Mac app tells this page supports the call")
        self.assertIs(state["tailscaleReady"], False)

    def test_tapping_i_have_done_this_is_kept_and_shown_in_the_state(self):
        (s1, posted), (s2, again), (s3, state) = self.calls(
            ("POST", "/api/tailscale-ready"), ("POST", "/api/tailscale-ready"), ("GET", "/api/state"))
        self.assertEqual((s1, s2, s3), (200, 200, 200))
        self.assertIs(posted["tailscaleReady"], True)
        self.assertIs(again["tailscaleReady"], True)
        self.assertIs(state["tailscaleReady"], True)
        self.assertIs(json.loads((self.root / "setup.json").read_text())["tailscaleReady"], True)

    def test_nothing_changes_once_setup_is_done(self):
        server.save_state(done=True)
        [(status, state)] = self.calls(("POST", "/api/tailscale-ready"))
        self.assertEqual(status, 200)
        self.assertIs(state["tailscaleReady"], False)

    def test_open_over_the_private_address_like_the_draft(self):
        self.assertIn(("POST", "/api/tailscale-ready"), server.SERVE_ROUTES)
        self.assertNotIn(("POST", "/api/tailscale-ready"), server.SERVE_DONE_ROUTES)


PAGE_STUBS = r"""
const classes = new Set()
const waitExtras = { classList: { add: (c) => classes.add(c), toggle: (c, on) => on ? classes.add(c) : classes.delete(c) } }
const handlers = {}
const done = { addEventListener: (ev, f) => { handlers[ev] = f } }
const $ = (sel) => sel === '#waitExtras' ? waitExtras : sel === '#tailscaleDone' ? done : null
const local = new Map()
const localStorage = { getItem: (k) => local.get(k) ?? null, setItem: (k, v) => local.set(k, String(v)) }
const posted = []
const api = async (path, opts = {}) => { posted.push([path, opts.method, opts.body]); throw Object.assign(new Error('404'), { status: 404 }) }
let state = {}
"""


def tailscale_logic(html):
    start = html.index("const TAILSCALE_READY = ")
    end = html.index("\n})", start) + 3
    return html[start:end]


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ThePageFoldsTheCard(unittest.TestCase):
    def run_node(self, scenario):
        script = PAGE_STUBS + tailscale_logic(PAGE.read_text()) + "\n;(async () => {\n" + scenario + \
            "\n})().catch((e) => { console.error(e); process.exit(1) })"
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_folded_from_the_state_with_an_empty_local_storage(self):
        out = self.run_node("""
const before = tailscaleReady()
state = { tailscaleReady: true }
console.log(JSON.stringify({ before, after: tailscaleReady() }))
""")
        self.assertEqual(out, {"before": False, "after": True})

    def test_the_click_folds_it_here_and_tells_the_wizard_even_when_that_fails(self):
        out = self.run_node("""
handlers.click(); await new Promise((r) => setImmediate(r))
console.log(JSON.stringify({ ready: classes.has('ready'), posted, local: tailscaleReady() }))
""")
        self.assertTrue(out["ready"])
        self.assertEqual(out["posted"], [["/api/tailscale-ready", "POST", "{}"]])
        self.assertTrue(out["local"], "the local copy stays the fallback (an older Mac app answers 404)")

    def test_the_waiting_screen_and_follow_read_it_from_the_state(self):
        html = PAGE.read_text()
        self.assertIn("$('#waitExtras').classList.toggle('ready', tailscaleReady())", html)
        follow = html[html.index("async function follow()"):]
        self.assertIsNotNone(re.search(r"s\.tailscaleReady === true\) \$\('#waitExtras'\)\.classList\.add\('ready'\)",
                                       follow[:3000]))


if __name__ == "__main__":
    unittest.main()
