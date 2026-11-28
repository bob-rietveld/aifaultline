"""X accounts as a source (Bob, 2026-11-28): links kept from FxTwitter posts."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "scripts"))
os.environ.setdefault("STORE_DIR", str(Path(tempfile.gettempdir()) / "guide-test-empty"))
import x_source


def facet(url):
    return {"type": "url", "original": "https://t.co/abc", "replacement": url}


def post(facets, quote=None, reposted=None):
    return {"id": "123", "url": "https://x.com/someone/status/123", "text": "New paper",
            "author": {"screen_name": "someone"}, "created_timestamp": 1795800000,
            "raw_text": {"facets": facets}, "quote": quote, "reposted_by": reposted}


class LinkTests(unittest.TestCase):
    def test_keeps_outside_links_and_expands_tco(self):
        s = post([facet("https://www.nber.org/papers/w1"), facet("https://x.com/a/status/1"),
                  {"type": "media", "replacement": "https://x.com/a/status/1/photo/1"},
                  facet("https://youtu.be/xyz"), facet("https://www.nber.org/papers/w1")])
        self.assertEqual([l["url"] for l in x_source.post_links(s)], ["https://www.nber.org/papers/w1"])

    def test_quoted_post_links(self):
        q = {"author": {"screen_name": "lab"}, "raw_text": {"facets": [facet("https://arxiv.org/abs/2611.1")]}}
        links = x_source.post_links(post([], quote=q))
        self.assertEqual(links, [{"url": "https://arxiv.org/abs/2611.1", "via": "quoted", "by": "lab"}])

    def test_row_only_with_links(self):
        self.assertIsNone(x_source.post_row("someone", post([]), "2026-11-28"))
        row = x_source.post_row("someone", post([facet("https://example.org/report")]), "2026-11-28")
        self.assertEqual((row["post_id"], row["kind"], row["account"]), ("123", "post", "someone"))
        self.assertTrue(row["posted"].startswith("2026-"))

    def test_handles_unique(self):
        self.assertEqual(len(x_source.X_ACCOUNTS), len({h.lower() for h in x_source.X_ACCOUNTS}))

    def test_list_is_screened(self):
        import fetch_references
        self.assertIn(x_source.LIST, fetch_references.SCREENED_LISTS)


if __name__ == "__main__":
    unittest.main()
