#!/usr/bin/env bash
# Modified by the AndBible project (Apache-2.0); credits in https://github.com/AndBible/flatpak#credits-and-licence
set -euo pipefail

if [[ $# != 2 || ! $2 =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    printf 'Usage: %s SITE_DIR VERSION\n' "$0" >&2
    exit 2
fi
site=$(realpath -- "$1")
version=$2
ref=org.andbible.AndBible/x86_64/stable
runtime=org.freedesktop.Platform/x86_64/26.08

# Reuse an installed runtime, but never install or modify anything in the caller's installation.
if ! flatpak info --system "$runtime" >/dev/null 2>&1 && flatpak info --user "$runtime" >/dev/null 2>&1; then
    export FLATPAK_SYSTEM_DIR=${FLATPAK_USER_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/flatpak}
fi
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
export HOME=$scratch/home
export XDG_DATA_HOME=$HOME/.local/share XDG_CONFIG_HOME=$HOME/.config XDG_CACHE_HOME=$HOME/.cache
export XDG_STATE_HOME=$HOME/.local/state FLATPAK_USER_DIR=$scratch/flatpak
mkdir -p -- "$HOME"

# Test the generated descriptor and its key against the staged repository, not the live site.
python3 -I - "$site" "$scratch" <<'PY'
import re
import sys
from pathlib import Path

site, scratch = map(Path, sys.argv[1:])
name = 'andbible.flatpakref'
text = (site / name).read_text()
text, count = re.subn(r'^Url=.*$', f'Url={(site / "repo").as_uri()}/', text, flags=re.MULTILINE)
if count != 1:
    sys.exit('Expected exactly one repository URL in the Flatpak ref')
(scratch / name).write_text(text)
PY
flatpak install --user -y --noninteractive --from "$scratch/andbible.flatpakref"

status=0
timeout --kill-after=5s 120s flatpak run --user --nosocket=x11 --nosocket=wayland \
    --unset-env=DISPLAY --unset-env=WAYLAND_DISPLAY "$ref" > "$scratch/startup.log" 2>&1 || status=$?
# On a headless runner AndBible is expected to exit after initialising the JVM and logging its version.
grep -F 'Startup: Version: ' "$scratch/startup.log" || true
if [[ $status != 0 && $status != 1 ]] || ! grep -Fxq "I/Startup: Version: $version" "$scratch/startup.log"; then
    tail -n 40 "$scratch/startup.log" >&2
    printf 'AndBible %s did not start as expected (status %s)\n' "$version" "$status" >&2
    exit 1
fi
flatpak uninstall --user -y --noninteractive "$ref"
printf 'Smoke test passed for AndBible %s.\n' "$version"
