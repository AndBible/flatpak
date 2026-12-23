#!/usr/bin/env bash
# Modified by the AndBible project (Apache-2.0); credits in https://github.com/AndBible/flatpak#credits-and-licence
set -euo pipefail

if [[ $# != 2 ]]; then
    printf 'Usage: %s WORKDIR OSTREE_REPO\n' "$0" >&2
    exit 2
fi
work=$(realpath -- "$1")
repo=$(realpath -m -- "$2")
read -r -a extra <<< "${FLATPAK_BUILDER_ARGS:-}"
cd -- "$work"
flatpak-builder --force-clean --disable-rofiles-fuse --install-deps-from=flathub \
    --arch=x86_64 --repo="$repo" "${extra[@]}" builddir org.andbible.AndBible.yml
