#!/bin/bash
# For development: build this checkout on a Zynthian and install it there.
#   ./deploy.sh [host]          (default host: root@zynthian.local)
set -euo pipefail
HOST="${1:-root@zynthian.local}"
cd "$(dirname "$0")"
rsync -a --delete --exclude build --exclude demo --exclude .git ./ "$HOST":/root/open-grand-lv2/
ssh "$HOST" 'cd /root/open-grand-lv2 && ./package.sh native && ./install.sh build/package-native/open-grand-lv2-aarch64.tar.gz'
