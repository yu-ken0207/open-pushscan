"""`open-pushscan publish-check`: everything to look at before a private repository is made public."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys

from . import config, gitscan, report, visibility
from .i18n import command, t
from .scanner import Scanner, gitleaks

TEXT = {
    'title': ('改公開前的檢查', 'Before making this repository public'),
    'step_history': ('1. 整段歷史（{n} 個 commit）', '1. The whole history ({n} commits)'),
    'history_clean': ('   沒有發現問題', '   Nothing found'),
    'history_found': ('   找到 {n} 項，列在下面', '   {n} item(s) found, listed below'),
    'step_clean': ('2. 怎麼把歷史清乾淨', '2. How to clean the history'),
    'clean_none': ('   不用清', '   Nothing to clean'),
    'clean_how': ('   歷史裡已經有的，改掉最新的檔案還不夠，舊的 commit 一樣看得到。照下面做：\n'
                  '   (1) 安裝 git-filter-repo：pip install git-filter-repo\n'
                  '   (2) 在這個 repo 的一份新 clone 裡跑：\n{cmds}\n'
                  '   (3) 重要：改寫過歷史的 repo 不要直接改成公開。GitHub 會留著舊的 commit，知道編號就讀得到。\n'
                  '       請另外開一個全新的公開 repo，把清好的歷史推上去；原本的私人 repo 改名留著或刪掉。',
                  '   Fixing the latest files is not enough: old commits still show it. Do this:\n'
                  '   (1) Install git-filter-repo: pip install git-filter-repo\n'
                  '   (2) In a fresh clone of this repository run:\n{cmds}\n'
                  '   (3) Important: do not just switch a rewritten repository to public. GitHub keeps the old commits,\n'
                  '       readable by anyone who knows their id. Create a brand-new public repository and push the\n'
                  '       cleaned history there; rename or delete the private one.'),
    'replace_file': ('   要替換的文字已經寫在：{path}（每一行一項，可以自己改）', '   The text to replace is listed in: {path} (one per line; edit as needed)'),
    'step_github': ('3. GitHub 上的其他地方', '3. Other places on GitHub'),
    'gh_missing': ('   沒有登入 gh（GitHub 的指令工具），請自己到網頁看：Release 附檔、issue 和 PR 的內文、wiki、有沒有人 fork',
                   '   gh (GitHub CLI) is not signed in; check these on the website: release files, issue and PR text, wiki, forks'),
    'gh_forks': ('   fork：{n} 個（私人 repo 的 fork 在改公開時不會跟著公開，但先確認是誰的）', '   Forks: {n} (forks of a private repo stay private, but check whose they are)'),
    'gh_releases': ('   Release：{n} 個，附檔 {files} 個，公開後都看得到，請確認內容', '   Releases: {n}, with {files} file(s); all become public, so check them'),
    'gh_text': ('   issue 和 PR：看了 {n} 則', '   Issues and pull requests: {n} checked'),
    'gh_wiki': ('   wiki 有內容，公開後也看得到，請自己看一次', '   The wiki has pages; they become public too, so read them once'),
    'step_files': ('4. 公開專案該有的檔案', '4. Files a public project should have'),
    'has': ('   有', '   yes'),
    'missing': ('   沒有', '   missing'),
    'license': ('授權（LICENSE）：別人才知道能不能用你的程式', 'LICENSE: tells people whether they may use your code'),
    'readme': ('說明（README）：別人第一眼看到的頁面', 'README: the first page people see'),
    'gitignore_env': ('.gitignore 有排除 .env', '.gitignore keeps .env out'),
    'done_ok': ('可以公開了。', 'Ready to go public.'),
    'done_fix': ('照上面處理完，再跑一次 {cmd} publish-check。', 'After handling the items above, run {cmd} publish-check again.'),
}


def tx(key, l, **kw):
    zh, en = TEXT[key]
    kw.setdefault('cmd', command())
    return (zh if l == 'zh' else en).format(**kw)


def _gh(*args):
    if not shutil.which('gh'):
        return None
    p = subprocess.run(['gh', *args], capture_output=True, timeout=60)
    return p.stdout.decode('utf-8', 'replace') if p.returncode == 0 else None


def run(l: str) -> int:
    top = gitscan.toplevel()
    url = gitscan.remote_url()
    key = config.repo_key(top, url)
    scanner = Scanner(repo=key)
    print(tx('title', l) + f'：{top}' if l == 'zh' else tx('title', l) + f': {top}')
    print()

    changes = gitscan.commits(['--all']) if gitscan.has_head() else []
    findings = []
    for c in changes:
        findings += scanner.scan_change(c, gitscan.blob, gitscan.size)
    findings += gitleaks(['--all'])
    findings, notes = report.split(findings)
    items = report.group(findings)
    report.save(key, items)
    print(tx('step_history', l, n=len(changes)))
    print(tx('history_found', l, n=len(items)) if items else tx('history_clean', l))
    if notes:
        print(report.fit(report.render_notes(notes, l), sys.stdout), end='')
    print()

    print(tx('step_clean', l))
    text_items = [i for i in items if i['where'] in ('content', 'metadata', 'message', 'filename') and i['rule'] not in ('large-file',)]
    file_items = sorted({i['path'] for i in items if i['rule'] in ('sensitive-file', 'ai-config', 'large-file') and i['path']})
    if not items:
        print(tx('clean_none', l))
    else:
        cmds = []
        if text_items:
            rp = config.path('state', f'replace-{key}.txt')
            config.ensure()
            with open(rp, 'w', encoding='utf-8') as f:
                for i in text_items:
                    # notes written for an AI are simply removed; everything else becomes REDACTED
                    f.write(f"{i['text']}==>{'' if i['rule'] == 'ai-note' else 'REDACTED'}\n")
            cmds.append(f'       git filter-repo --replace-text "{rp}" --force')
        if file_items:
            cmds.append('       git filter-repo --invert-paths ' + ' '.join(f'--path "{p}"' for p in file_items) + ' --force')
        if any(i['where'] in ('author', 'committer') for i in items):
            cmds.append('       ' + ('（作者資訊）用 git filter-repo --mailmap 換成要公開的名字和 email' if l == 'zh'
                                     else '(author details) use git filter-repo --mailmap to set the public name and email'))
        print(tx('clean_how', l, cmds='\n'.join(cmds)))
        if text_items:
            print(tx('replace_file', l, path=config.path('state', f'replace-{key}.txt')))
    print()

    print(tx('step_github', l))
    gh = visibility.github_repo(url) if url else None
    github_findings = []
    if gh and _gh('auth', 'status') is not None:
        full = f'{gh[0]}/{gh[1]}'
        info = _gh('api', f'repos/{full}')
        if info:
            data = json.loads(info)
            print(tx('gh_forks', l, n=data.get('forks_count', 0)))
            if data.get('has_wiki'):
                wiki = subprocess.run(['git', 'ls-remote', f'https://github.com/{full}.wiki.git'], capture_output=True)
                if wiki.returncode == 0 and wiki.stdout.strip():
                    print(tx('gh_wiki', l))
        rel = _gh('api', f'repos/{full}/releases', '--paginate')
        if rel:
            releases = json.loads(rel) if rel.strip().startswith('[') else []
            print(tx('gh_releases', l, n=len(releases), files=sum(len(r.get('assets', [])) for r in releases)))
            for r in releases:
                github_findings += scanner.scan_text(r.get('body') or '', 'content', f"Release {r.get('tag_name')}", 0)
        n = 0
        for kind in ('issue', 'pr'):
            out = _gh(kind, 'list', '-R', full, '--state', 'all', '--limit', '200', '--json', 'number,title,body')
            for it in json.loads(out) if out else []:
                n += 1
                where = f"{'Issue' if kind == 'issue' else 'PR'} #{it.get('number')}"
                for part in (it.get('title') or '', it.get('body') or ''):
                    for ln, line in enumerate(part.splitlines(), 1):
                        github_findings += scanner.scan_text(line, 'content', where, ln)
        print(tx('gh_text', l, n=n))
    else:
        print(tx('gh_missing', l))
    print()

    print(tx('step_files', l))
    tree = gitscan.git('ls-tree', '--name-only', 'HEAD', check=False) if gitscan.has_head() else ''
    lower = {n.lower() for n in tree.split('\n') if n}
    checks = [
        ('license', any(n.startswith(('license', 'licence', 'copying')) for n in lower)),
        ('readme', any(n.startswith('readme') for n in lower)),
    ]
    ignore = gitscan.git('show', 'HEAD:.gitignore', check=False) if '.gitignore' in lower else ''
    checks.append(('gitignore_env', '.env' in ignore))
    for k, ok in checks:
        print(f"   {'✓' if ok else '✗'} {tx(k, l)}")
    print()

    all_items = report.group(findings + report.split(github_findings)[0])
    if all_items:
        report.save(key, all_items)
        print(report.fit(report.render(all_items, t('check_found', l, n=len(all_items)), [t('foot_allow_any', l)], l,
                                       limit=200), sys.stdout))
    print(tx('done_fix', l) if all_items or not all(ok for _, ok in checks[:2]) else tx('done_ok', l))
    return 1 if all_items else 0
