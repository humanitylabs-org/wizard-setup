"""The setup page carries no old "Wizard MVP" name, and loads its brand marks relatively (also under /wizard-setup/)."""
from pathlib import Path
import re
import unittest

STATIC = Path(__file__).resolve().parents[1] / "static"


class Branding(unittest.TestCase):
    def test_no_wizard_mvp(self):
        for page in STATIC.rglob("*"):
            if page.suffix in (".html", ".js", ".css", ".json"):
                self.assertNotRegex(page.read_text(), r"(?i)wizard mvp", str(page))

    def test_brand_marks_are_relative(self):
        html = (STATIC / "index.html").read_text()
        for name in ("wizard-mark-white.png", "wizard-icon-32.png"):
            self.assertIn('"static/' + name, html)
            self.assertTrue((STATIC / name).is_file())
        # Robert's redesign (27 Dec 2026): each provider shows its own mark, drawn inline (no network, no emoji).
        self.assertIn('data-kind="chatgpt"><span class="ico tile"><svg', html)
        self.assertIn('data-kind="claude"><span class="ico"><svg', html)
        self.assertNotIn('<span class="ico">✦</span>', html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
