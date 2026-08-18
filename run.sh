#!/usr/bin/env bash
# 청약노트 실행 (macOS / Linux)
set -u
cd "$(dirname "$0")"

PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then PY="$candidate"; break; fi
done

if [ -z "$PY" ]; then
  echo "파이썬(python3)이 설치되어 있지 않습니다. https://www.python.org/downloads/ 에서 설치해 주세요."
  exit 1
fi

PYTHONUTF8=1 PYTHONIOENCODING=utf-8 "$PY" -m cheongyak "$@"
