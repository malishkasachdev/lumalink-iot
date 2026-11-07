#!/usr/bin/env bash
# ==============================================================================
# LUMINA-VISION // Smart Cane Caregiver Hub Launcher
# ==============================================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "=========================================================="
echo "  ⚡ LUMINA-VISION // Assistive Cane Dashboard Launcher"
echo "=========================================================="

# Check for existing venv in project or fall back to desktop venv
if [ -d "$PROJECT_DIR/venv" ]; then
    PYTHON_EXEC="$PROJECT_DIR/venv/bin/python"
elif [ -d "/Users/patty/Desktop/SmartNav_App/venv" ]; then
    PYTHON_EXEC="/Users/patty/Desktop/SmartNav_App/venv/bin/python"
else
    echo "Creating Python virtual environment in ./venv..."
    python3 -m venv "$PROJECT_DIR/venv"
    "$PROJECT_DIR/venv/bin/pip" install -r "$PROJECT_DIR/backend/requirements.txt"
    PYTHON_EXEC="$PROJECT_DIR/venv/bin/python"
fi

# Kill any existing server on port 5050
EXISTING_PID=$(lsof -ti :5050 2>/dev/null)
if [ ! -z "$EXISTING_PID" ]; then
    echo "Closing previous server process (PID $EXISTING_PID)..."
    kill -9 "$EXISTING_PID" 2>/dev/null
    sleep 1
fi

echo "🚀 Starting LUMINA Backend Server..."
"$PYTHON_EXEC" "$PROJECT_DIR/backend/app.py" &
SERVER_PID=$!

# Wait for server to respond
sleep 2

echo "🌐 Opening Caregiver Portal in browser: http://localhost:5050"
open "http://localhost:5050"

echo "Dashboard running with PID $SERVER_PID. Press CTRL+C to terminate."
wait $SERVER_PID

