#!/usr/bin/env bash
# Simulator screenshots of the screen states of the field, with the real
# engine fed by the debug replay (source/ReplaySource.mc).
#
#   scripts/screenshots.sh <device> <round|rect> <state>...
#
# states: aer ana hrchg warmup artifacts gap  (replay scenarios 1 2 3 4 5 6)
#         bike, bike-ana, bike-artifacts, bike-warmup
#               the same replay scenarios (aer, ana, artifacts, warmup) with
#               the bike set forced on (metricsMode 2) and power from the
#               replay. The activity timer is started in the simulator
#               (Simulation > Activity Data > Start) and the capture waits
#               TIMER_WAIT s (default 135) so lap power and the lap alpha1
#               (first 120 s of a lap discarded) have values. Use them with
#               the Edge layouts: LAYOUT="2 Fields" ... (names of the
#               simulator's Data Fields > Layout menu for that device)
# env:    LAYOUT="1 Field"   the simulator's Data Fields > Layout item
#         WAIT=45            seconds to wait before the capture (the replay
#                            pre-roll takes about 20 s)
#         TIMER_WAIT=135     bike states: seconds between Start and capture
#         RAW_OUT=dir        also keep the full-size capture, named
#                            <device>-<layout>-<state>.png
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
USER_PROPS="$ROOT_DIR/resources/settings/properties.xml"
mkdir -p "$OUT"
cd "$ROOT_DIR"

scenario_of() {
    case "$1" in
        aer) echo 1 ;; ana) echo 2 ;; hrchg) echo 3 ;; warmup) echo 4 ;;
        artifacts) echo 5 ;; gap) echo 6 ;;
        bike) echo 1 ;; bike-ana) echo 2 ;; bike-artifacts) echo 5 ;;
        bike-warmup) echo 4 ;;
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
    if [[ "$state" == bike* ]]; then
        # Force the bike set (the simulator has no cycling profile); the
        # properties file is put back from a copy, not from git, so edits
        # that are not committed yet survive.
        cp "$USER_PROPS" "$USER_PROPS.bak"
        sed -i '' 's|<property id="metricsMode" type="number">[0-9]*</property>|<property id="metricsMode" type="number">2</property>|' "$USER_PROPS"
    fi
    scripts/build.sh "$DEVICE" >/dev/null
    git checkout -q -- "$PROPS"
    if [[ -f "$USER_PROPS.bak" ]]; then mv "$USER_PROPS.bak" "$USER_PROPS"; fi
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
    if [[ "$state" == bike* ]]; then
        # Start the activity timer: the data field only counts lap power and
        # lap alpha1 while it runs.
        osascript -e 'tell application "System Events" to tell process "simulator" to click menu item "Activity Data" of menu 1 of menu bar item "Simulation" of menu bar 1' >/dev/null
        sleep 2
        osascript <<'APPLE' >/dev/null
tell application "System Events" to tell process "simulator"
  repeat with w in windows
    try
      click button "Start" of w
      exit repeat
    end try
  end repeat
end tell
APPLE
        sleep "${TIMER_WAIT:-135}"
    fi
    osascript -e "tell application \"System Events\" to tell process \"simulator\" to click menu item \"$LAYOUT\" of menu 1 of menu item \"Layout\" of menu 1 of menu bar item \"Data Fields\" of menu bar 1"
    sleep 2
    raw="$(mktemp -d)/raw.png"
    # The first save dialog of a fresh simulator often misses its keystrokes;
    # a retry works.
    for _ in 1 2 3; do
        capture "$raw"
        [[ -f "$raw" ]] && break
        sleep 2
    done
    [[ -f "$raw" ]] || { echo "capture failed for $state (is the desktop locked?)" >&2; exit 1; }
    # RAW_OUT=dir keeps the full-size capture (store images).
    if [[ -n "${RAW_OUT:-}" ]]; then
        mkdir -p "$RAW_OUT"
        cp "$raw" "$RAW_OUT/$DEVICE-$(echo "$LAYOUT" | tr ' ' '_')-$state.png"
    fi
    shape_arg=()
    [[ $SHAPE == round ]] && shape_arg=(round)
    python3 scripts/crop_shot.py "$raw" "$OUT/$DEVICE-L-$state.png" 300 ${shape_arg[@]+"${shape_arg[@]}"}
    echo "$OUT/$DEVICE-L-$state.png"
done
