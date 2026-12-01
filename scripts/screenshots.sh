#!/usr/bin/env bash
# Simulator screenshots of the screen states of the field, with the real
# engine fed by the debug replay (source/ReplaySource.mc).
#
#   scripts/screenshots.sh <device> <round|rect> <state>...
#
# states: aer ana hrchg warmup artifacts gap  (replay scenarios 1 2 3 4 5 6)
# env:    LAYOUT="1 Field"   the simulator's Data Fields > Layout item
#         WAIT=45            seconds to wait before the capture (the replay
#                            pre-roll takes about 20 s)
#         OUT=docs/img       output directory; files <device>-L-<state>.png
#
# macOS only, needs an UNLOCKED desktop (the simulator window is driven
# through System Events and "File > Save Screen Capture"), Accessibility
# permission for the terminal, Pillow, and $CONNECTIQ_KEY as in build.sh.
# Written from the helpers that produced the first screenshots; the scenario
# selection was tested, the capture steps were not run in the session that
# added them (the desktop was locked).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK_DIR="${CONNECTIQ_SDK:-$(ls -1d "$HOME/Library/Application Support/Garmin/ConnectIQ/Sdks"/connectiq-sdk-mac-* | sort -V | tail -n 1)}"
DEVICE="$1"; SHAPE="$2"; shift 2
LAYOUT="${LAYOUT:-1 Field}"
WAIT="${WAIT:-45}"
OUT="${OUT:-$ROOT_DIR/docs/img}"
SETTINGS="$(getconf DARWIN_USER_TEMP_DIR)com.garmin.connectiq/GARMIN/APPS/SETTINGS"
PROPS="$ROOT_DIR/resources-debug/settings/properties.xml"
mkdir -p "$OUT"
cd "$ROOT_DIR"

scenario_of() {
    case "$1" in
        aer) echo 1 ;; ana) echo 2 ;; hrchg) echo 3 ;; warmup) echo 4 ;;
        artifacts) echo 5 ;; gap) echo 6 ;;
        *) echo "unknown state $1" >&2; exit 1 ;;
    esac
}

capture() { # out.png
    rm -f "$1"
    osascript <<APPLE >/dev/null
tell application "System Events" to tell process "simulator"
  set frontmost to true
  click menu item "Save Screen Capture" of menu 1 of menu bar item "File" of menu bar 1
  delay 1
  keystroke "g" using {command down, shift down}
  delay 0.8
  keystroke "$1"
  delay 0.4
  keystroke return
  delay 0.8
  keystroke return
  delay 0.8
end tell
APPLE
}

for state in "$@"; do
    scn="$(scenario_of "$state")"
    # The replay scenario is a property of the debug resources; restore it
    # afterwards.
    sed -i '' "s|<property id=\"debugScenario\" type=\"number\">[0-9]*</property>|<property id=\"debugScenario\" type=\"number\">$scn</property>|" "$PROPS"
    scripts/build.sh "$DEVICE" >/dev/null
    git checkout -q -- "$PROPS"
    # The simulator keeps an app's properties per .prg name: without this the
    # scenario of the first run sticks.
    pkill -f MonkeyDoDeux || true
    pkill -f "ConnectIQ.app/Contents/MacOS/simulator" || true
    sleep 3
    rm -f "$SETTINGS"/TRUEALPHA1-*.SET
    open -a "$SDK_DIR/bin/ConnectIQ.app"
    sleep 10
    ("$SDK_DIR/bin/monkeydo" "bin/TrueAlpha1-$DEVICE.prg" "$DEVICE" >/dev/null 2>&1 &)
    sleep "$WAIT"
    osascript -e "tell application \"System Events\" to tell process \"simulator\" to click menu item \"$LAYOUT\" of menu 1 of menu item \"Layout\" of menu 1 of menu bar item \"Data Fields\" of menu bar 1"
    sleep 2
    raw="$(mktemp -d)/raw.png"
    capture "$raw"
    [[ -f "$raw" ]] || { echo "capture failed for $state (is the desktop locked?)" >&2; exit 1; }
    python3 scripts/crop_shot.py "$raw" "$OUT/$DEVICE-L-$state.png" 300 $([[ $SHAPE == round ]] && echo round)
    echo "$OUT/$DEVICE-L-$state.png"
done
