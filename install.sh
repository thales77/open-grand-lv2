#!/bin/bash
# Install, update or remove Open Grand on a Zynthian. Paste this into the Terminal
# page of Zynthian's web configuration, or run it over SSH:
#
#   curl -fsSL https://raw.githubusercontent.com/thales77/open-grand-lv2/main/install.sh | bash
#
# Add "-s uninstall" after bash to remove it again.
# "install.sh file.tar.gz" installs a local package made by package.sh.
set -eo pipefail

RELEASE=https://github.com/thales77/open-grand-lv2/releases/latest/download
PACKAGE=open-grand-lv2-arm64.tar.gz
CHECK=open-grand-check-arm64.tar.gz
KEY="JV/Open Grand"
URI=urn:open-grand-lv2:piano
LV2=/zynthian/zynthian-plugins/lv2
BUNDLE=$LV2/open-grand.lv2
BACKUP=/root/open-grand-backup

fail() { echo "Error: $*" >&2; exit 1; }

# Run Python with Zynthian's own plugin registry loaded as z.
registry() {
    local python=/zynthian/venv/bin/python3
    [ -x "$python" ] || python=python3
    (cd /zynthian/zynthian-ui/zyngine && "$python" -c "
import sys
sys.path.insert(0, '.')
import zynthian_lv2 as z
key, uri, stage = sys.argv[1:]
z.get_engines()
$1" "$KEY" "$URI" "${2:-}")
}

restart() {
    echo
    echo "Zynthian must restart before it sees the change."
    echo "Unsaved changes are lost, so save your snapshot first."
    local answer=
    # Under "curl | bash" stdin is this script, so ask the terminal itself.
    if { true </dev/tty; } 2>/dev/null; then
        read -r -p "Restart Zynthian now? [y/N] " answer </dev/tty || true
    fi
    case "$answer" in
        [yY]*) systemctl restart zynthian; echo "Restarting." ;;
        *) echo "Restart it later from the Admin menu, or with: systemctl restart zynthian" ;;
    esac
}

install() {
    work=$(mktemp -d)
    trap 'rm -rf "$work" "$LV2/.open-grand.new"' EXIT
    if [ -n "$1" ]; then
        cp "$1" "$work/$PACKAGE"
        cp "$(dirname "$1")/$CHECK" "$work/" 2>/dev/null || true
    else
        echo "Downloading Open Grand..."
        curl -fsSL -o "$work/$PACKAGE" "$RELEASE/$PACKAGE" || fail "the download failed. Is the Zynthian online?"
        curl -fsSL -o "$work/$PACKAGE.sha256" "$RELEASE/$PACKAGE.sha256" || fail "the checksum download failed"
        (cd "$work" && sha256sum --quiet -c "$PACKAGE.sha256") || fail "the download is damaged. Please try again"
    fi
    mkdir "$work/new"
    tar xzf "$work/$PACKAGE" -C "$work/new" --no-same-owner || fail "cannot unpack the download"
    # The test program has its own archive. Releases up to 0.4.0 have it in the package.
    if [ ! -f "$work/new/check" ]; then
        if [ ! -f "$work/$CHECK" ]; then
            curl -fsSL -o "$work/$CHECK" "$RELEASE/$CHECK" || fail "the download of the test program failed"
            curl -fsSL -o "$work/$CHECK.sha256" "$RELEASE/$CHECK.sha256" || fail "the checksum download failed"
            (cd "$work" && sha256sum --quiet -c "$CHECK.sha256") || fail "the download is damaged. Please try again"
        fi
        tar xzf "$work/$CHECK" -C "$work/new" --no-same-owner || fail "cannot unpack the test program"
    fi

    echo "Checking that it plays on this machine..."
    echo "0 144 60 100" > "$work/note.txt"
    "$work/new/check" "$work/new/open-grand.lv2" render "$work/note.txt" "$work/note.f32" 0.5 \
        && [ -n "$(tr -d '\0' < "$work/note.f32" | head -c 1)" ] \
        || fail "the plugin does not run here. Nothing was changed"

    mkdir -p "$BACKUP"
    cp /zynthian/config/engine_config.json "$BACKUP/" 2>/dev/null || true
    rm -rf "$LV2/.open-grand.new"
    cp -r "$work/new/open-grand.lv2" "$LV2/.open-grand.new"
    if [ -d "$BUNDLE" ]; then
        # Swap by rename, so a running copy keeps its old file.
        rm -rf "$BACKUP/open-grand.lv2"
        mv "$BUNDLE" "$BACKUP/"
        echo "Kept the previous version in $BACKUP"
    fi
    mv "$LV2/.open-grand.new" "$BUNDLE"

    echo "Registering it with Zynthian..."
    registry "
if key not in z.engines:
    error = z.add_engine(stage, force=True)
    if error or key not in z.engines:
        sys.exit(error or 'Zynthian did not accept the plugin')
    z.engines[key]['CAT'] = 'Piano'
    z.save_engines()
z.generate_plugin_presets_cache(uri)" "$work/new" || fail "could not register the plugin"
    echo
    echo "Open Grand is installed. Find it under Piano when you add an instrument chain."
    restart
}

uninstall() {
    [ -d "$BUNDLE" ] || fail "Open Grand is not installed"
    mkdir -p "$BACKUP"
    cp /zynthian/config/engine_config.json "$BACKUP/" 2>/dev/null || true
    registry "
if z.engines.pop(key, None):
    z.save_engines()" || fail "could not unregister the plugin"
    rm -rf "$BUNDLE" /zynthian/config/jalv/presets_Open_Grand.json
    echo "Open Grand is removed. Snapshots that use it will load without the piano."
    restart
}

# Everything runs from here, so a download cut short does nothing.
main() {
    [ "$(id -u)" = 0 ] || fail "please run this as root"
    [ -d "$LV2" ] || fail "this is not a Zynthian. See the README for other Linux systems"
    [ "$(uname -m)" = aarch64 ] || fail "this needs a 64-bit ZynthianOS"
    set +e; source /zynthian/config/zynthian_envars.sh; set -e
    case "${1:-}" in
        uninstall) uninstall ;;
        "" | *.tar.gz) install "${1:-}" ;;
        *) fail "unknown option: $1" ;;
    esac
}
main "$@"
