#!/bin/bash
# Restore refs/ at the commits pinned in sources.lock.json. Read-only clones, never edited.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/refs"
python3 - "$ROOT/sources.lock.json" <<'PY' | while read -r name url commit; do
import json, sys
for name, r in json.load(open(sys.argv[1]))["refs"].items():
    print(name, r["url"], r["commit"])
PY
  dir="$ROOT/refs/$name"
  if [ ! -d "$dir/.git" ]; then
    git clone -q "$url" "$dir"
  fi
  git -C "$dir" fetch -q --all 2>/dev/null || true
  git -C "$dir" checkout -q "$commit" 2>/dev/null || echo "WARN: $name: commit $commit not reachable, left at $(git -C "$dir" rev-parse --short HEAD)"
  echo "$name $(git -C "$dir" rev-parse --short HEAD)"
done
