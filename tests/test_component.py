"""The setup page as a WizardOS component: which copy answers, and handing over to a newer copy only when idle."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

SRC = Path(__file__).resolve().parents[1]


def load_from(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Component(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        os.environ["WIZARD_ROOT"] = str(self.tmp / "state")
        self.addCleanup(os.environ.pop, "WIZARD_ROOT", None)
        for commit in ("a" * 40, "b" * 40):
            d = self.tmp / "share" / commit
            shutil.copytree(SRC, d, ignore=shutil.ignore_patterns("tests", ".git", "__pycache__", ".github"))
            (d / "wizard-setup.json").write_text(json.dumps({"component": "wizard-setup", "repo": "humanitylabs-org/wizard-setup",
                                                             "commit": commit, "release": "0.3.999"}))
        self.current = self.tmp / "share/current"
        self.current.symlink_to("a" * 40)

    def load(self):
        # Started the way wizard-setup-start starts it: through the `current` link.
        return load_from(self.current / "server.py", f"wizard_setup_component_{time.monotonic_ns()}")

    def test_wizardos_copy_names_itself(self):
        server = self.load()
        self.assertEqual(server.SOURCE["from"], "wizardos")
        self.assertEqual(server.SOURCE["commit"], "a" * 40)
        self.assertEqual(server.SOURCE["release"], "0.3.999")
        self.assertFalse(server.superseded())

    def test_disk_copy_without_marker(self):
        d = self.tmp / "disk"
        shutil.copytree(SRC, d, ignore=shutil.ignore_patterns("tests", ".git", "__pycache__"))
        (d / "wizard-setup.json").unlink(missing_ok=True)
        server = load_from(d / "server.py", "wizard_setup_component_disk")
        self.assertEqual(server.SOURCE["from"], "disk")
        self.assertIsNone(server.SOURCE["commit"])
        self.assertFalse(server.superseded())

    def test_version_route_state_and_header(self):
        server = self.load()

        async def go():
            client = TestClient(TestServer(server.build_app()))
            await client.start_server()
            try:
                r = await client.get("/api/version")
                v = await r.json()
                self.assertEqual(v["commit"], "a" * 40)
                self.assertEqual(v["from"], "wizardos")
                self.assertFalse(v["superseded"])
                self.assertEqual(r.headers.get("X-Wizard-Setup"), "a" * 40)
                r = await client.get("/api/state")
                self.assertEqual((await r.json())["source"]["commit"], "a" * 40)
                r = await client.get("/")
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers.get("X-Wizard-Setup"), "a" * 40)
            finally:
                await client.close()
        asyncio.run(go())

    def swap(self):
        tmp = self.tmp / "share/.current.new"
        tmp.symlink_to("b" * 40)
        os.replace(tmp, self.current)

    def test_superseded_after_swap(self):
        server = self.load()
        self.swap()
        self.assertTrue(server.superseded())

    def test_hands_over_only_when_idle_or_done(self):
        server = self.load()
        self.swap()
        server.SUPERSEDED_CHECK_SECONDS = 0
        kills = []

        def run():
            kills.clear()
            with patch.object(server.os, "kill", lambda pid, sig: kills.append(sig)):
                async def go():
                    try:
                        await asyncio.wait_for(server.watch_for_update(None), 0.2)
                    except asyncio.TimeoutError:
                        pass
                asyncio.run(go())
            return bool(kills)

        server._last_change = time.monotonic()               # the owner just did something
        self.assertFalse(run(), "mid-setup: keep the running copy")
        server._last_change = time.monotonic() - server.IDLE_SECONDS - 1
        server._claude.update(attempt="x")                    # a Claude sign-in waits for its code
        self.assertFalse(run(), "a sign-in in flight is held in memory: keep it")
        server._claude.clear()
        self.assertTrue(run(), "idle: hand over to the new copy")
        server._last_change = time.monotonic()
        server.save_state(done=True)
        self.assertTrue(run(), "setup done: hand over at once")

    def test_not_superseded_never_exits(self):
        server = self.load()
        server.SUPERSEDED_CHECK_SECONDS = 0
        server._last_change = 0
        with patch.object(server.os, "kill") as kill:
            async def go():
                try:
                    await asyncio.wait_for(server.watch_for_update(None), 0.1)
                except asyncio.TimeoutError:
                    pass
            asyncio.run(go())
        kill.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
