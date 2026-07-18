#!/bin/bash
set -euo pipefail

# Only needed on Claude Code on the web (ephemeral containers).
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

# Install the hallmark design skill if the vendored copy is missing.
# The skill lives in .agents/skills/hallmark (symlinked from
# .claude/skills/hallmark), so this is a no-op on a normal checkout.
if [ ! -e "$CLAUDE_PROJECT_DIR/.claude/skills/hallmark" ]; then
  cd "$CLAUDE_PROJECT_DIR"
  npx -y skills add nutlope/hallmark
fi
