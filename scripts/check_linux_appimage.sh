#!/usr/bin/env bash
#
# Check that an NCExplorer AppImage works on this machine: that it starts, that
# it can use the CDO inside it, and that the main window opens.
#
# Run it somewhere the app was *not* built. A path that still points at the
# build machine only shows up there.
#
# Needs xvfb-run and ImageMagick's import. Saves a picture of the window.
#
# Usage: scripts/check_linux_appimage.sh NCExplorer.AppImage screenshot.png

set -euo pipefail
[ $# -eq 2 ] || { echo "Usage: $0 APPIMAGE SCREENSHOT.png" >&2; exit 2; }

appimage="$(readlink -f "$1")"
screenshot="$(readlink -f "$2")"

# Unpacked rather than run directly, because containers cannot mount one.
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
cd "$work"
chmod +x "$appimage"
"$appimage" --appimage-extract >/dev/null
app="$work/squashfs-root/AppRun"

"$app" --version
"$app" --self-check

# A library path like the one `module load` leaves behind must not reach CDO.
mkdir decoy
for lib in libnetcdf.so.22 libproj.so.25 libstdc++.so.6; do echo broken > "decoy/$lib"; done
bundled="$work/squashfs-root/usr/lib/NCExplorer/cdo_bundle/cdo"
LD_LIBRARY_PATH="$work/decoy" "$bundled" --version >/dev/null 2>&1 \
  || { echo "The bundled CDO picks libraries up from LD_LIBRARY_PATH" >&2; exit 1; }

"$app" --check-cdo | tee check-cdo.log
grep -q "cdo_bundle/cdo" check-cdo.log \
  || { echo "The app is not using its bundled CDO" >&2; exit 1; }

# main.py logs this line once the window is up.
cat > window.sh <<'INNER'
"$1" --no-splash > app.log 2>&1 &
pid=$!
for _ in $(seq 120); do
  grep -q "Starting event loop" app.log && break
  kill -0 "$pid" 2>/dev/null || break
  sleep 1
done
sleep 5
import -window root "$2"
if grep -q "Starting event loop" app.log && kill -0 "$pid" 2>/dev/null; then ok=0; else ok=1; fi
kill "$pid" 2>/dev/null
exit "$ok"
INNER
status=0
xvfb-run -a -s "-screen 0 1600x1000x24" bash window.sh "$app" "$screenshot" || status=$?
cat app.log
[ "$status" -eq 0 ] || { echo "The main window did not open" >&2; exit 1; }
echo "The main window opened"
