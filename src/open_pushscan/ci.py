"""The GitHub Action: check what a push or pull request adds. Runs on GitHub, so it cannot see your computer's
fingerprints; it checks the general rules, keys, AI traces, and team rules given through a secret."""
from __future__ import annotations

import json
import os
import subprocess

from . import config, gitscan, report
from .i18n import t
from .rules import RULES
from .scanner import Scanner, gitleaks

ZERO = '0' * 40


def _git(*args) -> str:
    p = subprocess.run(['git', *args], capture_output=True)
    return p.stdout.decode().strip() if p.returncode == 0 else ''


def _exists(sha) -> bool:
    return bool(sha) and subprocess.run(['git', 'cat-file', '-e', f'{sha}^{{commit}}'], capture_output=True).returncode == 0


def _range() -> list:
    # a checkout without `fetch-depth: 0` has only the latest commit; get the rest so the pushed range can be read
    if _git('rev-parse', '--is-shallow-repository') == 'true':
        subprocess.run(['git', 'fetch', '--no-tags', '--quiet', '--unshallow', 'origin'], capture_output=True)
    event = os.environ.get('GITHUB_EVENT_NAME', '')
    try:
        with open(os.environ.get('GITHUB_EVENT_PATH', ''), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if event.startswith('pull_request'):
        base = data.get('pull_request', {}).get('base', {}).get('sha')
        head = data.get('pull_request', {}).get('head', {}).get('sha')
        if _exists(base) and _exists(head):
            return [f"{_git('merge-base', base, head) or base}..{head}"]
    before, after = data.get('before'), data.get('after') or os.environ.get('GITHUB_SHA', 'HEAD')
    if before != ZERO and _exists(before):  # after a force push the old commit may be gone
        return [f'{before}..{after}']
    default = data.get('repository', {}).get('default_branch')
    ref = data.get('ref') or os.environ.get('GITHUB_REF', '')
    if default and ref != f'refs/heads/{default}':  # a new branch or tag
        commit = _git('rev-parse', f'{after}^{{commit}}') or after
        mb = _git('merge-base', f'origin/{default}', commit)
        if mb == commit:
            return []  # it points at commits already on the default branch, which were checked when pushed
        if mb:
            return [f'{mb}..{commit}']
    return [after]  # the first push of the default branch, or its old commit is gone: check everything


def run(l: str) -> int:
    rules = os.environ.get('INPUT_TEAM_RULES') or os.environ.get('OPEN_PUSHSCAN_RULES') or ''
    if rules.strip():
        config.ensure()
        os.makedirs(config.path('team'), exist_ok=True)
        with open(config.path('team', 'rules.txt'), 'w', encoding='utf-8') as f:
            f.write(rules)
    scanner = Scanner(repo='ci', fingerprints=[])
    rng = _range()
    if not rng:
        print(t('ci_nothing', l))
        return 0
    findings = []
    for c in gitscan.commits(rng):
        findings += scanner.scan_change(c, gitscan.blob, gitscan.size)
    findings += gitleaks(rng)
    findings, notes = report.split(findings)
    for f in notes:
        loc = f'file={f.path},line={f.line},' if f.path and f.line else ''
        print(f'::warning {loc}title=open-pushscan::{t("notes", l, n=1).rstrip("：:")}')
    if notes:
        print(report.render_notes(notes, l))
    items = report.group(findings)
    if not items:
        print(t('check_clean', l, what=' '.join(rng)))
        return 0
    for item in items:
        rule = RULES.get(item['rule'])
        title = rule.title[l] if rule else item['rule']
        loc = f"file={item['path']},line={item['line']}," if item.get('path') and item.get('line') else (f"file={item['path']}," if item.get('path') else '')
        print(f'::error {loc}title=open-pushscan::{title}')
    print(report.render(items, t('ci_found', l, n=len(items)), [], l, limit=10_000))
    return 1
