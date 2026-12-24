#!/bin/bash
# Build and test the package that install.sh installs. Run it on a 64-bit Pi:
#   ./package.sh [cpu]      (default cortex-a72, which runs on both Pi 4 and Pi 5)
set -euo pipefail
cd "$(dirname "$0")"
CPU=${1:-cortex-a72}
BUILD=build/package-$CPU
NAME=open-grand-lv2-$(uname -m).tar.gz
nice cmake -S . -B "$BUILD" -DOPEN_GRAND_CPU="$CPU" -DCMAKE_CXX_STANDARD_LIBRARIES="-static-libstdc++ -static-libgcc" >/dev/null
nice cmake --build "$BUILD" -j3
(cd "$BUILD" && nice ctest --output-on-failure)
cp "$BUILD/host" "$BUILD/check"
strip "$BUILD/check"
tar czf "$BUILD/$NAME" --owner=0 --group=0 -C "$BUILD" open-grand.lv2 check
(cd "$BUILD" && sha256sum "$NAME" > "$NAME.sha256")
echo "$BUILD/$NAME"
