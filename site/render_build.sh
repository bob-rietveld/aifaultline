#!/usr/bin/env bash
# Build command for the Render static site (render.yaml): build _site/
# with the stdlib-only generator. CONVEX_SITE_URL (set on Render) turns on
# search and the newsletter signup. The living paper is no longer rendered
# (2026-10-24): its manuscript stays in research/paper/ and /paper/ redirects.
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
  else
    echo "render_build: SYNC_SECRET or CONVEX_SITE_URL unset; skipping the content sync" >&2
  fi
else
  echo "render_build: PR preview; skipping the Convex deploy and sync" >&2
fi

python3 site/build.py
