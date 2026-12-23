<!-- Modified by the AndBible project (Apache-2.0); credits in https://github.com/AndBible/flatpak#credits-and-licence -->

# AndBible Flatpak repository

This repository publishes the official x86-64 Flatpak of [AndBible](https://andbible.org), an offline Bible study app. It packages stable releases only.

```sh
flatpak install --user https://flatpak.andbible.org/andbible.flatpakref
flatpak run org.andbible.AndBible
flatpak update org.andbible.AndBible
flatpak uninstall org.andbible.AndBible
```

Flatpak offers to add Flathub for the Freedesktop 26.08 runtime if needed. AndBible updates through Flatpak rather than its own update checker. App data lives in `~/.var/app/org.andbible.AndBible/`. To move data from another package type, use AndBible's backup and restore.

For a few minutes after a publish, GitHub Pages caching may cause `flatpak update` to fail; wait a few minutes and retry.

## Sandbox permissions

- Network: download Bible modules and use optional sync.
- X11 and shared IPC: the packaged Java desktop UI.
- PulseAudio: text-to-speech.
- DRI device access: graphics for Compose and the embedded browser.
- `org.freedesktop.secrets`: the desktop keyring for sync credentials.

The manifest does not grant access to the home directory. File selection uses portals.

## Publishing

The release script in [AndBible/and-bible](https://github.com/AndBible/and-bible) dispatches `publish.yml` after the production tarball is published, when `FLATPAK_REPO_ENABLED` is `true`. A push to `main` can also republish; omit `tag` to select the highest production build number with a Linux x64 tarball. A first job, without the signing key, checks the tarball against the GitHub asset digest and requires its [build attestation](https://docs.github.com/actions/security-for-github-actions/using-artifact-attestations): the `desktop.yml` workflow of AndBible/and-bible must have built it from the release tag. A tarball added to a release in any other way is not published. If the check fails, nothing is built, signed or deployed, and the live site stays as it is.

Do not re-run an old or failed run once a newer release may be live; start a new run instead. A re-run uses the old workflow file, and re-running only the deploy job puts its old site back.

The next job builds from that same digest. It reads desktop metadata at that tag, builds and signs a fresh OSTree repository, installs it from the generated Flatpak ref, and checks startup before deploying to Pages. The repository retains only the current app build, with no static deltas, and the site must fit under 900 MB.

The `signing` environment must allow deployments only from `main`. Configure its secret as described in [the signing instructions](keys/README.md). Set the Pages source to GitHub Actions and the custom domain to `flatpak.andbible.org`. For the first publish use `force=true`, which skips the live version check before the domain and certificate are ready. Verify the live install before enabling the release-script switch.

`check.yml` is a daily backup; it dispatches the publisher only if the existing site is behind. If GitHub disables the schedule after 60 days without repository activity, re-enable it with:

```sh
gh workflow enable check.yml -R AndBible/flatpak
```

### Roll back

Before rolling back, pause pushes to `main` in this repository and turn off both automatic dispatches:

```sh
gh workflow disable check.yml -R AndBible/flatpak
gh variable set FLATPAK_REPO_ENABLED -R AndBible/and-bible --body false
```

Cancel any queued or running publishes so they do not republish the release being rolled back. Then dispatch the older tag with `force=true`, using the actual rollback tag in place of `production-1295`:

```sh
gh workflow run publish.yml -R AndBible/flatpak -f tag=production-1295 -f force=true
```

The job builds a new OSTree commit: redeploying an older Pages artifact instead will not roll back existing Flatpak installs. Manually dispatch `publish.yml` for the fixed production tag. Once it is live on Pages, resume normal pushes to `main` and turn both automatic dispatches back on:

```sh
gh workflow enable check.yml -R AndBible/flatpak
gh variable set FLATPAK_REPO_ENABLED -R AndBible/and-bible --body true
```

## Local build

Install Flatpak, Flatpak Builder, OSTree, GnuPG, Python 3, curl, desktop-file-utils and AppStream. To check the build attestation too, install the [GitHub CLI](https://cli.github.com) and log in with `gh auth login`. The smoke script uses a disposable Flatpak installation and app profile.

```sh
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
# Copy the tag, URL and sha256 values printed by this command:
python3 scripts/release_info.py select --force --site https://flatpak.andbible.org
scripts/verify-source.sh "$tag" "$url" "$sha256"
work=$(mktemp -d)
scripts/prepare.sh "$tag" "$url" "$sha256" "$work/build"
FLATPAK_BUILDER_ARGS=--user scripts/build.sh "$work/build" "$work/repo"
python3 -m unittest discover -s tests -v
```

To sign a local build, use a throwaway key. The private key never goes into the checkout. The `EXIT` trap below assumes a disposable shell and removes both keyring and build outputs when that shell exits.

```sh
export GNUPGHOME=$(mktemp -d)
trap 'gpgconf --kill all; rm -rf -- "$GNUPGHOME" "$work"' EXIT
gpg --batch --passphrase '' --quick-generate-key 'AndBible Flatpak TEST' rsa4096 sign never
gpg --batch --export > "$work/public.gpg"
version=$(<"$work/build/version.txt")
PUBLIC_KEY_FILE="$work/public.gpg" FLATPAK_REPO_URL=http://127.0.0.1:8765 \
  scripts/make-site.sh "$work/repo" "$work/site" "$tag" "$version"
scripts/smoke-test.sh "$work/site" "$version"
```

## Credits and licence

Thanks to [mcepl's AndBible Flatpak](https://github.com/mcepl/andbible-flatpak), which this packaging is adapted from, including the workaround for the Linux launcher that can crash when the kernel allocates small pipes. This packaging is licensed under the [Apache License 2.0](LICENSE).

This repository repackages the production tarball. The matching AndBible source is in [AndBible/and-bible](https://github.com/AndBible/and-bible/tags) at the same `production-<build>` tag, published in [the site's version.txt](https://flatpak.andbible.org/version.txt). AndBible itself is licensed under GPL-3.0-or-later. The [parked Flathub packaging](https://github.com/AndBible/and-bible/tree/ios/packaging/flatpak) builds from source and is separate.
