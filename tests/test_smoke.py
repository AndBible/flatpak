import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = 'org.andbible.AndBible'


class SmokeTest(unittest.TestCase):
    def smoke(self, mode):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home = temp / 'home'
        home.mkdir()
        marker = home / f'.var/app/{APP}/data/marker'
        marker.parent.mkdir(parents=True)
        marker.write_text('existing app data')
        fake = temp / 'flatpak'
        fake.write_text('''#!/usr/bin/env bash
set -eu
if [[ $1 == install ]]; then
    printf '%s\\n' "$HOME" "$FLATPAK_USER_DIR" > "$RECORD"
    mkdir -p "$FLATPAK_USER_DIR" "$HOME/.var/app/org.andbible.AndBible/data"
    touch "$FLATPAK_USER_DIR/new-remote"
    printf 'test data' > "$HOME/.var/app/org.andbible.AndBible/data/marker"
    [[ $MODE != interrupted ]]
elif [[ $1 == run ]]; then
    printf 'I/Startup: Version: %s\\n' "$MODE"
    exit 1
elif [[ $1 == info ]]; then
    exit 1
fi
''')
        fake.chmod(0o700)
        site = temp / 'site'
        site.mkdir()
        (site / 'andbible.flatpakref').write_text('[Flatpak Ref]\nUrl=https://example.com/repo/\n')
        record = temp / 'record'
        original_installation = temp / 'existing-installation'
        original_installation.mkdir()
        result = subprocess.run(['bash', str(ROOT / 'scripts/smoke-test.sh'), str(site), '6.0.1296'],
                                env=dict(os.environ, HOME=str(home), PATH=f'{temp}:{os.environ["PATH"]}',
                                         FLATPAK_USER_DIR=str(original_installation), MODE=mode,
                                         RECORD=str(record)), text=True, capture_output=True)
        self.assertEqual(marker.read_text(), 'existing app data')
        self.assertEqual(list(original_installation.iterdir()), [])
        scratch_home, scratch_install = (Path(line) for line in record.read_text().splitlines())
        self.assertFalse(scratch_home.exists())
        self.assertFalse(scratch_install.exists())
        return result

    def test_interrupted_install_leaves_existing_profile_and_installation_alone(self):
        self.assertNotEqual(self.smoke('interrupted').returncode, 0)

    def test_version_must_match_exactly(self):
        self.assertNotEqual(self.smoke('6.0.12960').returncode, 0)
        result = self.smoke('6.0.1296')
        self.assertEqual(result.returncode, 0, result.stderr)
