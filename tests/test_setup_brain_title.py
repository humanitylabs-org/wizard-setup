#!/usr/bin/env python3
"""Mac setup's brain step title (Robert's onboarding redesign, James-approved 27 Dec 2026).

It was "Connect bob's brain" (try-wizard#306, a possessive slot setName() filled). Robert's step 04 reads
"Connect your AI" with "Choose how your Wizard thinks. You can add more connections later." under it, so the title no
longer carries the name. The other steps keep the bare name ("Getting bob ready…"); setName() still fills them.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / 'static/index.html'


class BrainTitle(unittest.TestCase):
    def setUp(self):
        self.html = PAGE.read_text()

    def test_title_is_connect_your_ai(self):
        self.assertIn('<h1>Connect your AI</h1>', self.html)
        self.assertIn('<p class="lead" id="lead2">Choose how your Wizard thinks. You can add more connections later.</p>',
                      self.html)
        self.assertNotIn('Connect <span class="wname', self.html)

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_set_name_still_names_the_other_steps(self):
        fn = re.search(r'function setName\(name\) \{.*?\n\}', self.html, re.S).group(0)
        spans = re.findall(r'<span class="(wname(?:-of)?)">([^<]*)</span>', self.html)
        script = """
const spans = %s.map(([cls, text]) => ({cls, textContent: text}))
const $$ = (sel) => spans.filter((s) => '.' + s.cls === sel)
%s
setName('bob')
console.log(JSON.stringify([...new Set(spans.filter((s) => s.cls === 'wname').map((s) => s.textContent))]))
""" % (json.dumps(spans), fn)
        out = json.loads(subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out, ['bob'], 'the other steps keep the bare name ("Getting bob ready…")')


if __name__ == '__main__':
    unittest.main()
