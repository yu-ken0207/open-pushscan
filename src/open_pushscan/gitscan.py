"""Read from git what is about to be committed or pushed: added lines, file names, commit details.

Everything uses plain git commands, one call per batch, so a whole history is read in a single pass.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field

ZERO = '0' * 40
DIFF_OPTS = ['--no-color', '--no-ext-diff', '--no-textconv', '--no-renames', '-U0', '--src-prefix=a/', '--dst-prefix=b/']


class GitError(Exception):
    pass


def git(*args, input=None, check=True, cwd=None) -> str:
    return git_bytes(*args, input=input, check=check, cwd=cwd).decode('utf-8', 'replace')


def git_bytes(*args, input=None, check=True, cwd=None) -> bytes:
    try:
        p = subprocess.run(['git', '-c', 'core.quotePath=false', *args], input=input, capture_output=True, cwd=cwd)
    except OSError as e:
        raise GitError(str(e))
    if check and p.returncode != 0:
        raise GitError(p.stderr.decode('utf-8', 'replace').strip())
    return p.stdout


@dataclass
class Change:
    """One commit, or the staged / uncommitted changes (commit is None)."""
    commit: str | None = None
    author: str = ''        # "Name <email>"
    committer: str = ''
    message: str = ''
    lines: list = field(default_factory=list)   # (path, line number, text) of added lines
    files: dict = field(default_factory=dict)   # path -> 'A' / 'M' / 'D'
    binary: set = field(default_factory=set)    # paths shown as binary
    source: str = 'commit'                      # 'commit', 'staged', 'working'


def _unquote(p: str) -> str:
    if len(p) >= 2 and p[0] == '"' and p[-1] == '"':
        b = p[1:-1].encode('latin-1', 'backslashreplace').decode('unicode_escape').encode('latin-1', 'replace')
        return b.decode('utf-8', 'replace')
    return p


HUNK = re.compile(r'^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def _header_path(line: str):
    """Path from "diff --git a/P b/P" (renames are off, so both sides are the same path)."""
    rest = line[len('diff --git '):]
    if rest.startswith('"'):
        m = re.match(r'^("(?:\\.|[^"\\])*") ("(?:\\.|[^"\\])*")$', rest)
        return _unquote(m.group(2))[2:] if m else None
    if (len(rest) - 5) % 2:
        return None
    n = (len(rest) - 5) // 2
    return rest[2:2 + n] if rest[:2] == 'a/' and rest[2 + n:2 + n + 3] == ' b/' else None


def parse_patch(text: str, change: Change) -> None:
    """Fill change.lines / files / binary from a unified diff made with DIFF_OPTS."""
    block = None  # dict for the file being read

    def finish():
        if not block:
            return
        path = block['new'] or block['header']
        if not path:
            return
        if block['status'] == 'D':
            change.files[block['old'] or path] = 'D'
            return
        change.files[path] = block['status']
        if block['binary']:
            change.binary.add(path)

    new_line = old_left = new_left = 0
    for raw in text.split('\n'):
        if old_left > 0 or new_left > 0:
            if raw.startswith('+'):
                if block and block['new']:
                    change.lines.append((block['new'], new_line, raw[1:]))
                new_line += 1
                new_left -= 1
                continue
            if raw.startswith('-'):
                old_left -= 1
                continue
            if raw.startswith('\\'):
                continue
            old_left = new_left = 0
        if raw.startswith('diff --git '):
            finish()
            hp = _header_path(raw)
            block = {'header': hp, 'old': hp, 'new': hp, 'status': 'M', 'binary': False}
        elif block is None:
            continue
        elif raw.startswith('new file mode'):
            block['status'] = 'A'
        elif raw.startswith('deleted file mode'):
            block['status'] = 'D'
        elif raw.startswith('--- '):
            name = raw[4:].split('\t')[0]
            block['old'] = None if name == '/dev/null' else _unquote(name)[2:]
        elif raw.startswith('+++ '):
            name = raw[4:].split('\t')[0]
            block['new'] = None if name == '/dev/null' else _unquote(name)[2:]
        elif raw.startswith('Binary files '):
            block['binary'] = True
        elif raw.startswith('@@'):
            m = HUNK.match(raw)
            if m:
                old_left = int(m.group(1)) if m.group(1) is not None else 1
                new_line = int(m.group(2))
                new_left = int(m.group(3)) if m.group(3) is not None else 1
    finish()


# ------------------------------------------------------------------- sources

def toplevel(cwd=None) -> str:
    return git('rev-parse', '--show-toplevel', cwd=cwd).strip()


def has_head() -> bool:
    return subprocess.run(['git', 'rev-parse', '--verify', '-q', 'HEAD'], capture_output=True).returncode == 0


def ident(kind='AUTHOR') -> str:
    out = git('var', f'GIT_{kind}_IDENT', check=False).strip()
    return re.sub(r'\s+\d+\s+[+-]\d{4}$', '', out)


def staged() -> Change:
    c = Change(source='staged', author=ident('AUTHOR'), committer=ident('COMMITTER'))
    parse_patch(git('diff', '--cached', *DIFF_OPTS), c)
    return c


def working() -> Change:
    """Everything not committed yet: staged, unstaged and untracked files."""
    c = Change(source='working')
    base = ['HEAD'] if has_head() else ['--cached']
    parse_patch(git('diff', *base, *DIFF_OPTS), c)
    for p in git_bytes('ls-files', '--others', '--exclude-standard', '-z').split(b'\0'):
        if not p:
            continue
        path = p.decode('utf-8', 'replace')
        c.files[path] = 'A'
        try:
            with open(path, 'rb') as f:
                data = f.read(2_000_000)
        except OSError:
            continue
        if b'\0' in data[:8000]:
            c.binary.add(path)
            continue
        for i, line in enumerate(data.decode('utf-8', 'replace').split('\n'), 1):
            c.lines.append((path, i, line.rstrip('\r')))
    return c


FMT = '%x00%x01%H%x00%an <%ae>%x00%cn <%ce>%x00%B%x00%x02'


def commits(rev_args) -> list:
    """Commits selected by git log arguments (e.g. ['abc..def'] or ['--all']), oldest first."""
    out = git('log', '--reverse', '-p', *DIFF_OPTS, f'--format={FMT}', *rev_args)
    result = []
    for chunk in out.split('\x00\x01')[1:]:
        head, _, patch = chunk.partition('\x00\x02')
        parts = head.split('\x00')
        if len(parts) < 4:
            continue
        c = Change(commit=parts[0], author=parts[1], committer=parts[2], message=parts[3].strip('\n'))
        parse_patch(patch, c)
        result.append(c)
    return result


def unpushed_args() -> list:
    """git log arguments for commits on this branch that are not on any remote yet."""
    if not has_head():
        return []
    up = subprocess.run(['git', 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}'], capture_output=True)
    if up.returncode == 0:
        return [f'{up.stdout.decode().strip()}..HEAD']
    return ['HEAD', '--not', '--remotes']


def pushed_ranges(stdin_text: str) -> tuple:
    """From pre-push input, the git log arguments for each pushed ref, and pushed tag names."""
    ranges, tags = [], []
    for line in stdin_text.splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        local_ref, local_sha, _remote_ref, remote_sha = parts
        if local_sha == ZERO:
            continue
        if local_ref.startswith('refs/tags/'):
            tags.append(local_ref[len('refs/tags/'):])
        known = remote_sha != ZERO and subprocess.run(['git', 'cat-file', '-e', remote_sha + '^{commit}'], capture_output=True).returncode == 0
        ranges.append([f'{remote_sha}..{local_sha}'] if known else [local_sha, '--not', '--remotes'])
    return ranges, tags


def blob(change: Change, path: str, limit=30_000_000) -> bytes:
    if change.source == 'working':
        try:
            with open(path, 'rb') as f:
                return f.read(limit)
        except OSError:
            return b''
    spec = f':{path}' if change.source == 'staged' else f'{change.commit}:{path}'
    p = subprocess.run(['git', 'cat-file', 'blob', spec], capture_output=True)
    return p.stdout[:limit] if p.returncode == 0 else b''


def size(change: Change, path: str) -> int:
    if change.source == 'working':
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    spec = f':{path}' if change.source == 'staged' else f'{change.commit}:{path}'
    p = subprocess.run(['git', 'cat-file', '-s', spec], capture_output=True)
    try:
        return int(p.stdout.strip()) if p.returncode == 0 else 0
    except ValueError:
        return 0


def remote_url(name: str = '') -> str:
    if not name:
        up = subprocess.run(['git', 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}'], capture_output=True)
        name = up.stdout.decode().split('/')[0].strip() if up.returncode == 0 else 'origin'
    p = subprocess.run(['git', 'remote', 'get-url', name], capture_output=True)
    return p.stdout.decode().strip() if p.returncode == 0 else ''
