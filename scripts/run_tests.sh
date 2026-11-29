#!/usr/bin/env bash
# Compile the unit tests (monkeyc -t) for some devices and run them in the
# Connect IQ simulator (monkeydo -t). macOS, needs the simulator app.
#
#   scripts/run_tests.sh [device ...]      default: fenix7pro fr955 fenix6pro
#
# Regenerates tests-mc/generated first (scripts/gen_test_data.py). Output of
# each device: bin/test-<device>.txt; the summary lines are printed. The
# simulator is restarted before every run, because monkeydo hangs now and then
# after a long one; a hung run is retried twice.
#
# Signing key: $CONNECTIQ_KEY (as build.sh). The unit-test framework runs
# without the watchdog, so these runs say nothing about it.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK_ROOT="$HOME/Library/Application Support/Garmin/ConnectIQ/Sdks"
KEY_FILE="${CONNECTIQ_KEY:-$ROOT_DIR/developer_key.der}"
SDK_DIR="${CONNECTIQ_SDK:-$(ls -1d "$SDK_ROOT"/connectiq-sdk-mac-* | sort -V | tail -n 1)}"
DEVICES=("$@")
[[ ${#DEVICES[@]} -gt 0 ]] || DEVICES=(fenix7pro fr955 fenix6pro)
[[ -f "$KEY_FILE" ]] || { echo "ERROR: signing key not found: $KEY_FILE" >&2; exit 1; }

cd "$ROOT_DIR"
mkdir -p bin
python3 -B scripts/gen_test_data.py

restart_sim() {
    pkill -f MonkeyDoDeux 2>/dev/null || true
    pkill -f "ConnectIQ.app/Contents/MacOS/simulator" 2>/dev/null || true
    sleep 3
    open -a "$SDK_DIR/bin/ConnectIQ.app"
    sleep 10
}

status=0
for dev in "${DEVICES[@]}"; do
    prg="bin/TrueAlpha1-test-$dev.prg"
    out="bin/test-$dev.txt"
    "$SDK_DIR/bin/monkeyc" -t -d "$dev" -f test.jungle -o "$prg" \
        -y "$KEY_FILE" -l 2 -w
    ok=0
    for try in 1 2 3; do
        restart_sim
        "$SDK_DIR/bin/monkeydo" "$prg" "$dev" -t > "$out" 2>&1 &
        pid=$!
        for _ in $(seq 1 150); do
            sleep 2
            kill -0 "$pid" 2>/dev/null || break
        done
        if kill -0 "$pid" 2>/dev/null; then
            echo "monkeydo hung on $dev (try $try); retrying"
            kill "$pid" 2>/dev/null || true
            pkill -f MonkeyDoDeux 2>/dev/null || true
            continue
        fi
        if grep -q "^PASSED\|^FAILED" "$out"; then ok=1; break; fi
    done
    echo "=== $dev"
    grep -E "^(A1VEC|A1TEST|A1TIME|A1MEM)\||^PASSED|^FAILED|atchdog|oo long" "$out" || true
    if [[ $ok -ne 1 ]] || ! grep -q "^PASSED" "$out"; then status=1; fi
done
exit $status
