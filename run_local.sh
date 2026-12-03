#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate

if [ -f "requirements.txt" ]; then
  pip install -q -r requirements.txt
fi

if command -v ollama >/dev/null 2>&1; then
  if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    ollama serve > /tmp/ollama.log 2>&1 &
    sleep 2
  fi
fi

for port in 8000 8001 5678; do
  pids=$(lsof -ti :$port 2>/dev/null || true)
  if [ -n "$pids" ]; then
    kill -9 $pids 2>/dev/null || true
  fi
done
sleep 1

.venv/bin/uvicorn src.a2a_specialist:app --host 127.0.0.1 --port 8001 > /tmp/a2a.log 2>&1 &
.venv/bin/uvicorn src.api_server:app --host 127.0.0.1 --port 8000 > /tmp/api.log 2>&1 &
if command -v npx >/dev/null 2>&1; then
  npx -y n8n > /tmp/n8n.log 2>&1 &
fi

for i in $(seq 1 30); do
  if curl -sf http://127.0.0.1:8000/api/tickets >/dev/null 2>&1 && curl -sf http://127.0.0.1:8001/.well-known/agent.json >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo ""
echo "=========================================="
echo "Campus AI Assistant is running at:"
echo "  Portal / API  : http://127.0.0.1:8000"
echo "  A2A Specialist: http://127.0.0.1:8001/docs"
echo "  n8n Workflow  : http://localhost:5678"
echo "=========================================="
open "http://127.0.0.1:8000/?v=$(date +%s)" 2>/dev/null || true
wait
