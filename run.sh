#!/bin/sh
set -eu

cd "$(dirname "$0")"

if [ ! -x .venv/bin/uvicorn ]; then
    echo "Backend dependencies not found. Set up .venv and install requirements.txt first." >&2
    exit 1
fi
if ! command -v node >/dev/null 2>&1 || [ ! -f node_modules/vite/bin/vite.js ]; then
    echo "Frontend dependencies not found. Install Node.js and run npm install first." >&2
    exit 1
fi

backend_pid=
frontend_pid=
cleanup() {
    for pid in "$backend_pid" "$frontend_pid"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 &
backend_pid=$!
node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort &
frontend_pid=$!

echo "Starting backend and frontend. Press Ctrl+C to stop both."
while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do
    sleep 1
done
echo "A server stopped unexpectedly; stopping the other server." >&2
exit 1
