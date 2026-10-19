#!/usr/bin/env bash
# Build command for the Render static site (render.yaml). Same steps as
# .github/workflows/pages.yml: build _site/ with the stdlib-only generator,
# then render the living paper with Quarto. CONVEX_SITE_URL (set on Render)
# turns on search, the newsletter signup and the agent docs.
set -euo pipefail
cd "$(dirname "$0")/.."

# Deploy the Convex backend (functions + schema) to prod on every Render
# deploy, then mirror the published content into it. CONVEX_DEPLOY_KEY is the
# prod deploy key, set on Render only (render.yaml: sync: false). Pull-request
# previews never touch prod. A failed deploy fails the build, so the site never
# goes live against a backend it doesn't match; a failed sync only warns (the
# next deploy re-syncs, every record is an upsert).
export CONVEX_DEPLOY_KEY="${CONVEX_DEPLOY_KEY:-${CONVEX_PROD_DEPLOYMENT:-}}"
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
  else
    echo "render_build: SYNC_SECRET or CONVEX_SITE_URL unset; skipping the content sync" >&2
  fi
else
  echo "render_build: no CONVEX_DEPLOY_KEY (or a PR preview); skipping the Convex deploy" >&2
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
  mv research/paper/paper.html _site/paper/index.html
else
  echo "render_build: Quarto render failed; /paper/ keeps its placeholder" >&2
fi
