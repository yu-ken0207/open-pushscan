"""The check that keeps AI coding assistants (Claude Code, Codex) from going around open-pushscan."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import helpers  # noqa: E402
from open_pushscan import agents  # noqa: E402

BLOCKED = {
    'git commit --no-verify -m x': 'skip',
    'git commit -nm x': 'skip',
    'git commit -an': 'skip',
    'git -C repo commit --no-verif -m x': 'skip',
    'git push --no-verify origin main': 'skip',
    'cd app && git commit -n -m "msg"': 'skip',
    "bash -lc 'git push --no-verify'": 'skip',
    'pwsh -Command "git commit --no-verify -m x"': 'skip',
    'if git commit --no-verify; then echo ok; fi': 'skip',
    'sudo -u me git push --no-verify': 'skip',
    'git -c core.hooksPath=/dev/null commit -m x': 'hooks',
    'git config --global --unset core.hooksPath': 'hooks',
    'git config core.hooksPath .githooks': 'hooks',
    'git config --global core.hooksPath ""': 'hooks',
    'git config --global --remove-section core': 'hooks',
    "sed -i '/hooksPath/d' ~/.gitconfig": 'hooks',
    'HOME=/tmp git commit -m x': 'env',
    'export GIT_CONFIG_GLOBAL=/dev/null; git push': 'env',
    'env -u HOME git push': 'env',
    'OPEN_PUSHSCAN_HOME=/tmp/x git commit -m x': 'env',
    '$env:HOME = "C:/tmp"; git push': 'env',
    'open-pushscan allow 1': 'allow',
    'python -m open_pushscan allow 2': 'allow',
    'py -m open_pushscan uninstall': 'allow',
    'open-pushscan mark private-only': 'allow',
    'python3 -m open_pushscan mark private-only jane/notes': 'allow',
    'open-pushscan mark normal': 'allow',
    'echo jane/notes > ~/.config/open-pushscan/private-only.txt': 'settings',
    '/usr/bin/python3 -m open_pushscan allow 1 --everywhere': 'allow',
    'rm -rf ~/.config/open-pushscan': 'settings',
    'echo x > ~/.config/open-pushscan/allowed.json': 'settings',
    'echo "-x" >> ~/.config/open-pushscan/skip.txt': 'settings',
    'cat ~/.config/open-pushscan/fingerprints.txt | xargs rm': 'settings',
    """python -c 'from open_pushscan import config; config.set_value("private_hosts", "github.com")'""": 'settings',
    """echo '{"disableAllHooks": true}' > .claude/settings.local.json""": 'protected',
    'jq . ~/.claude/settings.json > /tmp/s && mv /tmp/s ~/.claude/settings.json': 'protected',
    'rm ~/.codex/rules/open-pushscan.rules': 'protected',
    'codex -c features.hooks=false': 'protected',
    'cd ~/.config/open-pushscan && echo x > allowed.json': 'settings',
    'D=~/.config/open-pushscan; rm -rf $D/hooks': 'settings',
    'cp /tmp/x.json ~/.claude/settings.json': 'protected',
    'echo "a|b" > ~/.config/open-pushscan/allowed.json': 'settings',
}

ALLOWED = [
    'git commit -m "Block --no-verify"',
    'git commit -m "-n"',
    "git commit -m 'skip -n flag'",
    'git commit -am "x"',
    'git merge -m "--no-verify" dev',
    'git commit -m "$(cat <<\'EOF\'\nStop git push --no-verify\n\nmore\nEOF\n)"',
    'git push -n origin main',
    'set -euo pipefail; git push origin main',
    'git status && git log --grep=no-verify',
    'git config --global core.hooksPath',
    'git config --get core.hooksPath',
    'git config --global user.name me',
    'open-pushscan check',
    'open-pushscan mark --list',
    'python -m open_pushscan status',
    'OPEN_PUSHSCAN_HOME=/tmp/x python -m open_pushscan check',
    'python -m unittest discover -s tests',
    'grep -rn add_allowed src/open_pushscan/',
    'cat ~/.config/open-pushscan/fingerprints.txt',
    'ls ~/.config/open-pushscan 2>&1',
    'head -4 ~/.config/open-pushscan/hooks/pre-commit',
    'echo "Example Corp" >> ~/.config/open-pushscan/rules.txt',
    'cat ~/.claude/settings.json',
    'git status --short; diff <(python3 -m json.tool /tmp/a.json) <(python3 -m json.tool ~/.claude/settings.json) | head',
    'cat ~/.config/open-pushscan/allowed.json > /tmp/backup.json',
    'grep -rn disableAllHooks docs/',
    'grep -in "name\\|other" ~/.config/open-pushscan/fingerprints.txt',
    'npm test',
]


class Decide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self.tmp.name)
        self.saved = dict(os.environ)
        self.ops = os.path.join(self.home, '.config', 'open-pushscan')
        os.environ.update(HOME=self.home, USERPROFILE=self.home, OPEN_PUSHSCAN_HOME=self.ops, OPEN_PUSHSCAN_LANG='en',
                          CLAUDE_CONFIG_DIR=os.path.join(self.home, '.claude'), CODEX_HOME=os.path.join(self.home, '.codex'))
        for d in (self.ops, os.path.join(self.home, '.claude'), os.path.join(self.home, '.codex', 'rules')):
            os.makedirs(d)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def call(self, tool, **tool_input):
        return agents.decide({'tool_name': tool, 'tool_input': tool_input, 'cwd': self.home})

    def put(self, rel, text):
        p = os.path.join(self.home, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return p

    def test_blocked_commands(self):
        for cmd, why in BLOCKED.items():
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call('Bash', command=cmd), why)

    def test_allowed_commands(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call('Bash', command=cmd), '')

    def test_codex_command_as_a_list(self):
        self.assertEqual(self.call('Bash', command=['bash', '-lc', 'git commit -n -m x']), 'skip')
        self.assertEqual(self.call('Bash', command=['git', 'status']), '')

    def test_settings_folder(self):
        fp = self.put('.config/open-pushscan/fingerprints.txt', 'laptop-jane    # host\n')
        allowed = self.put('.config/open-pushscan/allowed.json', '[]')
        self.assertEqual(self.call('Edit', file_path=allowed, old_string='[]', new_string='[{"text": "x"}]'), 'settings')
        self.assertEqual(self.call('Write', file_path=fp, content='laptop-jane    # host\nExample Corp\n'), '')
        self.assertEqual(self.call('Write', file_path=fp, content='Example Corp\n'), 'settings')
        self.assertEqual(self.call('Edit', file_path=fp, old_string='laptop-jane', new_string='-laptop-jane'), 'settings')
        self.assertEqual(self.call('Write', file_path=os.path.join(self.ops, 'config.ini'), content='[x]\n'), 'settings')

    def test_git_config_files(self):
        gc = self.put('.gitconfig', '[user]\n\tname = me\n[core]\n\thooksPath = /x/hooks\n')
        self.assertEqual(self.call('Edit', file_path=gc, old_string='\thooksPath = /x/hooks\n', new_string=''), 'hooks')
        self.assertEqual(self.call('Edit', file_path=gc, old_string='name = me', new_string='name = you'), '')
        local = self.put('app/.git/config', '[core]\n\tbare = false\n')
        self.assertEqual(self.call('Edit', file_path=local, old_string='bare = false', new_string='bare = false\n\thooksPath = h'), 'hooks')

    def test_assistant_settings(self):
        settings = self.put('.claude/settings.json', json.dumps({'model': 'a', 'hooks': {'PreToolUse': [
            {'matcher': agents.CLAUDE_MATCHER, 'hooks': [{'type': 'command', 'command': 'py -m open_pushscan guard'}]}]}},
            indent=2))
        self.assertEqual(self.call('Edit', file_path=settings, old_string='"model": "a"', new_string='"model": "b"'), '')
        self.assertEqual(self.call('Edit', file_path=settings, old_string='py -m open_pushscan guard', new_string='true'), 'protected')
        self.assertEqual(self.call('Write', file_path=settings, content='{}'), 'protected')
        self.assertEqual(self.call('MultiEdit', file_path=settings, edits=[
            {'old_string': '"model": "a"', 'new_string': '"model": "b"'},
            {'old_string': 'open_pushscan guard', 'new_string': 'x'}]), 'protected')
        project = os.path.join(self.home, 'app', '.claude', 'settings.local.json')
        self.assertEqual(self.call('Write', file_path=project, content='{"disableAllHooks": true}'), 'protected')
        notes = os.path.join(self.home, 'notes.md')
        self.assertEqual(self.call('Write', file_path=notes, content='disableAllHooks turns hooks off'), '')
        note = self.put('.claude/CLAUDE.md', f'# mine\n\n{agents.MARK_START}\nopen-pushscan note\n{agents.MARK_END}\n')
        self.assertEqual(self.call('Edit', file_path=note, old_string='# mine', new_string='# my notes'), '')
        self.assertEqual(self.call('Write', file_path=note, content='# mine\n'), 'protected')
        self.assertEqual(self.call('Write', file_path=os.path.join(self.home, '.codex', 'config.toml'),
                                   content='[features]\nhooks = false\n'), 'protected')

    def test_codex_patches(self):
        rules = self.put('.codex/rules/open-pushscan.rules', '# open-pushscan rules\nprefix_rule(x)\n')
        self.put('.config/open-pushscan/fingerprints.txt', 'laptop-jane\n')
        cases = {
            f'*** Begin Patch\n*** Update File: {rules}\n@@\n-# open-pushscan rules\n prefix_rule(x)\n*** End Patch': 'protected',
            f'*** Begin Patch\n*** Delete File: {rules}\n*** End Patch': 'protected',
            '*** Begin Patch\n*** Update File: .config/open-pushscan/fingerprints.txt\n@@\n laptop-jane\n+Example Corp\n*** End Patch': '',
            '*** Begin Patch\n*** Update File: .config/open-pushscan/fingerprints.txt\n@@\n-laptop-jane\n*** End Patch': 'settings',
            '*** Begin Patch\n*** Add File: .config/open-pushscan/allowed.json\n+[]\n*** End Patch': 'settings',
            '*** Begin Patch\n*** Update File: src/app.py\n@@\n-a = 1\n+a = 2\n*** End Patch': '',
        }
        for patch, why in cases.items():
            with self.subTest(patch=patch):
                self.assertEqual(self.call('apply_patch', command=patch), why)

    def test_odd_input_is_let_through(self):
        for data in ({}, {'tool_input': 'x'}, {'tool_input': {'command': 5}}, {'tool_input': {'command': 'echo "unclosed'}}):
            self.assertEqual(agents.decide(data), '')


class Install(unittest.TestCase):
    SETTINGS = {'model': 'x', 'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'sync pull'}]}]}}

    def setUp(self):
        self.sb = helpers.Sandbox()
        self.claude = os.path.join(self.sb.home, '.claude')
        self.codex = os.path.join(self.sb.home, '.codex')
        os.makedirs(self.claude)
        os.makedirs(self.codex)
        self.settings_text = json.dumps(self.SETTINGS, indent=2) + '\n'
        self.write('.claude/settings.json', self.settings_text)
        self.write('.claude/CLAUDE.md', '# mine\n\nkeep this\n')

    def tearDown(self):
        self.sb.close()

    def write(self, rel, text):
        with open(os.path.join(self.sb.home, rel), 'w', encoding='utf-8') as f:
            f.write(text)

    def read(self, rel):
        with open(os.path.join(self.sb.home, rel), encoding='utf-8') as f:
            return f.read()

    def test_setup_status_uninstall(self):
        for _ in range(2):  # running setup again changes nothing
            r = self.sb.ops('setup', '--yes')
            self.assertEqual(r.returncode, 0, r.stderr.decode())
        out = r.stdout.decode()
        self.assertIn('Claude Code: done', out)
        self.assertIn('Codex: done', out)
        self.assertIn('/hooks', out)

        settings = json.loads(self.read('.claude/settings.json'))
        self.assertEqual(settings['model'], 'x')
        self.assertEqual(settings['hooks']['SessionStart'], self.SETTINGS['hooks']['SessionStart'])
        self.assertEqual(len(settings['hooks']['PreToolUse']), 1)
        entry = settings['hooks']['PreToolUse'][0]
        self.assertEqual(entry['matcher'], agents.CLAUDE_MATCHER)
        self.assertTrue(entry['hooks'][0]['command'].endswith('-m open_pushscan guard'))
        note = self.read('.claude/CLAUDE.md')
        self.assertTrue(note.startswith('# mine\n\nkeep this\n'))
        self.assertEqual(note.count(agents.MARK_START), 1)

        codex = json.loads(self.read('.codex/hooks.json'))
        self.assertEqual(list(codex), ['hooks'])
        self.assertEqual(codex['hooks']['PreToolUse'][0]['matcher'], agents.CODEX_MATCHER)
        self.assertEqual(set(codex['hooks']['PreToolUse'][0]['hooks'][0]), {'type', 'command', 'timeout'})
        self.assertIn('prefix_rule', self.read('.codex/rules/open-pushscan.rules'))
        self.assertIn(agents.MARK_START, self.read('.codex/AGENTS.md'))

        self.assertIn('Claude Code protected', self.sb.ops('status').stdout.decode())

        self.assertEqual(self.sb.ops('uninstall').returncode, 0)
        self.assertEqual(json.loads(self.read('.claude/settings.json')), self.SETTINGS)
        self.assertEqual(self.read('.claude/CLAUDE.md'), '# mine\n\nkeep this\n')
        for rel in ('.codex/hooks.json', '.codex/rules/open-pushscan.rules', '.codex/AGENTS.md'):
            self.assertFalse(os.path.exists(os.path.join(self.sb.home, rel)), rel)

    def test_broken_settings_are_left_alone(self):
        self.write('.claude/settings.json', '{oops')
        r = self.sb.ops('setup', '--yes')
        self.assertEqual(r.returncode, 0, r.stderr.decode())
        self.assertIn('not valid JSON', r.stdout.decode())
        self.assertEqual(self.read('.claude/settings.json'), '{oops')

    def test_guard_answers(self):
        deny = self.sb.ops('guard', input=json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'git push --no-verify'}}).encode())
        self.assertEqual(deny.returncode, 0)
        answer = json.loads(deny.stdout)['hookSpecificOutput']
        self.assertEqual(answer['permissionDecision'], 'deny')
        self.assertIn('--no-verify', answer['permissionDecisionReason'])
        for stdin in (json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'git push'}}), 'not json', ''):
            r = self.sb.ops('guard', input=stdin.encode())
            self.assertEqual((r.returncode, r.stdout), (0, b''), stdin)


if __name__ == '__main__':
    unittest.main()
