#!/bin/bash
# Build on the Zynthian and install the plugin. Run from the laptop:
#   ./deploy.sh [host]          (default host: root@zynthian.local)
# The first install shows up after: systemctl restart zynthian
set -euo pipefail
HOST="${1:-root@zynthian.local}"
cd "$(dirname "$0")"
rsync -a --delete --exclude build --exclude demo --exclude .git ./ "$HOST":/root/open-grand-lv2/
ssh "$HOST" 'set -e
cd /root/open-grand-lv2
nice cmake -S . -B build >/dev/null
nice cmake --build build -j3
nice ./build/host build/open-grand.lv2 test
LV2=/zynthian/zynthian-plugins/lv2
if [ -d $LV2/open-grand.lv2 ]; then
    # Swap by rename, so a running copy keeps its old file.
    rm -rf $LV2/.open-grand.new $LV2/.open-grand.old
    cp -r build/open-grand.lv2 $LV2/.open-grand.new
    mv $LV2/open-grand.lv2 $LV2/.open-grand.old
    mv $LV2/.open-grand.new $LV2/open-grand.lv2
    rm -rf $LV2/.open-grand.old
    echo "Updated. Remove and re-add the chain (or restart zynthian) to load it."
else
    source /zynthian/config/zynthian_envars.sh
    stage=$(mktemp -d)
    cp -r build/open-grand.lv2 "$stage"/
    cp /zynthian/config/engine_config.json /zynthian/config/engine_config.json.bak-open-grand
    cd /zynthian/zynthian-ui/zyngine
    python3 - "$stage" <<PY
import sys
sys.path.insert(0, ".")
import zynthian_lv2 as z
z.get_engines()
error = z.add_engine(sys.argv[1])
if error:
    sys.exit(error)
z.engines["JV/Open Grand"]["CAT"] = "Piano"
z.save_engines()
z.generate_plugin_presets_cache("urn:open-grand-lv2:piano", False)
PY
    rm -rf "$stage"
    echo "Installed. Run: systemctl restart zynthian"
fi'
