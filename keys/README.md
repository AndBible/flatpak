# Repository signing key

`andbible-flatpak.asc` is the public OpenPGP key for the official AndBible Flatpak repository. Its primary fingerprint is `BEB7 E4E9 CA49 66F0 A374 900A A468 93EF 80D4 8B45`.

The private key must never be stored here or in a build artifact. It is an environment secret named `FLATPAK_GPG_PRIVATE_KEY` in the `signing` environment, with deployment restricted to `main`. Keep the encrypted backup offline. The publish script refuses to sign if the secret does not match this public key. If the key is lost or replaced, users must add the repository again to trust the new key.

Local testing uses a disposable keyring outside the checkout and sets `PUBLIC_KEY_FILE` to the matching disposable public key.
