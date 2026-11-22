"""Checks for "The main arguments": the frozen lists, the merge validator and
the question-page section. Run after `python3 site/build.py`:
python3 -m unittest discover -s site/tests -v
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for d in ("scripts", "research/scripts", "site"):
    sys.path.insert(0, str(ROOT / d))
import arguments  # noqa: E402  (research/scripts)
import merge_arguments  # noqa: E402
import main_arguments  # noqa: E402  (site)

TEXTS = {"a": ["AI raised output by 14%. Bottlenecks limit the aggregate gain."], "b": ["Nothing here."]}
SPEC = arguments.ARGUMENTS["productivity"]


class Lists(unittest.TestCase):
    def test_every_argument_has_a_known_side_and_plain_text(self):
        for q, spec in arguments.ARGUMENTS.items():
            for a, s in spec["arguments"].items():
                self.assertIn(s["side"], spec["sides"], a)
                self.assertTrue(s["name"] and s["explain"].endswith("."), a)
                self.assertNotRegex(s["explain"], r"[<>*_\[\]]", a)

    def test_argument_ids_are_unique_across_questions(self):
        ids = [a for spec in arguments.ARGUMENTS.values() for a in spec["arguments"]]
        self.assertEqual(len(ids), len(set(ids)))


    def test_every_question_has_a_list_with_both_main_sides(self):
        import debate
        self.assertEqual(set(arguments.ARGUMENTS), set(debate.QUESTIONS))
        for q, spec in arguments.ARGUMENTS.items():
            used = {s["side"] for s in spec["arguments"].values()}
            self.assertEqual(used, set(spec["sides"]), q)

    def test_convex_list_is_generated_from_the_frozen_lists(self):
        ts = (ROOT / "convex" / "argumentList.ts").read_text(encoding="utf-8")
        self.assertEqual(ts, arguments.ts_module(), "run arguments.py --ts > convex/argumentList.ts")


class Agreement(unittest.TestCase):
    def test_counts_and_kappa(self):
        recs = {("a", "productivity"): {"arguments": [{"argument": "bottlenecks", "quote": "x"}]},
                ("b", "productivity"): {"none": True},
                ("c", "productivity"): {"arguments": [{"argument": "bottlenecks", "quote": "x"}]}}
        jev = {("a", "productivity"): {"bottlenecks": 0.9}, ("b", "productivity"): {"bottlenecks": 0.1},
               ("c", "productivity"): {"bottlenecks": 0.2}}
        r = arguments.agreement(recs, jev)["productivity"]
        self.assertEqual(r["papers"], 3)
        b = r["arguments"]["bottlenecks"]
        self.assertEqual((b["both"], b["session_only"], b["jev_only"], b["neither"]), (1, 1, 0, 1))
        self.assertEqual(b["agree"], 0.67)
        self.assertEqual(arguments.kappa(5, 0, 0, 5), 1.0)


class Merge(unittest.TestCase):
    def rec(self, **kw):
        return {"key": "a", "question": "productivity",
                "arguments": [{"argument": "bottlenecks", "quote": "Bottlenecks limit the aggregate gain."}], **kw}

    def test_valid(self):
        self.assertEqual(merge_arguments.validate(self.rec(), TEXTS), [])
        self.assertEqual(merge_arguments.validate({"key": "b", "question": "productivity", "none": True}, TEXTS), [])

    def test_rejects_unknown_argument_question_and_quote(self):
        bad = self.rec(arguments=[{"argument": "vibes", "quote": "Bottlenecks limit the aggregate gain."}])
        self.assertTrue(merge_arguments.validate(bad, TEXTS))
        self.assertTrue(merge_arguments.validate(self.rec(question="weather"), TEXTS))
        made_up = self.rec(arguments=[{"argument": "bottlenecks", "quote": "Bottlenecks cap growth forever."}])
        self.assertTrue(any("verbatim" in e for e in merge_arguments.validate(made_up, TEXTS)))

    def test_rejects_twice_and_unknown_key(self):
        twice = self.rec(arguments=[{"argument": "bottlenecks", "quote": "Bottlenecks limit the aggregate gain."}] * 2)
        self.assertTrue(any("twice" in e for e in merge_arguments.validate(twice, TEXTS)))
        self.assertTrue(merge_arguments.validate(self.rec(key="zzz"), TEXTS))


class Section(unittest.TestCase):
    def html(self):
        coded = {"a": [{"argument": "bottlenecks", "quote": "Bottlenecks limit the aggregate gain."},
                       {"argument": "measured_task_gains", "quote": "AI raised output by 14%."}], "b": []}
        papers = [{"key": "a", "title": "Paper A", "date": "2025-01-01", "authors": [{"name": "X"}]},
                  {"key": "b", "title": "Paper B"}]
        return main_arguments.section("productivity", SPEC, coded, papers, lambda p: "p/" + p["key"] + "/", "AI")

    def test_counts_against_papers_read_and_no_fold_outs(self):
        h = self.html()
        self.assertIn("the 2 published papers", h)
        self.assertIn("1 of them make", h)
        self.assertIn("1 of the 2 papers read make this argument", h)
        self.assertNotIn("<details", h)
        self.assertIn('id="arg-bottlenecks"', h)
        self.assertNotIn('id="arg-full_automation"', h)  # no papers, no panel

    def test_empty_when_nothing_coded(self):
        self.assertEqual(main_arguments.section("productivity", SPEC, {}, [], str, ""), "")


class BuiltPage(unittest.TestCase):
    def test_productivity_page_has_the_section(self):
        page = ROOT / "_site" / "debate" / "productivity" / "index.html"
        if not page.exists():
            self.skipTest("run site/build.py first")
        h = page.read_text(encoding="utf-8")
        self.assertIn('id="main-arguments"', h)
        self.assertLess(h.index('id="main-arguments"'), h.index('id="why"'))
        self.assertTrue(re.search(r"We read the abstracts of the \d+ published papers", h))


if __name__ == "__main__":
    unittest.main()
