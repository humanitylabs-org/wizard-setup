"""Secondary buttons look like buttons (wizard-setup#18).

"Change brain", Back and Skip for now used to be dim grey text with no fill or outline. The .ghost rule must give
them a visible shape, a 44 px tap target and a readable label, and no in-page style may shrink one below that.
"""
import pathlib
import re
import unittest

HTML = (pathlib.Path(__file__).resolve().parent.parent / "static" / "index.html").read_text()


def rule(selector):
    m = re.search(r"^\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", HTML, re.M)
    assert m, selector
    return m.group(1)


def luminance(hex6):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex6[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


class SecondaryButtons(unittest.TestCase):
    def test_ghost_has_button_shape(self):
        ghost = rule(".ghost")
        self.assertNotIn("transparent", ghost)
        self.assertRegex(ghost, r"border:\s*1px solid #[0-9a-f]{6}")
        self.assertRegex(ghost, r"min-height:\s*44px")
        self.assertNotIn("padding-left: 0", ghost)

    def test_ghost_has_hover_and_pressed_states(self):
        self.assertIn("background", rule(".ghost:hover"))
        self.assertIn("background", rule(".ghost:active"))

    def test_label_contrast_at_least_4_5(self):
        self.assertIn("color: var(--text)", rule(".ghost"))
        text = re.search(r"--text:\s*#([0-9a-f]{6})", HTML).group(1)
        panel = re.search(r"--panel:\s*#([0-9a-f]{6})", HTML).group(1)
        hi, lo = sorted((luminance(text), luminance(panel)), reverse=True)
        self.assertGreaterEqual((hi + 0.05) / (lo + 0.05), 4.5)

    def test_no_inline_style_shrinks_a_ghost_button(self):
        for tag in re.findall(r'<button class="ghost[^>]*>', HTML):
            self.assertNotRegex(tag, r"padding", tag)


if __name__ == "__main__":
    unittest.main()
