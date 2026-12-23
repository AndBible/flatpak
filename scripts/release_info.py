#!/usr/bin/env python3
"""Select public stable builds and guard the live repository against downgrades."""

import argparse
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

REPOSITORY = 'AndBible/and-bible'
API = f'https://api.github.com/repos/{REPOSITORY}/releases'
TAG = re.compile(r'production-([0-9]{1,10})')
DIGEST = re.compile(r'sha256:([a-fA-F0-9]{64})')
TIMEOUT = 20


class ReleaseError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    tag: str
    build: int
    url: str
    sha256: str


def select_release(releases: list[dict], tag: str | None) -> Release:
    if tag is not None and not TAG.fullmatch(tag):
        raise ReleaseError('Expected a production-<versionCode> tag')
    candidates = []
    for release in releases:
        name = release.get('tag_name', '')
        match = TAG.fullmatch(name)
        if not match or release.get('draft') or release.get('prerelease') or tag not in (None, name):
            continue
        filename = f'andbible-desktop-{name}-linux-x64.tar.gz'
        asset = next((a for a in release['assets']
                      if a.get('name') == filename and a.get('state') == 'uploaded'), None)
        if asset is not None:
            candidates.append((int(match[1]), name, filename, asset))
    if not candidates:
        raise ReleaseError(f'No public production release with the Linux x64 tarball for {tag or "latest"}')
    build, name, filename, asset = max(candidates, key=lambda row: row[0])
    digest = DIGEST.fullmatch(asset.get('digest') or '')
    if not digest:
        raise ReleaseError(f'{name}: missing or invalid SHA-256 asset digest')
    expected = f'https://github.com/{REPOSITORY}/releases/download/{name}/{filename}'
    if asset.get('browser_download_url') != expected:
        raise ReleaseError(f'{name}: unexpected asset download URL')
    return Release(name, build, expected, digest[1].lower())


def fetch_releases(tag=None):
    if tag is not None and not TAG.fullmatch(tag):
        raise ReleaseError('Expected a production-<versionCode> tag')
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'flatpak-release-check',
               'X-GitHub-Api-Version': '2022-11-28'}
    if token := os.environ.get('GITHUB_TOKEN'):
        headers['Authorization'] = f'Bearer {token}'
    releases = []
    page = 1
    while True:
        url = f'{API}/tags/{tag}' if tag else f'{API}?per_page=100&page={page}'
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT) as response:
                data = json.load(response)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise ReleaseError(f'Could not read the GitHub release API: {exc}') from exc
        if tag:
            return [data]
        releases.extend(data)
        if len(data) < 100:
            return releases
        page += 1


def live_build(url: str, opener=urllib.request.urlopen) -> int | None:
    try:
        with opener(f'{url.rstrip("/")}/version.txt', timeout=TIMEOUT) as response:
            if response.status != 200:
                raise ReleaseError(f'Unexpected HTTP status for version.txt: {response.status}')
            expected_bytes = response.length
            body = response.read(128)
            if expected_bytes is not None and len(body) != expected_bytes:
                raise ReleaseError('Incomplete or oversized version.txt response')
            text = body.decode('ascii')
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 404:
            return None
        raise ReleaseError(f'Could not read the live build: {exc}') from exc
    except (OSError, UnicodeError, http.client.HTTPException) as exc:
        raise ReleaseError(f'Could not read the live build: {exc}') from exc
    match = TAG.fullmatch(text[:-1]) if text.endswith('\n') else None
    if not match:
        raise ReleaseError('Live version.txt does not contain one production tag')
    return int(match[1])


def check_not_downgrade(new: int, live: int | None, force: bool) -> None:
    if not force and live is not None and new < live:
        raise ReleaseError(f'Refusing to downgrade the live build from {live} to {new}; use force to roll back')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    select = sub.add_parser('select')
    select.add_argument('--tag')
    select.add_argument('--force', action='store_true')
    select.add_argument('--site', required=True)
    guard = sub.add_parser('guard')
    guard.add_argument('--tag', required=True)
    guard.add_argument('--site', required=True)
    sub.add_parser('check').add_argument('--site', required=True)
    args = parser.parse_args(argv)
    tag = getattr(args, 'tag', None)
    if args.command == 'guard':
        match = TAG.fullmatch(tag)
        if not match:
            raise ReleaseError('Expected a production-<versionCode> tag')
        check_not_downgrade(int(match[1]), live_build(args.site), False)
        return
    build = select_release(fetch_releases(tag), tag)
    if args.command == 'select':
        check_not_downgrade(build.build, None if args.force else live_build(args.site), args.force)
        fields = vars(build)
    else:
        live = live_build(args.site)
        fields = {'outdated': str(live is not None and live < build.build).lower(), 'tag': build.tag}
    output = ''.join(f'{key}={value}\n' for key, value in fields.items())
    if path := os.environ.get('GITHUB_OUTPUT'):
        with open(path, 'a', encoding='utf-8') as file:
            file.write(output)
    else:
        sys.stdout.write(output)


if __name__ == '__main__':
    try:
        main()
    except ReleaseError as error:
        sys.exit(f'Error: {error}')
