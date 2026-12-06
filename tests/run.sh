#!/usr/bin/env bash
# Full local M4 acceptance. Original image and hardware card stay read-only.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -p 'test_*.py'
if [[ "${1:-}" == "--quick" && $# == 1 ]]; then
  echo 'PASS: local unit checks (full M4 gate skipped)'
  exit 0
fi
if [[ "${1:-}" == "--from-evidence" && $# == 4 ]]; then
  # Resume completed bounded runs. The verifier checks current source/image
  # hashes, every result, RAM modes, exact input values and VI offsets.
  python3 tools/check_m4.py --same-script --prefix "$2" --sync-port "$3" --reference "$4"
  exit 0
fi
races_only=false
run_id="m4-$(date +%Y%m%d-%H%M%S)"
if [[ "${1:-}" == "--races-only" && $# == 2 ]]; then
  races_only=true
  run_id="$2"
elif [[ $# != 0 ]]; then
  echo 'usage: bash tests/run.sh [--quick | --races-only PREFIX | --from-evidence PREFIX SYNC_PORT REFERENCE]' >&2
  exit 2
fi
bash tools/build-shim.sh
python3 tools/patch.py
for race in 1 2 3; do
  python3 tools/run_port.py --name "${run_id}-race-${race}" --seconds 1200 --menus --menu-coin --finish-race
done
python3 tools/run_port.py --name "${run_id}-backup" --backup-snapshot --seconds 120 --expect 'state=4 '
if $races_only; then
  echo 'PASS: three consecutive port races (M4 native reference gate remains open)'
  exit 0
fi
python3 tools/run_reference.py --name "${run_id}-sync-port" --record-port \
  --recording "build/evidence/port/${run_id}-race-3" \
  --backup "build/evidence/port/${run_id}-backup/backup-ram.bin" --seconds 1800
python3 tools/run_reference.py --name "$run_id" --drive-native \
  --recording "build/evidence/port/${run_id}-sync-port" \
  --backup "build/evidence/port/${run_id}-backup/backup-ram.bin" --seconds 1800
python3 tools/check_m4.py --same-script --prefix "$run_id" --sync-port "${run_id}-sync-port" --reference "$run_id"
