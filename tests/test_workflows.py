import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / '.github/workflows'


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.publish = (WORKFLOWS / 'publish.yml').read_text()
        cls.check = (WORKFLOWS / 'check.yml').read_text()
        cls.jobs = dict(re.findall(r'(?ms)^  ([a-z]+):\n(.*?)(?=^  [a-z]+:\n|\Z)', cls.publish.split('\njobs:\n', 1)[1]))

    def step(self, job, name):
        return self.jobs[job].split(f'      - name: {name}\n', 1)[1].split('\n      - ', 1)[0]

    def test_nothing_is_built_or_signed_before_the_attestation_is_verified(self):
        self.assertEqual(list(self.jobs), ['verify', 'build', 'deploy'])
        self.assertRegex(self.jobs['build'], r'(?m)^    needs: verify$')
        self.assertRegex(self.jobs['deploy'], r'(?m)^    needs: build$')
        # A failed or skipped job stops the jobs that need it, unless a condition or a step says otherwise.
        self.assertNotRegex(self.publish, r'continue-on-error|always\(\)|failure\(\)|cancelled\(\)')
        self.assertEqual(re.findall(r'(?m)^ +(?:- )?if: .*$', self.publish),
                         ["    if: github.ref == 'refs/heads/main'"] * 2)

    def test_verify_job_checks_the_selected_release(self):
        step = self.step('verify', 'Verify the build attestation of the tarball')
        self.assertEqual(step.rstrip('\n'), '''\
        env:
          GH_TOKEN: ${{ github.token }}
          TAG: ${{ steps.release.outputs.tag }}
          URL: ${{ steps.release.outputs.url }}
          SHA256: ${{ steps.release.outputs.sha256 }}
        run: scripts/verify-source.sh "$TAG" "$URL" "$SHA256"''')
        self.assertIn('        id: release\n', self.step('verify', 'Select the release'))
        self.assertIn('''    outputs:
      tag: ${{ steps.release.outputs.tag }}
      url: ${{ steps.release.outputs.url }}
      sha256: ${{ steps.release.outputs.sha256 }}
''', self.jobs['verify'])

    def test_build_uses_exactly_the_verified_tarball(self):
        self.assertIn('''        env:
          TAG: ${{ needs.verify.outputs.tag }}
          URL: ${{ needs.verify.outputs.url }}
          SHA256: ${{ needs.verify.outputs.sha256 }}
        run: scripts/prepare.sh "$TAG" "$URL" "$SHA256" builddir''',
                      self.step('build', 'Prepare the manifest and metadata'))
        self.assertIn('          TAG: ${{ needs.verify.outputs.tag }}\n',
                      self.step('build', 'Sign and assemble the site'))
        # Selecting again could pick a release that was published after the verification.
        self.assertNotRegex(self.jobs['build'], r'release_info\.py select|steps\.release|inputs\.tag')

    def test_build_repeats_the_downgrade_check_before_it_builds_or_signs(self):
        # "Re-run failed jobs" repeats the build with the old result of the verify job, when a newer build may be live.
        name = 'Refuse to replace a newer live build'
        step = self.step('build', name)
        self.assertLess(self.jobs['build'].index(name), self.jobs['build'].index('scripts/prepare.sh'))
        env, script = step.split('        run: |\n', 1)
        self.assertEqual(env, '''\
        env:
          TAG: ${{ needs.verify.outputs.tag }}
          FORCE: ${{ inputs.force }}
''')
        script = '\n'.join(line[10:] for line in script.splitlines())
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'python3'
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$CAPTURE"\nexit 1\n')
            fake.chmod(0o755)
            for force in ('true', 'false', ''):
                with self.subTest(force=force):
                    capture = Path(directory) / f'args-{force}'
                    env = dict(os.environ, PATH=directory + os.pathsep + os.environ['PATH'],
                               CAPTURE=str(capture), FORCE=force, TAG='production-1296')
                    result = subprocess.run(['bash', '-eo', 'pipefail', '-c', script], env=env)
                    self.assertEqual(result.returncode == 0, force == 'true')
                    self.assertEqual(capture.exists(), force != 'true')
                    if capture.exists():
                        self.assertEqual(capture.read_text().splitlines(), [
                            'scripts/release_info.py', 'guard', '--tag=production-1296',
                            '--site', 'https://flatpak.andbible.org'])

    def test_verify_job_runs_on_the_plain_runner_without_the_signing_environment(self):
        job = self.jobs['verify']
        self.assertRegex(job, r'(?m)^    runs-on: ubuntu-24\.04$')
        self.assertNotRegex(job, r'(?m)^    (environment|container|permissions):')
        self.assertNotIn('secrets.', job)

    def test_every_action_and_image_is_pinned(self):
        for text in (self.publish, self.check):
            actions = re.findall(r'^\s*(?:-\s+)?uses:\s*(\S+)', text, re.MULTILINE)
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
            lines = text.splitlines()
            commands = []
            for index, line in enumerate(lines):
                match = re.match(r'^( *)(?:- +)?run: *(.*)$', line)
                if not match:
                    continue
                indent, command = match.groups()
                if command.startswith('|') or command.startswith('>'):
                    body = []
                    for following in lines[index + 1:]:
                        if following.strip() and len(following) - len(following.lstrip()) <= len(indent):
                            break
                        body.append(following)
                    command += '\n' + '\n'.join(body)
                commands.append(command)
            self.assertTrue(commands)
            for command in commands:
                self.assertNotIn('${{', command)

    def test_publish_build_guards_and_concurrency(self):
        for job in ('verify', 'build'):
            self.assertRegex(self.jobs[job], r"(?m)^    if: github\.ref == 'refs/heads/main'$")
        self.assertRegex(self.jobs['build'], r'(?m)^    environment: signing$')
        self.assertRegex(self.publish, r'(?m)^concurrency:\n  group: publish\n  cancel-in-progress: false$')

    def test_select_step_force_is_wired_and_controls_real_shell(self):
        step = self.publish.split('      - name: Select the release\n', 1)[1].split('\n      - name:', 1)[0]
        self.assertRegex(step, r'(?m)^          TAG: \$\{\{ inputs\.tag \}\}$')
        self.assertRegex(step, r'(?m)^          FORCE: \$\{\{ inputs\.force \}\}$')
        script = step.split('        run: |\n', 1)[1]
        script = '\n'.join(line[10:] for line in script.splitlines())
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'python3'
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$CAPTURE"\n')
            fake.chmod(0o755)
            for force in ('true', 'false', '', 'TRUE'):
                with self.subTest(force=force):
                    capture = Path(directory) / f'args-{force}'
                    env = dict(os.environ, PATH=directory + os.pathsep + os.environ['PATH'],
                               CAPTURE=str(capture), FORCE=force, TAG='production-1296')
                    subprocess.run(['bash', '-e', '-c', script], env=env, check=True)
                    args = capture.read_text().splitlines()
                    self.assertIn('--tag=production-1296', args)
                    self.assertEqual('--force' in args, force == 'true')

    def test_push_ignores_non_publishing_changes(self):
        push = self.publish.split('  push:\n', 1)[1].split('  workflow_dispatch:', 1)[0]
        ignored = re.search(r'(?m)^    paths-ignore:\n((?:      - .*\n)+)', push)
        self.assertIsNotNone(ignored)
        patterns = [line.strip()[2:].strip("'\"") for line in ignored.group(1).splitlines()]
        for pattern in ('**.md', 'LICENSE', 'tests/**', '.github/workflows/check.yml'):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)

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
