"""Where settings live and how they are read. Nothing here is ever written into a repository.

Folder (Linux/macOS ~/.config/open-pushscan, Windows %APPDATA%\\open-pushscan):
  config.ini         language, team rules address, large file size, AI checks on/off, private hosts,
                     commit_language (en: commit messages must be in English; off by default),
                     commit_subject_max (longest commit subject line allowed, e.g. 72; off by default)
  fingerprints.txt   names and addresses that identify you (found by setup; you can add or remove lines)
  rules.txt          your own rules: a word per line, "re:" + regular expression, or "name<TAB>regular expression"
  allow.txt          regular expressions that are always fine
  skip.txt           paths (regular expressions) that are never checked
  allowed.json       items allowed with `open-pushscan allow`
  private-only.txt   repositories marked with `open-pushscan mark private-only` (only reminded, never stopped)
  team/              a copy of your team's rules repository
  state/             last report of each repository, cache of public/private answers
"""
from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
import shutil
import subprocess
import time

from .fingerprints import Fingerprint

APP = 'open-pushscan'


def config_dir() -> str:
    if os.environ.get('OPEN_PUSHSCAN_HOME'):
        return os.environ['OPEN_PUSHSCAN_HOME']
    if os.name == 'nt':
        return os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), APP)
    return os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config'), APP)


def path(*parts) -> str:
    return os.path.join(config_dir(), *parts)


def ensure() -> None:
    os.makedirs(path('state'), exist_ok=True)


# ---------------------------------------------------------------- config.ini

DEFAULTS = {'language': 'auto', 'team_url': '', 'large_file_mb': '50', 'ai_checks': 'on', 'private_hosts': '',
            'commit_language': '', 'commit_subject_max': ''}


def load() -> configparser.ConfigParser:
    """Settings with their defaults. A file without the [open-pushscan] heading still counts (people often add just
    the one line), and a file that cannot be read leaves the defaults, so the checks never stop because of it."""
    cp = configparser.ConfigParser()
    cp['open-pushscan'] = dict(DEFAULTS)
    try:
        with open(path('config.ini'), encoding='utf-8-sig') as f:
            text = f.read()
    except OSError:
        return cp
    if not re.search(r'^\s*\[', text, re.M):
        text = '[open-pushscan]\n' + text
    try:
        cp.read_string(text)
    except configparser.Error:
        cp = configparser.ConfigParser()
        cp['open-pushscan'] = dict(DEFAULTS)
    return cp


def get(key: str) -> str:
    return load()['open-pushscan'].get(key, DEFAULTS.get(key, ''))


def set_value(key: str, value: str) -> None:
    ensure()
    cp = load()
    cp['open-pushscan'][key] = value
    with open(path('config.ini'), 'w', encoding='utf-8') as f:
        cp.write(f)


# ---------------------------------------------------------------- simple line files

def read_lines(name: str) -> list:
    try:
        with open(path(name), encoding='utf-8') as f:
            return [l.rstrip('\n') for l in f if l.strip() and not l.lstrip().startswith('#')]
    except OSError:
        return []


def fingerprints(include_off: bool = False) -> list:
    """Lines look like "value    # label". A line starting with "-" is turned off (kept so setup does not add it back)."""
    out = []
    for line in read_lines('fingerprints.txt'):
        value, _, label = line.partition('#')
        value = value.strip()
        off = value.startswith('-')
        if off:
            value = value[1:].strip()
        if value and (include_off or not off):
            out.append(Fingerprint(('-' if off and include_off else '') + value, label.strip() or 'added'))
    return out


def write_fingerprints(items: list) -> None:
    ensure()
    head = ('# open-pushscan: names and addresses that identify you. Anything here is reported when it shows up\n'
            '# in something about to be made public. Add a line to add one; put "-" in front of a line to stop checking it.\n'
            '# 會被當成你的指紋的名稱和位址。要多查一個就加一行；不想查的，在那一行最前面加上「-」。\n')
    width = max((len(f.value) for f in items), default=0) + 4
    with open(path('fingerprints.txt'), 'w', encoding='utf-8') as f:
        f.write(head)
        for fp in items:
            f.write(f'{fp.value.ljust(width)}# {fp.label}\n')


def _rule_lines(lines: list, source: str) -> list:
    """(name, compiled regex, source) from rule lines."""
    out = []
    for line in lines:
        line = line.strip()
        try:
            if line.startswith('re:'):
                out.append((line[3:].strip(), re.compile(line[3:].strip()), source))
            elif '\t' in line:
                name, _, pat = line.partition('\t')
                out.append((name.strip(), re.compile(pat.strip()), source))
            else:
                word = line
                out.append((word, re.compile(r'(?i)(?<![A-Za-z0-9])' + re.escape(word) + r'(?![A-Za-z0-9])'), source))
        except re.error:
            continue
    return out


def personal_rules() -> list:
    return _rule_lines(read_lines('rules.txt'), 'personal')


def team_rules() -> list:
    rules = []
    base = path('team')
    if not os.path.isdir(base):
        return rules
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d != '.git']
        for name in sorted(files):
            if name.endswith('.txt'):
                try:
                    with open(os.path.join(root, name), encoding='utf-8') as f:
                        lines = [l.rstrip('\n') for l in f if l.strip() and not l.lstrip().startswith('#')]
                except OSError:
                    continue
                rules += _rule_lines(lines, 'team')
    return rules


def allow_patterns() -> list:
    out = []
    for line in read_lines('allow.txt'):
        try:
            out.append(re.compile(line.strip()))
        except re.error:
            pass
    return out


def skip_patterns() -> list:
    out = []
    for line in read_lines('skip.txt'):
        try:
            out.append(re.compile(line.strip()))
        except re.error:
            pass
    return out


# ---------------------------------------------------------------- repositories that will never be public

def private_only() -> set:
    return {line.split('#')[0].strip().lower() for line in read_lines('private-only.txt') if line.split('#')[0].strip()}


def set_private_only(repos: list, on: bool) -> None:
    ensure()
    marked = private_only()
    marked = (marked | set(repos)) if on else (marked - set(repos))
    with open(path('private-only.txt'), 'w', encoding='utf-8') as f:
        f.write('# open-pushscan: repositories that will never be public. Commits and pushes to them are only reminded,\n'
                '# not stopped. Change with `open-pushscan mark private-only` and `open-pushscan mark normal`.\n'
                '# 永遠不會公開的 repo：commit 和 push 只提醒、不擋。\n')
        for r in sorted(marked):
            f.write(r + '\n')


# ---------------------------------------------------------------- allowed items and reports

def repo_key(top: str, url: str) -> str:
    base = url or top
    return hashlib.sha256(base.encode('utf-8')).hexdigest()[:16]


def allowed() -> list:
    try:
        with open(path('allowed.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def add_allowed(rule: str, text: str, repo: str) -> None:
    ensure()
    items = allowed()
    entry = {'rule': rule, 'text': text, 'repo': repo, 'added': time.strftime('%Y-%m-%d')}
    if not any(i.get('rule') == rule and i.get('text') == text and i.get('repo') == repo for i in items):
        items.append(entry)
    with open(path('allowed.json'), 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=1)


def save_report(repo: str, findings: list) -> None:
    ensure()
    with open(path('state', f'report-{repo}.json'), 'w', encoding='utf-8') as f:
        json.dump(findings, f, ensure_ascii=False)


def last_report(repo: str) -> list:
    try:
        with open(path('state', f'report-{repo}.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


# ---------------------------------------------------------------- team rules repository

def update_team(force: bool = False) -> bool:
    """Pull the team rules at most once a day. Never stops a commit or push if it fails."""
    base = path('team')
    if not os.path.isdir(os.path.join(base, '.git')):
        return False
    stamp = path('state', 'team-updated')
    try:
        if not force and time.time() - os.path.getmtime(stamp) < 86400:
            return False
    except OSError:
        pass
    try:
        subprocess.run(['git', '-C', base, 'pull', '--ff-only', '-q'], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    ensure()
    with open(stamp, 'w') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M'))
    return True


def clone_team(url: str) -> bool:
    base = path('team')
    if os.path.isdir(base):
        shutil.rmtree(base, ignore_errors=True)
    ensure()
    p = subprocess.run(['git', 'clone', '-q', '--depth', '1', url, base], capture_output=True)
    if p.returncode == 0:
        set_value('team_url', url)
        with open(path('state', 'team-updated'), 'w') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M'))
    return p.returncode == 0


# ---------------------------------------------------------------- from git-public-check

OLD = os.path.expanduser('~/.config/git-public-check')


def migrate_old() -> list:
    """Copy git-public-check's rule files the first time. Returns the names copied."""
    copied = []
    pairs = [('patterns.txt', 'rules.txt'), ('allow.txt', 'allow.txt'), ('skip.txt', 'skip.txt')]
    ensure()
    for src, dst in pairs:
        s, d = os.path.join(OLD, src), path(dst)
        if os.path.exists(s) and not os.path.exists(d):
            shutil.copyfile(s, d)
            copied.append(dst)
    return copied
