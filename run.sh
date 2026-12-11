#!/usr/bin/env bash
# macOS / Linux equivalent of run.ps1, for teammates not on Windows.
#   ./run.sh          start the app on http://localhost:8000
#   ./run.sh --test   run the tests instead
set -euo pipefail
cd "$(dirname "$0")"

PY=".venv/bin/python"
[ -x "$PY" ] || PY=".venv/Scripts/python.exe"   # a venv made on Windows

if [ ! -x "$PY" ]; then
    echo "Creating the virtual environment..."
    python3 -m venv .venv
    PY=".venv/bin/python"
    "$PY" -m pip install -q -r requirements.txt
fi

if [ -f .env ]; then
    set -a; . ./.env; set +a
    echo "Loaded .env"
fi

if [ "${1:-}" = "--test" ]; then
    exec "$PY" -m pytest -q
fi

if [ -z "${GEMINI_API_KEY:-}" ] && [ -z "${ANTHROPIC_API_KEY:-}" ]; then
    echo "No API key - running in STUB mode (the app still works)."
fi
echo "Open http://localhost:8000"
exec "$PY" -m uvicorn app.main:app --reload --port 8000
