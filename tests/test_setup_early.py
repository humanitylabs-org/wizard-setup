#!/usr/bin/env python3
"""try-wizard#341: Name your Wizard and Connect brain answered while WizardOS still installs on a new Mac.

The Mac app shows this setup page from its own bundle during the install and keeps the answers; once WizardOS is up it
hands them to this setup server. Covered here: the setup server's side of the hand-over (a Claude sign-in the Mac
already finished, `/api/brain/claude/token` + hermes_brain.py `claudetoken`) and the page's install-time branches.
The Mac side is Tests/EarlySetup (Swift) and next/mac/Tests/test_early_setup_window.py.
"""
import asyncio
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

SETUP = Path(__file__).resolve().parents[1]
PAGE = (SETUP / "static/index.html").read_text()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = load(SETUP / "server.py", "wizard_setup_server_early_test")
TOKEN = "sk-ant-oat01-" + "t" * 40


class ClaudeTokenRoute(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.execs, self.restarts = [], []
        self.exec_result = {"kind": "claude", "provider": "anthropic", "model": "claude-x", "label": "Claude account"}
        self.pf_on = False
        self.patches = [
            patch.object(server, "ROOT", self.root),
            patch.object(server, "STATE_PATH", self.root / "setup.json"),
            patch.object(server, "PORTRAIT_PATH", self.root / "portrait"),
            patch.object(server, "brain_exec", side_effect=self.fake_exec),
            patch.object(server, "restart_hermes", side_effect=self.fake_restart),
            patch.object(server, "private_first", side_effect=self.fake_private_first),
        ]
        for p in self.patches:
            p.start()
        server.save_state(name="Merlin")

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def fake_exec(self, command, payload=None, timeout=120):
        self.execs.append((command, payload))
        if isinstance(self.exec_result, Exception):
            raise self.exec_result
        return dict(self.exec_result)

    async def fake_restart(self):
        self.restarts.append(True)

    async def fake_private_first(self):
        return {"on": self.pf_on, "offered": True, "supported": False}

    def post(self, path, body):
        async def run():
            client = TestClient(TestServer(server.build_app()))
            await client.start_server()
            try:
                resp = await client.post(path, json=body)
                return resp.status, await resp.json()
            finally:
                await client.close()
        return asyncio.run(run())

    def test_a_sign_in_finished_on_the_mac_becomes_the_brain_and_setup_goes_on_to_waking(self):
        status, body = self.post("/api/brain/claude/token", {"token": TOKEN})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.execs, [("claudetoken", {"token": TOKEN})])
        self.assertEqual(self.restarts, [True])
        self.assertEqual(body["brain"]["kind"], "claude")
        self.assertEqual((body["name"], body["verified"]), ("Merlin", False))
        self.assertNotIn(TOKEN, json.dumps(body), "the credential is not handed back")

    def test_no_token_or_a_finished_setup_or_private_first_changes_nothing(self):
        self.assertEqual(self.post("/api/brain/claude/token", {"token": "  "})[0], 400)
        self.pf_on = True
        self.assertEqual(self.post("/api/brain/claude/token", {"token": TOKEN})[0], 409)
        self.pf_on = False
        server.save_state(done=True)
        self.assertEqual(self.post("/api/brain/claude/token", {"token": TOKEN})[0], 409)
        self.assertEqual(self.execs, [])

    def test_a_refused_sign_in_says_why(self):
        self.exec_result = RuntimeError("Claude's sign-in finished without a usable sign-in. Sign in again.")
        status, body = self.post("/api/brain/claude/token", {"token": TOKEN})
        self.assertEqual(status, 400)
        self.assertIn("Sign in again", body["error"])
        self.assertIsNone(server.load_state().get("brain"))


class ClaudeTokenScript(unittest.TestCase):
    """hermes_brain.py `claudetoken` saves it the way `claude` saves its own exchange."""

    def setUp(self):
        self.env, self.models, self.said = {}, [], []
        config = types.ModuleType("hermes_cli.config")
        config.save_env_value = lambda k, v: self.env.__setitem__(k, v)
        config.remove_env_value = lambda k: self.env.pop(k, None) is not None
        models = types.ModuleType("hermes_cli.models")
        models._PROVIDER_MODELS = {"anthropic": ["claude-fable-5-2"]}
        self.modules = patch.dict(sys.modules, {"hermes_cli": types.ModuleType("hermes_cli"),
                                                "hermes_cli.config": config, "hermes_cli.models": models})
        self.modules.start()
        self.brain = load(SETUP / "hermes_brain.py", "wizard_hermes_brain_early_test")
        self.brain.set_model = lambda provider, base_url, model: self.models.append((provider, base_url, model))
        self.brain.say = self.said.append

    def tearDown(self):
        self.modules.stop()

    def run_command(self, payload):
        with patch.object(sys, "stdin", types.SimpleNamespace(read=lambda: json.dumps(payload))), \
                patch.dict("os.environ", {}, clear=False):
            self.brain.claudetoken()

    def test_saves_the_sign_in_for_hermes(self):
        self.run_command({"token": TOKEN})
        self.assertEqual(self.env, {"ANTHROPIC_TOKEN": TOKEN})
        self.assertEqual(self.models, [("anthropic", "https://api.anthropic.com", "claude-fable-5-2")])
        self.assertEqual(self.said, [{"kind": "claude", "provider": "anthropic", "model": "claude-fable-5-2",
                                      "label": "Claude account"}])

    def test_refuses_an_empty_or_broken_token(self):
        for bad in ("", "two words"):
            with self.assertRaisesRegex(RuntimeError, "Sign in again"):
                self.run_command({"token": bad})
        self.assertEqual(self.env, {})


ACCESS = "eyJ" + "a" * 60
REFRESH = "rt_" + "r" * 40


class CodexTokenRoute(ClaudeTokenRoute):
    """POST /api/brain/chatgpt/token: a ChatGPT device login the Mac app finished during the install."""

    def setUp(self):
        super().setUp()
        self.exec_result = {"kind": "chatgpt", "provider": "openai-codex", "model": "gpt-x", "label": "ChatGPT account"}
        server._codex.clear(); server._codex.update(status="idle")

    def test_a_sign_in_finished_on_the_mac_becomes_the_brain_and_setup_goes_on_to_waking(self):
        status, body = self.post("/api/brain/chatgpt/token", {"access_token": ACCESS, "refresh_token": REFRESH})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.execs, [("codextoken", {"access_token": ACCESS, "refresh_token": REFRESH})])
        self.assertEqual(self.restarts, [True])
        self.assertEqual(body["brain"]["kind"], "chatgpt")
        self.assertEqual(server.load_state()["brain"]["provider"], "openai-codex")
        self.assertEqual((body["name"], body["verified"]), ("Merlin", False))
        self.assertNotIn(ACCESS, json.dumps(body)); self.assertNotIn(REFRESH, json.dumps(body))

    def test_no_token_or_a_finished_setup_or_private_first_or_a_running_sign_in_changes_nothing(self):
        self.assertEqual(self.post("/api/brain/chatgpt/token", {"access_token": " ", "refresh_token": REFRESH})[0], 400)
        self.assertEqual(self.post("/api/brain/chatgpt/token", [ACCESS])[0], 400)
        self.pf_on = True
        self.assertEqual(self.post("/api/brain/chatgpt/token", {"access_token": ACCESS})[0], 409)
        self.pf_on = False
        server._codex.update(status="waiting", attempt="a" * 32)
        self.assertEqual(self.post("/api/brain/chatgpt/token", {"access_token": ACCESS})[0], 409)
        server._codex.clear(); server._codex.update(status="idle")
        server.save_state(done=True)
        self.assertEqual(self.post("/api/brain/chatgpt/token", {"access_token": ACCESS})[0], 409)
        self.assertEqual(self.execs, [])

    def test_a_refused_sign_in_says_why(self):
        self.exec_result = RuntimeError("ChatGPT's sign-in finished without a usable sign-in. Sign in again.")
        status, body = self.post("/api/brain/chatgpt/token", {"access_token": ACCESS, "refresh_token": REFRESH})
        self.assertEqual(status, 400)
        self.assertIn("Sign in again", body["error"])
        self.assertIsNone(server.load_state().get("brain"))

    def test_the_route_is_mac_only(self):
        # Never published to the phone (try-wizard#342): only the Mac app hands a sign-in over.
        self.assertNotIn(("POST", "/api/brain/chatgpt/token"), server.SERVE_ROUTES)


class CodexTokenScript(unittest.TestCase):
    """hermes_brain.py `codextoken` saves the tokens the way `codex` saves its own device login."""

    def setUp(self):
        self.saved, self.models, self.said = [], [], []
        auth = types.ModuleType("hermes_cli.auth"); auth._utc_now_z = lambda: "2026-12-15T00:00:00Z"
        auth_codex = types.ModuleType("hermes_cli.auth_codex")
        auth_codex._codex_base_url = lambda: "https://chatgpt.com/backend-api/codex"
        auth_codex._save_codex_tokens = lambda tokens, last_refresh=None: self.saved.append((tokens, last_refresh))
        models = types.ModuleType("hermes_cli.models"); models._PROVIDER_MODELS = {"openai-codex": ["gpt-5.5", "gpt-5"]}
        self.modules = patch.dict(sys.modules, {"hermes_cli": types.ModuleType("hermes_cli"), "hermes_cli.auth": auth,
                                                "hermes_cli.auth_codex": auth_codex, "hermes_cli.models": models})
        self.modules.start()
        self.brain = load(SETUP / "hermes_brain.py", "wizard_hermes_brain_codextoken_test")
        self.brain.set_model = lambda provider, base_url, model: self.models.append((provider, base_url, model))
        self.brain.say = self.said.append

    def tearDown(self):
        self.modules.stop()

    def run_command(self, payload):
        with patch.object(sys, "stdin", types.SimpleNamespace(read=lambda: json.dumps(payload))):
            self.brain.codextoken()

    def test_saves_the_sign_in_like_the_device_login(self):
        self.run_command({"access_token": ACCESS, "refresh_token": REFRESH})
        self.assertEqual(self.saved, [({"access_token": ACCESS, "refresh_token": REFRESH}, "2026-12-15T00:00:00Z")])
        self.assertEqual(self.models, [("openai-codex", "https://chatgpt.com/backend-api/codex", "gpt-5.5")])
        self.assertEqual(self.said, [{"kind": "chatgpt", "provider": "openai-codex", "model": "gpt-5.5", "label": "ChatGPT account"}])

    def test_refuses_an_empty_or_broken_token(self):
        for bad in ({"access_token": ""}, {"access_token": "two words"}, {"access_token": ACCESS, "refresh_token": "a b"}):
            with self.assertRaisesRegex(RuntimeError, "Sign in again"):
                self.run_command(bad)
        self.assertEqual(self.saved, [])

    def test_the_command_is_wired(self):
        src = (SETUP / "hermes_brain.py").read_text()
        self.assertIn('"codextoken": codextoken', src)


class PageWhileInstalling(unittest.TestCase):
    def test_install_line_shows_only_while_the_mac_answers_the_page(self):
        self.assertIn('id="installLine"', PAGE)
        self.assertRegex(PAGE, r'class="installline hidden" id="installLine"')
        self.assertRegex(PAGE, r"window\.wizardInstall = \(fraction, line\) => \{\s*if \(!preboot\) return")
        self.assertIn("preboot = state.preboot === true", PAGE)

    def test_wake_up_check_waits_for_wizardos_while_it_installs(self):
        self.assertRegex(PAGE, r"async function verify\(\) \{\s*if \(preboot\) \{ waitForWizardOS\(\); return \}")

    def test_chatgpt_signs_in_during_the_install_on_a_mac_that_can(self):
        # James, 15 Dec 2026: ChatGPT signs in right there, like Claude. The Mac app runs the device login and answers
        # the same start/poll calls; only an older Mac app (no `chatgptEarly`) keeps the deferred sign-in.
        self.assertIn("function chatgptDeferred() { return preboot && state.chatgptEarly !== true }", PAGE)
        # Robert, 27 Dec: no Connect to press; an older Mac app's deferred ChatGPT moves on at once.
        self.assertIn("if (brainKind === 'chatgpt' && chatgptDeferred()) { chatgptLater(); $('#next2').click() }\n  else if (brainKind === 'chatgpt') startCodex()", PAGE)
        self.assertIn("if (brainKind === 'chatgpt' && chatgptDeferred()) {\n    try { state = await api('/api/brain/chatgpt/later'", PAGE)
        self.assertNotIn("&& preboot) chatgptLater()", PAGE)
        # The poll treats the Mac's answer like WizardOS's: signed-in moves on to the wait (verify -> waitForWizardOS).
        poll = PAGE.split("async function pollCodex(attempt, generation) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("api(`/api/brain/chatgpt?attempt=${encodeURIComponent(attempt)}`)", poll)
        self.assertIn("show(3)", poll)

    def test_name_step_has_no_portrait_prompt(self):
        # Robert's redesign (27 Dec 2026): the name step is one instruction and the name field.
        name = PAGE.split('<section data-step="1"', 1)[1].split('</section>', 1)[0]
        self.assertIn('<h1 id="h1name">Give your Wizard a name</h1>', name)
        self.assertNotIn('portrait', name.lower())
        self.assertNotIn("$('#portrait')", PAGE)

    def test_setup_opens_the_brain_wizardos_refused_with_why(self):
        self.assertIn("asked.get('setup_error')", PAGE)
        self.assertIn("['claude', 'chatgpt', 'apikey', 'private'].includes(pick)", PAGE)

    def test_new_words_stay_short(self):
        for text in ("You sign in once setup finishes.",):   # an older Mac app's deferred ChatGPT
            self.assertIn(text, PAGE)
            self.assertLessEqual(len(text.split()), 12)

    def test_waiting_card_is_quiet(self):
        # The line under the bar says what happens and how long; the card says nothing that could contradict it.
        self.assertNotIn("Almost done", PAGE)
        self.assertNotIn("Almost ready", PAGE)
        self.assertIn("$('#l3').textContent = ''   // the line under the bar says what happens and how long", PAGE)

    def test_wait_screen_cleanup(self):
        # try-wizard#376 + Miguel 8 Dec: one title, the bar, one short line (time left), one optional Tailscale card;
        # no Change brain, no rotating facts, no disabled Continue while waiting.
        wait = PAGE.split("function waitForWizardOS()", 1)[1].split("\n}", 1)[0]
        self.assertIn("$('#back3').classList.add('hidden')", wait)
        self.assertIn("Getting ${state.name || 'your Wizard'} ready…", wait)
        self.assertIn("waitExtras(true)", wait)
        extras = PAGE.split("function waitExtras(on) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("$('#next3').classList.toggle('hidden', on)", extras)
        self.assertIn("$('#h3').after($('#installLine')); else $('main.card > .top').after($('#installLine'))", extras)
        self.assertIn('href="https://login.tailscale.com/start" target="_blank"', PAGE)
        # Miguel, 9 Dec: the same words as the desktop's phone sheet, safe for someone who never heard of Tailscale.
        # Robert, 27 Dec 2026: an instruction, not a question, and plainly something that can wait.
        self.assertIn('<p class="wc-title">Talk to <span class="wname">your Wizard</span> from your phone</p>', PAGE)
        self.assertIn('Tailscale lets your phone connect privately to this Mac.<br>You can create your free account now or later.', PAGE)
        self.assertNotIn('from your phone later?', PAGE)
        # The orb: the looping animated PNG and its still, both bundled with the page (no network).
        self.assertIn('<img class="orb busy" id="orb3" src="static/orb-loop.png"', PAGE)
        self.assertIn("matchMedia('(prefers-reduced-motion: reduce)')", PAGE)
        self.assertTrue((Path(__file__).resolve().parents[1] / 'static/orb-loop.png').is_file())
        self.assertTrue((Path(__file__).resolve().parents[1] / 'static/orb-still.png').is_file())
        self.assertNotIn("While you wait", PAGE)
        self.assertNotIn("Get Wizard on your phone", PAGE)
        self.assertNotIn("WAIT_FACTS", PAGE)
        self.assertIn("min left`", PAGE)
        self.assertIn("'a few minutes left'", PAGE)
        line = PAGE.split("function statusLine(what, fraction) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("return etaWords(fraction) || what", line)

    def test_time_left_rule(self):
        # Miguel, 9 Dec (the same rule in the Mac window): above 5 minutes 'a few minutes left'; at 5 minutes or less
        # 'about N min left'; under a minute 'almost done'. No estimate yet: 'a few minutes left'.
        words = PAGE.split("function timeLeftWords(seconds) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("if (seconds < 60) return 'almost done'", words)
        self.assertIn("if (seconds > 5 * 60) return 'a few minutes left'", words)
        self.assertIn("return `about ${Math.max(1, Math.round(seconds / 60))} min left`", words)
        self.assertNotIn("about a minute left", PAGE)
        eta = PAGE.split("function etaWords(fraction) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("if (now - t0 < 20000 || !(rate > 0)) return 'a few minutes left'", eta)
        self.assertIn("return timeLeftWords((1 - fraction) / rate)", eta)
        # Run the real function once (node is on the dev boxes; CI without it just keeps the text checks above).
        import shutil, subprocess
        if shutil.which("node"):
            js = "function timeLeftWords(seconds) {" + words + "\n}\nconsole.log(JSON.stringify([5, 59, 60, 61, 89, 90, 180, 300, 301, 600, 3600].map(timeLeftWords)))"
            out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(json.loads(out), ["almost done", "almost done", "about 1 min left", "about 1 min left", "about 1 min left", "about 2 min left",
                                               "about 3 min left", "about 5 min left", "a few minutes left", "a few minutes left", "a few minutes left"])

    def test_tailscale_card_folds_once_done(self):
        # James walkthrough, 9 Dec: the optional card can be put away; remembered on this device across reloads.
        self.assertIn('id="tailscaleDone">I\'ve done this</button>', PAGE)
        self.assertIn('<p class="wc-ready">✓ Tailscale account ready</p>', PAGE)
        self.assertIn("localStorage.setItem(TAILSCALE_READY, '1')", PAGE)
        extras = PAGE.split("function waitExtras(on) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("$('#waitExtras').classList.toggle('ready', tailscaleReady())", extras)

    def test_line_under_awake_says_what_runs_in_the_background(self):
        # James walkthrough, 9 Dec: a bare 'a few minutes left' under '<name> is awake' read as still loading.
        line = PAGE.split("function voiceLine(downloading, stage, fraction) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("'Downloading local voice' : 'Setting up local voice'", line)
        self.assertIn("`${what} in the background · ${left}`", line)
        self.assertIn("$('#installLine').classList.toggle('bg', !on && !preboot)", PAGE)
        self.assertNotIn("statusLine(downloading ? 'Installing local voice'", PAGE)

    def test_install_line_is_one_stable_line_that_never_goes_back(self):
        css = PAGE.split(".installline {", 1)[1].split("}", 1)[0]
        for rule in ("white-space: nowrap", "text-overflow: ellipsis", "font-variant-numeric: tabular-nums", "height:"):
            self.assertIn(rule, css)
        self.assertIn("installShown = Math.max(installShown,", PAGE)


if __name__ == "__main__":
    unittest.main()
