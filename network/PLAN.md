# Plan: Author network — who works together, who agrees, who disagrees

> **Storage (2026-10-20):** every data path in this plan (`*.jsonl`, `*.csv`, `graph.json`, digests, reports) is now a store *name* in Convex, read and written through `scripts/store.py`; nothing is written to files in the repo. See `CLAUDE.md`, "Data stores".

> **Status (2026-07-17): implemented** — see "Implementation notes" at the
> bottom for the two places the build deviated from this plan and why.

Goal: an interactive map of the researchers behind wemustactnow.ai (and their
wider academic/industry network) that a **layperson** can read in under a
minute: *who has worked together*, and *where they agree or disagree* on the
big questions about AI's impact — e.g. Brynjolfsson and Acemoglu have
co-authored and both signed, yet publicly disagree on how much AI will lift
productivity.

Two kinds of relationships, deliberately kept separate in the data model:

1. **Collaboration** (objective, extractable): co-authorship of papers.
2. **Position** (interpretive, AI-assisted): each author's stance on a small
   fixed set of debate claims, with cited evidence. Agreement/disagreement is
   then *computed* between any two authors by comparing their stances — it is
   a property of positions on a claim, never a claim about personal conflict.

## What we already have

| Asset | Contents | Useful for |
|---|---|---|
| `data/signatures.jsonl` | 1,770 signatories with affiliation, sector, country | node metadata; who counts as a "signatory" |
| `research/seeds.json` | 179 featured academic authors, 55 institutions | the core node set |
| `research/data/papers.jsonl` | 360 papers with full authorship + institutions | co-authorship edges, stance evidence |

**Measured gap** (2026-07-17): the paper DB names 1,052 distinct authors but
only **10 papers involve a seed author**, because the collector only looks
back a few days. A co-authorship graph from current data alone would leave
the signatories almost entirely disconnected. → The back-catalog fetch below
is part of the foundation, not a nice-to-have.

## Phase 1 — Collaboration graph

### 1a. Back-catalog collection (OpenAlex)

For each of the 179 seed authors, fetch their works from OpenAlex
(`/works?filter=raw_author_name.search:...` or author-ID once the entity
endpoint recovers — see caveat in `research/PLAN.md`), limited to:

- last ~15 years, and
- topically relevant (same AI-term ∧ econ-term gate as `collect.py`), **plus**
  each author's ~10 most-cited works regardless of topic (so famous
  collaborations like Acemoglu–Robinson still appear).

Append into the existing `research/data/papers.jsonl` store (same record
shape, same DOI/title dedupe, `source: "openalex-backfill"`). One-off bulk
run, then the daily collector keeps it current. Expected volume: a few
thousand papers; OpenAlex needs no key and allows polite paging.

### 1b. Graph construction — `network/scripts/build_network.py`

Stdlib-only, like every script in this repo. Reads `papers.jsonl`,
`seeds.json`, `signatures.jsonl`; writes:

- **`network/data/authors.jsonl`** (append-only node store) — one line per
  author: `id` (normalized name; OpenAlex author ID when known), `name`,
  `institutions`, `sector` + `country` (joined from the signature store when
  the author is a signatory), `signatory` (bool), `n_papers`, `citations`.
- **`network/data/coauthorships.jsonl`** (edge store) — one line per pair:
  `a`, `b` (author ids), `n_joint_papers`, `paper_keys` (list, capped),
  `first_year`, `last_year`.

**Name matching** is the main correctness risk (J. Smith vs John Smith,
diacritics, Chinese-name collisions). Rules: normalize unicode + case;
require full given name match for seed authors (the same conservative
matching `collect.py` already uses); prefer OpenAlex author IDs whenever
present; log ambiguous matches to a review file rather than guessing.

**Node admission** — the full graph (≈ thousands of authors) is unreadable.
Keep: all seed/signatory authors, plus non-signatories with ≥ 2 joint papers
with the kept set (configurable). Everyone else is folded into a
`+n more co-authors` count on the node card.

## Phase 2 — Stances: agreement & disagreement

### The claims taxonomy (fixed, like the category taxonomy)

Agreement must be *about something specific*. Five claims, phrased so a
layperson understands them and "agree/disagree" is meaningful:

| id | Claim (plain language) |
|---|---|
| `productivity` | "AI will substantially boost productivity and economic growth" |
| `jobs` | "AI will displace more jobs than it creates" |
| `inequality` | "AI is likely to increase inequality unless policy intervenes" |
| `regulation` | "Governments need to act on AI regulation now" |
| `pace` | "Transformative economic effects of AI will arrive fast (within ~a decade)" |

Stance values per author per claim: `agree` | `lean_agree` | `mixed` |
`lean_disagree` | `disagree` | `unknown`, each with a `confidence`, a 1–2
sentence plain-language rationale, and **required evidence**: paper keys from
`papers.jsonl` and/or a quoted public statement with URL. No evidence ⇒
stance stays `unknown`. Since everyone in scope signed wemustactnow.ai,
`regulation` will skew heavily "agree" — that's fine and itself informative;
the interesting spread is on `productivity`, `jobs`, and `pace`.

### Classification pipeline (same pattern as signatures/summaries)

```bash
python3 network/scripts/build_network.py                  # rebuild nodes+edges
python3 network/scripts/build_network.py --pending-stances  # authors needing stances (JSON, with their abstracts as evidence)
# → AI agent (scheduled Claude session) writes [{author_id, claim, stance, confidence, rationale, evidence}, ...]
python3 network/scripts/merge_stances.py <stances.json>   # validate enum + evidence, merge
python3 network/scripts/export_graph.py                   # → network/graph.json for the site
```

- `stances.jsonl` is append-only per (author, claim); re-classification adds
  a new dated record, latest wins — so stances can be revised as authors
  publish, with history kept.
- Start with the ~50 highest-degree authors (where disagreement is
  best-documented), expand outward. Most of the long tail will honestly be
  `unknown`, and the visualization must show that rather than paper over it.

### Edge polarity (computed, never stored as opinion)

For a selected claim, a co-authorship edge between two authors whose stances
are both known is rendered as:

- **agree** — same side (agree/lean_agree vs disagree/lean_disagree);
- **disagree** — opposite sides;
- **unclear** — either is `mixed`/`unknown`.

Also computed: notable **disagree-without-collaboration** pairs (both
high-profile, opposite stances, no joint papers) shown as dashed "debate"
links in a dedicated toggle — this is where much of the real public
disagreement lives (op-eds, not co-authored papers).

## Phase 3 — Visualization (`/network/` on the site)

Self-contained HTML like `report/index.html`: no CDN dependencies; a small
hand-rolled canvas force layout (or vendored ~5 kB force implementation)
with `network/graph.json` inlined at build time by `site/build.py`.

Layman-first design decisions:

- **Opens with a question, not a hairball.** A claim selector reading
  *"What do these researchers think about: [AI boosting productivity ▾]"*.
  Node color = that claim's stance (diverging: green agree ↔ red disagree,
  grey unknown, amber mixed); edge color = computed polarity (green/red/grey,
  thickness = # joint papers). One-line legend in words, not jargon:
  *"A line means they've written papers together. Green: they agree on this
  question. Red: they disagree."*
- **Guided tour**: 4–6 curated story cards ("Collaborators who disagree",
  "The optimist cluster", …) that pan/zoom to the pair and explain it in two
  sentences. This is the fastest route to the "aha" for a non-expert.
- **Node card on click**: who they are (name, affiliation, sector, signatory
  badge), their stance per claim in plain words, the evidence quotes with
  links, and their top co-authors.
- **Search + filters**: by name, institution, sector, country,
  "signatories only".
- **Honest about unknowns**: a visible "stances known for X of Y authors"
  counter; unknown-stance nodes stay grey, never guessed.
- **Scale/perf**: target ≤ ~400 visible nodes (admission rule above), canvas
  not SVG, mobile-usable, plus a sortable table fallback (like the
  signature browser) for accessibility.
- Follow the site's existing visual system (`--accent`/`--over`/`--under`
  palette, dark-mode variables) and the dataviz skill when building.

## Architecture

```
network/
├── PLAN.md                    ← this document
├── data/
│   ├── authors.jsonl          ← node store (append-only)
│   ├── coauthorships.jsonl    ← edge store
│   └── stances.jsonl          ← (author, claim) stances w/ evidence, dated
├── scripts/
│   ├── build_network.py       ← papers+seeds+signatures → nodes+edges; --pending-stances
│   ├── merge_stances.py       ← validated merge of agent output
│   └── export_graph.py        ← → graph.json (trimmed for the page)
└── graph.json                 ← generated; consumed by site/build.py → /network/
```

Refresh: extend the daily research Routine with a weekly network rebuild +
stance pass for new authors; add `graph.json` age to
`site/check_freshness.py` once live.

## Delivery order

1. **1a+1b** — backfill + graph build; ship `/network/` with co-authorship
   only (grey edges). Already useful: "who works with whom".
2. **Stance pipeline** for top ~50 authors; ship the claim selector +
   polarity coloring.
3. **Guided tour + debate links**; widen stance coverage.
4. **Routine integration** + freshness check.

## Review checklist

1. **Connectivity** — after backfill, are ≥ 60% of seed authors in the giant
   component? If not, loosen the topical filter on back-catalog fetch.
2. **Identity precision** — sample 20 nodes: do all listed papers really
   belong to that person? Any merge of two people is worse than a split.
3. **Stance fidelity** — sample 10 non-`unknown` stances: does the cited
   evidence actually support the label? Spot-check the famous ones
   (Acemoglu skeptical on `productivity` magnitude, Brynjolfsson optimistic).
4. **Layman test** — can someone unfamiliar with the field answer "who
   disagrees about productivity?" within 60 seconds of opening the page?
5. **Honesty** — does the page make clear what's inferred vs measured, and
   how much is unknown?

## Risks & mitigations

- **Defamation-adjacent risk**: "X disagrees with Y" must always resolve to
  *documented positions on a stated claim* with visible evidence — never
  sentiment about persons. The UI wording keeps it about the question.
- **Name collisions** → conservative matching, OpenAlex IDs, review log.
- **Stale stances** → dated records, latest-wins, revisable by the Routine.
- **OpenAlex author endpoint migration** (see research/PLAN.md) → match by
  `raw_author_name.search` until entity records are reliable again.

## Implementation notes (2026-07-17)

Two deliberate deviations from the plan above:

1. **Backfill goes to `network/data/works.jsonl`, not `papers.jsonl`.**
   Appending thousands of historical works (including deliberately off-topic
   top-cited papers) to the research store would flood the daily research
   browser with entries that aren't "new AI-economy research", balloon the
   site pages that inline the whole paper DB, and muddy the freshness
   check's `collected`-date semantics. `build_network.py` reads both stores.
2. **`authors.jsonl` / `coauthorships.jsonl` are derived, not append-only.**
   They are deterministic projections of the works stores (like `report/`),
   regenerated on each build. Append-only applies to the underlying works
   and to `stances.jsonl` (dated records, latest wins, history kept).

Hard-won correctness fixes baked into `backfill_openalex.py`:

- **Homonym defense**: seed "Niall Ferguson" (the historian) name-matches
  Niall D. Ferguson, a heavily cited ICU physician — his medical papers
  produced an intensive-care cluster in the first build. Off-topic top-cited
  keeps now require the work's OpenAlex `primary_topic` domain to be Social
  or Physical Sciences (econ/CS), never Health/Life Sciences.
- **Gate tightening**: the shared AI×econ keyword gate passes generic ML
  papers via single hits like "task"; the backfill additionally requires
  ≥ 2 economics-term hits for a work to count as on-topic.
- OpenAlex rate-limits aggressive paging (429s): 1.2 s between requests.

Weekly refresh commands (for the scheduled Routine):

```bash
python3 network/scripts/backfill_openalex.py   # incremental; dedupes, ~15 min
python3 network/scripts/build_network.py
python3 network/scripts/build_network.py --pending-stances   # → classify → merge
python3 network/scripts/merge_stances.py <stances.json>
python3 network/scripts/export_graph.py
```

## Profiles (people.jsonl)

The `/people/` pages render short author profiles joined against
`network/graph.json` (stances, co-authorships) and the paper stores. The
profile store is `network/data/people.jsonl` — append-only, dated, latest
record per `author_id` wins at read (like `stances.jsonl`).

### Schema (one JSON object per line)

```
{
  "author_id":   node id in network/graph.json (required),
  "name":        display name,
  "role_line":   factual one-liner, <= 80 chars (e.g. "Economist, MIT"),
  "bio_md":      <= 120 words of documented facts only,
  "links":       [{"kind": "homepage"|"scholar"|"orcid"|"wikipedia"|"other",
                   "url": "https://..."}],
  "notable_works": [{"paper_key": <key in works.jsonl or papers.jsonl>}
                    | {"title": "...", "url": "https://..."}],
  "sources":     NON-EMPTY list; every biographical claim must be traceable:
                 {"paper_key": ...} | {"quote": "...", "url": "https://..."}
                 | {"url": "https://...", "title": "..."},
  "added":       date first profiled (preserved on re-merge),
  "updated":     date of this record,
  "ai_generated": true
}
```

### Documented-facts-only rule (defamation rule — binding)

Everything in a profile must be a documented fact with a cited source:
institution and field via the person's papers (`paper_key` sources),
signatory status via a quote+URL to wemustactnow.ai, honors only with a
URL source. Never characterization, sentiment, or inferred opinion —
`merge_bios.py` rejects records containing characterization language
(a deny-list backstop: "controversial", "brilliant", "notorious", …) on
top of the structural checks (enums, caps, non-empty sources, author_id
must exist in the graph, paper_keys must exist in the stores).

### Workflow (AI-in-the-loop, ~5-8 bios per weekly run)

```bash
python3 network/scripts/pending_bios.py --limit 8   # who needs a bio (JSON)
# → the Claude session writes bios.json (schema above, facts + sources only)
python3 network/scripts/merge_bios.py bios.json     # validate + append
```

`pending_bios.py` ranks graph nodes by (has stances desc, signatory desc,
n_works desc) and skips authors already profiled — the people most visible
on the map get profiles first. The weekly quota (~5-8) keeps each batch
reviewable; re-merging an `author_id` appends a revision and preserves the
original `added` date.

## Network statistics (added 2026-10-18)

`network/scripts/graph_stats.py` (stdlib) runs inside `export_graph.py` and
stores per-node `degree`, `pagerank`/`pr_rank` (weighted, d = 0.85),
`betweenness`/`bt_rank` (Brandes, unweighted hops), `steps` (hops to the
PageRank #1, the map's "Erdős number") and `cluster` (Leiden on modularity,
resolution 1.0, best of 10 fixed seeds; clusters of 3 or fewer people get none
since 2026-10-21, and each shown cluster carries an AI-written topic label from
`network/data/cluster_labels.jsonl`, see CLAUDE.md),
plus a graph-level `netstats` block. `site/build.py` computes them itself if
an older graph.json lacks them. The site renders them on `/authors/network/`
(tiles, color-by-cluster, degrees-of-separation path finder, top-10 lists,
cluster table) and as an "In the network" line on profiles, always with the
caveat that they describe this signatory-seeded map, not the field.
