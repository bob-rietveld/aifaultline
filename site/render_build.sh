#!/usr/bin/env bash
# Build command for the Render static site (render.yaml). Same steps as
# .github/workflows/pages.yml: build _site/ with the stdlib-only generator,
# then render the living paper with Quarto. CONVEX_SITE_URL (set on Render)
# turns on search, the newsletter signup and the agent docs.
set -euo pipefail
cd "$(dirname "$0")/.."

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
