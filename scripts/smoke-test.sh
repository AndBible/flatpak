#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 || ! $2 =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    printf 'Usage: %s SITE_DIR VERSION\n' "$0" >&2
    exit 2
fi
site=$(realpath -- "$1")
version=$2
app=org.andbible.AndBible
ref=$app/x86_64/stable
if flatpak info --user "$ref" >/dev/null 2>&1; then
    printf 'Refusing to replace an already installed user copy of %s\n' "$app" >&2
    exit 1
fi
scratch=$(mktemp -d)
remote=andbible-smoke-${scratch##*.}
cleanup() {
    if [[ $(flatpak info --user --show-origin "$ref" 2>/dev/null) == "$remote" ]]; then
        flatpak uninstall --user -y --noninteractive "$ref" || true
    fi
    flatpak remote-delete --user "$remote" 2>/dev/null || true
    rm -rf -- "$scratch"
}
trap cleanup EXIT

# Test the generated descriptor and its key against the staged repository, not the live site.
python3 -I - "$site" "$scratch" "$remote" <<'PY'
import re
import sys
from pathlib import Path

site, scratch = map(Path, sys.argv[1:3])
remote = sys.argv[3]
name = 'andbible.flatpakref'
text = (site / name).read_text()
text = re.sub(r'^Url=.*$', f'Url={(site / "repo").as_uri()}/', text, flags=re.MULTILINE)
text = re.sub(r'^SuggestRemoteName=.*$', f'SuggestRemoteName={remote}', text, flags=re.MULTILINE)
(scratch / name).write_text(text)
PY
flatpak install --user -y --noninteractive --from "$scratch/andbible.flatpakref"
actual_remote=$(flatpak info --user --show-origin "$ref")
# Some Flatpak versions choose <app-id>-origin when installing from a .flatpakref.
remote=$actual_remote

status=0
timeout --kill-after=5s 120s flatpak run --user --nosocket=x11 --nosocket=wayland \
    --unset-env=DISPLAY --unset-env=WAYLAND_DISPLAY "$ref" > "$scratch/startup.log" 2>&1 || status=$?
# On a headless runner AndBible is expected to exit after initialising the JVM and logging its version.
grep -F 'Startup: Version: ' "$scratch/startup.log" || true
if [[ $status != 0 && $status != 1 ]] || ! grep -F 'Startup: Version: ' "$scratch/startup.log" | grep -Fq "Startup: Version: $version"; then
    tail -n 40 "$scratch/startup.log" >&2
    printf 'AndBible %s did not start as expected (status %s)\n' "$version" "$status" >&2
    exit 1
fi
flatpak uninstall --user -y --noninteractive "$ref"
flatpak remote-delete --user "$remote" 2>/dev/null || true
printf 'Smoke test passed for AndBible %s.\n' "$version"
