"""Install once per computer. git's global core.hooksPath points at our folder, so every repository
(including ones cloned later) is checked. Each repository's own hooks (for example git-lfs) still run after ours.
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys

from . import config

CHECKED = ('pre-commit', 'commit-msg', 'pre-push')
# Hooks we do not check, but must keep running for tools such as git-lfs, husky or pre-commit.
PASS_THROUGH = ('applypatch-msg', 'pre-applypatch', 'post-applypatch', 'prepare-commit-msg', 'post-commit', 'pre-rebase',
                'post-checkout', 'post-merge', 'pre-merge-commit', 'post-rewrite', 'pre-auto-gc', 'reference-transaction',
                'push-to-checkout', 'sendemail-validate', 'post-index-change')
MARK = '# open-pushscan'


def hooks_dir() -> str:
    return config.path('hooks')


def _python() -> str:
    return sys.executable.replace('\\', '/')


def _script(name: str) -> str:
    py = _python()
    stdin = name in ('pre-push', 'reference-transaction', 'post-rewrite', 'pre-receive')
    chain = f'''own="$(git rev-parse --git-dir)/hooks/{name}"
if [ -f "$own" ] && ! grep -q -e git-public-check -e open-pushscan "$own" 2>/dev/null; then
  {'printf "%s" "$input" | ' if stdin else ''}"$own" "$@" || exit $?
fi
prev="$(git config --global open-pushscan.previousHooksPath)"
if [ -n "$prev" ] && [ -f "$prev/{name}" ]; then
  {'printf "%s" "$input" | ' if stdin else ''}"$prev/{name}" "$@" || exit $?
fi
exit 0
'''
    lines = ['#!/bin/sh', f'{MARK}: made by `open-pushscan setup`; run it again to rebuild this file.']
    if stdin:
        lines.append('input="$(cat; echo x)"; input="${input%x}"')
    if name in CHECKED:
        call = f'"{py}" -m open_pushscan hook {name} "$@"'
        lines.append(f'printf "%s" "$input" | {call} || exit 1' if stdin else f'{call} || exit 1')
    return '\n'.join(lines) + '\n' + chain


def global_hooks_path() -> str:
    p = subprocess.run(['git', 'config', '--global', '--get', 'core.hooksPath'], capture_output=True)
    return p.stdout.decode().strip()


def installed() -> bool:
    return os.path.normcase(os.path.abspath(os.path.expanduser(global_hooks_path() or '-'))) == os.path.normcase(os.path.abspath(hooks_dir()))


def install() -> str:
    """Write the hook scripts and point git at them. Returns the previous global hooksPath, if any."""
    d = hooks_dir()
    os.makedirs(d, exist_ok=True)
    for name in CHECKED + PASS_THROUGH:
        p = os.path.join(d, name)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(_script(name))
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    prev = global_hooks_path()
    was_ours = installed()
    if prev and not was_ours:
        subprocess.run(['git', 'config', '--global', 'open-pushscan.previousHooksPath', prev], check=False)
    subprocess.run(['git', 'config', '--global', 'core.hooksPath', d.replace('\\', '/')], check=True)
    return prev if prev and not was_ours else ''


def uninstall() -> None:
    prev = subprocess.run(['git', 'config', '--global', '--get', 'open-pushscan.previousHooksPath'], capture_output=True).stdout.decode().strip()
    if installed():
        if prev:
            subprocess.run(['git', 'config', '--global', 'core.hooksPath', prev], check=False)
        else:
            subprocess.run(['git', 'config', '--global', '--unset', 'core.hooksPath'], check=False)
    subprocess.run(['git', 'config', '--global', '--unset', 'open-pushscan.previousHooksPath'], check=False, capture_output=True)
    d = hooks_dir()
    if os.path.isdir(d):
        for name in os.listdir(d):
            try:
                os.remove(os.path.join(d, name))
            except OSError:
                pass
        try:
            os.rmdir(d)
        except OSError:
            pass


def repo_override(cwd: str = '.') -> str:
    """A repository can set its own core.hooksPath, which hides ours. Returns it, or ''."""
    p = subprocess.run(['git', 'config', '--local', '--get', 'core.hooksPath'], capture_output=True, cwd=cwd)
    return p.stdout.decode().strip()


def find_overrides(root: str, max_depth: int = 6, limit: int = 2000) -> list:
    """Repositories under root that set their own hooksPath (so our checks do not run there)."""
    found, seen = [], 0
    skip = {'node_modules', '.cache', '.venv', 'venv', '__pycache__', '.git', 'site-packages', '.local', 'snap', '.npm', '.cargo'}
    root_depth = root.rstrip(os.sep).count(os.sep)
    for cur, dirs, _files in os.walk(root):
        seen += 1
        if seen > limit:
            break
        if os.path.isdir(os.path.join(cur, '.git')):
            hp = repo_override(cur)
            if hp:
                found.append((cur, hp))
        if cur.count(os.sep) - root_depth >= max_depth:
            dirs[:] = []
        else:
            dirs[:] = [d for d in dirs if d not in skip and not d.startswith('.')]
    return found
