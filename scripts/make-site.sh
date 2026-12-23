#!/usr/bin/env bash
# Modified by the AndBible project (Apache-2.0); credits in https://github.com/AndBible/flatpak#credits-and-licence
# Publish only the selected app commit and the newly generated repository metadata.
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# == 4 ]] || fail "Usage: $0 OSTREE_REPO SITE_DIR TAG VERSION"
src=$(cd -- "$(dirname -- "$0")/.." && pwd)
app=org.andbible.AndBible
ref=app/$app/x86_64/stable
build_repo=$(realpath -- "$1")
site=$2 tag=$3 version=$4
url=${FLATPAK_REPO_URL:-https://flatpak.andbible.org}
url=${url%/}
public=${PUBLIC_KEY_FILE:-$src/keys/andbible-flatpak.asc}
max_mb=${SITE_MAX_MB:-900}
[[ $tag =~ ^production-([0-9]{1,10})$ ]] || fail 'Expected a production tag'
[[ $version =~ ^[0-9]+\.[0-9]+\.${BASH_REMATCH[1]}$ ]] || fail 'Version does not match the tag'
[[ $url =~ ^(https://[a-zA-Z0-9.-]+|http://127\.0\.0\.1)(:[0-9]+)?(/[a-zA-Z0-9._/-]+)?$ ]] || fail 'Invalid site URL'
[[ $max_mb =~ ^(0|[1-9][0-9]{0,5})$ ]] || fail 'Invalid site size limit in MB'
[[ -n ${GNUPGHOME:-} && -d $GNUPGHOME ]] || fail 'GNUPGHOME must point to the signing keyring'
[[ -s $public ]] || fail 'The repository public key is missing'
[[ ! -e $site && ! -L $site ]] || fail 'Site destination already exists'

# Require exactly one public primary key. Always export the public key from GnuPG,
# never copy the input directly into the site, even when it came from keys/.
public_info=$(gpg --batch --with-colons --show-keys -- "$public") || fail 'Cannot read the repository public key'
key=$(awk -F: '
    $1 == "pub" { count++; primary=1 }
    $1 == "sec" || $1 == "ssb" { bad=1 }
    $1 == "fpr" && primary { key=$10; primary=0 }
    END { if (count != 1 || bad || !key) exit 1; print key }
' <<< "$public_info") || fail 'Expected exactly one repository public key, not secret material'
secret_info=$(gpg --batch --with-colons --list-secret-keys)
secret=$(awk -F: '
    $1 == "sec" { count++; primary=1 }
    $1 == "fpr" && primary { key=$10; primary=0 }
    END { if (count == 1) print key }
' <<< "$secret_info")
[[ -n $secret && $secret == "$key" ]] || fail 'The secret signing key does not match the committed public key'

# Stage next to the destination and leave no partial site on failure.
mkdir -p -- "$(dirname -- "$site")"
staging=$(mktemp -d -- "$(dirname -- "$site")/.flatpak-site.XXXXXXXX")
trap 'rm -rf -- "$staging"' EXIT
repo=$staging/repo
ostree --repo="$repo" init --mode=archive
ostree --repo="$repo" pull-local --depth=0 "$build_repo" "$ref"
commit=$(ostree --repo="$repo" rev-parse "$ref")
flatpak build-sign --gpg-sign="$key" --gpg-homedir="$GNUPGHOME" --arch=x86_64 "$repo" "$app" stable
ostree --repo="$repo" show --list-detached-metadata-keys "$commit" | grep -Fx 'ostree.gpgsigs'
flatpak build-update-repo --gpg-sign="$key" --gpg-homedir="$GNUPGHOME" \
    --title=AndBible --comment='Official AndBible Flatpak repository' \
    --description='The AndBible desktop application for Linux.' --homepage=https://andbible.org \
    --icon="$url/icon.png" --default-branch=stable "$repo"
ostree --repo="$repo" fsck --quiet
rm -rf -- "$repo/tmp/cache"
rm -f -- "$repo/.lock"

ostree --repo="$repo" cat "$ref" "/files/share/icons/hicolor/512x512/apps/$app.png" > "$staging/icon.png"
gpg --batch --export "$key" > "$staging/andbible-flatpak.gpg"
gpg_key=$(base64 --wrap=0 < "$staging/andbible-flatpak.gpg")
fingerprint=$(printf '%s' "$key" | sed 's/..../& /g; s/ $//')
expand() {
    sed -e "s|@FLATPAK_REPO_URL@|$url|g" -e "s|@GPG_KEY@|$gpg_key|g" \
        -e "s|@FINGERPRINT@|$fingerprint|g" -e "s|@VERSION@|$version|g" "$1" > "$2"
    if grep -Eq '@[A-Z_]+@' "$2"; then fail "Unexpanded placeholder in $1"; fi
}
expand "$src/andbible.flatpakref.in" "$staging/andbible.flatpakref"
expand "$src/andbible.flatpakrepo.in" "$staging/andbible.flatpakrepo"
expand "$src/site/index.html.in" "$staging/index.html"
printf '%s\n' "$tag" > "$staging/version.txt"
for path in icon.png andbible-flatpak.gpg repo/summary repo/summary.sig; do
    [[ -s $staging/$path ]] || fail "Missing site file: $path"
done
[[ -z $(find "$staging" -type l -print -quit) ]] || fail 'The site must not contain symbolic links'
bytes=$(du -sb -- "$staging" | cut -f1)
(( bytes <= max_mb * 1000000 )) || fail "Site size ($bytes bytes) exceeds $max_mb MB"
chmod -R a+rX -- "$staging"
mv -T -- "$staging" "$site"
printf 'Site for AndBible %s (commit %s): %s bytes\n' "$version" "$commit" "$bytes"
