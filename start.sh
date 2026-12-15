#!/usr/bin/env bash
# Start everything:  bash start.sh        Stop everything:  bash start.sh stop
# Safe to run from a fresh clone: anything missing is set up on the first run.
# Only stops processes this project started.
set -e
set -m   # each service gets its own process group, so it can be stopped cleanly
cd "$(dirname "$0")"
RUN=".run"; mkdir -p "$RUN"

API_PORT=${API_PORT:-8000}
A2A_PORT=${A2A_PORT:-8001}
N8N_PORT=${N8N_PORT:-5678}
N8N_VERSION=2.50.12              # pinned: a newer n8n can change its database and break the workflow
WORKFLOW_ID=sWfgq6gUnvJAnO8E
CREDENTIAL_ID=k3QGAHzqYqwfQUbp
N8N_DB="${N8N_USER_FOLDER:-$HOME}/.n8n/database.sqlite"

die() { echo "ERROR: $*" >&2; exit 1; }
n8n() { npx --yes "n8n@$N8N_VERSION" "$@"; }
busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
up() { curl -fsS -m 3 -o /dev/null "$1" 2>/dev/null; }

stop_all() {
  for f in "$RUN"/*.pid; do
    [ -e "$f" ] || continue
    pid=$(cat "$f")
    # Guard against a reused PID before signalling the group
    if ps -o command= -p "$pid" 2>/dev/null | grep -qE 'uvicorn|n8n'; then
      kill -- "-$pid" 2>/dev/null || true
    fi
    rm -f "$f"
  done
  # Leftovers of this app, for example started from another copy of the folder
  pkill -f "uvicorn src\.a2a_specialist:app .*--port $A2A_PORT" 2>/dev/null || true
  pkill -f "uvicorn src\.api_server:app .*--port $API_PORT" 2>/dev/null || true
  for _ in $(seq 1 15); do
    busy "$API_PORT" || busy "$A2A_PORT" || break
    sleep 1
  done
  sleep 2
}
start() { name=$1; shift; nohup "$@" >"$RUN/$name.log" 2>&1 </dev/null & echo $! >"$RUN/$name.pid"; }
wait_for() {
  for _ in $(seq 1 "$3"); do
    up "$2" && { echo "READY: $1"; return 0; }
    sleep 1
  done
  echo "FAILED: $1 did not start. Log: $PWD/$RUN/$4.log"; tail -15 "$RUN/$4.log"; exit 1
}
# Read-only query against the n8n database; prints nothing if it does not exist yet
n8n_db() {
  .venv/bin/python - "$N8N_DB" "$1" <<'PY'
import os, pathlib, sqlite3, sys
path, sql = sys.argv[1:]
if os.path.exists(path):
    try:
        row = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True).execute(sql).fetchone()
        if row:
            print(row[0])
    except sqlite3.Error:
        pass
PY
}

stop_all
[ "${1:-}" = "stop" ] && { echo "Stopped."; exit 0; }

# Required programs
command -v ollama >/dev/null || die "Ollama is missing. Install it from https://ollama.com/download"
command -v node >/dev/null || die "Node.js is missing. Install it with: brew install node"
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 24 ] || die "n8n needs Node.js 24 or newer (found $(node -v)). Update with: brew upgrade node"

[ -f .env ] || { cp .env.example .env; echo "Created .env from .env.example"; }

# Python environment. Reinstalls only when requirements.txt changes.
if [ ! -x .venv/bin/python ]; then
  PY=$(command -v python3.11 || command -v python3.12) || die "Python 3.11 is missing. Install it with: brew install python@3.11"
  "$PY" -m venv .venv
fi
if ! cmp -s requirements.txt .venv/requirements.installed; then
  echo "Installing Python packages (a few minutes the first time)..."
  .venv/bin/python -m pip install -q -r requirements.txt
  cp requirements.txt .venv/requirements.installed
fi

# Ollama and its models
if ! up http://127.0.0.1:11434; then
  echo "Starting Ollama..."
  open -a Ollama 2>/dev/null || start ollama ollama serve
  for _ in $(seq 1 30); do up http://127.0.0.1:11434 && break; sleep 1; done
  up http://127.0.0.1:11434 || die "Ollama did not start. Open the Ollama app and run this again."
fi
for m in llama3.2 nomic-embed-text; do ollama show "$m" >/dev/null 2>&1 || ollama pull "$m"; done

for p in "$API_PORT" "$A2A_PORT"; do
  busy "$p" && { lsof -nP -iTCP:"$p" -sTCP:LISTEN; die "Port $p is used by the app above."; }
done

# n8n
LAB=n8n-student-lab-n8n-1
if [ "$N8N_PORT" = 5678 ] && docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$LAB"; then
  echo "Pausing your other n8n project ($LAB) to free port 5678. Bring it back with: docker start $LAB"
  docker stop "$LAB" >/dev/null
fi
WORKFLOW_ACTIVE="select active from workflow_entity where id='$WORKFLOW_ID'"
if busy "$N8N_PORT"; then
  # Another copy of this project may already be running n8n; use it if it has the workflow
  if up "http://127.0.0.1:$N8N_PORT/healthz" && [ "$(n8n_db "$WORKFLOW_ACTIVE")" = 1 ]; then
    echo "Using the n8n that is already running on port $N8N_PORT"
  else
    lsof -nP -iTCP:"$N8N_PORT" -sTCP:LISTEN; die "Port $N8N_PORT is used by the app above."
  fi
else
  echo "Preparing n8n (the very first time this can take 15 minutes or more)..."
  n8n --version >"$RUN/n8n-install.log" 2>&1 || { tail -15 "$RUN/n8n-install.log"; die "n8n could not be installed."; }
  # Existing credentials and workflows are never overwritten
  if [ -z "$(n8n_db "select id from credentials_entity where id='$CREDENTIAL_ID'")" ]; then
    n8n import:credentials --input=n8n/gmail_credential_placeholder.json >>"$RUN/n8n-install.log" 2>&1 || die "Credential import failed. Log: $RUN/n8n-install.log"
  fi
  if [ -z "$(n8n_db "$WORKFLOW_ACTIVE")" ]; then
    echo "Importing the n8n workflow..."
    n8n import:workflow --input=n8n/campus_helpdesk_workflow.json >>"$RUN/n8n-install.log" 2>&1 || die "Workflow import failed. Log: $RUN/n8n-install.log"
  fi
  if [ "$(n8n_db "$WORKFLOW_ACTIVE")" != 1 ]; then
    n8n publish:workflow --id="$WORKFLOW_ID" >>"$RUN/n8n-install.log" 2>&1 || die "Workflow activation failed. Log: $RUN/n8n-install.log"
  fi
  export N8N_PORT
  start n8n npx --yes "n8n@$N8N_VERSION" start
fi

export N8N_EMAIL_WEBHOOK_URL="http://127.0.0.1:$N8N_PORT/webhook/campus-enquiry"
export A2A_SPECIALIST_URL="http://127.0.0.1:$A2A_PORT/a2a/tasks/send"
start a2a .venv/bin/python -m uvicorn src.a2a_specialist:app --host 127.0.0.1 --port "$A2A_PORT"
start api .venv/bin/python -m uvicorn src.api_server:app --host 127.0.0.1 --port "$API_PORT"

wait_for "A2A specialist  http://127.0.0.1:$A2A_PORT" "http://127.0.0.1:$A2A_PORT/docs" 120 a2a
wait_for "Helpdesk portal http://127.0.0.1:$API_PORT" "http://127.0.0.1:$API_PORT/docs" 120 api
wait_for "n8n             http://localhost:$N8N_PORT" "http://127.0.0.1:$N8N_PORT/healthz/readiness" 240 n8n

if [ -z "${NO_OPEN:-}" ]; then
  open "http://127.0.0.1:$API_PORT" 2>/dev/null || true
  open "http://localhost:$N8N_PORT/workflow/$WORKFLOW_ID" 2>/dev/null || true
fi
# A connected Gmail credential is much longer than the empty placeholder
if [ "$(n8n_db "select length(data) > 500 from credentials_entity where id='$CREDENTIAL_ID'")" != 1 ]; then
  echo "EMAIL NOT CONNECTED YET: open http://localhost:$N8N_PORT/home/credentials, open \"Gmail account\" and sign in with Google (see README)."
fi
echo "All running. To stop: bash \"$PWD/start.sh\" stop"
