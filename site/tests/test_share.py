"""Share row on paper and question pages (copy link + email via Convex)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("STORE_DIR", str(Path(tempfile.gettempdir()) / "guide-test-empty"))
import build


class ShareTests(unittest.TestCase):
    def test_copy_only_without_backend(self):
        with patch.object(build, "BACKEND_URL", ""):
            h = build.share_html("paper", "paper")
        self.assertIn("Copy link", h)
        self.assertNotIn("/api/share", h)
        self.assertNotIn("<details", h)

    def test_email_form_with_backend(self):
        with patch.object(build, "BACKEND_URL", "https://api.example.org"):
            h = build.share_html("question", "question")
        self.assertIn('action="https://api.example.org/api/share"', h)
        self.assertIn('name="website"', h)  # honeypot
        self.assertIn("shared_link", h)
        self.assertIn('data-kind="question"', h)
        # the form never lets a visitor write the message or the link
        self.assertNotIn('name="message"', h)
        self.assertNotIn('name="path"', h)

    def test_paper_page_has_share_row(self):
        paper = {"key": "k1", "title": "A study of AI and jobs", "source": "arxiv",
                 "authors": [{"name": "A researcher"}], "date": "2026-10-01",
                 "url": "https://arxiv.org/abs/1"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build, "BACKEND_URL", "https://api.example.org"):
            build.build_paper_pages([paper], {"k1": "a-study"}, {}, {})
            page = (Path(tmp) / "research/p/a-study/index.html").read_text()
        self.assertIn("Share this paper", page)
        self.assertIn("/api/share", page)


if __name__ == "__main__":
    unittest.main()
