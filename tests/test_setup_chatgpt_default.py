#!/usr/bin/env python3
"""Miguel, 17 Dec 2026: a Wizard signed in with ChatGPT only starts on the strongest model its plan lists
("GPT Astra 6.3" = gpt-6.3-astra), not Hermes' first offline fallback row (which landed a Mac on Luna).
hermes_brain.py `best_codex_model`, `codex_start_model`, `codextoken`, `codexmodels`."""
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

SETUP = Path(__file__).resolve().parents[1]
# The live openai-codex catalogue a ChatGPT Pro sign-in returned on 17 Dec 2026 (Hermes /api/model/options).
LIVE = ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6.1-sol", "gpt-6.1-sol-900k", "gpt-6-astra",
        "gpt-6-astra-900k", "gpt-6-sol", "gpt-6-sol-900k", "gpt-6-luna", "gpt-6-luna-900k", "gpt-5.6-luna", "gpt-5.6-luna-900k"]
# Hermes' offline fallback (no account-gated Astra rows).
FALLBACK = ["gpt-6-sol", "gpt-6-sol-900k", "gpt-6-luna", "gpt-6-luna-900k", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"]
ACCESS = "eyJ" + "a" * 60


def load(name):
    spec = importlib.util.spec_from_file_location(name, SETUP / "hermes_brain.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ChatGPTDefault(unittest.TestCase):
    def setUp(self):
        self.live, self.asked, self.saved, self.models, self.said = list(LIVE), [], [], [], []
        auth = types.ModuleType("hermes_cli.auth"); auth._utc_now_z = lambda: "2026-12-17T00:00:00Z"
        auth_codex = types.ModuleType("hermes_cli.auth_codex")
        auth_codex._codex_base_url = lambda: "https://chatgpt.com/backend-api/codex"
        auth_codex._save_codex_tokens = lambda tokens, last_refresh=None: self.saved.append(tokens)
        auth_codex.resolve_codex_catalog_credentials = lambda: (ACCESS, "https://chatgpt.com/backend-api/codex")
        codex_models = types.ModuleType("hermes_cli.codex_models")

        def ids(access_token=None, base_url=None):
            self.asked.append(access_token)
            return list(self.live) if access_token else list(FALLBACK)
        codex_models.get_codex_model_ids = ids
        catalog = types.ModuleType("hermes_cli.models"); catalog._PROVIDER_MODELS = {"openai-codex": list(FALLBACK)}
        self.modules = patch.dict(sys.modules, {"hermes_cli": types.ModuleType("hermes_cli"), "hermes_cli.auth": auth,
                                                "hermes_cli.auth_codex": auth_codex, "hermes_cli.codex_models": codex_models,
                                                "hermes_cli.models": catalog})
        self.modules.start()
        self.brain = load("wizard_hermes_brain_chatgpt_default_test")
        self.brain.set_model = lambda provider, base_url, model: self.models.append(model)
        self.brain.say = self.said.append

    def tearDown(self):
        self.modules.stop()

    def test_the_strongest_model_is_the_newest_astra(self):
        self.assertEqual(self.brain.best_codex_model(LIVE), "gpt-6.3-astra")
        self.assertEqual(self.brain.best_codex_model(["gpt-6-luna", "gpt-6.1-sol", "gpt-6-sol"]), "gpt-6.1-sol")
        self.assertEqual(self.brain.best_codex_model(["gpt-6-astra-900k", "gpt-6-luna"]), "gpt-6-luna", "never a 900k twin")
        self.assertEqual(self.brain.best_codex_model(["gpt-5.5"]), "")
        self.assertEqual(self.brain.best_codex_model(FALLBACK), "gpt-6-sol", "offline: Sol, never Luna")

    def test_a_chatgpt_sign_in_starts_on_gpt_6_3_astra(self):
        with patch.object(sys, "stdin", types.SimpleNamespace(read=lambda: json.dumps({"access_token": ACCESS}))):
            self.brain.codextoken()
        self.assertEqual(self.models, ["gpt-6.3-astra"])
        self.assertEqual(self.asked, [ACCESS], "asks OpenAI's live catalogue with the new sign-in")
        self.assertEqual(self.said[-1]["model"], "gpt-6.3-astra")

    def test_without_astra_on_the_plan_it_starts_on_the_best_it_has(self):
        self.live = ["gpt-6.1-terra", "gpt-6.1-sol", "gpt-6-sol", "gpt-6-luna"]
        self.assertEqual(self.brain.codex_start_model(ACCESS), "gpt-6.1-sol")
        self.live = []   # catalogue unreachable: Hermes' known list, strongest first
        self.assertEqual(self.brain.codex_start_model(ACCESS), "gpt-6-sol")

    def test_the_fallback_list_is_strongest_first(self):
        self.brain.codexmodels()
        listed = self.said[-1]["models"]
        self.assertEqual(listed[:4], ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6-astra", "gpt-6.2-sol"])
        self.assertLess(listed.index("gpt-6.1-sol"), listed.index("gpt-6-luna"))
        self.assertTrue(all(m.endswith("-900k") for m in listed[-5:]), "long-context twins last")


if __name__ == "__main__":
    unittest.main()
