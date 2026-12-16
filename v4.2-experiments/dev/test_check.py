"""Exercise the development command in disposable, entirely fictional Git repos."""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

SOURCE = Path(__file__).resolve().parents[1]


class CheckDev(TestCase):
    def git(self, *args, ok=True, **env):
        result = subprocess.run(['git', *args], cwd=self.root,
            env=dict(self.env, **env), capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout.strip()

    def setUp(self):
        area = TemporaryDirectory(prefix='vaks-workflow-test-')
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve()
        self.env = dict(PATH=os.environ['PATH'], HOME=str(self.root),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        self.git('init', '--template=', '-b', 'dev')
        self.git('config', 'user.name', 'VAKS test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'core.hooksPath', 'dev/hooks')
        self.git('config', 'alias.check-dev', '!python3 -I -B dev/check.py')
        for f in ('.gitignore', 'dev/check.py', 'dev/hooks/pre-commit'):
            (self.root / f).parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(SOURCE / f, self.root / f)
        (self.root / 'tests').mkdir()
        (self.root / 'tests/__init__.py').touch()
        (self.root / 'tests/test_sample42.py').write_text(
            'import unittest, os, sample\nfrom pathlib import Path\n'
            'class Case(unittest.TestCase):\n'
            '    def test_example(self):\n'
            '        self.assertGreater(sample.value, 0)\n'
            '        if os.getenv("DUMMY_RACE"):\n'
            '            Path(os.environ["DUMMY_RACE"]).write_text("value = 9\\n")\n')
        (self.root / 'tests/test_flow41.py').write_text(
            'import unittest, sample\n'
            'class Flow(unittest.TestCase):\n'
            '    def test_continuity(self):\n'
            '        self.assertNotEqual(sample.value, 404)\n')
        self.sample = self.root / 'sample.py'
        self.sample.write_text('value = 1\n')
        (self.root / 'legacy.py').write_text('old = True\n')
        self.git('add', '--', '.gitignore', 'sample.py', 'legacy.py', 'dev', 'tests')
        self.git('commit', '-m', 'fixture')
        self.initial = self.git('rev-parse', 'HEAD')
        self.sample.write_text('value = 2\n')

    def check_change(self, *files, **opts):
        return self.git('check-dev', '-m', '示例修改', '--', *files, **opts)

    def unchanged(self):
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.initial)
        self.assertFalse(self.git('diff', '--cached', '--name-only'))

    def test_earlier_review_path_must_also_pass(self):
        self.sample.write_text('value = 404\n')
        self.check_change('sample.py', ok=False)
        self.unchanged()

    def test_success_and_no_empty_commit(self):
        (self.root / 'other.py').write_text('other = 23\n')
        (self.root / 'legacy.py').unlink()
        (self.root / 'new.py').write_text('new = 3\n')
        self.check_change('sample.py', 'legacy.py', 'new.py')
        self.assertEqual(self.git('show', 'HEAD:sample.py'), 'value = 2')
        self.assertEqual(self.git('show', 'HEAD:new.py'), 'new = 3')
        self.assertFalse(self.git('ls-files', '--', 'other.py', 'legacy.py'))
        self.check_change('sample.py')
        self.assertEqual(self.git('rev-list', '--count', 'HEAD'), '2')
        self.assertEqual(self.git('status', '--porcelain'), '?? other.py')

    def test_failures_and_edits_during_test(self):
        self.sample.write_text('value = -1\n')
        self.check_change('sample.py', ok=False)
        self.unchanged()
        self.sample.write_text('value = 2\n')
        self.check_change('sample.py', ok=False, DUMMY_RACE=str(self.sample))
        self.assertEqual(self.sample.read_text(), 'value = 9\n')
        self.unchanged()

    def test_existing_index_and_protected_branch(self):
        self.git('branch', 'main')
        self.git('switch', 'main')
        self.check_change('sample.py', ok=False)
        self.unchanged()
        self.git('switch', 'dev')
        (self.root / 'other.py').write_text('other = 1\n')
        self.git('add', '--', 'other.py')
        before = self.git('write-tree')
        self.check_change('sample.py', ok=False)
        self.assertEqual(self.git('write-tree'), before)
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.initial)

    def test_private_ignored_and_link(self):
        (self.root / 'link.py').symlink_to(self.sample)
        (self.root / 'unsafe.py').write_text('value = "sk-' + 'z' * 32 + '"\n')
        for name in ('unsafe.py', 'link.py', '../sample.py', '.', ':/*', '.env', 'models',
                     'data', 'study', 'reports', 'acceptance', 'tests/holdout.py'):
            self.check_change(name, ok=False)
            self.unchanged()

    def test_final_guard(self):
        self.git('commit', '--only', '-m', 'mismatch', '--', 'sample.py', ok=False,
                 VAKS_CHECKED_TREE=self.git('rev-parse', 'HEAD^{tree}'),
                 VAKS_CHECKED_PARENT=self.initial, VAKS_CHECKED_BRANCH='refs/heads/dev')
        self.unchanged()
