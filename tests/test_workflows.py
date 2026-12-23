import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / '.github/workflows'


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.publish = (WORKFLOWS / 'publish.yml').read_text()
        cls.check = (WORKFLOWS / 'check.yml').read_text()

    def test_every_action_and_image_is_pinned(self):
        for text in (self.publish, self.check):
            actions = re.findall(r'^\s*uses:\s*(\S+)', text, re.MULTILINE)
            self.assertTrue(actions)
            for action in actions:
                self.assertRegex(action, r'^[^@]+@[0-9a-f]{40}$')
        images = re.findall(r'^\s*image:\s*(\S+)', self.publish + self.check, re.MULTILINE)
        self.assertTrue(images)
        for image in images:
            self.assertRegex(image, r'^[^@]+@sha256:[0-9a-f]{64}$')

    def test_signing_key_is_in_one_step_only(self):
        self.assertEqual((self.publish + self.check).count('secrets.FLATPAK_GPG_PRIVATE_KEY'), 1)
        self.assertRegex(self.publish, r'- name: Sign and assemble the site\n +env:\n'
                         r' +FLATPAK_GPG_PRIVATE_KEY: \$\{\{ secrets\.FLATPAK_GPG_PRIVATE_KEY \}\}')

    def test_no_expression_inside_run_blocks(self):
        for text in (self.publish, self.check):
            commands = re.findall(r'^( +)run: *(.*(?:\n(?=\1 +).*)*)', text, re.MULTILINE)
            self.assertTrue(commands)
            for _, command in commands:
                self.assertNotIn('${{', command)

    def test_run_name_is_the_contract(self):
        self.assertIn("run-name: Publish ${{ inputs.tag || 'latest' }}\n", self.publish)

    def test_deploy_needs_build_and_smoke_test_precedes_upload(self):
        self.assertRegex(self.publish, r'(?m)^    needs: build$')
        self.assertLess(self.publish.index('scripts/smoke-test.sh'), self.publish.index('uses: actions/upload-pages-artifact@'))

    def test_publish_has_no_schedule_and_check_only_dispatches(self):
        self.assertNotIn('  schedule:', self.publish)
        self.assertIn('  schedule:', self.check)
        self.assertIn('gh workflow run publish.yml --ref main -f tag="$TAG"', self.check)
        self.assertIn("if: steps.release.outputs.outdated == 'true'", self.check)
        self.assertNotRegex(self.check, r'git (commit|push)|scripts/(build|make-site)\.sh')

    def test_permissions_are_minimal(self):
        def permissions(text):
            return [set(line.strip() for line in block.splitlines())
                    for block in re.findall(r'^\s*permissions:\n((?: +[a-z-]+: [a-z]+\n)+)', text, re.MULTILINE)]
        self.assertEqual(permissions(self.publish), [{'contents: read'}, {'pages: write', 'id-token: write'}])
        self.assertEqual(permissions(self.check), [{'contents: read', 'actions: write'}])
