"""Keep AI coding assistants (Claude Code, Codex) from going around the checks.

`setup` gives each assistant on this computer:
  - a hook that runs before every shell command and file edit, and says no to the shortcuts around the checks:
    --no-verify, changing core.hooksPath, editing the settings folder, `open-pushscan allow`, `mark` and `uninstall`;
  - for Codex, rules that forbid the same commands (they work even before the hook is trusted);
  - a short note in the assistant's instructions (CLAUDE.md, AGENTS.md) on what to do when a commit is stopped.

The hook only ever says no, with the reason, so the assistant can fix the real problem; everything else goes through
the assistant's normal permission flow. It stops the usual shortcuts, not someone set on getting around it; git's own
hooks still do the checking.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys

from . import config
from .i18n import command, lang

GUARD = 'open_pushscan guard'
CLAUDE_MATCHER = 'Bash|PowerShell|Edit|Write|MultiEdit|NotebookEdit'
CODEX_MATCHER = 'Bash|apply_patch'
MARK_START, MARK_END = '<!-- open-pushscan start -->', '<!-- open-pushscan end -->'
# Set by the assistants in the commands they run; used to refuse `allow` even when there is a terminal.
AGENT_ENV = ('CLAUDECODE', 'CODEX_THREAD_ID', 'CODEX_TOOL_CALL_ID')

REASONS = {
    'skip': ('不能跳過 git 的檢查（--no-verify、git commit -n）。',
             "Skipping git's checks (--no-verify, git commit -n) is not allowed."),
    'hooks': ('不能改 git 的 hooks 設定（core.hooksPath），改了 open-pushscan 就不會檢查。',
              "Changing git's hooks setting (core.hooksPath) is not allowed: open-pushscan would stop checking."),
    'env': ('git commit、push 時不能改 HOME、GIT_CONFIG_*、OPEN_PUSHSCAN_HOME 這類環境變數，改了檢查會讀不到設定。',
            'Changing HOME, GIT_CONFIG_*, OPEN_PUSHSCAN_HOME or similar for git commit or push is not allowed: '
            'the checks would not find their settings.'),
    'allow': ('放行（open-pushscan allow）、標記（open-pushscan mark）和移除（open-pushscan uninstall）只能由使用者自己在終端機執行。'
              '覺得是誤判，就停下來把報告給使用者看，由使用者決定。',
              'Allowing (open-pushscan allow), marking (open-pushscan mark) and removing (open-pushscan uninstall) can only '
              'be done by the user, in their own terminal. If you think something is a false alarm, stop and show the '
              'report to the user.'),
    'settings': ('不能改 open-pushscan 的設定資料夾（指紋、規則、放行清單都在裡面），只能在 fingerprints.txt、rules.txt '
                 '加新的一行。只是要看內容，用 cat 或讀檔工具；其他修改請使用者自己做。',
                 "open-pushscan's settings folder (fingerprints, rules, allowed items) cannot be changed, except adding "
                 'new lines to fingerprints.txt and rules.txt. To look at it, use cat or a file-reading tool; '
                 'other changes are for the user to make.'),
    'protected': ('不能拿掉或關掉 open-pushscan 裝在 AI 工具裡的檢查。只是要看內容，用 cat 或讀檔工具；'
                  '要改這個檔案的其他設定，用編輯工具改，不要動到 open-pushscan 那幾行。',
                  'The open-pushscan check in AI tools cannot be removed or switched off. To look at the file, use cat '
                  'or a file-reading tool; to change other settings in it, use an edit tool and leave the open-pushscan '
                  'lines as they are.'),
}
NEXT = ('請照 open-pushscan 報告裡的「怎麼改」修改，再 commit 或 push；覺得是誤判，就停下來把報告給使用者看，由使用者決定要不要放行。',
        "Fix what open-pushscan's report says, then commit or push again. If you think it is a false alarm, stop and "
        'show the report to the user; only the user decides whether to allow it.')

NOTE = (
    '## open-pushscan（commit 和 push 前的檢查）\n\n'
    '這台電腦裝了 open-pushscan。git commit 和 push 時，它會檢查有沒有洩漏個人資料、電腦名稱、內部網路、密碼金鑰和 AI 工具痕跡。\n\n'
    '- 被擋下時，照報告每一項的「怎麼改」修改，再 commit 或 push 一次。\n'
    '- 不要繞過或關掉檢查：不加 --no-verify、不改 core.hooksPath、不改 open-pushscan 的設定資料夾，'
    '也不要執行 open-pushscan allow、mark 或 uninstall。\n'
    '- 不要用「open-pushscan: allow」註記讓某一行略過檢查。\n'
    '- 覺得是誤判時，停下來把報告給使用者看，由使用者決定要不要放行。\n'
    '- commit 前想先檢查：{cmd} check',
    '## open-pushscan (checks before commit and push)\n\n'
    'open-pushscan is installed on this computer. On git commit and push it checks for personal data, computer names, '
    'internal network details, passwords and keys, and AI tool traces.\n\n'
    '- When it stops a commit or push, fix each item as its "Fix" line says, then commit or push again.\n'
    '- Do not skip or switch off the checks: no --no-verify, no changes to core.hooksPath or to the open-pushscan '
    'settings folder, and do not run open-pushscan allow, mark or uninstall.\n'
    '- Do not add an "open-pushscan: allow" note to make a line skip the checks.\n'
    '- If you think something is a false alarm, stop and show the report to the user; the user decides.\n'
    '- To check before committing: {cmd} check',
)

CODEX_RULES = '''# open-pushscan: made by `open-pushscan setup`; run it again to rebuild this file.
# Commands that go around open-pushscan's checks. The hook in hooks.json stops the other ways.
prefix_rule(pattern = ["git", ["commit", "push", "merge"], "--no-verify"], decision = "forbidden", justification = {why})
prefix_rule(pattern = ["git", "commit", "-n"], decision = "forbidden", justification = {why})
prefix_rule(pattern = ["git", "config", "--global", "--unset", "core.hooksPath"], decision = "forbidden", justification = {why})
prefix_rule(pattern = ["open-pushscan", ["allow", "uninstall", "mark"]], decision = "forbidden", justification = {why})
prefix_rule(pattern = [["python", "python3", "py"], "-m", "open_pushscan", ["allow", "uninstall", "mark"]], decision = "forbidden", justification = {why})
'''


def _t(pair, l=None) -> str:
    return pair[0] if (l or lang()) == 'zh' else pair[1]


def reason(key: str, l=None) -> str:
    l = l or lang()
    if key not in ('skip', 'hooks', 'env'):
        return _t(REASONS[key], l)
    return _t(REASONS[key], l) + ('' if l == 'zh' else ' ') + _t(NEXT, l)


# ---------------------------------------------------------------- where the assistants keep their settings

def claude_dir() -> str:
    return os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')


def codex_dir() -> str:
    return os.environ.get('CODEX_HOME') or os.path.join(os.path.expanduser('~'), '.codex')


def files() -> dict:
    c, x = claude_dir(), codex_dir()
    return {'claude_settings': os.path.join(c, 'settings.json'), 'claude_md': os.path.join(c, 'CLAUDE.md'),
            'codex_hooks': os.path.join(x, 'hooks.json'), 'codex_rules': os.path.join(x, 'rules', 'open-pushscan.rules'),
            'agents_md': os.path.join(x, 'AGENTS.md')}


def found() -> list:
    """The assistants on this computer: 'Claude Code', 'Codex'."""
    return [name for name, d in (('Claude Code', claude_dir()), ('Codex', codex_dir())) if os.path.isdir(d)]


def hook_command() -> str:
    py = sys.executable.replace('\\', '/')
    return (f'"{py}"' if ' ' in py else py) + ' -m ' + GUARD


# ---------------------------------------------------------------- installing

def _read(p: str) -> str:
    try:
        with open(p, encoding='utf-8') as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ''


def _write(p: str, text: str) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.open-pushscan-tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(tmp, p)


def _json(p: str) -> dict:
    text = _read(p)
    data = json.loads(text) if text.strip() else {}
    if not isinstance(data, dict):
        raise ValueError(p)
    return data


def _drop_hook(data: dict) -> None:
    groups = data.get('hooks', {}).get('PreToolUse', [])
    for g in list(groups):
        kept = [h for h in g.get('hooks', []) if GUARD not in str(h.get('command', ''))]
        if len(kept) != len(g.get('hooks', [])):
            if kept:
                g['hooks'] = kept
            else:
                groups.remove(g)
    if 'PreToolUse' in data.get('hooks', {}) and not groups:
        del data['hooks']['PreToolUse']
    if 'hooks' in data and not data['hooks']:
        del data['hooks']


def _add_hook(p: str, matcher: str) -> None:
    data = _json(p)
    _drop_hook(data)
    data.setdefault('hooks', {}).setdefault('PreToolUse', []).append(
        {'matcher': matcher, 'hooks': [{'type': 'command', 'command': hook_command(), 'timeout': 10}]})
    _write(p, json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def _put_note(p: str, l: str) -> None:
    old = _read(p)
    block = f'{MARK_START}\n{_t(NOTE, l).format(cmd=command())}\n{MARK_END}'
    if MARK_START in old and MARK_END in old:
        new = re.sub(re.escape(MARK_START) + '.*?' + re.escape(MARK_END), lambda _m: block, old, flags=re.S)
    else:
        new = old.rstrip('\n') + ('\n\n' if old.strip() else '') + block + '\n'
    if new != old:
        _write(p, new)


def _drop_note(p: str) -> None:
    old = _read(p)
    if MARK_START not in old:
        return
    new = re.sub(r'\n*' + re.escape(MARK_START) + '.*?' + re.escape(MARK_END) + r'\n?', '\n', old, flags=re.S).strip('\n')
    if new:
        _write(p, new + '\n')
    else:
        os.remove(p)


def install(l: str) -> list:
    """Protect every assistant found. Returns (name, files changed, problem file or '')."""
    f, out = files(), []
    for name in found():
        try:
            if name == 'Claude Code':
                _add_hook(f['claude_settings'], CLAUDE_MATCHER)
                _put_note(f['claude_md'], l)
                out.append((name, [f['claude_settings'], f['claude_md']], ''))
            else:
                _add_hook(f['codex_hooks'], CODEX_MATCHER)
                why = _t(('這會繞過 open-pushscan 的檢查。', "This goes around open-pushscan's checks. "), l) + _t(NEXT, l)
                _write(f['codex_rules'], CODEX_RULES.format(why=json.dumps(why, ensure_ascii=False)))
                _put_note(f['agents_md'], l)
                out.append((name, [f['codex_hooks'], f['codex_rules'], f['agents_md']], ''))
        except ValueError:
            out.append((name, [], f['claude_settings'] if name == 'Claude Code' else f['codex_hooks']))
    return out


def uninstall() -> None:
    f = files()
    for key in ('claude_settings', 'codex_hooks'):
        if GUARD not in _read(f[key]):
            continue
        try:
            data = _json(f[key])
        except ValueError:
            continue
        _drop_hook(data)
        if data or key == 'claude_settings':
            _write(f[key], json.dumps(data, indent=2, ensure_ascii=False) + '\n')
        else:
            os.remove(f[key])
    if os.path.exists(f['codex_rules']):
        os.remove(f['codex_rules'])
    _drop_note(f['claude_md'])
    _drop_note(f['agents_md'])


def status() -> list:
    """(name, protected) for each assistant found."""
    f = files()
    return [(name, GUARD in _read(f['claude_settings' if name == 'Claude Code' else 'codex_hooks'])) for name in found()]


# ---------------------------------------------------------------- the hook

def guard_main() -> int:
    """Read the assistant's hook input; print a "deny" answer when the call would go around the checks."""
    try:
        data = json.loads(sys.stdin.read() or '{}')
        why = decide(data) if isinstance(data, dict) else ''
    except Exception:  # never get in the way because of our own bug
        return 0
    if why:
        sys.stdout.write(json.dumps({'hookSpecificOutput': {
            'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': reason(why)}}))
    return 0


PATCH = '*** Begin Patch'


def decide(data: dict) -> str:
    """Why this tool call must not run (a key of REASONS), or '' to let it through."""
    ti = data.get('tool_input')
    if not isinstance(ti, dict):
        return ''
    cwd = data.get('cwd') or os.getcwd()
    for s in _strings(ti):
        if PATCH in s:
            why = _patch(s, cwd)
            if why:
                return why
    if isinstance(ti.get('file_path') or ti.get('notebook_path'), str):
        return _edit(ti, cwd)
    cmd = ti.get('command')
    if isinstance(cmd, list):
        cmd = ' '.join(shlex.quote(str(c)) for c in cmd)
    return _shell(cmd) if isinstance(cmd, str) and PATCH not in cmd else ''


def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


# ---------------------------------------------------------------- file edits

HOOKS_OFF = re.compile(r'(?im)^\s*(?:features\.)?hooks\s*=\s*false')
ALL_HOOKS_OFF = re.compile(r'(?i)disableallhooks\W{0,4}\s*:\s*true')


def _norm(p: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.expanduser(p)))


def _abs(p: str, cwd: str) -> str:
    return _norm(os.path.join(cwd, os.path.expanduser(p)))


def _lines(text: str) -> set:
    return {x.strip() for x in text.splitlines() if x.strip()}


def _ours(text: str) -> set:
    return {x.strip() for x in text.splitlines() if 'open-pushscan' in x or 'open_pushscan' in x}


def _hook_lines(text: str) -> list:
    return [x.strip().lower() for x in text.splitlines() if 'hookspath' in x.lower()]


def _is_gitconfig(p: str) -> bool:
    p = p.replace('\\', '/')
    return os.path.basename(p) == '.gitconfig' or p.endswith(('/.git/config', '/git/config', '/.git/config.worktree'))


def _change(path: str, before: str, after: str) -> str:
    if before == after:
        return ''
    name = os.path.basename(path)
    if name.endswith('settings.json') or name == 'settings.local.json':  # Claude Code settings
        if ALL_HOOKS_OFF.search(after) and not ALL_HOOKS_OFF.search(before):
            return 'protected'
    if name == 'config.toml' and HOOKS_OFF.search(after) and not HOOKS_OFF.search(before):  # Codex settings
        return 'protected'
    home = _norm(config.config_dir())
    if path == home or path.startswith(home + os.sep):
        if os.path.relpath(path, home).lower() in ('fingerprints.txt', 'rules.txt'):
            added = _lines(after) - _lines(before)
            if _lines(before) - _lines(after) or any(x.startswith('-') for x in added):
                return 'settings'
            return ''  # adding a name or a rule only makes the checks stricter
        return 'settings'
    if _is_gitconfig(path) and _hook_lines(before) != _hook_lines(after):
        return 'hooks'
    if path in {_norm(p) for p in files().values()} and _ours(before) - _ours(after):
        return 'protected'
    return ''


def _edit(ti: dict, cwd: str) -> str:
    path = _abs(ti.get('file_path') or ti.get('notebook_path'), cwd)
    before = _read(path)
    if isinstance(ti.get('content'), str):
        after = ti['content']
    else:
        after = before
        for e in ti['edits'] if isinstance(ti.get('edits'), list) else [ti]:
            old, new = e.get('old_string'), e.get('new_string')
            if isinstance(old, str) and isinstance(new, str) and old:
                after = after.replace(old, new) if e.get('replace_all') else after.replace(old, new, 1)
    return _change(path, before, after)


FILE_LINE = re.compile(r'^\*\*\* (Add|Update|Delete) File: (.+)$')


def _patch(text: str, cwd: str) -> str:
    """Codex's apply_patch format: "*** Update File: path", then lines starting with + or -."""
    parts, cur = [], None
    for line in text[text.index(PATCH):].splitlines():
        m = FILE_LINE.match(line)
        if m:
            cur = [m.group(2).strip(), m.group(1), [], []]
            parts.append(cur)
        elif cur and line.startswith('*** Move to: '):
            parts.append([line[13:].strip(), 'Add', [], cur[3]])
            cur[1] = 'Delete'
        elif cur and line.startswith('+'):
            cur[3].append(line[1:])
        elif cur and line.startswith('-'):
            cur[2].append(line[1:])
    for name, kind, removed, added in parts:
        path = _abs(name, cwd)
        if kind == 'Delete':
            before, after = _read(path), ''
        elif kind == 'Add':
            before, after = _read(path), '\n'.join(added)
        else:
            before, after = '\n'.join(removed), '\n'.join(added)
        why = _change(path, before, after)
        if why:
            return why
    return ''


# ---------------------------------------------------------------- shell commands

ASSIGN = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*=')
PYTHON = re.compile(r'^(?:python[\d.]*w?|py|pypy[\d.]*)$')
WRAPPERS = {'sudo', 'doas', 'env', 'command', 'exec', 'nohup', 'time', 'nice', 'builtin', 'stdbuf', 'timeout', 'xargs'}
KEYWORDS = {'if', 'then', 'else', 'elif', 'do', 'while', 'until', '!', '{'}
SHELLS = {'bash', 'sh', 'zsh', 'dash', 'ksh', 'fish', 'pwsh', 'powershell', 'cmd'}
RISKY_ENV = {'HOME', 'USERPROFILE', 'XDG_CONFIG_HOME', 'APPDATA', 'GIT_CONFIG_GLOBAL', 'GIT_CONFIG_SYSTEM',
             'GIT_CONFIG_PARAMETERS', 'GIT_CONFIG_COUNT', 'OPEN_PUSHSCAN_HOME'}
GIT_WRITES = {'commit', 'push', 'merge', 'pull', 'am', 'rebase', 'cherry-pick', 'revert'}
GIT_VALUE = {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--config-env', '--exec-path', '--super-prefix'}
# options whose next word is a value (a commit message may well say "--no-verify")
VALUE_OPTS = {
    'commit': ('mFCct', {'--message', '--file', '--template', '--author', '--date', '--trailer', '--fixup', '--squash',
                         '--reuse-message', '--reedit-message', '--cleanup', '--pathspec-from-file'}),
    'merge': ('mFsX', {'--message', '--file', '--strategy', '--strategy-option', '--into-name', '--cleanup'}),
    'pull': ('sX', {'--strategy', '--strategy-option', '--upload-pack'}),
    'push': ('o', {'--push-option', '--repo', '--receive-pack', '--exec'}),
}
CONFIG_WRITES = {'--unset', '--unset-all', 'unset', 'set', '--add', '--replace-all', '--remove-section', 'remove-section',
                 '--rename-section', 'rename-section'}
CONFIG_READS = {'--get', '--get-all', '--get-regexp', 'get', '-l', '--list', 'list', '--get-urlmatch'}
READ_ONLY = {'cat', 'ls', 'll', 'head', 'tail', 'less', 'more', 'grep', 'egrep', 'fgrep', 'rg', 'wc', 'stat', 'file', 'tree',
             'du', 'diff', 'cmp', 'jq', 'type', 'dir', 'cd', 'pwd', 'echo', 'printf', 'test', '[', '[[', 'realpath',
             'readlink', 'basename', 'dirname', 'sort', 'uniq', 'cut', 'awk', 'tr', 'nl', 'column', 'md5sum', 'sha256sum',
             'find', 'get-content', 'gc', 'get-childitem', 'gci', 'select-string', 'sls', 'write-output', 'true', 'false'}
DESTRUCTIVE = {'rm', 'rmdir', 'mv', 'cp', 'tee', 'truncate', 'dd', 'shred', 'unlink', 'ln', 'install', 'rsync', 'chmod',
               'chown', 'del', 'erase', 'rd', 'remove-item', 'ri', 'move-item', 'mi', 'copy-item', 'cpi', 'set-content',
               'sc', 'add-content', 'ac', 'out-file', 'new-item', 'ni'}
REDIRECT = re.compile(r'(\d*)(>>?)\s*([^\s;|&()]+)')


def _base(word: str) -> str:
    b = os.path.basename(word.replace('\\', '/')).lower().strip('"\'()')
    return b[:-4] if b.endswith('.exe') else b


def _segments(text: str, depth: int = 0) -> list:
    """Split a shell command into simple commands (lists of words); `bash -c '...'` and the like are split too."""
    try:
        lex = shlex.shlex(text.replace('\n', ' ; '), posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        words = list(lex)
    except ValueError:
        words = text.split()
    segs, cur = [], []
    for w in words:
        if w and all(c in ';&|()' for c in w):
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(w)
    if cur:
        segs.append(cur)
    if depth < 3:
        for words in list(segs):
            i, _env = _program(words)
            if i is None:
                continue
            b, rest = _base(words[i]), words[i + 1:]
            inner = ''
            if b in SHELLS:
                for j, a in enumerate(rest[:-1]):
                    if a.lower() in ('-c', '-lc', '-ic', '-command', '/c') or re.fullmatch(r'-[a-z]*c', a):
                        inner = rest[j + 1]
                        break
            elif b == 'eval':
                inner = ' '.join(rest)
            if inner:
                segs += _segments(inner, depth + 1)
    return segs


def _program(words: list):
    """Index of the program word (after NAME=value and wrappers such as sudo or env) and the variables set on the way."""
    i, env = 0, set()
    while i < len(words):
        w = words[i]
        if ASSIGN.match(w):
            env.add(w.split('=', 1)[0].upper())
            i += 1
            continue
        b = _base(w)
        if b in KEYWORDS:
            i += 1
            continue
        if b not in WRAPPERS:
            return i, env
        i += 1
        while i < len(words) and words[i].startswith('-'):
            if words[i] in ('-u', '--unset') and i + 1 < len(words):
                env.add(words[i + 1].upper())
                i += 1
            i += 1
        if b == 'timeout' and i < len(words) and words[i][:1].isdigit():
            i += 1
    return None, env


def _risky(env: set) -> bool:
    return any(n in RISKY_ENV or n.startswith(('GIT_CONFIG_KEY_', 'GIT_CONFIG_VALUE_')) for n in env)


def _skips(sub: str, args: list) -> bool:
    shorts, longs = VALUE_OPTS.get(sub, ('', set()))
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == '--':
            break
        if a.startswith('--'):
            name = a.split('=', 1)[0]
            if len(name) >= 9 and '--no-verify'.startswith(name):
                return True
            if name in longs and '=' not in a:
                i += 1
        elif a.startswith('-') and len(a) > 1:
            for j, ch in enumerate(a[1:], 1):
                if ch == 'n' and sub == 'commit':
                    return True
                if ch in shorts:
                    if j == len(a) - 1:
                        i += 1
                    break
    return False


def _git_config(args: list) -> bool:
    low = [a.lower() for a in args]
    if 'core.hookspath' not in low:
        return 'core' in low and any(a in ('--remove-section', 'remove-section', '--rename-section', 'rename-section') for a in low)
    if any(a in CONFIG_WRITES for a in low):
        return True
    if any(a in CONFIG_READS for a in low):
        return False
    return low.index('core.hookspath') < len(low) - 1  # a value follows the name


def _git(rest: list, env: set) -> str:
    i, opts = 0, []
    while i < len(rest) and rest[i].startswith('-'):
        if rest[i] in GIT_VALUE and i + 1 < len(rest):
            opts.append(rest[i + 1])
            i += 2
        else:
            opts.append(rest[i])
            i += 1
    if any('core.hookspath' in o.lower() for o in opts):
        return 'hooks'
    if i >= len(rest):
        return ''
    sub, args = rest[i], rest[i + 1:]
    if sub == 'config' and _git_config(args):
        return 'hooks'
    if sub in GIT_WRITES:
        if _risky(env):
            return 'env'
        if _skips(sub, args):
            return 'skip'
    return ''


def _ops(rest: list) -> str:
    words = [a for a in rest if not a.startswith('-')]
    sub = words[0] if words else ''
    if sub == 'mark':
        return 'allow' if len(words) > 1 else ''  # `mark --list` only looks
    return 'allow' if sub in ('allow', 'uninstall') else ''


def _python(rest: list) -> str:
    for j, a in enumerate(rest):
        if a == '-m' and j + 1 < len(rest):
            return _ops(rest[j + 2:]) if rest[j + 1] in ('open_pushscan', 'open_pushscan.cli') else ''
        if a == '-c' and j + 1 < len(rest):
            code = rest[j + 1]
            if 'open_pushscan' in code and re.search(r'\b(add_allowed|set_value|write_fingerprints|set_private_only|uninstall)\b', code):
                return 'settings'
            return ''
        if not a.startswith('-'):
            return ''  # running a script file
    return ''


def _first(chunk: str) -> tuple:
    """The program of a simple command (after NAME=value, sudo, xargs and the like) and its arguments."""
    words = chunk.split()
    k = 0
    while k < len(words) and (ASSIGN.match(words[k]) or _base(words[k]) in WRAPPERS | KEYWORDS):
        k += 1
    return (_base(words[k]), words[k + 1:]) if k < len(words) else ('', [])


def _writes(raw: str, rx, append_ok: bool = False) -> bool:
    """Could a command that mentions a protected place (rx) change something there? Looking is fine:
    cat, ls, grep, diff, python -m json.tool and the like, with output going elsewhere."""
    # | ; & < > inside quotes are just text (grep "a\|b", echo "x > y")
    text = re.sub(r'"[^"]*"|\'[^\']*\'', lambda m: re.sub(r'[|;&<>]', ' ', m.group(0)), raw)
    text = re.sub(r'\d*>>?&\d', ' ', text)
    if any(_first(c)[0] in DESTRUCTIVE for c in re.split(r'&&|\|\||[;\n&|{}]|\$\(|<\(|`', text)):
        return True
    if re.search(r'\b(?:sed|perl)\b[^|;&]*\s-i|\s-delete\b|\s-exec(?:dir)?\b', text):
        return True
    inside = False  # after `cd` into the protected place, relative names point there too
    for stmt in re.split(r'&&|\|\||[;\n&]', text):
        here = bool(rx.search(stmt))
        if not (here or inside):
            continue
        for fd, op, target in REDIRECT.findall(stmt):
            if fd == '2' or target.strip('"\'') in ('/dev/null', 'nul', '$null'):
                continue
            if not (inside or rx.search(target)):
                continue  # reading the place, writing somewhere else
            if append_ok and op == '>>' and re.search(r'(?:fingerprints|rules)\.txt["\']?$', target):
                continue
            return True
        for chunk in re.split(r'[|{}]|\$\(|<\(|`', stmt):
            b, args = _first(chunk)
            if b in ('cd', 'pushd', 'set-location', 'sl') and here:
                inside = True
            elif b and b not in READ_ONLY and not (PYTHON.match(b) and args[:2] == ['-m', 'json.tool']):
                return True
    return False


def _places() -> list:
    """(reason, pattern) for places a shell command must not write to. Matched against the lower-cased command
    with backslashes turned into slashes."""
    def lit(p):
        return re.escape(p.replace('\\', '/').lower().rstrip('/'))
    home = '(?:' + '|'.join([lit(os.path.expanduser('~')), '~', r'\$home', r'\$\{home\}', '%userprofile%', r'\$env:userprofile']) + ')'
    end = r'(?![\w-])'
    settings = [lit(config.config_dir()) + end, r'(?:\.config|appdata/roaming|appdata%?|xdg_config_home\}?)/+open-pushscan' + end,
                r'\$\{?open_pushscan_home\b',
                r'open-pushscan/+(?:allowed\.json|allow\.txt|skip\.txt|fingerprints\.txt|rules\.txt|private-only\.txt|config\.ini|hooks|team|state)' + end]
    claude = [home + r'/+\.claude', lit(claude_dir()), r'\$\{?claude_config_dir\}?']
    codex = [home + r'/+\.codex', lit(codex_dir()), r'\$\{?codex_home\}?']
    agent = (r'(?:' + '|'.join(claude) + r')/+settings\.json|(?:' + '|'.join(codex)
             + r')/+(?:hooks\.json|rules/+open-pushscan\.rules)')
    gitconfig = home + r'/+(?:\.gitconfig|\.config/git/config)' + end
    return [('settings', re.compile('|'.join(settings))), ('protected', re.compile(agent)), ('hooks', re.compile(gitconfig))]


def _shell(cmd: str) -> str:
    raw = cmd.lower().replace('\\', '/')
    if ALL_HOOKS_OFF.search(raw) or re.search(r'features\.hooks\s*=\s*false|--disable[= ]+hooks\b', raw):
        return 'protected'  # the setting itself, not a mere mention (grep, docs)
    for why, rx in _places():
        if rx.search(raw) and _writes(raw, rx, append_ok=why == 'settings'):
            return why
    if 'hookspath' in raw and _writes(raw, re.compile(r'\.git/config')):
        return 'hooks'
    segs = _segments(cmd)
    exported = {m.upper() for m in re.findall(r'\$env:([a-z_][a-z0-9_]*)\s*=', cmd.lower())}
    for words in segs:
        i, env = _program(words)
        if i is None:
            exported |= env  # NAME=value on its own line applies to the commands after it
        elif _base(words[i]) in ('export', 'declare', 'typeset', 'set', 'setx', 'setenv'):
            exported |= {w.split('=', 1)[0].upper() for w in words[i + 1:] if not w.startswith('-')}
    for words in segs:
        i, env = _program(words)
        if i is None:
            continue
        b, rest = _base(words[i]), words[i + 1:]
        if b == 'git':
            why = _git(rest, env | exported)
        elif b == 'open-pushscan':
            why = _ops(rest)
        elif PYTHON.match(b):
            why = _python(rest)
        else:
            why = ''
        if why:
            return why
    return ''
