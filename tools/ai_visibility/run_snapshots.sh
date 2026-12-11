#!/usr/bin/env bash
# Run AI visibility snapshots for prospects and build their report pages.
#   ./tools/ai_visibility/run_snapshots.sh circus-ppc        # one prospect (start here)
#   ./tools/ai_visibility/run_snapshots.sh                   # all prospects in prospects/
# Spending: CAP dollars per prospect (default 0.30). The run stops before going over.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$ROOT"
ENV_FILE="${ENV_FILE:-$HOME/Desktop/Developer Side/Projects/dsa class/.env}"
KEY="$(grep -E '^[[:space:]]*OPENROUTER_API_KEY[[:space:]]*=' "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d "\"' \r")"
[ -n "$KEY" ] || { echo "No OPENROUTER_API_KEY found in $ENV_FILE"; exit 1; }
export OPENROUTER_API_KEY="$KEY"
CAP="${CAP:-0.30}"
if [ "$#" -gt 0 ]; then slugs=("$@"); else slugs=(); for f in tools/ai_visibility/prospects/*.json; do slugs+=("$(basename "$f" .json)"); done; fi
for s in "${slugs[@]}"; do
  echo "== $s"
  python3 tools/ai_visibility/tracker.py "tools/ai_visibility/prospects/$s.json" --out "tools/ai_visibility/runs/$s" --max-cost "$CAP"
  python3 tools/ai_visibility/finalize.py "tools/ai_visibility/runs/$s/results.json" >/dev/null
  python3 tools/ai_visibility/build_snapshot.py "tools/ai_visibility/runs/$s/results.json" "snapshots/$s"
  echo "   link: https://theanamolycoder.github.io/harshbuilds/snapshots/$s/"
done
