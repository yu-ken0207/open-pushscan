import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from open_pushscan.fingerprints import Fingerprint, usable  # noqa: E402
from open_pushscan.scanner import Scanner  # noqa: E402


def make_scanner(**kw):
    os.environ['OPEN_PUSHSCAN_HOME'] = tempfile.mkdtemp()
    fps = [Fingerprint('laptop-jane', 'host'), Fingerprint('jdoe', 'account'), Fingerprint('/home/jdoe', 'home'),
           Fingerprint('C:\\Users\\JDOE', 'home'), Fingerprint('192.168.7.42', 'ip'), Fingerprint('LAB7', 'added')]  # open-pushscan: allow
    return Scanner(repo='t', fingerprints=fps, **kw)


class Catches(unittest.TestCase):
    """Each line must be reported with the given rule."""
    CASES = [
        ('server = "http://192.168.7.42:8080"', 'fingerprint'),  # open-pushscan: allow
        ('ssh build@laptop-jane', 'fingerprint'),
        ('author: pat_LAB7', 'fingerprint'),
        ('data = "/home/jdoe/projects/x.csv"', 'local-path'),  # open-pushscan: allow
        ('data = "C:\\\\Users\\\\JDOE\\\\x.csv"', 'fingerprint'),
        ('open("/Users/alice/notes.txt")', 'local-path'),  # open-pushscan: allow
        ('host = "10.20.30.40"', 'private-ip'),  # open-pushscan: allow
        ('ping 100.101.102.103', 'private-ip'),  # open-pushscan: allow
        ('addr fd12:3456:789a::1', 'private-ipv6'),  # open-pushscan: allow
        ('url = "https://box.tail0a1b2c.ts.net/"', 'internal-host'),  # open-pushscan: allow
        ('url = "http://nas.home.lan/share"', 'internal-host'),  # open-pushscan: allow
        ('mac 3c:22:fb:12:34:56', 'mac-address'),  # open-pushscan: allow
        ('contact = "jane.doe@gmail.com"', 'email'),  # open-pushscan: allow
        ('id = "B200000004"', 'tw-id'),  # open-pushscan: allow
        ('call 0912-345-678', 'tw-mobile'),  # open-pushscan: allow
        ('-----BEGIN OPENSSH PRIVATE KEY-----', 'private-key'),  # open-pushscan: allow
        ('token = "ghp_' + 'A1b2' * 9 + '"', 'api-key'),
        ('ANTHROPIC = "sk-ant-api03-' + 'Qm7vT2pLk9Zr4Xw8Bn3Hc6Jd1Fg5Sa0' + '"', 'api-key'),
        ('aws AKIAABCDEFGHIJKLMNOP', 'api-key'),  # open-pushscan: allow
        ('hook https://discord.com/api/webhooks/123/abcDEF_ghi', 'webhook'),  # open-pushscan: allow
        ('db = "postgres://admin:s3cretPass@db.acme-corp.io/app"', 'url-credentials'),  # open-pushscan: allow
        ('password = "hunter2hunter2"', 'password'),  # open-pushscan: allow
        ('signing_key = "q8F3kLz9Xv2Rm7Tp4Wn6Yb1Hc5Jd0Ge"', 'high-entropy'),  # open-pushscan: allow
        ('API_SECRET=q8F3kLz9Xv2Rm7Tp4Wn6Yb1Hc5Jd0Ge', 'high-entropy'),
    ]

    def test_catches(self):
        s = make_scanner()
        for line, rule in self.CASES:
            with self.subTest(line=line):
                rules = [f.rule for f in s.scan_text(line, path='src/app.py', line=1)]
                self.assertIn(rule, rules, f'{line!r} gave {rules}')


class Ignores(unittest.TestCase):
    """Each (path, line) must not be reported."""
    CASES = [
        ('src/a.py', 'net = "192.168.0.0/16"'),
        ('src/a.py', 'bcast = "10.1.2.255"'),
        ('src/a.py', 'link = "169.254.10.1"'),
        ('src/a.py', 'v6 = "fe80::1"'),
        ('src/a.py', 'local = "127.0.0.1" and "0.0.0.0"'),
        ('requirements.txt', 'nvidia-curand-cu12==10.3.5.147'),
        ('environment.yml', '  - cuda-nvrtc=10.9.0.58'),  # open-pushscan: allow
        ('src/a.py', 'tokenizer = AutoTokenizer.from_pretrained(name)'),
        ('src/a.go', 'usage.CompletionTokens = chunk.Usage.PromptTokens'),
        ('tests/t.py', 'API_KEY = "test-api-key"'),
        ('src/a.py', 'password = "change-me-please"'),
        ('src/a.py', 'token = "your-token-here"'),
        ('src/a.py', 'email = "1+jane@users.noreply.github.com"'),
        ('src/a.py', 'mail support@github.com for help'),
        ('LICENSE', 'Contact: legal-person@university.edu'),
        ('USE_POLICY.md', 'report to LlamaUseReport@meta.com'),
        ('.env.example', 'HOST=10.0.3.7'),  # open-pushscan: allow
        ('src/a.ts', "'my-pc.tail1234.ts.net'"),
        ('src/a.py', 'example = "A123456789"'),
        ('src/a.py', 'bad checksum B123456789'),
        ('src/a.py', 'ci = "/home/runner/work/x"'),
        ('src/a.py', 'x = foo.internal.method()'),
        ('src/a.py', 'see https://github.com/jane/repo'),
        ('src/a.py', 'the user chose not to answer'),
        ('src/a.py', '問使用者選擇題'),
        ('tokenizer.json', '"LAB7": 1234,'),
    ]

    def test_ignores(self):
        s = make_scanner()
        for path, line in self.CASES:
            if s.skipped(path):
                continue
            with self.subTest(path=path, line=line):
                found = [(f.rule, f.text) for f in s.scan_text(line, path=path, line=1, ai_kind='content')]
                self.assertEqual(found, [], f'{path}: {line!r}')


class InlineAllow(unittest.TestCase):
    def test_marked_line_becomes_a_reminder(self):
        found = make_scanner().scan_text('host = "laptop-jane"  # open-pushscan: allow', path='src/a.py', line=3)  # open-pushscan: allow
        self.assertEqual([(f.rule, f.line) for f in found], [('inline-allow', 3)])


class AiTraces(unittest.TestCase):
    def test_notes_and_signatures(self):
        s = make_scanner()
        self.assertIn('ai-note', [f.rule for f in s.scan_text('配色改成藍色（使用者決定，10/30）', ai_kind='content')])  # open-pushscan: allow
        self.assertIn('ai-note', [f.rule for f in s.scan_text('Three samples, and the user picked one.', ai_kind='content')])  # open-pushscan: allow
        self.assertIn('ai-signature', [f.rule for f in s.scan_message('fix\n\nCo-Authored-By: Claude <noreply@anthropic.com>', 'abc')])
        self.assertEqual([f.rule for f in s.scan_message('fix\n\nCo-Authored-By: Jane <1+jane@users.noreply.github.com>', 'abc')], [])

    def test_assistant_style_notes(self):
        s = make_scanner()
        for line in ['# 使用者要我把逾時改成 30 秒', '依使用者的要求先不做匯出',  # open-pushscan: allow
                     '# The user asked me to keep the old flag', 'Renamed as the user requested.',  # open-pushscan: allow
                     "Kept both, per the user's request", 'You asked me to drop the cache.']:  # open-pushscan: allow
            with self.subTest(line=line):
                self.assertIn('ai-note', [f.rule for f in s.scan_text(line, ai_kind='content')])
        # in a commit message too
        self.assertIn('ai-note', [f.rule for f in s.scan_message('Shorter timeout\n\nThe user asked me to.', 'abc')])  # open-pushscan: allow

    def test_generated_by_notes(self):
        s = make_scanner()
        for line in ['<!-- Generated with Claude Code -->', '// This file was written by ChatGPT',  # open-pushscan: allow
                     '本文件由 Claude 產生']:  # open-pushscan: allow
            with self.subTest(line=line):
                self.assertIn('ai-generated', [f.rule for f in s.scan_text(line, ai_kind='content')])
        for line in ['Works with Claude Code, Codex and Cursor.', 'If you use Copilot, run setup again.',
                     'Captions generated by AI models run on your computer.', 'when the user wants to export a file']:
            with self.subTest(line=line):
                self.assertEqual([f.rule for f in s.scan_text(line, ai_kind='content')], [])

    def test_ai_accounts(self):
        s = make_scanner()
        for ident in ['Cursor Agent <1+cursoragent@users.noreply.github.com>', 'copilot-swe-agent[bot] <198982749+Copilot@users.noreply.github.com>']:
            with self.subTest(ident=ident):
                self.assertIn('ai-signature', [f.rule for f in s.scan_identity(ident, 'author', 'abc')])

    def test_off(self):
        s = make_scanner(ai=False)
        self.assertEqual(s.scan_text('（使用者決定，10/30）', ai_kind='content'), [])  # open-pushscan: allow


class MessageLanguage(unittest.TestCase):
    def test_off_by_default(self):
        self.assertEqual(make_scanner().scan_message('修正逾時', 'abc'), [])

    def test_english_only(self):
        s = make_scanner()
        s.message_language = 'en'
        self.assertEqual([f.rule for f in s.scan_message('Fix the timeout\n\n第二段說明\n第三段', 'abc')], ['message-language'])
        self.assertEqual(s.scan_message('Fix the timeout (closes #12)', 'abc'), [])


class SubjectLength(unittest.TestCase):
    def test_off_by_default(self):
        self.assertEqual(make_scanner().scan_message('x' * 300, 'abc'), [])

    def test_limit(self):
        s = make_scanner()
        s.subject_max = 72
        found = s.scan_message('Sentry: ' + 'and then more ' * 10 + '\n\nA body line can be as long as it needs ' * 3, 'abc')
        self.assertEqual([f.rule for f in found], ['subject-length'])
        self.assertTrue(found[0].text.startswith('147/72: '))
        self.assertEqual(s.scan_message('Keep .env files out of the repo\n\n' + 'body ' * 40, 'abc'), [])


class Identity(unittest.TestCase):
    def test_author_name_and_email(self):
        s = make_scanner()
        rules = [(f.rule, f.detail) for f in s.scan_identity('pat_LAB7 <jane.doe@gmail.com>', 'author', 'abc1234')]  # open-pushscan: allow
        self.assertIn(('commit-identity', 'added'), rules)
        self.assertIn(('commit-identity', 'email'), rules)
        self.assertEqual(s.scan_identity('Jane <1+jane@users.noreply.github.com>', 'author', 'abc'), [])

    def test_public_hosts_are_not_fingerprints(self):
        self.assertFalse(usable('github.com'))
        self.assertFalse(usable('ssh.github.com'))
        self.assertTrue(usable('spark-box'))


if __name__ == '__main__':
    unittest.main()
