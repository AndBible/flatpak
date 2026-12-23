import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = 'org.andbible.AndBible'
TAG = 'production-1296'
URL = f'https://github.com/AndBible/and-bible/releases/download/{TAG}/andbible-desktop-{TAG}-linux-x64.tar.gz'
DIGEST = 'a' * 64


class PrepareTest(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.metadata = temp / 'metadata'
        self.metadata.mkdir()
        self.work = temp / 'work'
        (self.metadata / f'{APP}.desktop').write_text(
            '[Desktop Entry]\nExec=/opt/andbible/bin/andbible %F\nIcon=/opt/andbible/lib/andbible.png\n'
            'StartupWMClass=net-bible-desktop-MainKt\n')
        self.version('6.0.1296')

    def version(self, version):
        (self.metadata / f'{APP}.metainfo.xml').write_text(
            f'<component><releases><release version="{version}"/></releases></component>')

    def prepare(self):
        return subprocess.run(['bash', str(ROOT / 'scripts/prepare.sh'), TAG, URL, DIGEST, str(self.work)],
                              env=dict(os.environ, PREPARE_METADATA_DIR=str(self.metadata)),
                              text=True, capture_output=True)

    def test_manifest_has_url_and_sha256_and_no_placeholder_left(self):
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = (self.work / f'{APP}.yml').read_text()
        self.assertIn(f'url: {URL}', manifest)
        self.assertIn(f'sha256: {DIGEST}', manifest)
        self.assertNotRegex(manifest, r'@[A-Z_]+@')
        self.assertEqual((self.work / 'version.txt').read_text(), '6.0.1296\n')

    def test_desktop_file_exec_and_icon_are_rewritten(self):
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.work / f'{APP}.desktop').read_text(), '[Desktop Entry]\n'
                         f'Exec=andbible %F\nIcon={APP}\nStartupWMClass=net-bible-desktop-MainKt\n')

    def test_metainfo_of_another_version_is_refused(self):
        self.version('6.0.1295')
        result = self.prepare()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('does not match', result.stderr)

    def test_nonempty_workdir_is_refused(self):
        self.work.mkdir()
        marker = self.work / 'existing'
        marker.write_text('leave me alone')
        result = self.prepare()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('must be empty', result.stderr)
        self.assertEqual(marker.read_text(), 'leave me alone')
