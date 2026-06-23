#!/bin/bash
set -e
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

log()  { echo -e "${GREEN}[start]${NC} $1"; }
warn() { echo -e "${YELLOW}[warn]${NC}  $1"; }
fail() { echo -e "${RED}[fail]${NC}  $1"; exit 1; }

# ── 1. Database ──────────────────────────────────────────────────────────────
log "Starting database..."
if docker ps --format '{{.Names}}' | grep -q '^surveillance-postgres$'; then
    warn "surveillance-postgres already running — skipping"
else
    docker start surveillance-postgres > /dev/null 2>&1 \
        || fail "Could not start surveillance-postgres container. Run 'docker ps -a' to check."
fi

# Wait for postgres to accept connections (max 20 s)
DB_DSN="postgresql://surveillance:surveillance@127.0.0.1:5435/surveillance"
log "Waiting for database to be ready..."
for i in $(seq 1 20); do
    if "$PROJECT_DIR/backend/.venv/bin/python3" -c \
        "import psycopg; psycopg.connect('$DB_DSN', connect_timeout=2).close()" 2>/dev/null; then
        break
    fi
    [ "$i" -eq 20 ] && fail "Database did not become ready in time."
    sleep 1
done
log "Database is ready."

# ── 2. Backend ───────────────────────────────────────────────────────────────
log "Starting backend on port 8099..."
if ss -tlnp 2>/dev/null | grep -q ':8099 '; then
    warn "Port 8099 already in use — backend may already be running."
else
    cat > /tmp/surveillance_run_backend.py << PYEOF
import os, sys
os.environ['BACKEND_DB_DSN'] = '$DB_DSN'
sys.path.insert(0, '$PROJECT_DIR/backend')
import uvicorn
uvicorn.run('app.main:app', host='0.0.0.0', port=8099, log_level='info')
PYEOF
    "$PROJECT_DIR/backend/.venv/bin/python3" /tmp/surveillance_run_backend.py \
        >> "$PROJECT_DIR/logs/backend.log" 2>&1 &
    echo $! > "$PROJECT_DIR/logs/backend.pid"
fi

# Wait for backend to be healthy (max 15 s)
log "Waiting for backend to be ready..."
for i in $(seq 1 15); do
    if curl -sf http://127.0.0.1:8099/health > /dev/null 2>&1; then
        break
    fi
    [ "$i" -eq 15 ] && fail "Backend did not start. Check logs/backend.log for errors."
    sleep 1
done
log "Backend is ready."

# ── 3. Dashboard ─────────────────────────────────────────────────────────────
log "Starting dashboard..."
if ss -tlnp 2>/dev/null | grep -qE ':517[0-9] '; then
    warn "Port 5173/5174 already in use — dashboard may already be running."
else
    echo "VITE_API_BASE_URL=http://127.0.0.1:8099" > "$PROJECT_DIR/dashboard/.env.local"
    cd "$PROJECT_DIR/dashboard"
    npm run dev -- --host >> "$PROJECT_DIR/logs/dashboard.log" 2>&1 &
    echo $! > "$PROJECT_DIR/logs/dashboard.pid"
    cd "$PROJECT_DIR"
fi

# Wait for dashboard (max 15 s)
log "Waiting for dashboard to be ready..."
for i in $(seq 1 15); do
    PORT=$(grep -oP '(?<=localhost:)\d+' "$PROJECT_DIR/logs/dashboard.log" 2>/dev/null | tail -1)
    [ -n "$PORT" ] && break
    [ "$i" -eq 15 ] && { warn "Could not detect dashboard port — check logs/dashboard.log"; PORT="5173 or 5174"; break; }
    sleep 1
done

# ── Done ─────────────────────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  All services are up${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "  Dashboard  →  ${GREEN}http://localhost:${PORT}${NC}"
echo -e "  Backend    →  http://127.0.0.1:8099"
echo -e "  API docs   →  http://127.0.0.1:8099/docs"
echo ""
echo -e "  Run ${YELLOW}./stop.sh${NC} to shut everything down."
echo ""
echo -e "  To run the vision pipeline:"
echo -e "  ${YELLOW}./vision/venv/bin/python3 vision/src/pipeline.py \\${NC}"
echo -e "  ${YELLOW}    --source data/raw/eval_loiter_intrusion_01.mp4 \\${NC}"
echo -e "  ${YELLOW}    --model-name vision/yolov8n.pt \\${NC}"
echo -e "  ${YELLOW}    --camera-id cam-01 \\${NC}"
echo -e "  ${YELLOW}    --loiter-zone-id window-area \\${NC}"
echo -e "  ${YELLOW}    --loiter-zone-polygon '0.40,0.05;0.65,0.05;0.65,0.95;0.40,0.95' \\${NC}"
echo -e "  ${YELLOW}    --loiter-seconds-threshold 5.0 \\${NC}"
echo -e "  ${YELLOW}    --backend-alert-url http://127.0.0.1:8099/alerts${NC}"
echo ""
