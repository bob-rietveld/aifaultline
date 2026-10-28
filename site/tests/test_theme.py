"""The generated colour tokens: every text colour passes WCAG AA on every
surface, in both modes and at both contrast levels."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import theme


class ThemeTests(unittest.TestCase):
    def test_text_passes_aa(self):
        for mode in ("light", "dark"):
            for level in ("normal", "more"):
                t = theme.tokens(mode, level)
                for fg in ("ink-1", "ink-2", "accent"):
                    for bg in ("page", "band", "hover"):
                        with self.subTest(mode=mode, level=level, fg=fg, bg=bg):
                            self.assertGreaterEqual(theme.contrast(t[fg], t[bg]), 4.5)
                with self.subTest(mode=mode, level=level, control="border"):
                    self.assertGreaterEqual(theme.contrast(t["border-control"], t["page"]), 3.0)

    def test_light_mode_keeps_the_brand(self):
        t = theme.tokens("light")
        self.assertEqual((t["page"], t["ink-1"], t["accent"]), ("#ffffff", "#061b31", "#533afd"))

    def test_more_contrast_is_more(self):
        for mode in ("light", "dark"):
            a, b = theme.tokens(mode), theme.tokens(mode, "more")
            self.assertGreater(theme.contrast(b["ink-2"], b["page"]), theme.contrast(a["ink-2"], a["page"]))


if __name__ == "__main__":
    unittest.main()
