#!/usr/bin/env python3
"""Where a paper appeared, placed on public journal rankings (stdlib only).

Added 2026-11-03 at Bob's request: "rank the research papers by source, the
site needs to provide a guide to the top research". Every published paper gets
one *source standing* from the frozen TIERS below, taken from rankings that
economics departments use for hiring and tenure:

  * the "top five" economics journals (AER, Econometrica, JPE, QJE, REStud)
    plus the general-science journals Science and Nature;
  * the AA and A lists of the Tinbergen Institute (Erasmus Rotterdam, UvA, VU)
    as printed side by side in De Nederlandsche Bank's journal list
    (https://www.dnb.nl/media/zq2fn52k/final_list.pdf);
  * the RePEc/IDEAS aggregate rankings of economics journals and of
    working-paper series (https://ideas.repec.org/top/), refreshed into the
    `research/data/source_ranks.jsonl` store by `--refresh`;
  * the CORE A* computer-science venues where AI papers on the economy appear.

The standing describes the venue, never the paper or its authors, and it is
not a curation score: it is a public fact about where the paper appeared, so
the site shows it (the decision models stay private). It orders the research
library ("Top sources first", and within each curation tier of "Key papers
first") and gives the library a Source filter.

CLI:
    python3 research/scripts/source_rank.py --refresh      # RePEc rankings -> store
    python3 research/scripts/source_rank.py --ls           # published papers per standing
    python3 research/scripts/source_rank.py --why "<venue>" [--source openalex]
"""
import html
import re
import sys
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import store  # noqa: E402

RANKS_STORE = ROOT / "research" / "data" / "source_ranks.jsonl"
REPEC_PAGES = {
    "journal": "https://ideas.repec.org/top/top.journals.all.html",
    "series": "https://ideas.repec.org/top/top.wpseries.all.html",
}
# RePEc aggregate rank cut-offs (of ~3,550 journals and ~2,600 series).
LEADING_JOURNAL_RANK = 60
RANKED_JOURNAL_RANK = 300
LEADING_SERIES_RANK = 150

# Frozen, in display (and sort) order: (id, label, plain-language note).
TIERS = [
    ("top", "Top journal",
     "One of the journals economics departments rank highest: the “top five” "
     "economics journals, and the general-science journals Science and Nature."),
    ("leading", "Leading field journal",
     "A leading journal in economics or a neighbouring field (on the Tinbergen Institute’s "
     "A list or near the top of the RePEc ranking), or a top-rated computer-science venue."),
    ("series", "Leading working-paper series",
     "A working-paper series ranked near the top by RePEc, such as NBER, CEPR, IZA, the IMF, "
     "the OECD or a central bank. Not yet peer reviewed, but where most economics research "
     "first appears."),
    ("ranked", "Ranked journal",
     "A peer-reviewed journal in the RePEc ranking of economics journals, below the leading ones."),
    ("lab", "AI lab or institute",
     "Published by an AI lab or research institute on its own site. Not peer reviewed, and "
     "the publisher may have a stake in the findings."),
    ("report", "Book, report or commentary",
     "A book, a consultancy or government report, an essay or an interview. Edited, but not "
     "journal peer review."),
    ("preprint", "Preprint",
     "Posted on a preprint server or repository (arXiv, SSRN, Zenodo and others) before or "
     "without peer review. Anyone can post there."),
    ("unranked", "Unranked journal",
     "A journal that is not on the economics or computer-science rankings this guide uses. "
     "That says nothing about one paper, but no ranking vouches for the journal’s review."),
    ("unknown", "Venue not recorded",
     "Our data source does not say where this appeared. Check the paper’s own page."),
]
TIER_IDS = [t[0] for t in TIERS]
TIER_LABEL = {t[0]: t[1] for t in TIERS}
TIER_NOTE = {t[0]: t[2] for t in TIERS}
TIER_ORDER = {t: i for i, t in enumerate(TIER_IDS)}


def norm(name):
    """Casefolded venue name without 'The', punctuation or a trailing (note)."""
    s = re.sub(r"\s*\([^)]*\)\s*$", "", str(name or "")).casefold()
    s = s.replace("&", " and ")
    s = re.sub(r"[^\w]+", " ", s).strip()
    return re.sub(r"^the ", "", s)


# Top: the "top five" (DNB/Tinbergen AA, minus the finance journal) + general science.
TOP = {norm(n): "Top five economics journals" for n in (
    "American Economic Review", "Econometrica", "Journal of Political Economy",
    "Quarterly Journal of Economics", "Review of Economic Studies")}
TOP.update({norm(n): "General-science journal" for n in ("Science", "Nature")})

# Leading: the Tinbergen Institute A list (via DNB) + journals economists of AI
# and work publish in that rank there + CORE A* computer-science venues.
_TI_A = (
    "Journal of Finance", "Economic Journal", "European Economic Review", "Games and Economic Behavior",
    "International Economic Review", "Journal of Business and Economic Statistics", "Journal of Econometrics",
    "Journal of Economic Literature", "Journal of Economic Perspectives", "Journal of Economic Theory",
    "Journal of Financial Economics", "Journal of Financial Intermediation", "Journal of International Economics",
    "Journal of Labor Economics", "Journal of Monetary Economics", "Journal of Public Economics",
    "Journal of Risk and Uncertainty", "Journal of the European Economic Association", "RAND Journal of Economics",
    "Review of Economics and Statistics", "Review of Financial Studies", "World Bank Economic Review",
    "Journal of Development Economics",
)
_LEADING_OTHER = (
    "American Economic Journal: Applied Economics", "American Economic Journal: Macroeconomics",
    "American Economic Journal: Economic Policy", "American Economic Journal: Microeconomics",
    "American Economic Review: Insights", "Brookings Papers on Economic Activity",
    "Annual Review of Economics", "Journal of Economic Growth", "Economic Policy", "Journal of Human Resources",
    "ILR Review", "Management Science", "Research Policy", "Strategic Management Journal", "Organization Science",
    "MIS Quarterly", "Information Systems Research", "Proceedings of the National Academy of Sciences",
    "Proceedings of the National Academy of Sciences of the United States of America",
    "Industrial and Labor Relations Review", "Nature Human Behaviour", "Science Advances", "Nature Communications", "Journal of Artificial Intelligence Research",
)
LEADING = {norm(n): "Tinbergen Institute A list" for n in _TI_A}
LEADING.update({norm(n): "Leading field journal" for n in _LEADING_OTHER})
# OpenAlex source ids of the top and leading journals above (resolved by name
# through the OpenAlex sources API, 2026-11-03), watched by
# collect.py: collect_top_venues so the guide does not miss their AI papers
# (plus AEA Papers and Proceedings, watched but ranked by RePEc).
OPENALEX_VENUES = {
    "S23254222": "American Economic Review",
    "S95464858": "Econometrica",
    "S95323914": "Journal of Political Economy",
    "S203860005": "The Quarterly Journal of Economics",
    "S88935262": "The Review of Economic Studies",
    "S3880285": "Science",
    "S137773608": "Nature",
    "S5353659": "The Journal of Finance",
    "S45992627": "The Economic Journal",
    "S69338747": "European Economic Review",
    "S94044085": "Games and Economic Behavior",
    "S179979277": "International Economic Review",
    "S18095783": "Journal of Business and Economic Statistics",
    "S127742747": "Journal of Econometrics",
    "S127708089": "Journal of Economic Literature",
    "S72880728": "The Journal of Economic Perspectives",
    "S149131268": "Journal of Economic Theory",
    "S149240962": "Journal of Financial Economics",
    "S5984737": "Journal of Financial Intermediation",
    "S198098467": "Journal of International Economics",
    "S8557221": "Journal of Labor Economics",
    "S6711363": "Journal of Monetary Economics",
    "S199447588": "Journal of Public Economics",
    "S106686155": "Journal of Risk and Uncertainty",
    "S165087003": "Journal of the European Economic Association",
    "S34139249": "The RAND Journal of Economics",
    "S180061323": "The Review of Economics and Statistics",
    "S170137484": "Review of Financial Studies",
    "S2735890421": "The World Bank Economic Review",
    "S101209419": "Journal of Development Economics",
    "S42893225": "American Economic Journal Applied Economics",
    "S170166683": "American Economic Journal Macroeconomics",
    "S158011328": "American Economic Journal Economic Policy",
    "S96919139": "American Economic Journal Microeconomics",
    "S4210174288": "American Economic Review Insights",
    "S4210213798": "AEA Papers and Proceedings",
    "S4210173904": "Brookings Papers on Economic Activity",
    "S196715598": "Annual Review of Economics",
    "S181171746": "Journal of Economic Growth",
    "S99606308": "Economic Policy",
    "S62957338": "The Journal of Human Resources",
    "S33323087": "Management Science",
    "S9731383": "Research Policy",
    "S102949365": "Strategic Management Journal",
    "S206124708": "Organization Science",
    "S57293258": "MIS Quarterly",
    "S202812398": "Information Systems Research",
    "S125754415": "Proceedings of the National Academy of Sciences",
    "S2764866340": "Nature Human Behaviour",
    "S2737427234": "Science Advances",
    "S64187185": "Nature Communications",
    "S139930977": "Journal of Artificial Intelligence Research",
    "S192274990": "Industrial and Labor Relations Review",
}
# CORE A* conferences, matched as substrings (proceedings titles vary).
CS_VENUES = (
    "neural information processing systems", "international conference on machine learning",
    "international conference on learning representations", "association for computational linguistics",
    "empirical methods in natural language processing", "aaai conference on artificial intelligence",
    "international joint conference on artificial intelligence", "fairness accountability and transparency",
    "ai ethics and society", "human factors in computing systems", "knowledge discovery and data mining",
    "acm web conference", "economics and computation",
)

# Working-paper series and their publishers, matched on venue or lab names.
SERIES_PATTERNS = [
    (r"\bnber\b|national bureau of economic research", "NBER"),
    (r"\bcepr\b|centre for economic policy research", "CEPR"),
    (r"\biza\b", "IZA"), (r"\bcesifo\b", "CESifo"),
    (r"\bimf\b|international monetary fund|selected issues papers", "IMF"),
    (r"\boecd\b", "OECD"), (r"world bank|policy research working paper", "World Bank"),
    (r"bank for international settlements|\bbis\b", "BIS"),
    (r"european central bank|\becb\b(?!.*forum)", "European Central Bank"),
    (r"federal reserve|\bfed\b(?!.*liberty street)", "Federal Reserve"),
    (r"bank of england", "Bank of England"), (r"\bilo\b|international labour (office|organi[sz]ation)", "ILO"),
    (r"(harvard|\bmit\b|massachusetts institute of technology|stanford|princeton|university of chicago|"
     r"berkeley|yale|columbia|london school of economics|\blse\b|oxford|cambridge).*working paper|"
     r"working paper.*(harvard|\bmit\b|stanford|princeton|chicago|berkeley|yale|columbia|lse)",
     "Top university working paper"),
]
# Lab items that are central-bank or institution working papers, not posts.
LAB_SERIES = {"federal reserve board", "bank for international settlements", "european central bank"}
# Hand-added items (source "manual") from AI labs and research institutes.
MANUAL_LABS = re.compile(
    r"\b(deepmind|openai|anthropic|metr|epoch ai|stanford digital economy lab|wharton human-ai|"
    r"ai futures project|ai impacts|forecasting research institute|brookings|pew research)\b")
# RePEc titles that name no series on their own ("Working Papers, <dept>").
GENERIC_WORDS = {"working", "paper", "papers", "series", "discussion", "staff", "report", "reports",
                 "research", "economics", "economic", "department", "of", "and", "documents", "policy",
                 "wp", "studies", "notes", "occasional", "the", "in", "articles", "scholarly"}

PREPRINT_HINTS = re.compile(
    r"\b(arxiv|ssrn|zenodo|osf|open science framework|preprints?|\w*rxiv|research square|figshare|"
    r"mendeley data|hal|repository|apollo|knowledge commons|agecon search|repec|eprints|dspace|"
    r"digital commons)\b")
REPORT_HINTS = re.compile(
    r"\b(ebooks?|books?|reports?|essays?|interview|brief|insights|magazine|outlook|conference volume|"
    r"eurobarometer|budget model|budget office)\b")


def load_ranks(rows=None):
    """{"journal" | "series": {normalised name: (rank, full RePEc name)}} from the store."""
    rows = store.read_jsonl(RANKS_STORE) if rows is None else rows
    out = {"journal": {}, "series": {}}
    for r in rows:
        kind, name, rank = r.get("kind"), r.get("name") or "", r.get("rank")
        if kind not in out or not rank:
            continue
        # RePEc names end in ", <publisher>"; index the title with and without
        # trailing segments, the best (lowest) rank winning a collision.
        parts = name.split(", ")
        for k in range(len(parts), 0, -1):
            key = norm(", ".join(parts[:k]))
            if key and not set(key.split()) <= GENERIC_WORDS and (key not in out[kind] or out[kind][key][0] > rank):
                out[kind][key] = (rank, name)
    return out


def _series(text):
    for pattern, publisher in SERIES_PATTERNS:
        if re.search(pattern, text):
            return publisher
    return None


def standing(paper, ranks):
    """(tier id, basis) for one paper record. `basis` names the list or
    publisher that placed it ("Top five economics journals", "RePEc journal
    ranking", "NBER", ...)."""
    src = paper.get("source")
    venue = paper.get("venue") or ""
    v, raw = norm(venue), venue.casefold()
    if src == "arxiv":
        return "preprint", "arXiv"
    if src == "nber":
        return "series", "NBER"
    if src == "lab":
        name = norm(paper.get("lab") or venue)
        if name in LAB_SERIES:
            return "series", _series(name)
        return "lab", paper.get("lab") or venue
    if not v:
        return ("report", "") if src == "manual" else ("unknown", "")
    if src == "manual" and MANUAL_LABS.search(raw):
        return "lab", venue
    if v in TOP:
        return "top", TOP[v]
    if v in LEADING:
        return "leading", LEADING[v]
    if any(h in v for h in CS_VENUES):
        return "leading", "CORE A* computer-science venue"
    rank = ranks["journal"].get(v, (10 ** 6,))[0]
    if rank <= LEADING_JOURNAL_RANK:
        return "leading", "RePEc journal ranking"
    if rank <= RANKED_JOURNAL_RANK:
        return "ranked", "RePEc journal ranking"
    if PREPRINT_HINTS.search(v):
        return "preprint", venue
    if REPORT_HINTS.search(v):
        return "report", venue
    if ranks["series"].get(v, (10 ** 6,))[0] <= LEADING_SERIES_RANK:
        return "series", "RePEc working-paper ranking"
    publisher = _series(raw)
    if publisher:
        return "series", publisher
    if src == "manual":
        return "report", venue
    return "unranked", ""


def label(tier):
    return TIER_LABEL.get(tier, TIER_LABEL["unknown"])


def fetch_repec(kind, url):
    req = urllib.request.Request(url, headers={"User-Agent": "aifaultline-source-rank/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        page = r.read().decode("utf-8", "replace")
    rows = re.findall(r'<A NAME="(repec:[^"]+)"></A>(\d+)</TD><TD><A[^>]*>(.*?)</A></TD><TD>[\d.]+</TD>'
                      r'<TD>(\d+)</TD>', page, re.S)
    today = date.today().isoformat()
    return [{"kind": kind, "handle": h, "rank": int(rank), "name": html.unescape(re.sub(r"\s+", " ", n)).strip(),
             "items": int(items), "source": url, "fetched": today} for h, rank, n, items in rows]


def refresh():
    rows = []
    for kind, url in REPEC_PAGES.items():
        got = fetch_repec(kind, url)
        if len(got) < 500:  # the page changed shape; keep the old snapshot
            sys.exit(f"RePEc {kind} ranking: only {len(got)} rows parsed from {url}; store not changed")
        rows += got
        print(f"RePEc {kind} ranking: {len(got)} rows", file=sys.stderr)
    store.write_jsonl(RANKS_STORE, rows)
    print(f"wrote {len(rows)} rows to {store.name_of(RANKS_STORE)}", file=sys.stderr)


def main(argv):
    if "--refresh" in argv:
        refresh()
        return
    ranks = load_ranks()
    if "--why" in argv:
        venue = argv[argv.index("--why") + 1]
        src = argv[argv.index("--source") + 1] if "--source" in argv else "openalex"
        tier, basis = standing({"venue": venue, "source": src}, ranks)
        rank = ranks["journal"].get(norm(venue)) or ranks["series"].get(norm(venue))
        print(f"{label(tier)} ({tier}) · {basis or '-'}" + (f" · RePEc rank {rank[0]}: {rank[1]}" if rank else ""))
        return
    sys.path.insert(0, str(ROOT / "research" / "scripts"))
    import assess
    papers = store.read_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    pub = assess.published_keys(papers)
    counts, venues = Counter(), {}
    for p in papers:
        if p["key"] in pub:
            tier, _ = standing(p, ranks)
            counts[tier] += 1
            venues.setdefault(tier, Counter())[p.get("lab") or p.get("venue") or p.get("source")] += 1
    for t in TIER_IDS:
        if counts[t]:
            top = ", ".join(f"{n} ({c})" for n, c in venues[t].most_common(6))
            print(f"{counts[t]:4d}  {label(t)}: {top}")
    print(f"{sum(counts.values()):4d}  published papers")


if __name__ == "__main__":
    main(sys.argv[1:])
