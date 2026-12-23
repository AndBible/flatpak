import base64
import configparser
import os
import re
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = 'org.andbible.AndBible'
REF = f'app/{APP}/x86_64/stable'
TAG = 'production-1296'
URL = 'http://127.0.0.1:8765'


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kwargs).stdout


class Page(HTMLParser):
    """The tags of a page, the text of its inline scripts, and the label and text of its snippets."""

    def __init__(self, text):
        super().__init__()
        self.tags, self.snippets, self.script, self.inside = [], [], '', None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == 'pre':
            self.snippets.append([dict(attrs).get('data-label'), ''])
        if tag in ('pre', 'script'):
            self.inside = tag

    def handle_endtag(self, tag):
        if tag == self.inside:
            self.inside = None

    def handle_data(self, data):
        if self.inside == 'pre':
            self.snippets[-1][1] += data
        elif self.inside == 'script':
            self.script += data


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.home = cls.root / 'signing'
        cls.wrong_home = cls.root / 'wrong'
        cls.empty_home = cls.root / 'empty'
        cls.public = cls.root / 'public.gpg'
        for home in (cls.home, cls.wrong_home, cls.empty_home):
            home.mkdir(mode=0o700)
            cls.addClassCleanup(subprocess.run, ('gpgconf', '--homedir', home, '--kill', 'all'), check=False)
        for home in (cls.home, cls.wrong_home):
            run('gpg', '--homedir', home, '--batch', '--passphrase', '', '--quick-generate-key',
                f'AndBible Flatpak TEST {home.name}', 'rsa4096', 'sign', 'never')
        run('gpg', '--homedir', cls.home, '--batch', '--output', cls.public, '--export')
        cls.private = cls.root / 'private.gpg'
        run('gpg', '--homedir', cls.home, '--batch', '--output', cls.private, '--export-secret-keys')
        cls.repo = cls.root / 'build-repo'
        # The same minimal build directory that build-init would create, without depending on an installed SDK.
        build = cls.root / 'build'
        icon = build / f'files/share/icons/hicolor/512x512/apps/{APP}.png'
        icon.parent.mkdir(parents=True)
        icon.write_bytes(b'fixture icon')
        (build / 'export').mkdir()
        (build / 'metadata').write_text(f'[Application]\nname={APP}\nruntime=org.freedesktop.Platform/x86_64/26.08\n'
                                       'sdk=org.freedesktop.Sdk/x86_64/26.08\ncommand=andbible\n')
        run('flatpak', 'build-export', '--arch=x86_64', cls.repo, build, 'stable')
        run('ostree', f'--repo={cls.repo}', 'refs', '--create=irrelevant', REF)
        cls.site = cls.root / 'site'
        cls.success = cls.make(cls.site)

    @classmethod
    def make(cls, site, **overrides):
        env = dict(os.environ, GNUPGHOME=str(cls.home), PUBLIC_KEY_FILE=str(cls.public), FLATPAK_REPO_URL=URL,
                   SITE_MAX_MB='900')
        env.update(overrides)
        return subprocess.run(['bash', str(ROOT / 'scripts/make-site.sh'), cls.repo, site, TAG, '6.0.1296'],
                              env=env, text=True, capture_output=True)

    def assert_site_built(self):
        self.assertEqual(self.success.returncode, 0, self.success.stderr)

    def assert_refused(self, name, message, **overrides):
        target = self.root / name
        result = self.make(target, **overrides)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse(target.exists())

    def test_site_contains_every_public_file(self):
        self.assert_site_built()
        self.assertEqual({p.name for p in self.site.iterdir()},
                         {'andbible.flatpakref', 'andbible.flatpakrepo', 'andbible-flatpak.gpg', 'version.txt',
                          'icon.png', 'index.html', 'repo'})
        self.assertEqual((self.site / 'version.txt').read_text(), TAG + '\n')
        self.assertEqual((self.site / 'icon.png').read_bytes(), b'fixture icon')
        refs = run('ostree', f'--repo={self.site}/repo', 'refs').splitlines()
        self.assertIn(REF, refs)
        self.assertNotIn('irrelevant', refs)
        self.assertFalse((self.site / 'repo/deltas').exists())

    def test_descriptors_carry_url_key_and_runtime_repo(self):
        self.assert_site_built()
        for ext, section in [('flatpakref', 'Flatpak Ref'), ('flatpakrepo', 'Flatpak Repo')]:
            parser = configparser.ConfigParser()
            parser.read(self.site / f'andbible.{ext}')
            descriptor = parser[section]
            self.assertEqual(descriptor['Url'], URL + '/repo/')
            self.assertEqual(base64.b64decode(descriptor['GPGKey']), self.public.read_bytes())
            if ext == 'flatpakref':
                self.assertEqual(descriptor['RuntimeRepo'], 'https://dl.flathub.org/repo/flathub.flatpakrepo')

    def test_commit_and_summary_are_signed(self):
        self.assert_site_built()
        verify = self.root / 'verify'
        run('ostree', f'--repo={verify}', 'init', '--mode=archive')
        run('ostree', f'--repo={verify}', 'remote', 'add', '--set=gpg-verify-summary=true',
            'andbible', (self.site / 'repo').as_uri())
        run('ostree', f'--repo={verify}', 'remote', 'gpg-import', '--keyring', self.public, 'andbible')
        run('ostree', f'--repo={verify}', 'pull', 'andbible', REF)

    def test_secret_key_other_than_public_key_is_refused(self):
        self.assert_refused('wrong-site', 'does not match', GNUPGHOME=str(self.wrong_home))

    def test_missing_secret_or_public_key_is_refused(self):
        self.assert_refused('no-secret-site', 'does not match', GNUPGHOME=str(self.empty_home))
        self.assert_refused('no-public-site', 'public key', PUBLIC_KEY_FILE=str(self.root / 'missing'))

    def test_private_export_is_not_accepted_as_the_public_key(self):
        self.assert_refused('private-export-site', 'public key', PUBLIC_KEY_FILE=str(self.private))

    def test_site_over_the_limit_is_refused(self):
        self.assert_refused('oversize-site', 'exceeds', SITE_MAX_MB='0')

    def test_no_placeholder_symlink_or_lock_file_left(self):
        self.assert_site_built()
        for name in ('andbible.flatpakref', 'andbible.flatpakrepo', 'index.html'):
            self.assertNotRegex((self.site / name).read_text(), r'@[A-Z_]+@')
        self.assertFalse(any(p.is_symlink() or p.name == '.lock' for p in self.site.rglob('*')))

    def test_snippets_are_labelled_and_hold_exactly_the_commands(self):
        self.assert_site_built()
        self.assertEqual(Page((self.site / 'index.html').read_text()).snippets, [
            ['install command', f'flatpak install --user {URL}/andbible.flatpakref'],
            ['run command', f'flatpak run {APP}'],
            ['update command', f'flatpak update {APP}'],
            ['uninstall command', f'flatpak uninstall {APP}']])

    def test_no_snippet_mixes_removal_with_other_actions(self):
        self.assert_site_built()
        for label, text in Page((self.site / 'index.html').read_text()).snippets:
            removes = {bool(re.search(r'\b(uninstall|remove|rm)\b', command))
                       for command in re.split(r'\n|&&|\|\||;|\|', text)}
            self.assertEqual(len(removes), 1, label)

    def test_copy_buttons_come_from_an_inline_script_alone(self):
        self.assert_site_built()
        page = Page((self.site / 'index.html').read_text())
        tags = [tag for tag, _ in page.tags]
        # Without JavaScript there must be no button, so the markup has none.
        self.assertNotIn('button', tags)
        # The favicon is the only linked file, and it is the site's own (its presence is tested with the layout).
        self.assertEqual([attrs for tag, attrs in page.tags if tag == 'link'],
                         [{'rel': 'icon', 'type': 'image/png', 'href': 'icon.png'}])
        self.assertEqual([attrs for tag, attrs in page.tags if tag == 'script'], [{}])
        for text in ('if (!navigator.clipboard', "createElement('button')", "button.type = 'button'",
                     "'aria-label'", "'aria-live', 'polite'", 'writeText(code.textContent.trim())',
                     'selectNodeContents(code)', 'addRange(range)', 'pre.append(button)', "'Copied'", 'setTimeout(',
                     "button.title = 'Copy'", 'stroke="currentColor"', 'aria-hidden="true"'):
            self.assertIn(text, page.script)
        # The button shows an icon only: a text label would end up in the box beside the commands.
        self.assertNotIn('button.textContent', page.script)
        # The box holds the button and reserves room for it, so it never covers a command.
        text = (self.site / 'index.html').read_text()
        self.assertIn('pre.copyable { position:relative; padding-right:2.9rem; }', text)
        # A touch screen keeps :hover after a tap, which would leave the wash on the button.
        self.assertIn('@media (hover:hover) { .copy:hover {', text)
