#!/usr/bin/env bash
# fix_ncexplorer_proj.sh: repair the pyproj / Rasterio PROJ library conflict
# in a locally built NCExplorer macOS app (PyInstaller bundle made by build.py).
#
# ADVANCED TROUBLESHOOTING WORKAROUND. This is not a guaranteed fix, and it
# does not replace a correctly packaged NCExplorer release. Read this file
# before you run it.
#
# You should not need it. Since build.py grew
# repair_vendored_library_collisions(), every build re-pins each wheel's
# binaries to its own bundled libraries before signing, and does it for all of
# them rather than for PROJ alone. Run on such a build this script reports
# nothing to change and exits without touching the app. It is kept for an .app
# that was built before that, or that came from somewhere else.
#
# Background
#   pyproj and Rasterio each ship their own private copy of the PROJ library.
#   Both copies can have the same file name (for example
#   libproj.25.9.8.1.dylib), but they export different symbol names: pyproj's
#   exports proj_context_create, while Rasterio's exports internal_-prefixed
#   names that Rasterio's GDAL expects. If a package loads the other package's
#   copy, startup fails with errors such as
#     Symbol not found: _proj_context_create   (pyproj got Rasterio's copy)
#     Symbol not found: _internal_geod_init    (Rasterio's GDAL got pyproj's copy)
#
# What it does
#   1. Checks that the app has the layout this script was written for.
#   2. Lists every PROJ reference inside the app's pyproj and rasterio folders
#      that does not point at that package's own copy. If there are none, it
#      stops and changes nothing.
#   3. Copies the whole app to <name>-backup.app, unless that backup already
#      exists (an existing backup is never overwritten).
#   4. Re-points each of those references at the same package's own copy
#      (install_name_tool -change). No library is deleted, renamed or replaced.
#   5. Re-signs the changed files and then the app with an ad-hoc signature
#      (inside-out, as build.py does), and verifies the signature.
#
# What it never does
#   Use sudo, touch anything outside the .app you name (apart from creating the
#   backup next to it), touch your NetCDF files or other data, or delete files.
#
# Ad-hoc signing is suitable only for running the app on this Mac. It is not
# a substitute for Developer ID signing and notarization of a public release.
#
# Requirements
#   macOS, plus the Xcode Command Line Tools (otool, install_name_tool and
#   python3 3.8 or newer). Install them with:  xcode-select --install
#   codesign and ditto are part of macOS.
#   Free disk space for one extra copy of the app (the backup).
#
# Usage (from the NCExplorer project folder)
#   bash scripts/fix_ncexplorer_proj.sh                    # repairs dist/NCExplorer.app
#   bash scripts/fix_ncexplorer_proj.sh path/to/NCExplorer.app
#   bash scripts/fix_ncexplorer_proj.sh --check [path]     # report only, change nothing
#
# Written for NCExplorer 1.0.0 macOS builds (Python 3.13, pyproj and Rasterio
# wheels bundling PROJ 9.8.1, PyInstaller layout Contents/Frameworks/<package>/
# __dot__dylibs). On any other layout it stops without changing anything.
#
# Source: https://github.com/ManishShivach/NCExplorer  License: MIT

set -euo pipefail

usage() {
  sed -n '/^# Usage/,/^# Written/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
}

die() { echo "ERROR: $*" >&2; exit 1; }

CHECK_ONLY=0
APP=''
while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --check) CHECK_ONLY=1 ;;
    -*) die "Unknown option: $1 (see --help)" ;;
    *) [[ -z "$APP" ]] || die 'Give at most one app path.'; APP="$1" ;;
  esac
  shift
done
APP="${APP:-dist/NCExplorer.app}"

# Strip trailing slashes, so "NCExplorer.app/" cannot put the backup inside
# the bundle itself.
while [[ "$APP" == */ && "$APP" != / ]]; do APP="${APP%/}"; done

[[ "$(uname -s)" == 'Darwin' ]] || die 'This repair only applies to macOS.'
[[ $EUID -ne 0 ]] || die 'Do not run this script with sudo or as root.'

for tool in python3 otool install_name_tool codesign ditto; do
  command -v "$tool" >/dev/null 2>&1 || die "Missing command: $tool. Install the Xcode Command Line Tools with: xcode-select --install"
done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null \
  || die 'python3 3.8 or newer is required (it comes with the Xcode Command Line Tools).'

[[ "$APP" == *.app ]] || die "Not an .app bundle: $APP"
[[ -d "$APP/Contents/Frameworks" ]] || die "Not a PyInstaller macOS app (no Contents/Frameworks): $APP"
case "$(basename "$APP")" in
  *-backup.app) die "Refusing to modify a backup copy: $APP. Run the script on the app itself." ;;
esac
[[ -w "$APP/Contents/Frameworks" ]] \
  || die "You do not have permission to change $APP. Do not use sudo; copy the app to a folder you own and run the script on that copy."

BACKUP="${APP%.app}-backup.app"

# The Python part only reads load commands (otool -L) in "plan" mode, and in
# "apply" mode changes nothing but the references it listed in "plan" mode.
read -r -d '' PY_CODE <<'PY' || true
import os, re, subprocess, sys
from pathlib import Path

mode, app = sys.argv[1], Path(sys.argv[2])
fw = app / 'Contents' / 'Frameworks'
PACKAGES = ('pyproj', 'rasterio')
PROJ_NAME = re.compile(r'(?:^|/)libproj\.[^/]+\.dylib$')


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout


def layout_error(message):
    print('ERROR: ' + message, file=sys.stderr)
    print('This app does not have the layout this script was written for. Nothing was changed.', file=sys.stderr)
    sys.exit(2)


def own_proj(package):
    libdir = fw / package / '__dot__dylibs'
    if not libdir.is_dir():
        layout_error('Missing folder: {}'.format(libdir))
    found = sorted(p for p in libdir.glob('libproj.*.dylib') if p.is_file() and not p.is_symlink())
    if len(found) != 1:
        layout_error('Expected exactly one PROJ library in {}, found {}'.format(libdir, [p.name for p in found]))
    return found[0]


def proj_refs(binary):
    try:
        out = run('otool', '-L', str(binary))
    except subprocess.CalledProcessError:
        return []  # not a Mach-O file
    refs = []
    for line in out.splitlines()[1:]:
        dep = line.strip().split(' (compatibility version', 1)[0].strip()
        if PROJ_NAME.search(dep) and dep not in refs:
            refs.append(dep)
    return refs


changes, pinned, warnings = [], 0, 0
for package in PACKAGES:
    own = own_proj(package)
    for binary in sorted(fw.joinpath(package).rglob('*')):
        if binary == own or binary.is_symlink() or not binary.is_file() or binary.suffix not in ('.so', '.dylib'):
            continue
        wanted = '@loader_path/' + Path(os.path.relpath(own, binary.parent)).as_posix()
        for dep in proj_refs(binary):
            if dep == wanted:
                pinned += 1
            elif Path(dep).name != own.name:
                warnings += 1
                print('WARNING: {} refers to a different PROJ version ({}); left unchanged.'.format(binary.relative_to(fw), dep))
            else:
                changes.append((package, binary, dep, wanted))

not_writable = sorted({str(b.relative_to(fw)) for _, b, _, _ in changes if not os.access(str(b), os.W_OK)})
if not_writable:
    print('ERROR: these files need changing but are not writable: {}'.format(', '.join(not_writable)), file=sys.stderr)
    print('Nothing was changed. Do not use sudo; make a copy of the app you own and run the script on that copy.', file=sys.stderr)
    sys.exit(3)

if mode == 'plan':
    print('PROJ references already pointing at their own package copy: {}'.format(pinned))
    if not changes:
        print('References that need re-pointing: 0')
        sys.exit(0)
    print('References that need re-pointing: {}'.format(len(changes)))
    for package, binary, dep, wanted in changes:
        print('  {}\n      {}  ->  {}'.format(binary.relative_to(fw), dep, wanted))
    sys.exit(10)

if mode == 'apply':
    changed = []
    for package, binary, dep, wanted in changes:
        run('install_name_tool', '-change', dep, wanted, str(binary))
        print('  UPDATED {}: {} -> {}'.format(binary.relative_to(fw), dep, wanted))
        if binary not in changed:
            changed.append(binary)
    for binary in changed:
        run('codesign', '--force', '--sign', '-', str(binary))
    print('Updated {} reference(s) in {} file(s) and re-signed those files.'.format(len(changes), len(changed)))
    sys.exit(0)

sys.exit('unknown mode: ' + mode)
PY

echo "NCExplorer PROJ repair: $APP"
echo
set +e
python3 -c "$PY_CODE" plan "$APP"
status=$?
set -e
case $status in
  0)
    echo
    echo 'Nothing to change: pyproj and Rasterio already use their own PROJ copies in this app.'
    echo 'No backup was made and the app was not modified.'
    echo 'If NCExplorer still fails to start, the cause is something this script does not fix.'
    echo 'Please report it: https://github.com/ManishShivach/NCExplorer/issues'
    exit 0 ;;
  10) ;;  # changes needed
  *) exit "$status" ;;
esac

if [[ $CHECK_ONLY -eq 1 ]]; then
  echo
  echo '--check: nothing was changed. Run again without --check to apply.'
  exit 0
fi

echo
if [[ -e "$BACKUP" ]]; then
  echo "Backup already exists; leaving it unchanged: $BACKUP"
else
  echo "Creating backup: $BACKUP"
  ditto "$APP" "$BACKUP"
fi

echo
echo 'Re-pointing references:'
python3 -c "$PY_CODE" apply "$APP"

# The changed files are already re-signed; sealing the bundle last keeps its
# signature consistent with them. Ad-hoc: valid for this Mac only.
echo
echo 'Re-signing the app (ad hoc, for local use only)...'
codesign --force --sign - "$APP"
if ! codesign --verify --deep --strict --verbose=2 "$APP"; then
  echo "ERROR: signature verification failed. Your backup is at: $BACKUP" >&2
  exit 1
fi

echo
echo 'Checking the result:'
set +e
python3 -c "$PY_CODE" plan "$APP"
status=$?
set -e
[[ $status -eq 0 ]] || die 'Some references still point at the wrong PROJ copy. Your backup is at: '"$BACKUP"

cat <<EOF

Done. Now test it. Start NCExplorer from Terminal so that any error is shown:

  "$APP/Contents/MacOS/NCExplorer"

Then open a NetCDF file, change the map projection, and add a GeoTIFF or
shapefile layer. If the app works, keep using it. The backup is not needed by
the app; delete it yourself when you no longer want it.

To undo, quit NCExplorer and put the backup back in place, for example:
  mv "$APP" "${APP%.app}-repaired.app" && mv "$BACKUP" "$APP"
EOF
