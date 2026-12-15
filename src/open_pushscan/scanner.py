"""Apply every rule to what is about to be made public."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, asdict

from . import config, media
from . import fingerprints as fpmod
from .rules import (AI_CONTENT, AI_FILES, AI_MESSAGE, AI_STAMP, BUILTIN_ALLOW, DEPENDENCY_FILES, EXAMPLE_FILES, LEGAL_FILES,
                    MEDIA_EXT, NOT_ENGLISH, ROLE_EMAIL, SENSITIVE_FILES, SKIP_PATHS, TEXT_RULES)

INLINE_ALLOW = re.compile(r'(?i)open-pushscan\s*:\s*allow')
AI_AUTHOR = re.compile(r'(?i)\b(?:claude|anthropic|codex|copilot|chatgpt|cursor|gemini|aider)\b'
                       r'|cursoragent|devin-ai-integration|google-labs-jules|openhands-agent|sweep-ai')
SECRET_RULES = {'private-key', 'api-key', 'password', 'url-credentials', 'webhook', 'high-entropy', 'gitleaks'}
# When matches overlap, the lower tier wins; inside a tier the longer match wins.
TIER = {'private-key': 0, 'api-key': 0, 'webhook': 0, 'fingerprint': 1, 'team': 1, 'personal': 1, 'local-path': 1,
        'password': 2, 'url-credentials': 2, 'high-entropy': 2, 'ai-note': 4, 'ai-signature': 4, 'ai-generated': 4}
ORDER = {'content': 0, 'filename': 1, 'file': 1, 'metadata': 2, 'message': 3, 'author': 4, 'committer': 4, 'tag': 5}


@dataclass
class Finding:
    rule: str
    text: str
    path: str = ''
    line: int = 0
    commit: str = ''
    where: str = 'content'  # content, filename, file, message, author, committer, tag, metadata
    detail: str = ''

    def to_dict(self):
        return asdict(self)


def _variants(value: str) -> set:
    v = {value}
    if '\\' in value or '/' in value:
        v |= {value.replace('\\', '/'), value.replace('/', '\\'), value.replace('/', '\\').replace('\\', '\\\\')}
    return {x for x in v if x}


class Scanner:
    def __init__(self, repo: str = '', fingerprints=None, ai=None, large_mb=None, team=True):
        if fingerprints is None:
            fingerprints = config.fingerprints() or fpmod.detect()
        self.fp_map = {}
        for fp in fingerprints:
            for var in _variants(fp.value):
                self.fp_map[var.lower()] = fp
        alts = sorted(self.fp_map, key=len, reverse=True)
        self.fp_re = (re.compile(r'(?i)(?<![A-Za-z0-9])(?:' + '|'.join(re.escape(a) for a in alts) + r')(?![A-Za-z0-9])')
                      if alts else None)
        self.rules = (config.team_rules() if team else []) + config.personal_rules()
        self.allow = BUILTIN_ALLOW + config.allow_patterns()
        self.skip = config.skip_patterns()
        self.allowed = {(a.get('rule'), a.get('text')) for a in config.allowed() if a.get('repo') in (repo, '*')}
        self.ai = (config.get('ai_checks') != 'off') if ai is None else ai
        self.message_language = config.get('commit_language').strip().lower()
        try:
            self.subject_max = int(config.get('commit_subject_max').strip() or 0)
        except ValueError:
            self.subject_max = 0
        try:
            self.large = float(large_mb if large_mb is not None else config.get('large_file_mb')) * 1_000_000
        except ValueError:
            self.large = 50_000_000

    # ------------------------------------------------------------ text

    def _allowed(self, rule: str, text: str, line: str) -> bool:
        if (rule, text) in self.allowed or ('*', text) in self.allowed:
            return True
        if any(a.fullmatch(text) for a in self.allow):
            return True
        if rule in ('password', 'high-entropy', 'url-credentials') and any(a.fullmatch(line.strip()) for a in self.allow):
            return True
        return False

    def scan_text(self, text: str, where='content', path='', line=0, commit='', ai_kind=None) -> list:
        if not text:
            return []
        if INLINE_ALLOW.search(text):
            return [Finding('inline-allow', text.strip()[:160], path, line, commit, where)]
        text = text[:5000]
        cands = []  # (priority, start, end, rule, shown text, detail)
        if self.fp_re:
            for m in self.fp_re.finditer(text):
                fp = self.fp_map.get(m.group(0).lower())
                cands.append((TIER['fingerprint'], m.start(), m.end(), 'fingerprint', m.group(0), fp.label if fp else ''))
        for name, rx, source in self.rules:
            for m in rx.finditer(text):
                if m.group(0):
                    cands.append((TIER[source], m.start(), m.end(), source, m.group(0), name))
        relaxed = set()
        if path and DEPENDENCY_FILES.search(path):
            relaxed |= {'private-ip', 'private-ipv6', 'mac-address'}
        if path and LEGAL_FILES.search(path):
            relaxed |= {'email', 'tw-mobile'}
        if path and EXAMPLE_FILES.search(path):
            relaxed |= {'private-ip', 'private-ipv6', 'internal-host', 'email', 'mac-address', 'local-path'}
        for rid, rx, grp, ok in TEXT_RULES:
            if rid in relaxed:
                continue
            for m in rx.finditer(text):
                value = m.group(grp) if grp else m.group(0)
                if not value or (ok and not ok(value)):
                    continue
                if rid == 'private-ip' and text[max(0, m.start() - 2):m.start()] in ('==', '>=', '<=', '~='):
                    continue  # a package version, not an address
                if rid == 'email' and ROLE_EMAIL.search(value):
                    continue  # public service or role address, not a person
                s, e = (m.start(grp), m.end(grp)) if grp else (m.start(), m.end())
                cands.append((TIER.get(rid, 3), s, e, rid, m.group(0), ''))
        if self.ai and ai_kind:
            groups = ([(AI_CONTENT, 'ai-note'), (AI_STAMP, 'ai-generated')] if ai_kind == 'content' else
                      [(AI_MESSAGE, 'ai-signature'), (AI_CONTENT, 'ai-note')])
            for rxs, rule in groups:
                for rx in rxs:
                    for m in rx.finditer(text):
                        cands.append((TIER[rule], m.start(), m.end(), rule, m.group(0), ''))
        out, kept = [], []
        for pri, s, e, rule, shown, detail in sorted(cands, key=lambda c: (c[0], -(c[2] - c[1]), c[1])):
            if any(s < ke and ks < e for ks, ke in kept):
                continue
            if self._allowed(rule, shown, text):
                continue
            kept.append((s, e))
            out.append(Finding(rule, shown, path, line, commit, where, detail))
        return out

    # ------------------------------------------------------------ commit details

    def scan_identity(self, ident: str, field: str, commit: str) -> list:
        out = []
        for f in self.scan_text(ident, field, commit=commit):
            if f.rule in ('fingerprint', 'team', 'personal', 'email', 'local-path', 'private-ip', 'internal-host'):
                detail = f.detail or f.rule
                out.append(Finding('commit-identity', f.text, '', 0, commit, field, detail))
            else:
                out.append(f)
        if self.ai and AI_AUTHOR.search(ident) and not self._allowed('ai-signature', ident, ident):
            out.append(Finding('ai-signature', ident, '', 0, commit, field, ''))
        return out

    def scan_message(self, message: str, commit: str) -> list:
        out = []
        lines = message.splitlines()
        for i, line in enumerate(lines, 1):
            out += self.scan_text(line, 'message', '', i, commit, ai_kind='message')
        if self.message_language == 'en':
            for i, line in enumerate(lines, 1):
                if NOT_ENGLISH.search(line) and not INLINE_ALLOW.search(line):
                    shown = line.strip()[:120]
                    if not self._allowed('message-language', shown, line):
                        out.append(Finding('message-language', shown, '', i, commit, 'message'))
                    break  # one item per message is enough
        subject = next((line.strip() for line in lines if line.strip()), '')
        if self.subject_max > 0 and len(subject) > self.subject_max and not INLINE_ALLOW.search(subject):
            shown = f'{len(subject)}/{self.subject_max}: ' + (subject[:60] + '…' if len(subject) > 60 else subject)
            if not self._allowed('subject-length', subject, subject):
                out.append(Finding('subject-length', shown, '', 1, commit, 'message'))
        return out

    # ------------------------------------------------------------ a commit or the working changes

    def skipped(self, path: str) -> bool:
        return bool(SKIP_PATHS.search(path) or any(p.search(path) for p in self.skip))

    def scan_change(self, change, blob, size) -> list:
        commit = change.commit[:7] if change.commit else ''
        out = []
        if change.author:
            out += self.scan_identity(change.author, 'author', commit)
        if change.committer and change.committer != change.author:
            out += self.scan_identity(change.committer, 'committer', commit)
        if change.message:
            out += self.scan_message(change.message, commit)
        for path, status in change.files.items():
            if status == 'D' or self.skipped(path):
                continue
            if SENSITIVE_FILES.search(path):
                out.append(Finding('sensitive-file', path, path, 0, commit, 'file'))
            if self.ai and AI_FILES.search(path):
                out.append(Finding('ai-config', path, path, 0, commit, 'file'))
            for f in self.scan_text(path, 'filename', path, 0, commit):
                if f.rule in ('fingerprint', 'team', 'personal', 'email', 'tw-id', 'tw-mobile'):
                    out.append(f)
            n = size(change, path)
            if n > self.large:
                out.append(Finding('large-file', f'{n / 1_000_000:.0f} MB', path, 0, commit, 'file'))
            if MEDIA_EXT.search(path):
                found, texts = media.inspect(path, blob(change, path))
                for rule, detail in found:
                    if not self._allowed(rule, detail, detail):
                        out.append(Finding(rule, detail, path, 0, commit, 'metadata'))
                for t in texts:
                    for piece in t.splitlines():
                        out += self.scan_text(piece, 'metadata', path, 0, commit)
        for path, ln, text in change.lines:
            if self.skipped(path) or (self.ai and AI_FILES.search(path)):
                continue
            out += self.scan_text(text, 'content', path, ln, commit, ai_kind='content')
        return out


# ---------------------------------------------------------------- gitleaks (used only when installed)

def gitleaks(rev_args=None, staged=False) -> list:
    exe = shutil.which('gitleaks')
    if not exe:
        return []
    fd, report = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    attempts = []
    if staged:
        attempts = [[exe, 'git', '--staged', '--pre-commit'], [exe, 'protect', '--staged']]
    else:
        opts = ' '.join(rev_args or [])
        attempts = [[exe, 'git', f'--log-opts={opts}'], [exe, 'detect', f'--log-opts={opts}']]
    try:
        for args in attempts:
            p = subprocess.run(args + ['--no-banner', '--exit-code', '0', '--report-format', 'json', '--report-path', report],
                               capture_output=True, timeout=300)
            if p.returncode == 0:
                break
        else:
            return []
        with open(report, encoding='utf-8') as f:
            items = json.load(f) or []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    finally:
        try:
            os.remove(report)
        except OSError:
            pass
    out = []
    for it in items:
        secret = it.get('Secret') or it.get('Match') or ''
        out.append(Finding('gitleaks', secret, it.get('File', ''), it.get('StartLine', 0) or 0,
                           (it.get('Commit') or '')[:7], 'content', it.get('RuleID', '')))
    return out
