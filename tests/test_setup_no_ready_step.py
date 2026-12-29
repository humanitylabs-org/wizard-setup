#!/usr/bin/env python3
"""No "<name> is awake" card: an answered brain goes straight into the first chat (Robert, 29 Dec 2026).

wizard-setup#19 removed the "<name> is ready" page after "is awake"; Robert (after a call with James) removed the
"is awake" card too: once the wake-up check answers, the "Getting <name> ready…" card opens the first chat itself
(/api/finish), where chat onboarding's welcome greets the owner. A failure to open it shows on the same card with
Continue (try again) and Change brain; a step 4 or 5 saved by an older page goes the same way.

The page's whole script runs in node on the real markup (the harness of test_setup_reload_awake.py).
"""
import importlib.util
import json
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('reload_awake', HERE / 'test_setup_reload_awake.py')
ra = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ra)


@unittest.skipUnless(shutil.which('node'), 'node not installed')
class NoReadyStep(unittest.TestCase):
    TARGET = ra.ReloadAfterTheCheck.TARGET
    WOKE = ra.ReloadAfterTheCheck.WOKE

    def run_page(self, state, finish=TARGET):
        return ra.ReloadAfterTheCheck.load(self, state, finish)

    def test_an_answered_brain_opens_the_first_chat_with_no_awake_card(self):
        out = self.run_page(self.WOKE)
        self.assertEqual(out['shown'], ['3'])
        self.assertNotIn('is awake', out['h3'])
        self.assertIn('POST /api/finish', out['calls'])
        self.assertIn('replace /wizard-os-home/?session=wizard_1', out['calls'])
        self.assertNotIn('"step":"5"', json.dumps(out['calls']))

    def test_there_is_no_is_ready_or_is_awake_card_in_the_markup(self):
        page = (HERE.parent / 'static/index.html').read_text()
        self.assertNotIn('data-step="5"', page)
        self.assertNotIn("is awake`", page, 'the "<name> is awake" title is gone (Robert, 29 Dec 2026)')

    def test_a_failure_to_open_the_chat_shows_on_the_card_with_continue_and_change_brain(self):
        out = self.run_page(self.WOKE, None)
        self.assertEqual(out['shown'], ['3'])
        self.assertEqual(out['err3'], 'The first chat did not open. Try again.')
        self.assertEqual((out['next3Text'], out['next3'], out['next3Hidden']), ('Continue', False, False))
        self.assertFalse(out['back3Hidden'], 'Change brain stays reachable when the chat does not open')
        self.assertFalse(any(c.startswith('replace') for c in out['calls']))

    def test_a_step_4_or_5_saved_by_an_older_page_opens_the_chat(self):
        for step in ('4', '5'):
            out = self.run_page({**self.WOKE, 'step': step})
            self.assertEqual(out['shown'], ['3'], step)
            self.assertNotIn('POST /api/verify', out['calls'], 'a second wake-up check ran')
            self.assertIn('replace /wizard-os-home/?session=wizard_1', out['calls'], step)


if __name__ == '__main__':
    unittest.main()
