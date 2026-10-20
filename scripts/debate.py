"""The five debate questions that define the guide's scope (Bob, 2026-10-20).

A paper or news item is in scope only if it relates to at least one of the
questions on /debate/; otherwise it is out. The Claude screen
(research/scripts/merge_screens.py) and Jev (convex/jev.ts) both judge every
record against these questions, and the publish gates read their latest
debate-scoped verdict per key: an older, pre-debate screen never decides.
Keys match the stance claims (network/scripts/build_network.py: CLAIMS).
"""

QUESTIONS = {
    "productivity": "Will AI actually boost productivity and growth?",
    "jobs": "Will AI destroy more jobs than it creates?",
    "inequality": "Will AI widen inequality?",
    "regulation": "Should governments act on AI now?",
    "pace": "How fast will the impact arrive?",
}
SCOPE = "debate"


def latest_scoped(records):
    """Latest debate-scoped record per key (append order; latest wins)."""
    out = {}
    for r in records:
        if r.get("scope") == SCOPE and r.get("key"):
            out[r["key"]] = r
    return out
