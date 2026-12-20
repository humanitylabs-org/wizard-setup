#!/usr/bin/env python3
"""Continue on "<name> is awake" goes straight into the first chat (wizard-setup#19).

After "<name> is awake" and Continue, the owner got one more page, "<name> is ready · Your first chat shows you around
in three quick steps · Start chatting", before the first chat welcomed them again. Continue now opens the first chat
itself (/api/finish); a failure shows on the same card and Continue can be pressed again; a step 4 or 5 saved by an
older page shows "is awake" with its Continue.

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

AFTER = r"""
;setTimeout(async () => {
  answers['/api/finish'] = __FINISH__
  if (__FINISH__ === null) globalThis.fetch = ((f) => async (url, opts = {}) => String(url).startsWith('/api/finish')
    ? (calls.push('POST /api/finish'), { ok: false, status: 500, json: async () => ({ error: 'The first chat did not open. Try again.' }) })
    : f(url, opts))(globalThis.fetch)
  const before = shown()
  $('#next3').click()
  await new Promise((r) => setTimeout(r, 20))
  console.log(JSON.stringify({ before, shown: shown(), calls, err3: $('#err3').textContent, next3: $('#next3').textContent,
    next3Disabled: $('#next3').disabled, sections: body.querySelectorAll('section').map((s) => s.dataset.step),
    dots: body.querySelectorAll('.dot').length }))
}, 80)
"""


@unittest.skipUnless(shutil.which('node'), 'node not installed')
class NoReadyStep(unittest.TestCase):
    def run_page(self, state, finish):
        script = ra.DOM + ra.HARNESS.replace('__MARKUP__', json.dumps(ra.main_markup())).replace(
            '__STATE__', json.dumps(state)).replace('__SCRIPT__', ra.SCRIPT) + AFTER.replace('__FINISH__', json.dumps(finish))
        res = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout.strip().splitlines()[-1])

    TARGET = {'target': '/wizard-os-home/?session=wizard_1'}

    def test_continue_on_awake_opens_the_first_chat(self):
        out = self.run_page(ra.ReloadAfterTheCheck.WOKE, self.TARGET)
        self.assertEqual(out['before'], ['3'])
        self.assertIn('POST /api/finish', out['calls'])
        self.assertIn('replace /wizard-os-home/?session=wizard_1', out['calls'])
        self.assertNotIn('"step":"5"', json.dumps(out['calls']))

    def test_there_is_no_is_ready_page(self):
        out = self.run_page(ra.ReloadAfterTheCheck.WOKE, self.TARGET)
        self.assertNotIn('5', out['sections'])
        self.assertEqual(out['dots'], 3)

    def test_a_failure_shows_on_the_awake_card_and_continue_works_again(self):
        out = self.run_page(ra.ReloadAfterTheCheck.WOKE, None)
        self.assertEqual(out['shown'], ['3'])
        self.assertEqual(out['err3'], 'The first chat did not open. Try again.')
        self.assertEqual((out['next3'], out['next3Disabled']), ('Continue', False))
        self.assertFalse(any(c.startswith('replace') for c in out['calls']))

    def test_a_step_5_saved_by_an_older_page_shows_awake(self):
        for step in ('4', '5'):
            out = self.run_page({**ra.ReloadAfterTheCheck.WOKE, 'step': step}, self.TARGET)
            self.assertEqual(out['before'], ['3'], step)
            self.assertNotIn('POST /api/verify', out['calls'], 'a second wake-up check ran')


if __name__ == '__main__':
    unittest.main()
