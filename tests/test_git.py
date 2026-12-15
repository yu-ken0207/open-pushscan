"""Whole flows in a temporary home: setup, commit, push, allow, private repos, other hooks."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402

LEAKY = 'DATA = "/home/jdoe/data.csv"\nHOST = "laptop-jane"\ncontact = "jane.doe@gmail.com"\n'  # open-pushscan: allow


class Flows(unittest.TestCase):
    def setUp(self):
        self.sb = helpers.Sandbox()
        r = self.sb.ops('setup', '--yes')
        self.assertEqual(r.returncode, 0, r.stderr.decode())

    def tearDown(self):
        self.sb.close()

    def write(self, repo, name, data, mode='w'):
        with open(os.path.join(repo, name), mode) as f:
            f.write(data)

    def commit(self, repo, msg='c', public=True):
        self.sb.git('add', '-A', cwd=repo)
        return self.sb.git('commit', '-q', '-m', msg, cwd=repo, env={'OPEN_PUSHSCAN_VISIBILITY': 'public'} if public else None)

    def private_repo(self):
        """A repository whose remote is a folder on this computer, which counts as private."""
        remote = os.path.join(self.sb.root, 'remote.git')
        self.sb.git('init', '-q', '--bare', remote)
        return self.sb.repo(remote=remote)

    def test_public_commit_is_stopped_and_explained(self):
        repo = self.sb.repo()
        self.write(repo, 'app.py', LEAKY)
        r = self.commit(repo)
        out = r.stderr.decode()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('stopped this commit', out)
        self.assertIn('Your account folder', out)
        self.assertIn('Personal email', out)
        self.assertRegex(out, r'(?:open-pushscan|-m open_pushscan) allow 1')  # the short command may not be on PATH

    @unittest.skipIf(os.name == 'nt', 'needs a POSIX terminal')
    def test_allow_asks_a_person_then_commit(self):
        repo = self.sb.repo()
        self.write(repo, 'app.py', 'HOST = "laptop-jane"\n')  # open-pushscan: allow
        self.assertNotEqual(self.commit(repo).returncode, 0)
        code, out = self.sb.ops_tty('allow', '1', cwd=repo, answer='n')
        self.assertEqual(code, 1, out)
        self.assertIn('Nothing was allowed', out)
        self.assertNotEqual(self.commit(repo).returncode, 0)
        code, out = self.sb.ops_tty('allow', '1', cwd=repo, answer='y')
        self.assertEqual(code, 0, out)
        self.assertIn('laptop-jane', out)
        self.assertEqual(self.commit(repo).returncode, 0)

    def test_allow_needs_a_person(self):
        repo = self.sb.repo()
        self.write(repo, 'app.py', 'HOST = "laptop-jane"\n')  # open-pushscan: allow
        self.assertNotEqual(self.commit(repo).returncode, 0)
        r = self.sb.ops('allow', '1', cwd=repo)  # no terminal, as when an AI assistant runs it
        self.assertEqual(r.returncode, 1)
        self.assertIn('in your own terminal', r.stdout.decode())
        if os.name != 'nt':  # a terminal is not enough when an AI assistant runs it
            self.sb.env['CLAUDECODE'] = '1'
            code, out = self.sb.ops_tty('allow', '1', cwd=repo, answer='y')
            self.assertEqual(code, 1, out)
        self.assertNotEqual(self.commit(repo).returncode, 0)

    def test_inline_allow_is_a_reminder(self):
        repo = self.sb.repo()
        self.write(repo, 'app.py', 'HOST = "laptop-jane"  # open-pushscan: allow\n')  # open-pushscan: allow
        r = self.commit(repo)
        self.assertEqual(r.returncode, 0)
        self.assertIn('skip the checks', r.stderr.decode())
        self.assertIn('app.py line 1', r.stderr.decode())

    def test_private_repo_only_reminds(self):
        repo = self.private_repo()
        self.write(repo, 'app.py', LEAKY)
        r = self.commit(repo, public=False)
        self.assertEqual(r.returncode, 0)
        self.assertIn('nothing was stopped', r.stderr.decode())

    def github_private(self, name='jane/notes'):
        """A repository on GitHub that GitHub says is private (the answer is put in the cache, so no network)."""
        import json
        import time
        os.makedirs(os.path.join(self.sb.env['OPEN_PUSHSCAN_HOME'], 'state'), exist_ok=True)
        with open(os.path.join(self.sb.env['OPEN_PUSHSCAN_HOME'], 'state', 'visibility.json'), 'w') as f:
            json.dump({name: ['private', time.time()]}, f)
        return self.sb.repo(remote=f'git@github.com:{name}.git')

    def test_private_github_repo_is_checked_like_public(self):
        repo = self.github_private()
        self.write(repo, 'app.py', LEAKY)
        r = self.commit(repo, public=False)
        out = r.stderr.decode()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('may be made public later', out)
        self.assertIn('mark private-only', out)

    @unittest.skipIf(os.name == 'nt', 'needs a POSIX terminal')
    def test_marked_private_only_only_reminds(self):
        repo = self.github_private()
        self.write(repo, 'app.py', LEAKY)
        code, out = self.sb.ops_tty('mark', 'private-only', cwd=repo, answer='n')
        self.assertEqual(code, 1, out)
        self.assertNotEqual(self.commit(repo, public=False).returncode, 0)
        code, out = self.sb.ops_tty('mark', 'private-only', cwd=repo, answer='y')
        self.assertEqual(code, 0, out)
        self.assertIn('github.com/jane/notes', out)
        r = self.commit(repo, public=False)
        self.assertEqual(r.returncode, 0, r.stderr.decode())
        self.assertIn('nothing was stopped', r.stderr.decode())
        self.assertIn('github.com/jane/notes', self.sb.ops('mark', '--list').stdout.decode())
        self.assertIn('private-only', self.sb.ops('status', cwd=repo).stdout.decode())
        code, out = self.sb.ops_tty('mark', 'normal', 'jane/notes', answer='y')  # by name, from anywhere
        self.assertEqual(code, 0, out)
        self.write(repo, 'more.py', LEAKY)
        self.assertNotEqual(self.commit(repo, public=False).returncode, 0)

    def test_mark_needs_a_person(self):
        repo = self.github_private()
        r = self.sb.ops('mark', 'private-only', cwd=repo)  # no terminal, as when an AI assistant runs it
        self.assertEqual(r.returncode, 1)
        self.assertIn('in your own terminal', r.stdout.decode())
        if os.name != 'nt':
            self.sb.env['CLAUDECODE'] = '1'
            code, out = self.sb.ops_tty('mark', 'private-only', cwd=repo, answer='y')
            self.assertEqual(code, 1, out)
        self.assertNotIn('jane/notes', self.sb.ops('mark', '--list').stdout.decode())

    def test_settings_line_without_heading(self):
        repo = self.sb.repo()
        with open(os.path.join(self.sb.env['OPEN_PUSHSCAN_HOME'], 'config.ini'), 'a') as f:
            f.write('commit_subject_max = 20\n')
        self.write(repo, 'a.txt', 'hi\n')
        r = self.commit(repo, msg='A subject line well past twenty characters')
        self.assertNotEqual(r.returncode, 0, r.stderr.decode())
        self.assertIn('subject line is too long', r.stderr.decode())
        with open(os.path.join(self.sb.env['OPEN_PUSHSCAN_HOME'], 'config.ini'), 'w') as f:
            f.write('[open-pushscan\nbroken = = =\n')
        r = self.commit(repo, msg='A subject line well past twenty characters')
        self.assertEqual(r.returncode, 0, r.stderr.decode())  # unreadable settings: defaults, still checked
        self.assertNotIn('failed', r.stderr.decode())

    def test_visibility_variable_cannot_make_it_private(self):
        repo = self.sb.repo(remote=None)
        self.write(repo, 'app.py', LEAKY)
        self.sb.git('add', '-A', cwd=repo)
        r = self.sb.git('commit', '-q', '-m', 'c', cwd=repo, env={'OPEN_PUSHSCAN_VISIBILITY': 'private'})
        self.assertNotEqual(r.returncode, 0)

    def test_unknown_destination_counts_as_public(self):
        repo = self.sb.repo(remote=None)
        self.write(repo, 'app.py', LEAKY)
        self.sb.git('add', '-A', cwd=repo)
        r = self.sb.git('commit', '-q', '-m', 'c', cwd=repo)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('treated as public', r.stderr.decode())

    def test_ai_signature_in_message(self):
        repo = self.sb.repo()
        self.write(repo, 'a.txt', 'hello\n')
        r = self.commit(repo, msg='x\n\nCo-Authored-By: Claude <noreply@anthropic.com>')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('AI tool signature', r.stderr.decode())

    def test_photo_with_location(self):
        repo = self.sb.repo()
        self.write(repo, 'photo.jpg', helpers.jpeg(helpers.tiff_exif()), 'wb')
        r = self.commit(repo)
        self.assertIn('GPS location', r.stderr.decode())

    def test_push_checks_commits_and_tags(self):
        repo = self.sb.repo(remote=None)
        remote = os.path.join(self.sb.root, 'remote.git')
        self.sb.git('init', '-q', '--bare', remote)
        self.sb.git('remote', 'add', 'origin', remote, cwd=repo)
        self.write(repo, 'app.py', LEAKY)
        self.assertEqual(self.commit(repo, public=False).returncode, 0)
        r = self.sb.git('push', '-q', 'origin', 'main', cwd=repo, env={'OPEN_PUSHSCAN_VISIBILITY': 'public'})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('stopped this push', r.stderr.decode())
        r = self.sb.git('push', '-q', 'origin', 'main', cwd=repo)  # a folder on this computer counts as private
        self.assertEqual(r.returncode, 0, r.stderr.decode())
        self.sb.git('tag', 'laptop-jane-v1', cwd=repo)
        r = self.sb.git('push', '-q', 'origin', 'laptop-jane-v1', cwd=repo, env={'OPEN_PUSHSCAN_VISIBILITY': 'public'})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('tag name', r.stderr.decode())

    def test_own_hooks_still_run(self):
        repo = self.sb.repo()
        hook = os.path.join(repo, '.git', 'hooks', 'pre-commit')
        self.write(repo, '.git/hooks/pre-commit', '#!/bin/sh\necho OWN-HOOK-RAN >&2\nexit 0\n')
        os.chmod(hook, 0o755)
        self.write(repo, 'a.txt', 'clean\n')
        r = self.commit(repo)
        self.assertEqual(r.returncode, 0)
        self.assertIn('OWN-HOOK-RAN', r.stderr.decode())

    def test_check_and_history(self):
        repo = self.sb.repo()
        self.write(repo, 'a.txt', 'clean\n')
        self.assertEqual(self.commit(repo).returncode, 0)
        self.write(repo, 'notes.md', 'see /home/jdoe/x\n')  # open-pushscan: allow
        r = self.sb.ops('check', cwd=repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn('notes.md line 1', r.stdout.decode())
        r = self.sb.ops('check', '--history', cwd=repo)
        self.assertEqual(r.returncode, 0, r.stdout.decode())

    def test_ci_after_force_push(self):
        repo = self.sb.repo(remote=None)
        self.write(repo, 'a.txt', 'clean\n')
        self.assertEqual(self.commit(repo).returncode, 0)
        event = os.path.join(self.sb.root, 'event.json')
        with open(event, 'w') as f:
            f.write('{"before": "%s", "after": "HEAD"}' % ('1' * 40))
        r = self.sb.ops('ci', cwd=repo, env={'GITHUB_EVENT_NAME': 'push', 'GITHUB_EVENT_PATH': event})
        self.assertEqual(r.returncode, 0, r.stdout.decode() + r.stderr.decode())

    def test_ci_new_tag_on_checked_commits(self):
        repo = self.private_repo()  # old history with a leak, already on the default branch
        self.write(repo, 'app.py', LEAKY)
        self.assertEqual(self.commit(repo, public=False).returncode, 0)
        self.assertEqual(self.sb.git('push', '-q', 'origin', 'main', cwd=repo).returncode, 0)
        self.sb.git('fetch', '-q', 'origin', cwd=repo)
        self.sb.git('tag', 'v1', cwd=repo)
        head = self.sb.git('rev-parse', 'HEAD', cwd=repo).stdout.decode().strip()
        event = os.path.join(self.sb.root, 'event.json')
        with open(event, 'w') as f:
            f.write('{"before": "%s", "after": "%s", "ref": "refs/tags/v1", "repository": {"default_branch": "main"}}'
                    % ('0' * 40, head))
        r = self.sb.ops('ci', cwd=repo, env={'GITHUB_EVENT_NAME': 'push', 'GITHUB_EVENT_PATH': event})
        self.assertEqual(r.returncode, 0, r.stdout.decode())
        self.assertIn('no new commits', r.stdout.decode())

    def test_push_through_pre_commit_framework(self):
        repo = self.private_repo()
        self.write(repo, 'app.py', LEAKY)
        self.assertEqual(self.commit(repo, public=False).returncode, 0)
        head = self.sb.git('rev-parse', 'HEAD', cwd=repo).stdout.decode().strip()
        env = {'PRE_COMMIT_TO_REF': head, 'PRE_COMMIT_FROM_REF': '', 'PRE_COMMIT_LOCAL_BRANCH': 'refs/heads/main',
               'PRE_COMMIT_REMOTE_BRANCH': 'refs/heads/main', 'PRE_COMMIT_REMOTE_URL': 'https://github.com/someone/demo.git',
               'OPEN_PUSHSCAN_VISIBILITY': 'public'}
        r = self.sb.ops('hook', 'pre-push', cwd=repo, env=env)  # the framework gives no input, only these variables
        self.assertEqual(r.returncode, 1, r.stderr.decode())
        self.assertIn('stopped this push', r.stderr.decode())

    def test_uninstall(self):
        r = self.sb.ops('uninstall')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.sb.git('config', '--global', 'core.hooksPath').stdout.strip(), b'')


if __name__ == '__main__':
    unittest.main()
