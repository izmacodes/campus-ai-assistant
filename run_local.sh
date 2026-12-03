#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# Create/activate virtual environment and install dependencies if needed
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
if [ -f "requirements.txt" ]; then
  pip install -q -r requirements.txt
fi

# Free ports 8000, 8001, and 5678 if already in use
for port in 8000 8001 5678; do
  pids=$(lsof -ti :$port 2>/dev/null || true)
  if [ -n "$pids" ]; then
    kill -9 $pids 2>/dev/null || true
  fi
done
sleep 1

# Start A2A Specialist (8001), FastAPI Campus Portal (8000), and n8n (5678)
.venv/bin/uvicorn src.a2a_specialist:app --host 127.0.0.1 --port 8001 > /tmp/a2a.log 2>&1 &
.venv/bin/uvicorn src.api_server:app --host 127.0.0.1 --port 8000 > /tmp/api.log 2>&1 &
if command -v npx >/dev/null 2>&1; then
  npx -y n8n > /tmp/n8n.log 2>&1 &
fi

# Wait until FastAPI localhost:8000 is ready
for i in $(seq 1 25); do
  if curl -sf http://127.0.0.1:8000/api/tickets >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo ""
echo "=========================================="
echo "Campus AI Assistant is running at:"
echo "  Portal / API : http://127.0.0.1:8000"
echo "  A2A Specialist: http://127.0.0.1:8001/docs"
echo "  n8n Workflow  : http://localhost:5678"
echo "=========================================="
open "http://127.0.0.1:8000/?t=$(date +%s)" 2>/dev/null || true
wait
