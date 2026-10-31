"""Checks for "Why they disagree": the assumption and crux-note validators and
the question-page section. Run after `python3 site/build.py`:
python3 -m unittest discover -s site/tests -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for d in ("site", "scripts", "research/scripts", "content/scripts"):
    sys.path.insert(0, str(ROOT / d))
import assumptions  # noqa: E402
import cruxes  # noqa: E402
import merge_assumptions  # noqa: E402


class FakeData:
    """What cruxes.validate() reads, without the stores."""
    def __init__(self):
        self.papers = {"a": {}, "b": {}, "c": {}}
        self.drivers = assumptions.DRIVERS
        self.coded = {"a": {"method": {"value": "experiment", "by": "session"}},
                      "b": {"method": {"value": "task_scaling", "by": "jev"}},
                      "c": {"method": {"value": "judgment", "by": "session"}}}

    def keys_for(self, claim):
        return {"a", "b", "c"}


def crux(driver="method", a=("experiment",), b=("task_scaling",)):
    return {"driver": driver, "question": "What evidence is it built on?", "settle": "Long-run firm data.",
            "positions": [{"values": list(a), "label": "Measured", "view": "Measure it.", "examples": ["a"]},
                          {"values": list(b), "label": "Modelled", "view": "Model it.", "examples": ["b"]}]}


def note(cs):
    return {"claim": "productivity", "spread": "Estimates differ a lot.", "cruxes": cs,
            "sources": [{"paper_key": "a"}]}


class CruxValidation(unittest.TestCase):
    def check(self, rec):
        errors = []
        cruxes.validate(rec, FakeData(), "t", errors)
        return errors

    def test_valid_note(self):
        cs = [crux(), {**crux(), "driver": "adoption_speed"}, {**crux(), "driver": "substitution"}]
        # other drivers need examples coded on them: only check the first for errors
        errors = self.check(note(cs))
        self.assertFalse([e for e in errors if "cruxes[0]" in e], errors)

    def test_too_few_cruxes(self):
        self.assertTrue(any("3 to 5" in e for e in self.check(note([crux()]))))

    def test_example_must_be_coded_with_the_value(self):
        bad = crux(a=("observational",))
        errors = self.check(note([bad, bad, bad]))
        self.assertTrue(any("not coded method" in e for e in errors), errors)

    def test_positions_must_not_overlap(self):
        errors = self.check(note([crux(a=("experiment",), b=("experiment", "task_scaling"))] * 3))
        self.assertTrue(any("overlap" in e for e in errors), errors)

    def test_plain_text_only(self):
        c = crux()
        c["settle"] = "See **this**"
        errors = self.check(note([c] * 3))
        self.assertTrue(any("plain text" in e for e in errors), errors)


class AssumptionValidation(unittest.TestCase):
    texts = {"k": ["We estimate the gains from the share of tasks exposed to AI."]}

    def test_verbatim_quote_passes(self):
        rec = {"key": "k", "assumptions": [{"driver": "method", "value": "task_scaling",
                                             "quote": "the share of tasks exposed to AI"}]}
        self.assertEqual(merge_assumptions.validate(rec, self.texts), [])

    def test_invented_quote_fails(self):
        rec = {"key": "k", "assumptions": [{"driver": "method", "value": "task_scaling",
                                             "quote": "AI will replace most jobs soon"}]}
        self.assertTrue(merge_assumptions.validate(rec, self.texts))

    def test_unknown_value_fails(self):
        rec = {"key": "k", "assumptions": [{"driver": "method", "value": "vibes",
                                             "quote": "the share of tasks exposed to AI"}]}
        self.assertTrue(merge_assumptions.validate(rec, self.texts))

    def test_session_wins_over_jev(self):
        session = {"k": {"key": "k", "assumptions": [{"driver": "method", "value": "experiment", "quote": "q"}]}}
        jev = {"k": {"key": "k", "assumptions": {"method": {"value": "judgment", "confidence": 0.9}}}}
        out = assumptions.coded(session, jev)
        self.assertEqual(out["k"]["method"]["by"], "session")


class QuestionPages(unittest.TestCase):
    def test_section_when_built(self):
        page = ROOT / "_site" / "debate" / "productivity" / "index.html"
        if not page.exists():
            self.skipTest("site not built")
        text = page.read_text()
        if 'id="why"' not in text:
            self.skipTest("no crux note in this build")
        self.assertIn('href="#why"', text)
        self.assertIn("What would settle it", text)
        self.assertIn("published papers on this question", text)  # every count has its denominator
        self.assertNotIn("<details", text)


if __name__ == "__main__":
    unittest.main()
