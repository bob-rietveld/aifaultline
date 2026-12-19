#!/usr/bin/env python3
"""Merge AI-authored editorial content into the content/data/*.jsonl stores.

Input files contain JSON: a list of records of one content type
(glossary term, explainer, learning path, claim note, or resource — see
content/PLAN.md for the exact schemas). The scheduled Claude session
authors these records; this script only validates and appends.

Validation is strict by design (fixed taxonomy — see content/PLAN.md):
unknown levels, personas, step kinds, resource kinds, or claim ids are
rejected, every cited paper_key must exist in research/data/papers.jsonl
or network/data/works.jsonl, and path steps must point at records that
already exist in the glossary/explainer stores. A file with ANY invalid
record is rejected whole (nothing is appended) so a batch is either all
in or all out.

The stores are append-only and dated; re-merging a key appends a new
record and the latest one wins at read time (`load_latest`), so content
can be revised with history kept. The original "added" date is preserved
across revisions; "updated" is stamped with today's date and every record
is labeled "ai_generated": true.

Usage:
  python3 content/scripts/merge_content.py --type glossary terms.json [...]
  python3 content/scripts/merge_content.py --type explainer|path|claim_note|resource <file.json ...>
  python3 content/scripts/merge_content.py --type essentials <file.json ...>   (see essentials.py)
  python3 content/scripts/merge_content.py --type crux_note <file.json ...>    (see cruxes.py)
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "content" / "data"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)

sys.path.insert(0, str(ROOT / "network" / "scripts"))
from build_network import CLAIMS  # noqa: E402

LEVELS = ["intro", "intermediate", "advanced"]
PERSONAS = ["layperson", "policymaker", "academic", "journalist", "educator"]
AUDIENCES = PERSONAS + ["all"]          # explainer/resource `personas` items
PATH_PERSONAS = PERSONAS + ["list"]     # path `persona` field
RESOURCE_KINDS = ["course", "book", "report", "podcast", "newsletter",
                  "dataset", "organization"]
STEP_KINDS = ["explainer", "glossary", "claim", "paper", "profile", "page",
              "external"]

# type -> (store filename, key field)
STORES = {
    "glossary": ("glossary.jsonl", "id"),
    "explainer": ("explainers.jsonl", "id"),
    "path": ("paths.jsonl", "id"),
    "claim_note": ("claim_notes.jsonl", "claim"),
    "resource": ("resources.jsonl", "id"),
    "essentials": ("essentials.jsonl", "id"),
    "crux_note": ("crux_notes.jsonl", "claim"),
}

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_latest(path, key=None):
    """Read an append-only JSONL store into {key: latest record}.

    Later lines win, which is the store contract: revisions are appended,
    never rewritten. `key` defaults to "id" (or "claim" for claim notes).
    Importable by other scripts (pending.py, site builders).
    """
    latest = {}
    for rec in datastore.read_jsonl(path):
        k = rec.get(key) if key else rec.get("id", rec.get("claim"))
        if k:
            latest[k] = rec
    return latest


def known_paper_keys():
    keys = set()
    for path in [ROOT / "research" / "data" / "papers.jsonl",
                 ROOT / "network" / "data" / "works.jsonl"]:
        keys.update(r["key"] for r in datastore.read_jsonl(path))
    return keys


def is_str(x):
    return isinstance(x, str) and x.strip() != ""


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def check_slug(rec, field, where, errors):
    v = rec.get(field)
    if not (is_str(v) and SLUG_RE.match(v)):
        errors.append(f"{where}: {field} must be a lowercase slug, got {v!r}")
        return False
    return True


def check_str(rec, field, where, errors, max_chars=None):
    v = rec.get(field)
    if not is_str(v):
        errors.append(f"{where}: {field} must be a non-empty string")
        return False
    if max_chars and len(v.strip()) > max_chars:
        errors.append(f"{where}: {field} exceeds {max_chars} chars "
                      f"({len(v.strip())})")
        return False
    return True


def check_enum(rec, field, allowed, where, errors):
    if rec.get(field) not in allowed:
        errors.append(f"{where}: invalid {field} {rec.get(field)!r} "
                      f"(allowed: {', '.join(allowed)})")
        return False
    return True


def check_personas(rec, where, errors):
    personas = rec.get("personas")
    if not (isinstance(personas, list) and personas):
        errors.append(f"{where}: personas must be a non-empty list")
        return False
    ok = True
    for p in personas:
        if p not in AUDIENCES:
            errors.append(f"{where}: invalid persona {p!r} "
                          f"(allowed: {', '.join(AUDIENCES)})")
            ok = False
    return ok


def check_sources(rec, field, paper_keys, where, errors, required=True):
    """A source item is {"paper_key"} or {"quote","url"} or {"url","title"}."""
    items = rec.get(field)
    if items is None and not required:
        return True
    if not isinstance(items, list) or (required and not items):
        errors.append(f"{where}: {field} must be a non-empty list")
        return False
    ok = True
    for i, item in enumerate(items):
        at = f"{where}: {field}[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{at}: must be an object")
            ok = False
        elif "paper_key" in item:
            if item["paper_key"] not in paper_keys:
                errors.append(f"{at}: unknown paper_key {item['paper_key']!r}")
                ok = False
        elif "quote" in item:
            if not (is_str(item.get("quote"))
                    and str(item.get("url", "")).startswith("http")):
                errors.append(f"{at}: quote evidence needs quote + http url")
                ok = False
        elif "url" in item:
            if not (str(item["url"]).startswith("http")
                    and is_str(item.get("title"))):
                errors.append(f"{at}: url source needs http url + title")
                ok = False
        else:
            errors.append(f"{at}: needs paper_key, quote+url, or url+title")
            ok = False
    return ok


def validate_glossary(rec, ctx, where, errors):
    ok = check_slug(rec, "id", where, errors)
    ok &= check_str(rec, "term", where, errors)
    ok &= check_str(rec, "short_def", where, errors, max_chars=160)
    ok &= check_str(rec, "long_def_md", where, errors)
    ok &= check_enum(rec, "level", LEVELS, where, errors)
    related = rec.get("related_terms")
    if not isinstance(related, list):
        errors.append(f"{where}: related_terms must be a list (may be empty)")
        ok = False
    else:
        for t in related:
            if not (is_str(t) and SLUG_RE.match(t)):
                errors.append(f"{where}: related_terms entry {t!r} is not a slug")
                ok = False
    if not isinstance(rec.get("see"), list):
        errors.append(f"{where}: see must be a list (may be empty)")
        ok = False
    else:
        ok &= check_sources(rec, "see", ctx["paper_keys"], where, errors,
                            required=False)
    return ok


def validate_explainer(rec, ctx, where, errors):
    ok = check_slug(rec, "id", where, errors)
    ok &= check_slug(rec, "slug", where, errors)
    ok &= check_str(rec, "title", where, errors)
    ok &= check_enum(rec, "level", LEVELS, where, errors)
    ok &= check_personas(rec, where, errors)
    ok &= check_str(rec, "summary", where, errors, max_chars=300)
    ok &= check_str(rec, "body_md", where, errors)
    ok &= check_sources(rec, "sources", ctx["paper_keys"], where, errors)
    if not (is_int(rec.get("reading_min")) and 1 <= rec["reading_min"] <= 30):
        errors.append(f"{where}: reading_min must be an int in 1..30, "
                      f"got {rec.get('reading_min')!r}")
        ok = False
    return ok


def validate_step(step, i, ctx, where, errors):
    at = f"{where}: steps[{i}]"
    if not isinstance(step, dict):
        errors.append(f"{at}: must be an object")
        return False
    ok = True
    kind, ref = step.get("kind"), step.get("ref")
    if kind not in STEP_KINDS:
        errors.append(f"{at}: invalid kind {kind!r} "
                      f"(allowed: {', '.join(STEP_KINDS)})")
        ok = False
    if not is_str(ref):
        errors.append(f"{at}: ref must be a non-empty string")
        ok = False
    elif kind == "explainer" and ref not in ctx["explainers"]:
        errors.append(f"{at}: explainer ref {ref!r} not in explainers store")
        ok = False
    elif kind == "glossary" and ref not in ctx["glossary"]:
        errors.append(f"{at}: glossary ref {ref!r} not in glossary store")
        ok = False
    elif kind == "claim" and ref not in CLAIMS:
        errors.append(f"{at}: claim ref {ref!r} not a known claim id "
                      f"({', '.join(CLAIMS)})")
        ok = False
    elif kind == "paper" and ref not in ctx["paper_keys"]:
        errors.append(f"{at}: paper ref {ref!r} not in papers/works stores")
        ok = False
    if not is_str(step.get("why_md")):
        errors.append(f"{at}: why_md must be a non-empty string")
        ok = False
    if not (is_int(step.get("minutes")) and step["minutes"] >= 1):
        errors.append(f"{at}: minutes must be a positive int, "
                      f"got {step.get('minutes')!r}")
        ok = False
    return ok


def validate_path(rec, ctx, where, errors):
    ok = check_slug(rec, "id", where, errors)
    ok &= check_enum(rec, "persona", PATH_PERSONAS, where, errors)
    ok &= check_str(rec, "title", where, errors)
    ok &= check_str(rec, "intro_md", where, errors)
    steps = rec.get("steps")
    if not (isinstance(steps, list) and steps):
        errors.append(f"{where}: steps must be a non-empty list")
        ok = False
    else:
        for i, step in enumerate(steps):
            ok &= validate_step(step, i, ctx, where, errors)
    questions = rec.get("check_questions")
    if questions is not None:
        if not isinstance(questions, list):
            errors.append(f"{where}: check_questions must be a list")
            ok = False
        else:
            for i, qa in enumerate(questions):
                if not (isinstance(qa, dict) and is_str(qa.get("q"))
                        and is_str(qa.get("a"))):
                    errors.append(f"{where}: check_questions[{i}] needs "
                                  f"non-empty q and a")
                    ok = False
    return ok


def validate_claim_note(rec, ctx, where, errors):
    ok = check_enum(rec, "claim", list(CLAIMS), where, errors)
    ok &= check_str(rec, "summary_md", where, errors)
    if is_str(rec.get("summary_md")) and len(rec["summary_md"].split()) > 60:
        errors.append(f"{where}: summary_md exceeds 60 words "
                      f"({len(rec['summary_md'].split())})")
        ok = False
    ok &= check_str(rec, "agree_md", where, errors)
    ok &= check_str(rec, "disagree_md", where, errors)
    ok &= check_str(rec, "open_questions_md", where, errors)
    ok &= check_sources(rec, "sources", ctx["paper_keys"], where, errors)
    return ok


def validate_resource(rec, ctx, where, errors):
    ok = check_slug(rec, "id", where, errors)
    ok &= check_str(rec, "title", where, errors)
    if not (is_str(rec.get("url")) and rec["url"].startswith("http")):
        errors.append(f"{where}: url must be an http(s) URL")
        ok = False
    ok &= check_str(rec, "org", where, errors)
    ok &= check_enum(rec, "kind", RESOURCE_KINDS, where, errors)
    ok &= check_personas(rec, where, errors)
    ok &= check_enum(rec, "level", LEVELS, where, errors)
    ok &= check_str(rec, "note_md", where, errors)
    if not (is_str(rec.get("last_checked"))
            and DATE_RE.match(rec["last_checked"])):
        errors.append(f"{where}: last_checked must be YYYY-MM-DD, "
                      f"got {rec.get('last_checked')!r}")
        ok = False
    return ok


def validate_essentials(rec, ctx, where, errors):
    import essentials  # content/scripts/essentials.py: the selector and its rules
    if "essentials" not in ctx:
        ctx["essentials"] = essentials.Data()
    return essentials.validate(rec, ctx["essentials"], where, errors)


def validate_crux_note(rec, ctx, where, errors):
    import cruxes  # content/scripts/cruxes.py: why experts disagree
    if "cruxes" not in ctx:
        ctx["cruxes"] = cruxes.Data()
    return cruxes.validate(rec, ctx["cruxes"], where, errors)


VALIDATORS = {
    "glossary": validate_glossary,
    "explainer": validate_explainer,
    "path": validate_path,
    "claim_note": validate_claim_note,
    "resource": validate_resource,
    "essentials": validate_essentials,
    "crux_note": validate_crux_note,
}


def main():
    ap = argparse.ArgumentParser(
        description="Validate and append editorial content records.")
    ap.add_argument("--type", required=True, choices=sorted(STORES),
                    help="content type of the input records")
    ap.add_argument("files", nargs="+", help="JSON files, each a list of records")
    args = ap.parse_args()

    filename, key_field = STORES[args.type]
    store_path = DATA / filename
    ctx = {
        "paper_keys": known_paper_keys(),
        "glossary": load_latest(DATA / "glossary.jsonl", key="id"),
        "explainers": load_latest(DATA / "explainers.jsonl", key="id"),
    }
    validate = VALIDATORS[args.type]

    incoming, errors = [], []
    for arg in args.files:
        try:
            records = json.loads(Path(arg).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            sys.exit(f"cannot read {arg}: {e}")
        if not isinstance(records, list):
            sys.exit(f"{arg}: expected a JSON list of records")
        for rec in records:
            if not isinstance(rec, dict):
                errors.append(f"{Path(arg).name}: record is not an object")
                continue
            where = f"{Path(arg).name}: {args.type}/{rec.get(key_field, '?')}"
            if validate(rec, ctx, where, errors):
                incoming.append(rec)

    if errors:
        print(f"Rejected — {len(errors)} problems, nothing appended:",
              file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    existing = load_latest(store_path, key=key_field)
    today = date.today().isoformat()
    rows = []
    for rec in incoming:
        prior = existing.get(rec[key_field])
        rec["added"] = prior["added"] if prior else today
        rec["updated"] = today
        rec["ai_generated"] = True
        rows.append(rec)
    datastore.append_jsonl(store_path, rows)
    revised = sum(1 for r in incoming if r["added"] != today)
    print(f"Appended {len(incoming)} {args.type} records "
          f"({revised} revisions of existing keys) → {store_path.name}")


if __name__ == "__main__":
    main()
