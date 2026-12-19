#!/usr/bin/env bash
# Usage: check_commit_messages.sh <base-ref> [head-ref]
set -euo pipefail
base="$1"; head="${2:-HEAD}"
pattern='^(feat|fix|docs|style|refactor|test|chore|conductor)(\([^)]+\))?!?: .+'
bad=$(git log --no-merges --format=%s "$base..$head" | grep -vE "$pattern" || true)
if [ -n "$bad" ]; then
  echo "Commit subjects must match <type>(<scope>): <description>:" >&2
  echo "$bad" >&2
  exit 1
fi
