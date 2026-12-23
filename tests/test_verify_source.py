import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = 'production-1296'
NAME = f'andbible-desktop-{TAG}-linux-x64.tar.gz'
URL = f'https://github.com/AndBible/and-bible/releases/download/{TAG}/{NAME}'
CONTENT = b'the release tarball'
DIGEST = hashlib.sha256(CONTENT).hexdigest()

# Copies $SERVED to the --output file, or fails like curl --fail does.
FAKE_CURL = '''#!/usr/bin/env bash
set -eu
printf '%s\\n' "$*" >> "$RECORD/curl"
while [[ $1 != --output ]]; do shift; done
[[ -f $SERVED ]] || exit 22
cp -- "$SERVED" "$2"
'''
# Records its arguments and the digest of the file it is given, then answers with $GH_STATUS.
FAKE_GH = '''#!/usr/bin/env bash
set -eu
[[ $1 == attestation && $2 == verify ]] || exit 2
sha256sum < "$3" | cut -d ' ' -f 1 >> "$RECORD/gh-digest"
shift 3
printf '%s\\n' "$@" >> "$RECORD/gh"
exit "$GH_STATUS"
'''


class VerifySourceTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ('bin', 'record', 'scratch'):
            (self.temp / name).mkdir()
        for name, body in (('curl', FAKE_CURL), ('gh', FAKE_GH)):
            (self.temp / 'bin' / name).write_text(body)
            (self.temp / 'bin' / name).chmod(0o755)
        self.served = self.temp / 'served'
        self.served.write_bytes(CONTENT)

    def verify(self, tag=TAG, url=URL, digest=DIGEST, gh_status=0):
        env = dict(os.environ, PATH=f'{self.temp}/bin:{os.environ["PATH"]}', SERVED=str(self.served),
                   RECORD=str(self.temp / 'record'), TMPDIR=str(self.temp / 'scratch'), GH_STATUS=str(gh_status))
        result = subprocess.run(['bash', str(ROOT / 'scripts/verify-source.sh'), tag, url, digest],
                                env=env, text=True, capture_output=True)
        self.assertEqual(list((self.temp / 'scratch').iterdir()), [], 'the download was left behind')
        return result

    def recorded(self, name):
        path = self.temp / 'record' / name
        return path.read_text().splitlines() if path.exists() else []

    def assert_refused(self, message, **arguments):
        result = self.verify(**arguments)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)

    def test_the_bytes_of_the_digest_need_the_attestation_of_the_release_workflow_at_the_tag(self):
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded('gh-digest'), [DIGEST])
        self.assertEqual(self.recorded('gh'), [
            '--repo', 'AndBible/and-bible',
            '--signer-workflow', 'AndBible/and-bible/.github/workflows/desktop.yml',
            '--source-ref', f'refs/tags/{TAG}'])
        download, = self.recorded('curl')
        self.assertTrue(download.endswith(f' {URL}'), download)
        for option in ('--fail', '--location', '--proto =https'):
            self.assertIn(option, download)

    def test_a_tarball_without_a_valid_attestation_is_refused(self):
        for status in (1, 4):  # 4: gh has no usable token
            with self.subTest(status=status):
                self.assert_refused('no valid build attestation', gh_status=status)

    def test_other_bytes_than_the_digest_are_refused(self):
        self.served.write_bytes(b'something else')
        self.assert_refused('SHA-256')

    def test_a_failed_download_is_refused(self):
        self.served.unlink()
        self.assert_refused('download')

    def test_invalid_arguments_are_refused_before_the_download(self):
        for arguments in (dict(tag='beta-1296'), dict(tag='production-1295'), dict(url='https://example.org/x.tar.gz'),
                          dict(digest='a' * 63), dict(digest=DIGEST.upper())):
            with self.subTest(**arguments):
                self.assert_refused('Invalid production tag', **arguments)
        self.assertEqual(self.recorded('curl'), [])


if __name__ == '__main__':
    unittest.main()
