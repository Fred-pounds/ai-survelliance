#!/bin/bash
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

GREEN='\033[0;32m'
NC='\033[0m'
log() { echo -e "${GREEN}[stop]${NC} $1"; }

# Kill backend
if [ -f "$PROJECT_DIR/logs/backend.pid" ]; then
    PID=$(cat "$PROJECT_DIR/logs/backend.pid")
    kill "$PID" 2>/dev/null && log "Backend stopped (pid $PID)." || log "Backend was not running."
    rm -f "$PROJECT_DIR/logs/backend.pid"
else
    pkill -f "surveillance_run_backend.py" 2>/dev/null && log "Backend stopped." || log "Backend was not running."
fi

# Kill dashboard
if [ -f "$PROJECT_DIR/logs/dashboard.pid" ]; then
    PID=$(cat "$PROJECT_DIR/logs/dashboard.pid")
    kill "$PID" 2>/dev/null && log "Dashboard stopped (pid $PID)." || log "Dashboard was not running."
    rm -f "$PROJECT_DIR/logs/dashboard.pid"
else
    pkill -f "vite.*5173\|vite.*5174" 2>/dev/null && log "Dashboard stopped." || log "Dashboard was not running."
fi

# Stop DB container
docker stop surveillance-postgres > /dev/null 2>&1 && log "Database stopped." || log "Database was not running."

echo ""
echo "All services stopped."
