#!/usr/bin/env bash
# Verify that the release workflow of AndBible/and-bible built this tarball from this tag. The digest that GitHub lists
# comes from the same release as the file, so it does not prove that. The build must use the same digest afterwards.
# gh needs a token, but no permission: the attestations are public.
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }
if [[ $# != 3 ]]; then
    printf 'Usage: %s TAG URL SHA256\n' "$0" >&2
    exit 2
fi
tag=$1 url=$2 sha=$3
expected="https://github.com/AndBible/and-bible/releases/download/$tag/andbible-desktop-$tag-linux-x64.tar.gz"
if [[ ! $tag =~ ^production-[0-9]{1,10}$ || $url != "$expected" || ! $sha =~ ^[a-f0-9]{64}$ ]]; then
    fail 'Invalid production tag, download URL or SHA-256 digest'
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
tarball=$work/source.tar.gz
curl --fail --location --proto =https --retry 3 --silent --show-error --output "$tarball" "$url" \
    || fail "$tag: the download failed"
printf '%s  %s\n' "$sha" "$tarball" | sha256sum --check --status || fail "$tag: SHA-256 mismatch"
gh attestation verify "$tarball" --repo AndBible/and-bible \
    --signer-workflow AndBible/and-bible/.github/workflows/desktop.yml --source-ref "refs/tags/$tag" \
    || fail "$tag: no valid build attestation"
printf 'Verified the build attestation of %s, SHA-256 %s\n' "$tag" "$sha"
