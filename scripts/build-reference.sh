#!/usr/bin/env bash
# Build OpenOBEX + ObexFTP locally, without installing them system-wide.
# This reference build is used only to validate the protocol against the phone.
set -euo pipefail

WORK="${WORK:-${TMPDIR:-/tmp}/n73-ref}"
PREFIX="${PREFIX:-$WORK/prefix}"
SRC="$WORK/src"
BUILD="$WORK/build"
CMAKE="${CMAKE:-cmake}"

mkdir -p "$SRC" "$BUILD" "$PREFIX"

fetch() { # url destination
    [ -d "$2" ] || { echo "==> $1"; curl -sL --fail --max-time 180 "$1" | tar xz -C "$SRC"; }
}

fetch "https://downloads.sourceforge.net/openobex/openobex-1.7.2-Source.tar.gz" \
      "$SRC/openobex-1.7.2-Source"
fetch "https://downloads.sourceforge.net/openobex/obexftp-0.24.2-Source.tar.gz" \
      "$SRC/obexftp-0.24.2-Source"

# obexftp: remove swig/doc/fuse, which the CLI does not need
rm -rf "$SRC/obexftp-cli"
cp -r "$SRC/obexftp-0.24.2-Source" "$SRC/obexftp-cli"
sed -i 's|^add_subdirectory ( swig )|# add_subdirectory ( swig )|;
        s|^add_subdirectory ( doc )|# add_subdirectory ( doc )|;
        s|^add_subdirectory ( fuse )|# add_subdirectory ( fuse )|' \
    "$SRC/obexftp-cli/CMakeLists.txt"

echo "==> OpenOBEX"
"$CMAKE" -S "$SRC/openobex-1.7.2-Source" -B "$BUILD/openobex" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DBUILD_DOCUMENTATION=OFF \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" >/dev/null
"$CMAKE" --build "$BUILD/openobex" -j"$(nproc)" >/dev/null
# DESTDIR keeps OpenOBEX's udev rule out of /usr
DESTDIR="$WORK/stage" "$CMAKE" --install "$BUILD/openobex" >/dev/null
cp -a "$WORK/stage$PREFIX/." "$PREFIX/"

echo "==> ObexFTP"
"$CMAKE" -S "$SRC/obexftp-cli" -B "$BUILD/obexftp" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PREFIX_PATH="$PREFIX" -DCMAKE_INSTALL_PREFIX="$PREFIX" >/dev/null
"$CMAKE" --build "$BUILD/obexftp" -j"$(nproc)" >/dev/null
DESTDIR="$WORK/stage" "$CMAKE" --install "$BUILD/obexftp" >/dev/null
cp -a "$WORK/stage$PREFIX/." "$PREFIX/"

echo
echo "Done: $PREFIX/bin/obexftp"
LD_LIBRARY_PATH="$PREFIX/lib" "$PREFIX/bin/obexftp" --version
echo
echo "Next:"
echo "  export LD_LIBRARY_PATH=$PREFIX/lib"
echo "  $PREFIX/bin/obexftp -u"
