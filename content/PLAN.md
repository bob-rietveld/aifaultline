# Content — editorial layer for the field guide

> **Storage (2026-10-20):** every data path in this plan (`*.jsonl`, `*.csv`, `graph.json`, digests, reports) is now a store *name* in Convex, read and written through `scripts/store.py`; nothing is written to files in the repo. See `CLAUDE.md`, "Data stores".

## Purpose

The site is repositioned from a signature tracker into a neutral, curated
field guide for learning about AI's economic impact. The other subsystems
collect *evidence* (signatures, papers, news, the author network); this
subsystem holds the *editorial layer* that makes it legible: a glossary,
short explainers, per-persona learning paths, notes on the five debate
claims, and a curated resource list. Site pages (`/learn/`, `/start/`,
`/debate/`, `/resources/`) render these stores.

Personas served: **layperson, policymaker, academic, journalist, educator**.

All editorial content is AI-authored, evidence-cited, and labeled as such
(`"ai_generated": true` on every record; pages must surface the label).

## Workflow (pending → author → merge)

Same AI-in-the-loop pattern as the other pipelines: scripts never call LLM
APIs. `pending.py` only detects gaps; the scheduled Claude session authors
the records; `merge_content.py` only validates and appends.

```bash
python3 content/scripts/pending.py --type glossary [--limit N]   # gaps (JSON)
python3 content/scripts/pending.py --type explainer|path|claim_note|resource
# → author records as a JSON list, then:
python3 content/scripts/merge_content.py --type glossary terms.json
python3 content/scripts/merge_content.py --type explainer|path|claim_note|resource <file.json ...>
```

`pending.py` gap logic: glossary = term ids referenced in `related_terms`,
explainer bodies, or claim notes (via `learn/#<id>` links) but missing,
plus a frozen ~40-term backlog in the script; explainer = the frozen
8-slug backlog not yet present; path = the 5 personas + `list` without a
path; claim_note = claims whose latest note is missing or > 14 days old;
resource = nothing (curated ad hoc — emits an explanatory note only).

## Stores (append-only JSONL, `content/data/`)

Records are keyed, appended, never rewritten; the **latest record per key
wins** at read time (`merge_content.load_latest`, importable by other
scripts). Every record carries `added` (date of first merge, preserved
across revisions), `updated` (date of this merge), `ai_generated: true`.

### glossary.jsonl — key `id`

| field | rule |
|---|---|
| `id` | slug (`[a-z0-9-]`) |
| `term` | display name |
| `short_def` | plain text, ≤ 160 chars, layperson-readable |
| `long_def_md` | markdown, may go deeper |
| `level` | `intro` \| `intermediate` \| `advanced` |
| `related_terms` | list of glossary ids (may be empty; dangling ids become pending gaps) |
| `see` | list of source items (may be empty) |

### explainers.jsonl — key `id`

`id`, `slug` (slugs; kept identical), `title`, `level` (enum above),
`personas` (non-empty list from `layperson`/`policymaker`/`academic`/
`journalist`/`educator`/`all`), `summary` (≤ 300 chars), `body_md`
(250–450 words), `sources` (**non-empty** list of source items),
`reading_min` (int 1–30).

### paths.jsonl — key `id`

`id`, `persona` (one of the five personas, or `list` for reading lists),
`title`, `intro_md`, `steps` (non-empty list of
`{"kind", "ref", "why_md", "minutes"}` with `kind` ∈ `explainer` \|
`glossary` \| `claim` \| `paper` \| `profile` \| `page` \| `external`,
`minutes` a positive int), optional `check_questions` (list of
`{"q", "a"}`). Keep paths 4–7 steps with honest minutes.

### claim_notes.jsonl — key `claim`

`claim` must be one of the five claim ids frozen in
`network/scripts/build_network.py: CLAIMS` — `productivity`, `jobs`,
`inequality`, `regulation`, `pace`. Fields: `summary_md` (≤ 60 words),
`agree_md`, `disagree_md` (each 2–4 sentences on the *documented*
positions in `network/data/stances.jsonl`), `open_questions_md`,
`sources` (**non-empty**). Latest-wins per claim; refresh ≈ every 2 weeks.

### resources.jsonl — key `id`

`id`, `title`, `url` (http/s), `org`, `kind` (`course` \| `book` \|
`report` \| `podcast` \| `newsletter` \| `dataset` \| `organization`),
`personas` (non-empty), `level`, `note_md` (1–2 sentences on why it is
worth the reader's time), `last_checked` (YYYY-MM-DD).

### Source items (shared shape)

Each item in `see` / `sources` is one of:

- `{"paper_key": "..."}` — must exist as a `key` in
  `research/data/papers.jsonl` or `network/data/works.jsonl`
- `{"quote": "...", "url": "https://..."}`
- `{"url": "https://...", "title": "..."}`

### Markdown subset

Site pages render only: `#` headings, blockquotes, `-`/`*` lists, `---`,
**bold**, *italic*, `[text](url)` links. No tables, no code fences, no
images. Glossary cross-references in bodies use `[term](learn/#term-id)`
links — `pending.py` scans exactly that pattern for dangling terms.

## Validation (merge_content.py)

Strict, in the style of `merge_stances.py`: every record is checked
(frozen enums, required fields non-empty, markdown fields strings,
`reading_min`/`minutes` ints, char/word limits, date formats), every
`paper_key` cross-checked against the paper stores, path step refs
cross-checked (`explainer`/`glossary` → existing store ids, `claim` → the
five claim ids, `paper` → known paper key, `page` → non-empty
root-relative path like `network/`, `profile`/`external` → non-empty
string). **A file with any invalid record is rejected whole** with a
message listing every problem, and the script exits non-zero. Merge
glossary/explainers before paths that reference them.

## Session quotas

- **Daily:** at most 3 glossary terms *or* 1 explainer (quality over
  volume; work through the frozen backlogs).
- **~2-weekly:** refresh claim notes — `pending.py --type claim_note`
  lists stale ones; re-read the latest stances/evidence before revising.
- **Ad hoc:** resources — only durable, well-known sources; verify the
  URL and stamp `last_checked`.
- Paths change rarely; revise when the pages or stores they reference
  change.

## Editorial rules

1. **Neutral field-guide voice.** Plain language, no advocacy, no hype and
   no doom; describe disagreements symmetrically and attribute them.
2. **Evidence-cited.** Every explainer and claim note carries non-empty
   `sources`; prefer `paper_key` cites into the existing stores.
3. **Documented positions only.** Anything about a person states only what
   their cited papers/quotes support — never inferred sentiment, never
   characterization beyond the record (same rule as stances).
4. **AI-labeled.** All records carry `ai_generated: true`; rendered pages
   must say the content is AI-authored and link to sources.
5. Frozen enums and backlogs are extended deliberately in code review,
   never bypassed at merge time.
