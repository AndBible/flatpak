#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 4 ]]; then
    printf 'Usage: %s TAG URL SHA256 WORKDIR\n' "$0" >&2
    exit 2
fi
src=$(cd -- "$(dirname -- "$0")/.." && pwd)
app=org.andbible.AndBible
tag=$1 url=$2 sha=$3 work=$4
expected="https://github.com/AndBible/and-bible/releases/download/$tag/andbible-desktop-$tag-linux-x64.tar.gz"
if [[ ! $tag =~ ^production-[0-9]{1,10}$ || $url != "$expected" || ! $sha =~ ^[a-f0-9]{64}$ ]]; then
    printf 'Invalid production tag, download URL or SHA-256 digest\n' >&2
    exit 1
fi
mkdir -p -- "$work"
if [[ -n $(find "$work" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
    printf 'Work directory must be empty: %s\n' "$work" >&2
    exit 1
fi

for name in "$app.desktop" "$app.metainfo.xml"; do
    if [[ -n ${PREPARE_METADATA_DIR:-} ]]; then
        cp -- "$PREPARE_METADATA_DIR/$name" "$work/$name"
    else
        curl --fail --silent --show-error --retry 2 --max-time 60 \
            "https://raw.githubusercontent.com/AndBible/and-bible/$tag/desktopApp/packaging/linux/$name" \
            -o "$work/$name"
    fi
done

python3 -I - "$work" "$app" "$tag" <<'PY'
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

work, app, tag = sys.argv[1:]
work = Path(work)
release = ET.parse(work / f'{app}.metainfo.xml').find('./releases/release')
version = release.get('version', '') if release is not None else ''
if not re.fullmatch(r'[0-9]+\.[0-9]+\.' + tag.removeprefix('production-'), version):
    sys.exit(f'Metainfo version {version!r} does not match {tag}')

path = work / f'{app}.desktop'
text = path.read_text(encoding='utf-8')
for key, value in {'Exec': 'andbible %F', 'Icon': app}.items():
    text, count = re.subn(rf'^{key}=.*$', f'{key}={value}', text, flags=re.MULTILINE)
    if count != 1:
        sys.exit(f'Expected exactly one {key} entry in the desktop file')
path.write_text(text, encoding='utf-8')
(work / 'version.txt').write_text(version + '\n', encoding='ascii')
PY

sed -e "s|@ASSET_URL@|$url|g" -e "s|@SHA256@|$sha|g" "$src/$app.yml.in" > "$work/$app.yml"
cp -- "$src/andbible.sh" "$src/relocate-classpath.sh" "$work/"
