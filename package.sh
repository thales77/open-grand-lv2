#!/bin/bash
# Build and test the archives of a release, for the machine it runs on (arm64 or x86_64):
#   ./package.sh [cpu]      (default cortex-a72, for Pi 4 and Pi 5, or x86-64-v2)
# Zynthian's package catalog unpacks open-grand-lv2-<arch>.tar.gz straight into its plugin folder, so that
# archive holds only the bundle. install.sh also uses open-grand-check-<arch>.tar.gz, the test program.
set -euo pipefail
cd "$(dirname "$0")"
case "$(uname -m)" in
    aarch64) ARCH=arm64; BASE=cortex-a72 ;;
    x86_64) ARCH=x86_64; BASE=x86-64-v2 ;;
    *) echo "Unsupported machine: $(uname -m)" >&2; exit 1 ;;
esac
CPU=${1:-$BASE}
BUILD=build/package-$CPU
NAME=open-grand-lv2-$ARCH.tar.gz
CHECK=open-grand-check-$ARCH.tar.gz
nice cmake -S . -B "$BUILD" -DOPEN_GRAND_CPU="$CPU" -DCMAKE_CXX_STANDARD_LIBRARIES="-static-libstdc++ -static-libgcc" >/dev/null
nice cmake --build "$BUILD" -j3
(cd "$BUILD" && nice ctest --output-on-failure -j2)
cp "$BUILD/host" "$BUILD/check"
strip "$BUILD/check"
tar czf "$BUILD/$NAME" --owner=0 --group=0 -C "$BUILD" open-grand.lv2
tar czf "$BUILD/$CHECK" --owner=0 --group=0 -C "$BUILD" check
(cd "$BUILD" && for f in "$NAME" "$CHECK"; do sha256sum "$f" > "$f.sha256"; done)
echo "$BUILD/$NAME"
