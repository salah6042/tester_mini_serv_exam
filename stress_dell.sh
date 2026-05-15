#!/bin/bash
# Simulates the new Dell exam machine environment by reducing TCP send
# buffers to values close to what the Dells appear to use by default.
#
# Requires sudo.
#
# Usage: sudo ./stress_dell.sh [PORT]

if [ "$EUID" -ne 0 ]; then
    echo "This script needs sudo (it changes kernel TCP buffer settings)."
    echo "Run: sudo $0"
    exit 1
fi

PORT="${1:-9897}"

cd "$(dirname "$0")"

echo "============================================================"
echo "Saving current TCP buffer settings..."
echo "============================================================"
ORIG_WMEM_DEF=$(sysctl -n net.core.wmem_default)
ORIG_WMEM_MAX=$(sysctl -n net.core.wmem_max)
ORIG_TCP_WMEM=$(sysctl -n net.ipv4.tcp_wmem)
echo "  net.core.wmem_default = $ORIG_WMEM_DEF"
echo "  net.core.wmem_max     = $ORIG_WMEM_MAX"
echo "  net.ipv4.tcp_wmem     = $ORIG_TCP_WMEM"

restore() {
    echo
    echo "============================================================"
    echo "Restoring original TCP buffer settings..."
    echo "============================================================"
    sysctl -w net.core.wmem_default=$ORIG_WMEM_DEF >/dev/null
    sysctl -w net.core.wmem_max=$ORIG_WMEM_MAX     >/dev/null
    sysctl -w net.ipv4.tcp_wmem="$ORIG_TCP_WMEM"   >/dev/null
    echo "Done."
}
trap restore EXIT

echo
echo "============================================================"
echo "Applying Dell-like (constrained) TCP buffer settings..."
echo "============================================================"
sysctl -w net.core.wmem_default=16384       >/dev/null
sysctl -w net.core.wmem_max=65536           >/dev/null
sysctl -w net.ipv4.tcp_wmem="4096 16384 65536" >/dev/null
echo "  net.core.wmem_default = $(sysctl -n net.core.wmem_default)"
echo "  net.core.wmem_max     = $(sysctl -n net.core.wmem_max)"
echo "  net.ipv4.tcp_wmem     = $(sysctl -n net.ipv4.tcp_wmem)"

echo
echo "============================================================"
echo "Running tester under buffer pressure..."
echo "If your notify() uses wfds, Test 9 will most likely fail now."
echo "============================================================"
python3 tester.py "$PORT"
