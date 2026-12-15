"""Messages in Traditional Chinese and English. The language follows the system unless set in config.ini."""
from __future__ import annotations

import locale
import os
import shutil

from . import config

MESSAGES = {
    # report headers
    'blocked_push': ('open-pushscan 擋下了這次推送（目的地是公開的 repo）', 'open-pushscan stopped this push (it goes to a public repo)'),
    'blocked_push_unknown': ('open-pushscan 擋下了這次推送（查不到目的地是公開還是私人，先當作公開）',
                             'open-pushscan stopped this push (could not tell whether the repo is public, so it is treated as public)'),
    'blocked_commit': ('open-pushscan 擋下了這次 commit（這個 repo 會推到公開的地方）', 'open-pushscan stopped this commit (this repo is pushed somewhere public)'),
    'blocked_commit_unknown': ('open-pushscan 擋下了這次 commit（查不到這個 repo 是公開還是私人，先當作公開）',
                               'open-pushscan stopped this commit (could not tell whether this repo is public, so it is treated as public)'),
    'blocked_push_later': ('open-pushscan 擋下了這次推送（這個 repo 現在是私人的，但之後可能公開，所以照公開的標準檢查）',
                           'open-pushscan stopped this push (the repo is private now, but may be made public later, so it is checked like a public one)'),
    'blocked_commit_later': ('open-pushscan 擋下了這次 commit（這個 repo 現在是私人的，但之後可能公開，所以照公開的標準檢查）',
                             'open-pushscan stopped this commit (the repo is private now, but may be made public later, so it is checked like a public one)'),
    'warn': ('open-pushscan 提醒：有 {n} 項可能不該公開（這是私人 repo，所以沒有擋）',
             'open-pushscan: {n} thing(s) may not belong in public (this repo is private, so nothing was stopped)'),
    'check_found': ('open-pushscan 找到 {n} 項可能不該公開的東西', 'open-pushscan found {n} thing(s) that may not belong in public'),
    'check_clean': ('open-pushscan 檢查完了，沒有發現問題（看了 {what}）', 'open-pushscan found nothing (checked {what})'),
    'ci_nothing': ('open-pushscan：沒有新的 commit 要檢查（這次推送的 commit 之前已經檢查過）',
                   'open-pushscan: no new commits to check (the commits pushed had already been checked)'),
    'ci_found': ('open-pushscan 找到 {n} 項不該公開的東西', 'open-pushscan found {n} thing(s) that should not be public'),
    # labels
    'why': ('為什麼', 'Why'),
    'fix': ('怎麼改', 'Fix'),
    'line': ('{path} 第 {line} 行', '{path} line {line}'),
    'filename': ('檔名 {path}', 'file name {path}'),
    'file': ('{path}', '{path}'),
    'metadata': ('{path} 裡藏的資訊', 'hidden details of {path}'),
    'message': ('commit 訊息', 'commit message'),
    'author': ('commit 作者', 'commit author'),
    'committer': ('commit 提交者', 'commit committer'),
    'tag': ('標籤名稱', 'tag name'),
    'in_commit': ('（commit {sha}）', ' (commit {sha})'),
    'same_as': ('（原因和改法同第 {n} 項）', '(same reason and fix as item {n})'),
    'also': ('另外還出現在 {n} 個地方', 'also in {n} other place(s)'),
    'more': ('還有 {n} 項沒列出來，用 {cmd} check --history 看全部', '{n} more not shown; run {cmd} check --history to see all'),
    'contains': ('裡面有{what}', 'contains {what}'),
    # footers
    'foot_push': ('改好後重新 commit 再推。', 'Fix these, commit again, then push.'),
    'foot_commit': ('改好後再 commit 一次。', 'Fix these, then commit again.'),
    'foot_allow': ('確定第 {n} 項沒問題：{cmd} allow {n}', 'If item {n} is fine: {cmd} allow {n}'),
    'foot_mark': ('這個 repo 永遠不會公開：{cmd} mark private-only（之後只提醒、不擋）',
                  'If this repo will never be public: {cmd} mark private-only (reminders only from then on)'),
    'foot_allow_any': ('確定某一項沒問題：{cmd} allow 編號', 'If an item is fine: {cmd} allow <number>'),
    'notes': ('open-pushscan 提醒：有 {n} 行用「open-pushscan: allow」略過了檢查，請確認是你自己加的：',
              'open-pushscan: {n} line(s) skip the checks with "open-pushscan: allow"; make sure you added them yourself:'),
    # what was checked
    'what_working': ('還沒 commit 的修改', 'uncommitted changes'),
    'what_unpushed': ('{n} 個還沒推的 commit', '{n} unpushed commit(s)'),
    'what_history': ('整段歷史，{n} 個 commit', 'the whole history, {n} commit(s)'),
}


def lang() -> str:
    choice = (os.environ.get('OPEN_PUSHSCAN_LANG') or config.get('language') or 'auto').lower()
    if choice.startswith('zh'):
        return 'zh'
    if choice.startswith('en'):
        return 'en'
    for var in ('LC_ALL', 'LC_MESSAGES', 'LANG', 'LANGUAGE'):
        v = os.environ.get(var, '')
        if v:
            return 'zh' if v.lower().startswith('zh') else 'en'
    if os.name == 'nt':
        try:
            import ctypes
            return 'zh' if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04 else 'en'
        except Exception:
            pass
    try:
        loc = locale.getlocale()[0] or ''
    except ValueError:
        loc = ''
    return 'zh' if loc.lower().startswith(('zh', 'chinese')) else 'en'


def command() -> str:
    """What to type: the short command when it is on PATH, otherwise `python -m open_pushscan`
    (a Windows `pip install --user` puts the short command in a folder that is not on PATH)."""
    if shutil.which('open-pushscan'):
        return 'open-pushscan'
    return ('python' if os.name == 'nt' else 'python3') + ' -m open_pushscan'


def t(key: str, l: str = None, **kw) -> str:
    l = l or lang()
    zh, en = MESSAGES[key]
    kw.setdefault('cmd', command())
    return (zh if l == 'zh' else en).format(**kw)
