#!/bin/bash
# AI 사무실 켜기 (macOS): 더블클릭 → 서버가 뒤에서 켜지고 브라우저에 http://127.0.0.1:8126 이 열린다.
cd "$(dirname "$0")/app" || exit 1
PY=python3
VENV="$(cd .. && pwd)/.venv/bin/python"; [ -x "$VENV" ] && PY="$VENV"
if lsof -iTCP:8126 -sTCP:LISTEN >/dev/null 2>&1; then
  open "http://127.0.0.1:8126"
else
  PYTHONIOENCODING=utf-8 nohup "$PY" server.py >/dev/null 2>&1 &
  echo "AI 사무실을 켰어요: http://127.0.0.1:8126  (이 창은 닫아도 됩니다)"
fi
