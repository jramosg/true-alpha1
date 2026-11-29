#!/usr/bin/env bash
# Build TrueAlpha1 with the Connect IQ SDK.
#
#   scripts/build.sh [device]            debug .prg (replay on), default fenix7pro
#   scripts/build.sh --release [device]  release .prg: no (:debug) code, no
#                                        replay; this is the one to install
#   scripts/build.sh --sim [device]      debug build, then run in the simulator
#   scripts/build.sh --export            multi-device release .iq (all products)
#
# Signing key: $CONNECTIQ_KEY, else developer_key.der in the repo root (git
# ignores *.der; never commit a key). SDK: $CONNECTIQ_SDK, else the newest
# one under ~/Library/Application Support/Garmin/ConnectIQ/Sdks.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK_ROOT="$HOME/Library/Application Support/Garmin/ConnectIQ/Sdks"
KEY_FILE="${CONNECTIQ_KEY:-$ROOT_DIR/developer_key.der}"
OUT_DIR="$ROOT_DIR/bin"
APP="TrueAlpha1"

find_sdk() {
    if [[ -n "${CONNECTIQ_SDK:-}" && -d "$CONNECTIQ_SDK/bin" ]]; then
        echo "$CONNECTIQ_SDK"
        return 0
    fi
    ls -1d "$SDK_ROOT"/connectiq-sdk-mac-* 2>/dev/null | sort -V | tail -n 1
}

SDK_DIR="$(find_sdk || true)"
if [[ -z "$SDK_DIR" ]]; then
    echo "ERROR: no Connect IQ SDK found in $SDK_ROOT (or \$CONNECTIQ_SDK)." >&2
    echo "Install it with the Connect IQ SDK Manager." >&2
    exit 1
fi
if [[ ! -f "$KEY_FILE" ]]; then
    echo "ERROR: signing key not found: $KEY_FILE" >&2
    echo "Set CONNECTIQ_KEY, or create one:" >&2
    echo "  openssl genrsa -out developer_key.pem 4096" >&2
    echo "  openssl pkcs8 -topk8 -inform PEM -outform DER -in developer_key.pem -out developer_key.der -nocrypt" >&2
    exit 1
fi

MONKEYC="$SDK_DIR/bin/monkeyc"
MODE="debug"
DEVICE="fenix7pro"
case "${1:-}" in
    --export)  MODE="export" ;;
    --release) MODE="release"; DEVICE="${2:-$DEVICE}" ;;
    --sim)     MODE="sim"; DEVICE="${2:-$DEVICE}" ;;
    "")        ;;
    *)         DEVICE="$1" ;;
esac

mkdir -p "$OUT_DIR"
cd "$ROOT_DIR"

if [[ "$MODE" == "export" ]]; then
    IQ_PATH="$OUT_DIR/$APP.iq"
    echo "Exporting multi-device release package -> $IQ_PATH"
    "$MONKEYC" -e -o "$IQ_PATH" -f monkey.jungle -y "$KEY_FILE" -r -w
    echo "OK: $IQ_PATH"
elif [[ "$MODE" == "release" ]]; then
    PRG_PATH="$OUT_DIR/$APP-$DEVICE-release.prg"
    echo "Compiling release for '$DEVICE' (SDK $SDK_DIR)"
    "$MONKEYC" -d "$DEVICE" -f monkey.jungle -o "$PRG_PATH" -y "$KEY_FILE" \
        -l 2 -r -w
    echo "OK: $PRG_PATH"
else
    PRG_PATH="$OUT_DIR/$APP-$DEVICE.prg"
    echo "Compiling debug for '$DEVICE' (SDK $SDK_DIR)"
    "$MONKEYC" -d "$DEVICE" -f "monkey.jungle;debug.jungle" -o "$PRG_PATH" \
        -y "$KEY_FILE" -l 2 -w
    echo "OK: $PRG_PATH"
    if [[ "$MODE" == "sim" ]]; then
        # A stale MonkeyDoDeux from an earlier run makes monkeydo hang.
        pkill -f MonkeyDoDeux || true
        open -a "$SDK_DIR/bin/ConnectIQ.app" || true
        sleep 3
        "$SDK_DIR/bin/monkeydo" "$PRG_PATH" "$DEVICE"
    fi
fi
