#!/usr/bin/env bash
#
# Build a MAGICS-enabled CDO for NCExplorer to bundle. Linux x86_64 only.
#
# The counterpart of provision_cdo_macos.sh, and needed for the same reason:
# MAGICS is linked into CDO at compile time, and build.py bundles whatever CDO
# the build machine has.
#
# WHERE THE PARTS COME FROM
#
#   The libraries and the compiler come from conda-forge, because they are built
#   against glibc 2.17 and so run on any distribution from the last ten years.
#   Libraries from the build machine's own distribution would tie the app to
#   that distribution's age.
#
#   CDO itself is compiled here. conda-forge packages it too, but has no 2.6.3
#   (it goes from 2.6.1 to 2.6.5), and NCExplorer's operator catalog describes
#   2.6.3 exactly. Distribution packages are older still.
#
# Nothing here needs sudo. It writes to $PREFIX and $SRCDIR, both under your
# home directory. Re-running with a good build in place exits at once; pass
# --force to rebuild.
#
# Needs: conda, mamba or micromamba on PATH (or $CONDA, as on GitHub's
# machines), and curl.

set -euo pipefail

# --- pinned versions -------------------------------------------------------
# Must match provision_cdo_macos.sh: both platforms ship the same CDO.
CDO_VERSION="2.6.3"
CDO_SHA256="889ece29314b48cbf47ba14ab5f1779886f128767f6d22dfcc7fad1e62f2d017"
CDO_URLS=(
  "https://code.mpimet.mpg.de/attachments/download/30224/cdo-${CDO_VERSION}.tar.gz"
  "https://mirror.spack.io/_source-cache/archive/${CDO_SHA256:0:2}/${CDO_SHA256}.tar.gz"
)
# What `cdo --operators` lists on the macOS build.
CDO_OPERATORS=943

# The library versions CDO 2.6.3 is known to build with: the ones in the macOS
# build. gfortran is not optional — the NCL operators (uv2dv_cfd, uv2vr_cfd) are
# Fortran, and configure drops them without a word when it finds no compiler.
PACKAGES=(
  magics=4.16.0 eccodes=2.47.0 proj=9.8.1 libnetcdf=4.10.1 hdf5=2.1 fftw=3.3
  libaec libuuid
  gcc_linux-64=14 gxx_linux-64=14 gfortran_linux-64=14 sysroot_linux-64=2.17
  make
)

PREFIX="${CDO_MAGICS_PREFIX:-$HOME/.local/cdo-magics}"
SRCDIR="${CDO_MAGICS_SRC:-$HOME/.local/src}"
FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

say()  { printf '\033[1m==> %s\033[0m\n' "$*"; }
fail() { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(uname -sm)" = "Linux x86_64" ] || fail "Linux x86_64 only, this is $(uname -sm)."

# --- 0. already good? ------------------------------------------------------
if [ "$FORCE" -eq 0 ] && [ "$("$PREFIX/bin/cdo" --config has-magics 2>/dev/null || true)" = "yes" ]; then
  say "Already provisioned: $PREFIX/bin/cdo reports has-magics:yes"
  exit 0
fi

# --- 1. libraries and compiler ---------------------------------------------
CONDA_TOOL=""
for candidate in micromamba mamba conda "${CONDA:-/nonexistent}/bin/conda"; do
  if command -v "$candidate" >/dev/null; then CONDA_TOOL="$candidate"; break; fi
done
[ -n "$CONDA_TOOL" ] || fail "conda, mamba or micromamba is required.
       See https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html"

say "Installing libraries and compiler into $PREFIX"
"$CONDA_TOOL" create -y -p "$PREFIX" --override-channels -c conda-forge "${PACKAGES[@]}"

# --- 2. source -------------------------------------------------------------
mkdir -p "$SRCDIR"; cd "$SRCDIR"
tarball="cdo-${CDO_VERSION}.tar.gz"
if [ ! -f "$tarball" ]; then
  for url in "${CDO_URLS[@]}"; do
    say "Downloading $url"
    if curl -fsSL --retry 3 -o "$tarball.part" "$url"; then
      mv "$tarball.part" "$tarball"; break
    fi
  done
fi
[ -f "$tarball" ] || fail "Could not download CDO ${CDO_VERSION}."
say "Verifying checksum"
echo "${CDO_SHA256}  ${tarball}" | sha256sum -c - \
  || fail "Checksum mismatch — refusing to build. Delete $SRCDIR/$tarball and retry."

rm -rf "cdo-${CDO_VERSION}"
tar xzf "$tarball"
cd "cdo-${CDO_VERSION}"

# --- 3. configure and build ------------------------------------------------
# The same options as the macOS build. --with-fftw3 takes no path, so FFTW is
# found through CPPFLAGS and LDFLAGS.
say "Configuring"
triplet="$PREFIX/bin/x86_64-conda-linux-gnu"
PATH="$PREFIX/bin:$PATH" \
CC="$triplet-gcc" CXX="$triplet-g++" FC="$triplet-gfortran" F77="$triplet-gfortran" \
CPPFLAGS="-I$PREFIX/include" \
LDFLAGS="-L$PREFIX/lib -Wl,-rpath,$PREFIX/lib -Wl,-rpath-link,$PREFIX/lib" \
./configure \
  --prefix="$PREFIX" \
  --disable-openmp \
  --with-magics="$PREFIX" \
  --with-fftw3 \
  --with-eccodes="$PREFIX" \
  --with-netcdf="$PREFIX" \
  --with-hdf5="$PREFIX" \
  --with-proj="$PREFIX" \
  --with-szlib="$PREFIX" \
  > configure.log 2>&1 || { tail -40 configure.log; fail "configure failed — see $PWD/configure.log"; }

say "Compiling (this takes a while)"
PATH="$PREFIX/bin:$PATH" make -j"$(nproc)" > make.log 2>&1 \
  || { grep -m20 -iE "error|undefined" make.log; fail "build failed — see $PWD/make.log"; }
PATH="$PREFIX/bin:$PATH" make install > install.log 2>&1 \
  || { tail -20 install.log; fail "make install failed — see $PWD/install.log"; }

# --- 4. prove it -----------------------------------------------------------
say "Verifying"
cdo="$PREFIX/bin/cdo"
banner="$("$cdo" --version 2>&1)"
echo "$banner"

[ "$("$cdo" --config has-magics)" = "yes" ] || fail "built, but without MAGICS."
# --config has no key for FFTW3; the version banner does name it.
grep -q '^Features:.* fftw3' <<<"$banner" || fail "built, but without FFTW3."

operators="$("$cdo" --operators | wc -l)"
[ "$operators" -eq "$CDO_OPERATORS" ] \
  || fail "this CDO has $operators operators; the macOS build has $CDO_OPERATORS."

work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
"$cdo" -s -f nc -topo,r36x18 "$work/in.nc"
"$cdo" -s shaded,device=png "$work/in.nc" "$work/plot" >/dev/null 2>&1 || true
plot="$(find "$work" -name 'plot*' -type f | head -1)"
[ -n "$plot" ] || fail "no plot was produced — the Magics data may be missing."
# Judged by size because a broken plot is still written; a real one is tens of KB.
size="$(stat -c%s "$plot")"
[ "$size" -gt 5000 ] || fail "the test plot is only ${size} bytes."

say "Done: $cdo, $operators operators, test plot ${size} bytes"
echo "    build.py finds it there on its own: python build.py --require-magics"
