import json
from pathlib import Path
import tempfile
import unittest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare
import run


class PrepareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.repo = root / 'repo'
        self.dest = root / 'jobs'
        self.source = root / 'tasks.json'
        self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        (self.repo / 'seed.txt').write_text('initial', encoding='utf8')
        self.git('add', '-f', 'seed.txt')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 'commit', '--no-gpg-sign', '-qm', 'initial')
        self.base = self.git('rev-parse', 'HEAD')
        self.tasks = [dict(role='build', profile='engineer', task='Implement'),
                      dict(role='review', profile='inspect', task='Review')]

    def git(self, *args):
        return prepare.git(self.repo, *args)

    def provision(self, **options):
        self.source.write_text(json.dumps(self.tasks), encoding='utf8')
        prepare.prepare(self.repo, self.dest, self.source, **options)
        jobs = json.loads((self.dest / 'jobs.json').read_bytes())
        run.validate(jobs)
        return jobs

    def test_standard_pinned_worktrees(self):
        jobs = self.provision()
        self.assertEqual(len(jobs), len(self.tasks))
        for job, task in zip(jobs, self.tasks):
            role = task['role']
            cwd = self.dest / role
            self.assertEqual(job, dict(task, thinking='low', cwd=str(cwd),
                                       branch='swarm/' + role, base=self.base))
            self.assertEqual(run.tree(job), self.base)
            common = prepare.git(cwd, 'rev-parse', '--git-common-dir')
            self.assertEqual((cwd / common).resolve(), self.repo / '.git')

    def test_same_named_tag(self):
        self.git('tag', 'swarm/dev02')
        self.tasks = [dict(role='dev02', profile='engineer', task='Implement')]
        job, = self.provision()
        self.assertEqual(job['branch'], 'swarm/dev02')
        self.assertEqual(prepare.git(job['cwd'], 'symbolic-ref', 'HEAD'), 'refs/heads/swarm/dev02')
        self.assertEqual(self.git('rev-parse', 'refs/tags/swarm/dev02'), self.base)
        self.assertEqual(run.tree(job), self.base)

    def test_max_defaults_and_text_compatibility(self):
        self.tasks[1]['profile'] = 'text'
        worker, text = self.provision(mode='max')
        self.assertEqual(worker['thinking'], 'medium')
        self.assertEqual(text, dict(self.tasks[1], thinking='medium',
                                    cwd=str(self.dest / 'review')))
        self.assertEqual(prepare.git(text['cwd'], 'rev-parse', 'HEAD'), self.base)

    def assert_rejected(self, message):
        branches = self.git('show-ref', '--heads')
        trees = self.git('worktree', 'list', '--porcelain')
        with self.assertRaisesRegex(ValueError, message):
            self.provision()
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.git('show-ref', '--heads'), branches)
        self.assertEqual(self.git('worktree', 'list', '--porcelain'), trees)

    def test_duplicate_role(self):
        self.tasks[1]['role'] = self.tasks[0]['role']
        self.assert_rejected('duplicate role')

    def test_dirty_repo(self):
        (self.repo / 'seed.txt').write_text('changed', encoding='utf8')
        self.assert_rejected('dirty repository')

    def test_second_branch_conflict(self):
        self.git('branch', 'swarm/review')
        self.assert_rejected('branch conflict: swarm/review')


if __name__ == '__main__':
    unittest.main()
