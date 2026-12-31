#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd)"
repo="$(realpath "${1:-$root/../../..}")"
stage="$(mktemp -d /tmp/blood-flow-XXXXXXXX)"
echo "$stage"
cd "$stage"
cp "$root"/*.blood "$root"/*.py .
cp "$repo"/fabrica/{test_modelo_fluxo,fluxo,politicas,revisao_pr}.py .
mkdir evidence
if git -C "$repo" rev-parse HEAD >evidence/base.txt 2>/dev/null; then cat evidence/base.txt; fi
blood check --offline
blood lint
blood build --release --offline -o ./model
BLOOD_NO_VERDICT_CACHE=1 blood test --offline --engine native --seeds 1024 | tee evidence/property.txt
python3 -E -B compare.py | tee evidence/results.json
python3 -E -B -m unittest test_modelo_fluxo 2>&1 | tee evidence/flow.txt
python3 -E -B contraprova.py | tee evidence/controle.txt
sha256sum *.py *.blood model >evidence/manifest.txt
