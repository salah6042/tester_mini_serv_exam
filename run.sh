#!/bin/bash
# Convenience launcher for the mini_serv tester suite.
# Usage: ./run.sh [PORT]

cd "$(dirname "$0")"

# Kill anything previously hung on the test port
PORT="${1:-9897}"
fuser -k "${PORT}/tcp" 2>/dev/null
pkill -f "mini_serv ${PORT}" 2>/dev/null
sleep 0.1

python3 tester.py "$PORT"
