#!/usr/bin/env bash
# Build command for the Render static site (render.yaml): build _site/
# with the stdlib-only generator, then wrap the Quarto living paper in
# the shared site interface. CONVEX_SITE_URL (set on Render)
# turns on search, the newsletter signup and the agent docs.
set -euo pipefail
cd "$(dirname "$0")/.."

# Every data store lives in Convex (scripts/store.py), so the build reads them
# with CONVEX_DEPLOY_KEY, the prod deploy key, set on Render only
# (render.yaml: sync: false). PR previews read the same stores but never
# deploy or sync. On main: deploy the Convex backend (functions + schema), then
# mirror the published content into its public tables. A failed deploy fails
# the build, so the site never goes live against a backend it doesn't match;
# a failed sync only warns (the next deploy re-syncs, every record is an upsert).
export CONVEX_DEPLOY_KEY="${CONVEX_DEPLOY_KEY:-${CONVEX_PROD_DEPLOYMENT:-}}"
if [ -z "${CONVEX_DEPLOY_KEY:-}" ]; then
  echo "render_build: CONVEX_PROD_DEPLOYMENT is not set; the site's data lives in Convex" >&2
  exit 1
fi
if [ -n "${CONVEX_DEPLOY_KEY:-}" ] && [ "${IS_PULL_REQUEST:-false}" != "true" ]; then
  npm ci --no-audit --no-fund
  npx convex deploy
  # the sync secret lives on the Convex deployment; read it with the deploy key
  if [ -z "${SYNC_SECRET:-}" ]; then
    SYNC_SECRET="$(npx convex env get SYNC_SECRET 2>/dev/null || true)"
    export SYNC_SECRET
  fi
  if [ -n "${SYNC_SECRET:-}" ] && [ -n "${CONVEX_SITE_URL:-}" ]; then
    python3 scripts/convex_sync.py \
      || echo "render_build: Convex content sync failed; the site still deploys" >&2
    # store today's daily edition (/today/) once the day's evaluation has run;
    # a no-op on any other deploy that day (content/scripts/today.py)
    python3 content/scripts/today.py --write \
      || echo "render_build: daily edition failed; the site still deploys" >&2
    # draft today's posts for X from the edition and mail them to the owner
    # once a day (never posts: the owner presses Post on X himself)
    python3 scripts/x_posts.py \
      || echo "render_build: X drafts failed; the site still deploys" >&2
    # refresh this week's newsletter draft (never sends: the owner approves each issue)
    python3 scripts/newsletter_issue.py \
      || echo "render_build: newsletter draft failed; the site still deploys" >&2
  else
    echo "render_build: SYNC_SECRET or CONVEX_SITE_URL unset; skipping the content sync" >&2
  fi
else
  echo "render_build: PR preview; skipping the Convex deploy and sync" >&2
fi

python3 site/build.py


QUARTO_VERSION="${QUARTO_VERSION:-1.6.42}"
QDIR="${XDG_CACHE_HOME:-$HOME/.cache}/quarto-$QUARTO_VERSION"
if [ ! -x "$QDIR/bin/quarto" ]; then
  mkdir -p "$QDIR"
  curl -fsSL "https://github.com/quarto-dev/quarto-cli/releases/download/v$QUARTO_VERSION/quarto-$QUARTO_VERSION-linux-amd64.tar.gz" \
    | tar -xz -C "$QDIR" --strip-components=1
fi
# a failed render keeps build.py's placeholder page at /paper/ rather than failing the deploy
if "$QDIR/bin/quarto" render research/paper/paper.qmd --to html; then
  mkdir -p _site/paper
  python3 site/wrap_paper.py
  python3 site/agent_md.py _site paper   # its index.md, from the rendered paper
else
  echo "render_build: Quarto render failed; /paper/ keeps its placeholder" >&2
fi

# the text of every page, for Ask the guide and the MCP server (convex/schema.ts:
# pageDocs); last, because the markdown copies (the living paper's too) only exist now
if [ -n "${SYNC_SECRET:-}" ] && [ -n "${CONVEX_SITE_URL:-}" ] && [ "${IS_PULL_REQUEST:-false}" != "true" ]; then
  python3 scripts/convex_sync.py --pages _site \
    || echo "render_build: page index sync failed; the site still deploys" >&2
fi
