#!/usr/bin/env bash
# usage: scripts/smoke_test.sh http://localhost:8001
set -euo pipefail
URL="${1:-http://localhost:8000}"
curl -fsS "$URL/health" | grep -q '"ok"'
curl -fsS "$URL/version" | grep -q 'model_version'
curl -fsS -X POST "$URL/check" -H "Content-Type: application/json" \
  -d '{"patient_id":"p_ulcer_001","text":"Назначил омепразол 40 мг 1 раз в сутки, контроль АЛТ/АСТ"}' \
  | grep -q '"verdict":"incorrect"'
echo "SMOKE OK"
