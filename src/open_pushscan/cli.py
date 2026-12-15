"""Command line: setup, check, publish-check, allow, mark, status, uninstall (and the hook and ci entry points)."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, agents, config, gitscan, hooks, report, visibility
from . import fingerprints as fpmod
from .i18n import command, lang, t
from .scanner import Scanner, gitleaks

TEXT = {
    'setup_title': ('open-pushscan 設定', '{cmd} setup'),
    'migrated': ('已經把 git-public-check 的設定搬過來了：{files}', 'Copied your git-public-check settings: {files}'),
    'fp_step': ('1/4 找出你的指紋（會洩漏你是誰、用哪台電腦的名稱和位址）', '1/4 Finding your fingerprints (names and addresses that identify you)'),
    'fp_found': ('    找到 {n} 個：{summary}', '    Found {n}: {summary}'),
    'fp_new': ('    其中 {n} 個是這次新找到的', '    {n} of them are new'),
    'fp_file': ('    全部列在 {path}\n    想加或拿掉，直接改那個檔案（不想查的在那一行最前面加「-」）',
                '    All listed in {path}\n    Edit that file to add or remove any (put "-" in front of a line to stop checking it)'),
    'fp_ask': ('    還有別的名稱要查嗎？例如公司名稱、機器暱稱（用逗號分隔，直接按 Enter 跳過）：',
               '    Any other names to check, e.g. your company or machine nicknames? (comma-separated, Enter to skip): '),
    'fp_added': ('    加好了 {n} 個', '    Added {n}'),
    'team_step': ('2/4 團隊規則', '2/4 Team rules'),
    'team_ask': ('    有團隊規則的 GitHub 網址嗎？（沒有就按 Enter）：', '    GitHub address of your team rules? (Enter to skip): '),
    'team_ok': ('    已經接上團隊規則（{n} 條），之後每天自動更新', '    Team rules connected ({n} rules); updated once a day'),
    'team_fail': ('    抓不到這個 repo，請確認網址和你有沒有權限；之後可以再跑一次 {cmd} setup',
                  '    Could not fetch that repository; check the address and your access, then run {cmd} setup again'),
    'team_keep': ('    繼續用原本的團隊規則：{url}', '    Keeping your team rules: {url}'),
    'team_skip': ('    跳過', '    Skipped'),
    'install_step': ('3/4 裝到這台電腦', '3/4 Installing on this computer'),
    'install_ok': ('    完成：這台電腦上所有 repo（包括之後 clone 的）commit 和 push 時都會自動檢查',
                   '    Done: every repository on this computer (including future clones) is checked on commit and push'),
    'install_prev': ('    你原本設定了別的 hooks 資料夾（{prev}），它裡面的檢查會接在後面照樣跑',
                     '    You already had a hooks folder ({prev}); its hooks still run after ours'),
    'ai_step': ('4/4 AI 寫程式助手', '4/4 AI coding assistants'),
    'ai_none': ('    沒有找到 Claude Code 或 Codex（之後裝了，再跑一次 {cmd} setup）',
                '    No Claude Code or Codex found (after installing one, run {cmd} setup again)'),
    'ai_found': ('    找到：{names}', '    Found: {names}'),
    'ai_ask': ('    要讓它們不能跳過或關掉檢查嗎？會在它們的設定加一個檢查和一段說明 [Y/n]：',
               '    Stop them from skipping or switching off the checks? This adds a check and a short note to their settings [Y/n]: '),
    'ai_ok': ('    {name}：完成，改了 {files}', '    {name}: done; changed {files}'),
    'ai_fail': ('    {name}：沒有改，{path} 讀不懂（不是正確的 JSON）', '    {name}: not changed; {path} is not valid JSON'),
    'ai_codex': ('    Codex 還要做一步：打開 Codex 輸入 /hooks，信任 open-pushscan 的檢查，再重開 Codex',
                 '    One more step for Codex: open Codex, type /hooks, trust the open-pushscan check, then restart Codex'),
    'ai_skip': ('    跳過', '    Skipped'),
    'done': ('好了！以後照常 commit、push，有問題才會出現。\n想現在檢查一次目前的 repo：{cmd} check',
             'All set. Commit and push as usual; you only hear from open-pushscan when something is wrong.\n'
             'To check the current repository now: {cmd} check'),
    'action_ok': ('已經建好 {path}，commit 並推上去之後，GitHub 每次收到推送都會檢查一次',
                  'Created {path}. Commit and push it, and GitHub checks every push too'),
    'action_exists': ('{path} 已經有了，沒有改它', '{path} already exists; left as it is'),
    'not_repo': ('這裡不是 git repo，請先 cd 到專案資料夾', 'This is not a git repository; cd into a project first'),
    'allow_person': ('放行要由你自己在終端機執行（AI 助手不能代為放行）：{cmd} allow {nums}',
                     'Allowing must be done by you, in your own terminal (an AI assistant cannot do it): {cmd} allow {nums}'),
    'allow_confirm': ('確定放行以上 {n} 項？[y/N]：', 'Allow the item(s) above? [y/N]: '),
    'allow_cancel': ('沒有放行任何一項', 'Nothing was allowed'),
    'allow_none': ('找不到上一次的報告，請先跑 {cmd} check（或重新 commit／push 一次）',
                   'No recent report; run {cmd} check first (or commit/push again)'),
    'allow_bad': ('上一次的報告沒有第 {n} 項（共 {total} 項）', 'The last report has no item {n} (it has {total})'),
    'allow_ok': ('好，以後{scope}「{text}」這一項不再提醒', 'OK: "{text}" will no longer be reported{scope}'),
    'scope_repo': ('在這個 repo 裡，', ' in this repository'),
    'scope_all': ('在所有 repo 裡，', ' in any repository'),
    'status_installed': ('已裝好：這台電腦所有 repo 都有保護', 'Installed: every repository on this computer is protected'),
    'status_not': ('還沒裝：請跑 {cmd} setup', 'Not installed: run {cmd} setup'),
    'status_other': ('git 的 hooks 指到別的地方（{path}），open-pushscan 沒有在檢查；請跑 {cmd} setup',
                     'git hooks point somewhere else ({path}), so open-pushscan is not checking; run {cmd} setup'),
    'status_settings': ('設定資料夾：{path}', 'Settings folder: {path}'),
    'status_fp': ('你的指紋：{n} 個{note}', 'Your fingerprints: {n}{note}'),
    'status_fp_live': ('（還沒跑 setup，先用自動找到的）', ' (setup not run yet; using what was found automatically)'),
    'status_team': ('團隊規則：{n} 條，來自 {url}，上次更新 {when}', 'Team rules: {n}, from {url}, last updated {when}'),
    'status_team_none': ('團隊規則：沒有接', 'Team rules: none'),
    'status_ai': ('AI 助手：{state}', 'AI assistants: {state}'),
    'ai_on': ('{name} 已保護', '{name} protected'),
    'ai_off': ('{name} 沒有保護（跑 {cmd} setup）', '{name} not protected (run {cmd} setup)'),
    'ai_absent': ('沒有找到 Claude Code 或 Codex', 'no Claude Code or Codex found'),
    'status_rules': ('你的自訂規則：{n} 條；已放行：{a} 項', 'Your own rules: {n}; allowed items: {a}'),
    'status_gitleaks': ('gitleaks：{state}', 'gitleaks: {state}'),
    'gl_yes': ('有裝，會一起用來找金鑰', 'installed; also used to find keys'),
    'gl_no': ('沒裝（可以不裝；裝了會多一層金鑰檢查）', 'not installed (optional; adds another layer of key checks)'),
    'status_repo': ('目前的 repo：{top}\n  推到：{url}（{vis}）', 'Current repository: {top}\n  Pushes to: {url} ({vis})'),
    'status_override': ('  注意：這個 repo 自己設了 hooks 資料夾（{path}），open-pushscan 在這裡不會檢查。\n'
                        '  要接上，在那個資料夾的 pre-commit、commit-msg、pre-push 最前面加一行：\n'
                        '  {cmd} hook <名稱> "$@" || exit 1',
                        '  Note: this repository sets its own hooks folder ({path}), so open-pushscan does not run here.\n'
                        '  To connect it, add this line at the top of pre-commit, commit-msg and pre-push in that folder:\n'
                        '  {cmd} hook <name> "$@" || exit 1'),
    'status_find': ('自己設了 hooks 資料夾、所以沒有被檢查的 repo：', 'Repositories with their own hooks folder (not checked):'),
    'status_find_none': ('沒有找到自己設 hooks 資料夾的 repo', 'No repositories with their own hooks folder were found'),
    'vis_public': ('公開', 'public'), 'vis_private': ('私人', 'private'), 'vis_unknown': ('查不到，當作公開', 'unknown, treated as public'),
    'kind_later': ('，之後可能公開，照公開的標準檢查', '; it may be made public later, so it is checked like a public one'),
    'kind_marked': ('，標成永遠不公開，只提醒不擋', '; marked private-only, so findings are only reminders'),
    'kind_local': ('，不會公開，只提醒不擋', '; never published, so findings are only reminders'),
    'status_marked': ('標成永遠不公開的 repo：{n} 個（{cmd} mark --list 看清單）', 'Repositories marked private-only: {n} ({cmd} mark --list to see them)'),
    'mark_person': ('標記要由你自己在終端機執行（AI 助手不能代為標記）：{cmd} mark {what}',
                    'Marking must be done by you, in your own terminal (an AI assistant cannot do it): {cmd} mark {what}'),
    'mark_which': ('要標哪個 repo？在 repo 資料夾裡執行，或在後面加上 owner/name（可以一次加好幾個）',
                   'Which repository? Run it inside one, or add owner/name (several are fine)'),
    'mark_private_ask': ('以下 repo 會標成永遠不公開：commit 和 push 只提醒、不擋。之後要公開，記得先跑 {cmd} mark normal',
                         'These will be marked private-only: commits and pushes are only reminded, never stopped. '
                         'Before making one public, run {cmd} mark normal'),
    'mark_normal_ask': ('以下 repo 會改回照公開的標準檢查：', 'These go back to being checked like public repositories:'),
    'mark_confirm': ('確定？[y/N]：', 'Go ahead? [y/N]: '),
    'mark_cancel': ('沒有改', 'Nothing changed'),
    'mark_done': ('好了', 'Done'),
    'mark_list_none': ('沒有標成永遠不公開的 repo', 'No repositories are marked private-only'),
    'no_remote': ('還沒設定', 'not set'),
    'uninstalled': ('已經移除。設定還留在 {path}，要一起刪掉請加 --purge', 'Removed. Settings are kept in {path}; add --purge to delete them'),
    'purged': ('已經移除，設定也刪掉了', 'Removed, settings deleted too'),
}


def tx(key, l=None, **kw):
    zh, en = TEXT[key]
    kw.setdefault('cmd', command())
    return (zh if (l or lang()) == 'zh' else en).format(**kw)


def _utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass


def _repo():
    top = gitscan.toplevel()
    url = gitscan.remote_url()
    return top, url, config.repo_key(top, url)


# ---------------------------------------------------------------- setup

def cmd_setup(args) -> int:
    l = lang()
    interactive = sys.stdin.isatty() and not args.yes
    config.ensure()
    print(tx('setup_title', l))
    print()
    copied = config.migrate_old()
    if copied:
        print(tx('migrated', l, files='、'.join(copied) if l == 'zh' else ', '.join(copied)))
        print()

    if args.github_action:
        return _write_action(l)

    print(tx('fp_step', l))
    existing = config.fingerprints(include_off=True)
    known = {f.value.lstrip('-').lower() for f in existing}
    found = fpmod.detect()
    new = [f for f in found if f.value.lower() not in known]
    merged = existing + new
    config.write_fingerprints(merged)
    active = [f for f in merged if not f.value.startswith('-')]
    counts = {}
    for f in active:
        counts[f.label] = counts.get(f.label, 0) + 1
    summary = ('、' if l == 'zh' else ', ').join(f'{fpmod.label_text(k, l)} {v}' for k, v in counts.items())
    print(tx('fp_found', l, n=len(active), summary=summary))
    if existing and new:
        print(tx('fp_new', l, n=len(new)))
    print(tx('fp_file', l, path=config.path('fingerprints.txt')))
    if interactive:
        extra = input(tx('fp_ask', l))
        added = [w.strip() for w in extra.replace('，', ',').split(',') if w.strip() and w.strip().lower() not in known]
        if added:
            merged += [fpmod.Fingerprint(w, 'added') for w in added]
            config.write_fingerprints(merged)
            print(tx('fp_added', l, n=len(added)))
    print()

    print(tx('team_step', l))
    url = args.team
    current = config.get('team_url')
    if url is None and interactive:
        url = input(tx('team_ask', l)).strip()
    if url:
        ok = config.clone_team(url)
        print(tx('team_ok', l, n=len(config.team_rules())) if ok else tx('team_fail', l))
    elif current:
        print(tx('team_keep', l, url=current))
    else:
        print(tx('team_skip', l))
    print()

    print(tx('install_step', l))
    prev = hooks.install()
    print(tx('install_ok', l))
    if prev:
        print(tx('install_prev', l, prev=prev))
    print()

    print(tx('ai_step', l))
    names = agents.found()
    if not names:
        print(tx('ai_none', l))
    else:
        print(tx('ai_found', l, names='、'.join(names) if l == 'zh' else ', '.join(names)))
        if interactive and input(tx('ai_ask', l)).strip().lower() in ('n', 'no', '否'):
            print(tx('ai_skip', l))
        else:
            for name, changed, problem in agents.install(l):
                if problem:
                    print(tx('ai_fail', l, name=name, path=problem))
                    continue
                home = os.path.expanduser('~')
                shown = [p.replace(home, '~', 1) if p.startswith(home) else p for p in changed]
                print(tx('ai_ok', l, name=name, files=('、' if l == 'zh' else ', ').join(shown)))
                if name == 'Codex':
                    print(tx('ai_codex', l))
    print()
    print(tx('done', l))
    return 0


ACTION = """name: open-pushscan
# Checks every push and pull request for things that should not be public.
on: [push, pull_request]
permissions:
  contents: read
jobs:
  open-pushscan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: yu-ken0207/open-pushscan@v0
        with:
          team-rules: ${{ secrets.OPEN_PUSHSCAN_RULES }}
"""


def _write_action(l) -> int:
    try:
        top = gitscan.toplevel()
    except gitscan.GitError:
        print(tx('not_repo', l))
        return 1
    rel = os.path.join('.github', 'workflows', 'open-pushscan.yml')
    p = os.path.join(top, rel)
    if os.path.exists(p):
        print(tx('action_exists', l, path=rel))
        return 0
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(ACTION)
    print(tx('action_ok', l, path=rel))
    return 0


# ---------------------------------------------------------------- hooks

def _finish(findings, mode, vis, key, l, url='') -> int:
    """Print a report for a commit or push. Returns the exit code (1 stops git)."""
    findings, notes = report.split(findings)
    items = report.group(findings)
    out, block = [], False
    if items:
        report.save(key, items)
        block = visibility.blocks(vis, url)
        if block:
            why = {visibility.UNKNOWN: '_unknown', visibility.PRIVATE: '_later'}.get(vis, '')
            header = t(('blocked_push' if mode == 'push' else 'blocked_commit') + why, l)
            footer = [t('foot_push' if mode == 'push' else 'foot_commit', l), t('foot_allow', l, n=items[0]['n'])]
            if vis == visibility.PRIVATE:
                footer.append(t('foot_mark', l))
        else:
            header = t('warn', l, n=len(items))
            footer = [t('foot_allow_any', l)]
        out.append(report.render(items, header, footer, l))
    if notes:
        out.append(report.render_notes(notes, l))
    sys.stderr.write(report.fit('\n'.join(out), sys.stderr))
    return 1 if block else 0


def cmd_hook(args) -> int:
    l = lang()
    name = args.name
    try:
        top = gitscan.toplevel()
    except gitscan.GitError:
        return 0  # bare repository or outside a work tree: nothing to check
    os.chdir(top)
    url = gitscan.remote_url()
    key = config.repo_key(top, url)
    scanner = Scanner(repo=key)
    if name == 'pre-commit':
        vis = visibility.check(url)
        change = gitscan.staged()
        findings = scanner.scan_change(change, gitscan.blob, gitscan.size) + gitleaks(staged=True)
        return _finish(findings, 'commit', vis, key, l, url)
    if name == 'commit-msg':
        if not args.rest:
            return 0
        try:
            with open(args.rest[0], encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            return 0
        text = text.split('# ------------------------ >8 ------------------------')[0]
        message = '\n'.join(x for x in text.splitlines() if not x.startswith('#'))
        vis = visibility.check(url)
        return _finish(scanner.scan_message(message, ''), 'commit', vis, key, l, url)
    if name == 'pre-push':
        env = os.environ
        if env.get('PRE_COMMIT_TO_REF'):  # run by the pre-commit framework: what is pushed comes in variables
            push_url = env.get('PRE_COMMIT_REMOTE_URL') or url
            pushed = (f"{env.get('PRE_COMMIT_LOCAL_BRANCH') or 'HEAD'} {env['PRE_COMMIT_TO_REF']} "
                      f"{env.get('PRE_COMMIT_REMOTE_BRANCH') or '-'} {env.get('PRE_COMMIT_FROM_REF') or gitscan.ZERO}")
        else:
            push_url = args.rest[1] if len(args.rest) > 1 else url
            pushed = sys.stdin.read()
        vis = visibility.check(push_url)
        config.update_team()
        scanner = Scanner(repo=key)
        ranges, tags = gitscan.pushed_ranges(pushed)
        seen, findings = set(), []
        for rng in ranges:
            for c in gitscan.commits(rng):
                if c.commit in seen:
                    continue
                seen.add(c.commit)
                findings += scanner.scan_change(c, gitscan.blob, gitscan.size)
            findings += gitleaks(rng)
        for tag in tags:
            findings += scanner.scan_text(tag, 'tag')
        return _finish(findings, 'push', vis, key, l, push_url)
    return 0


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    l = lang()
    try:
        top, url, key = _repo()
    except gitscan.GitError:
        print(tx('not_repo', l))
        return 2
    os.chdir(top)
    scanner = Scanner(repo=key)
    findings = []
    if args.history:
        changes = gitscan.commits(['--all']) if gitscan.has_head() else []
        what = t('what_history', l, n=len(changes))
        rng = ['--all']
    else:
        changes = [gitscan.working()]
        unpushed = gitscan.unpushed_args()
        pushed = gitscan.commits(unpushed) if unpushed else []
        changes += pushed
        what = t('what_working', l) + ('、' if l == 'zh' else ', ') + t('what_unpushed', l, n=len(pushed))
        rng = unpushed
    for c in changes:
        findings += scanner.scan_change(c, gitscan.blob, gitscan.size)
    if rng:
        findings += gitleaks(rng)
    findings, notes = report.split(findings)
    items = report.group(findings)
    report.save(key, items)
    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=1))
        return 1 if items else 0
    if items:
        print(report.fit(report.render(items, t('check_found', l, n=len(items)), [t('foot_allow_any', l)], l, limit=10_000),
                         sys.stdout))
    else:
        print(t('check_clean', l, what=what))
    if notes:
        print()
        print(report.fit(report.render_notes(notes, l), sys.stdout), end='')
    return 1 if items else 0


# ---------------------------------------------------------------- allow, status, uninstall

def cmd_allow(args) -> int:
    l = lang()
    try:
        _top, _url, key = _repo()
    except gitscan.GitError:
        print(tx('not_repo', l))
        return 2
    if not sys.stdin.isatty() or any(os.environ.get(v) for v in agents.AGENT_ENV):
        print(tx('allow_person', l, nums=' '.join(map(str, args.numbers))))
        return 1
    items = config.last_report(key)
    if not items:
        print(tx('allow_none', l))
        return 1
    chosen = []
    for n in args.numbers:
        if 1 <= n <= len(items):
            chosen.append(items[n - 1])
        else:
            print(tx('allow_bad', l, n=n, total=len(items)))
    if not chosen:
        return 1
    for item in chosen:
        print(report.fit('\n'.join(report.brief(item, l)), sys.stdout))
    if input(tx('allow_confirm', l, n=len(chosen))).strip().lower() not in ('y', 'yes', '是'):
        print(tx('allow_cancel', l))
        return 1
    for item in chosen:
        config.add_allowed(item['rule'], item['text'], '*' if args.everywhere else key)
        print(tx('allow_ok', l, text=item['text'], scope=tx('scope_all' if args.everywhere else 'scope_repo', l)))
    return 0


def cmd_mark(args) -> int:
    l = lang()
    if args.list:
        marked = sorted(config.private_only())
        print('\n'.join(marked) if marked else tx('mark_list_none', l))
        return 0
    if args.kind is None:
        print(tx('mark_which', l))
        return 2
    repos = [visibility.repo_id(r) for r in args.repos]
    if not repos:
        try:
            _top, url, _key = _repo()
        except gitscan.GitError:
            url = ''
        if not url:
            print(tx('mark_which', l))
            return 2
        repos = [visibility.repo_id(url)]
    if not sys.stdin.isatty() or any(os.environ.get(v) for v in agents.AGENT_ENV):
        print(tx('mark_person', l, what=' '.join([args.kind] + args.repos)))
        return 1
    on = args.kind == 'private-only'
    print(tx('mark_private_ask' if on else 'mark_normal_ask', l))
    for r in repos:
        print('  ' + r)
    if input(tx('mark_confirm', l)).strip().lower() not in ('y', 'yes', '是'):
        print(tx('mark_cancel', l))
        return 1
    config.set_private_only(repos, on)
    print(tx('mark_done', l))
    return 0


def cmd_status(args) -> int:
    l = lang()
    if hooks.installed():
        print(tx('status_installed', l))
    elif hooks.global_hooks_path():
        print(tx('status_other', l, path=hooks.global_hooks_path()))
    else:
        print(tx('status_not', l))
    print(tx('status_settings', l, path=config.config_dir()))
    stored = config.fingerprints()
    print(tx('status_fp', l, n=len(stored) or len(fpmod.detect()), note='' if stored else tx('status_fp_live', l)))
    team_url = config.get('team_url')
    if team_url:
        try:
            with open(config.path('state', 'team-updated'), encoding='utf-8') as f:
                when = f.read().strip()
        except OSError:
            when = '-'
        print(tx('status_team', l, n=len(config.team_rules()), url=team_url, when=when))
    else:
        print(tx('status_team_none', l))
    print(tx('status_rules', l, n=len(config.personal_rules()), a=len(config.allowed())))
    print(tx('status_marked', l, n=len(config.private_only())))
    protected = agents.status()
    state = ('、' if l == 'zh' else ', ').join(tx('ai_on' if ok else 'ai_off', l, name=name) for name, ok in protected)
    print(tx('status_ai', l, state=state or tx('ai_absent', l)))
    import shutil
    print(tx('status_gitleaks', l, state=tx('gl_yes' if shutil.which('gitleaks') else 'gl_no', l)))
    try:
        top, url, _key = _repo()
        vis = visibility.check(url)
        print()
        shown = tx('vis_' + vis, l)
        if vis == visibility.PRIVATE:
            shown += tx('kind_' + visibility.private_kind(url), l)
        print(tx('status_repo', l, top=top, url=url or tx('no_remote', l), vis=shown))
        override = hooks.repo_override(top)
        if override:
            print(tx('status_override', l, path=override))
    except gitscan.GitError:
        pass
    if args.find_repos:
        print()
        found = hooks.find_overrides(os.path.expanduser('~'))
        if found:
            print(tx('status_find', l))
            for repo, hp in found:
                print(f'  {repo}  ({hp})')
        else:
            print(tx('status_find_none', l))
    return 0


def cmd_uninstall(args) -> int:
    l = lang()
    hooks.uninstall()
    agents.uninstall()
    if args.purge:
        import shutil
        shutil.rmtree(config.config_dir(), ignore_errors=True)
        print(tx('purged', l))
    else:
        print(tx('uninstalled', l, path=config.config_dir()))
    return 0


def cmd_publish(args) -> int:
    from . import publish
    try:
        gitscan.toplevel()
    except gitscan.GitError:
        print(tx('not_repo'))
        return 2
    return publish.run(lang())


def cmd_ci(args) -> int:
    from . import ci
    return ci.run(lang())


# ---------------------------------------------------------------- entry

def main(argv=None) -> int:
    _utf8()
    zh = lang() == 'zh'
    p = argparse.ArgumentParser(prog='open-pushscan', description=(
        '推到公開的地方之前，檢查有沒有洩漏你是誰、用哪台電腦、公司內部資訊，以及密碼和金鑰。' if zh else
        'Before code goes public, check it for anything that tells who you are, which computer you use, '
        'what is internal to your organisation, and for passwords and keys.'))
    p.add_argument('--version', action='version', version=f'open-pushscan {__version__}')
    sub = p.add_subparsers(dest='cmd', metavar='')
    s = sub.add_parser('setup', help='第一次用：裝好、找指紋、接團隊規則' if zh else 'first time: install, find fingerprints, team rules')
    s.add_argument('--yes', action='store_true', help='不要問問題' if zh else 'do not ask questions')
    s.add_argument('--team', metavar='URL', help='團隊規則 repo 的網址' if zh else 'address of the team rules repository')
    s.add_argument('--github-action', action='store_true', help='在目前的 repo 建好 GitHub Action 設定檔' if zh else 'add the GitHub Action to this repository')
    c = sub.add_parser('check', help='手動檢查目前的 repo' if zh else 'check the current repository now')
    c.add_argument('--history', action='store_true', help='檢查整段歷史' if zh else 'check the whole history')
    c.add_argument('--json', action='store_true', help='用 JSON 輸出' if zh else 'output JSON')
    sub.add_parser('publish-check', help='私人 repo 改公開前的完整檢查' if zh else 'full check before making a private repo public')
    a = sub.add_parser('allow', help='把報告的第幾項放行' if zh else 'allow an item from the last report')
    a.add_argument('numbers', type=int, nargs='+', metavar='N')
    a.add_argument('--everywhere', action='store_true', help='所有 repo 都放行' if zh else 'allow in every repository')
    m = sub.add_parser('mark', help='標記 repo 永遠不公開（只提醒不擋），或改回照公開的標準檢查' if zh else
                       'mark repositories that will never be public (reminders only), or undo it')
    m.add_argument('kind', nargs='?', choices=['private-only', 'normal'])
    m.add_argument('repos', nargs='*', metavar='owner/name', help='不在 repo 資料夾裡時，指定 repo（可以多個）' if zh else
                   'repositories to mark when not run inside one')
    m.add_argument('--list', action='store_true', help='列出標成永遠不公開的 repo' if zh else 'list repositories marked private-only')
    st = sub.add_parser('status', help='看有沒有裝好、指紋和規則' if zh else 'show what is installed and checked')
    st.add_argument('--find-repos', action='store_true', help='找出自己設了 hooks 資料夾的 repo' if zh else 'find repositories with their own hooks folder')
    u = sub.add_parser('uninstall', help='移除' if zh else 'remove')
    u.add_argument('--purge', action='store_true', help='連設定一起刪掉' if zh else 'also delete settings')
    h = sub.add_parser('hook')
    h.add_argument('name')
    h.add_argument('rest', nargs=argparse.REMAINDER)
    sub.add_parser('ci')
    sub.add_parser('guard')
    args = p.parse_args(argv)
    handlers = {'setup': cmd_setup, 'check': cmd_check, 'publish-check': cmd_publish, 'allow': cmd_allow,
                'status': cmd_status, 'mark': cmd_mark, 'uninstall': cmd_uninstall, 'hook': cmd_hook, 'ci': cmd_ci,
                'guard': lambda _args: agents.guard_main()}
    if not args.cmd:
        p.print_help()
        return 0
    try:
        return handlers[args.cmd](args)
    except KeyboardInterrupt:
        return 130
    except gitscan.GitError as e:
        if args.cmd == 'hook':
            sys.stderr.write(f'open-pushscan: git error, check skipped: {e}\n')
            return 0
        if args.cmd == 'guard':
            return 0
        print(f'open-pushscan: {e}', file=sys.stderr)
        return 2
    except Exception as e:  # a bug must never leave someone unable to commit
        if args.cmd == 'guard':
            return 0
        if args.cmd == 'hook':
            sys.stderr.write(('open-pushscan 出錯了，這次沒有檢查：' if zh else 'open-pushscan failed, nothing was checked this time: ')
                             + f'{type(e).__name__}: {e}\n')
            return 0
        raise


if __name__ == '__main__':
    sys.exit(main())
