#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
source .venv/bin/activate

echo "Stopping any old listeners on 8000, 8001, 5678..."
for port in 8000 8001 5678; do
  pids=$(lsof -ti :$port 2>/dev/null || true)
  [ -n "$pids" ] && kill -9 $pids 2>/dev/null || true
done
pkill -9 -f "n8n" 2>/dev/null || true
sleep 1

echo "Starting A2A Policy Specialist on :8001..."
nohup .venv/bin/uvicorn src.a2a_specialist:app --host 127.0.0.1 --port 8001 > /tmp/a2a.log 2>&1 &

echo "Starting Campus Helpdesk API & Portal on :8000..."
nohup .venv/bin/uvicorn src.api_server:app --host 127.0.0.1 --port 8000 > /tmp/api.log 2>&1 &

echo "Starting n8n Automation Engine on :5678..."
nohup npx n8n start > /tmp/n8n.log 2>&1 &

.venv/bin/python - <<'PY'
import time, urllib.request
for name, url in [
    ("A2A Specialist (:8001)", "http://127.0.0.1:8001/docs"),
    ("Helpdesk Portal (:8000)", "http://127.0.0.1:8000/docs"),
    ("n8n Webhook (:5678)", "http://127.0.0.1:5678"),
]:
    for _ in range(30):
        try:
            if urllib.request.urlopen(url, timeout=2).status == 200:
                print(f"READY: {name}")
                break
        except Exception:
            time.sleep(1)
PY

echo "Opening http://127.0.0.1:8000"
open "http://127.0.0.1:8000" 2>/dev/null || true
