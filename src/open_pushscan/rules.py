"""All checks: what each rule looks for, and the words shown to people (why it matters, how to fix it).

A rule's text is written for someone new to programming: short, plain, and always with a next step.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    category: str  # see CATEGORIES
    title: dict    # {'zh': ..., 'en': ...}
    why: dict
    fix: dict


CATEGORIES = {
    'fingerprint': {'zh': '你的電腦指紋', 'en': 'Your computer'},
    'team': {'zh': '團隊規則', 'en': 'Team rules'},
    'personal': {'zh': '你的自訂規則', 'en': 'Your own rules'},
    'network': {'zh': '內部網路', 'en': 'Private network'},
    'path': {'zh': '本機路徑', 'en': 'Local path'},
    'pii': {'zh': '個人資料', 'en': 'Personal data'},
    'secret': {'zh': '密碼與金鑰', 'en': 'Passwords and keys'},
    'file': {'zh': '敏感檔案', 'en': 'Sensitive file'},
    'commit': {'zh': 'commit 資訊', 'en': 'Commit details'},
    'media': {'zh': '檔案裡藏的資訊', 'en': 'Hidden file details'},
    'ai': {'zh': 'AI 工具痕跡', 'en': 'AI tool traces'},
}


def _r(id, category, title_zh, title_en, why_zh, why_en, fix_zh, fix_en):
    return Rule(id, category, {'zh': title_zh, 'en': title_en}, {'zh': why_zh, 'en': why_en}, {'zh': fix_zh, 'en': fix_en})


RULES = {r.id: r for r in [
    # ---- fingerprints, team, personal (patterns come from the computer or from files) ----
    _r('fingerprint', 'fingerprint', '你的電腦指紋', 'Something that identifies your computer',
       '這是從你電腦上找到的名稱或位址（主機名稱、帳號、內網位址等），公開出去別人就知道你用哪台電腦、在哪個網路',
       'This name or address was found on your computer (host name, account, private address…). Made public, it tells people which computer and network you use',
       '換成一般的寫法，例如「my-server」「localhost」，或直接拿掉',
       'Replace it with something generic such as "my-server" or "localhost", or remove it'),
    _r('team', 'team', '團隊規則裡的名稱', 'A name from your team rules',
       '你的團隊把這個名稱列為不能公開（單位、專案、客戶或內部網域）',
       'Your team listed this name as not public (organisation, project, client or internal domain)',
       '拿掉或換成一般的說法', 'Remove it or use a generic word instead'),
    _r('personal', 'personal', '你的自訂規則', 'Matches one of your own rules',
       '你自己把這個寫法列為不能公開', 'You listed this as not public',
       '拿掉或換成一般的說法', 'Remove it or use a generic word instead'),
    # ---- network ----
    _r('private-ip', 'network', '內部網路位址', 'Private network address',
       '這是家裡或公司內部的網路位址（包括 Tailscale 的 100.x），公開後別人知道你的網路怎麼配置',
       'This is an address inside a home or company network (including Tailscale 100.x). It shows how your network is laid out',
       '換成 127.0.0.1、localhost，或文件用的範例位址 192.0.2.10',
       'Use 127.0.0.1, localhost, or the documentation example address 192.0.2.10'),
    _r('private-ipv6', 'network', '內部網路位址（IPv6）', 'Private network address (IPv6)',
       '這是內部網路用的 IPv6 位址', 'This IPv6 address is only used inside a private network',
       '換成 ::1 或文件用的範例位址 2001:db8::1', 'Use ::1 or the documentation example address 2001:db8::1'),
    _r('internal-host', 'network', '內部主機名稱', 'Internal host name',
       '這個網址只在你的內部網路或 Tailscale 裡用得到，公開後別人知道你的機器叫什麼',
       'This address only works inside your own network or Tailscale; it names your machines',
       '換成 example.com 或 localhost', 'Use example.com or localhost'),
    _r('mac-address', 'network', '網卡硬體位址（MAC）', 'Hardware (MAC) address',
       'MAC 位址可以認出是哪一台裝置', 'A MAC address identifies one particular device',
       '換成 00:00:00:00:00:00 這種範例值', 'Use an example value such as 00:00:00:00:00:00'),
    # ---- path ----
    _r('local-path', 'path', '你的電腦帳號資料夾', 'Your account folder on this computer',
       '路徑裡有你的帳號名稱和資料夾結構，別人看得到', 'The path shows your account name and how your folders are laid out',
       '改成相對路徑，或用 ~ 代替家目錄', 'Use a relative path, or ~ for the home folder'),
    # ---- personal data ----
    _r('email', 'pii', '個人 email', 'Personal email address',
       '公開後會被收集去寄垃圾信，也可能被認出是你', 'Once public it gets collected for spam and can be traced back to you',
       '換成 you@example.com；commit 用的 email 可以改成 GitHub 給的隱藏 email（設定 > Emails）',
       'Use you@example.com; for commits, use the private email GitHub gives you (Settings > Emails)'),
    _r('tw-id', 'pii', '身分證或居留證號碼', 'Taiwan ID or residence permit number',
       '這是可以認出一個人的證件號碼', 'This ID number identifies a person',
       '馬上拿掉；測試資料請用假的號碼', 'Remove it now; use made-up numbers in test data'),
    _r('tw-mobile', 'pii', '手機號碼', 'Mobile phone number',
       '公開後可能被拿去騷擾或詐騙', 'Once public it can be used for spam calls or scams',
       '換成 0900-000-000 這種假號碼', 'Use a fake number such as 0900-000-000'),
    # ---- secrets ----
    _r('private-key', 'secret', '私鑰', 'Private key',
       '有了私鑰就能冒用你登入伺服器或簽章', 'With this key anyone can log in or sign as you',
       '從檔案拿掉，並立刻換一把新的金鑰（舊的要當作已經外洩）', 'Remove it and create a new key right away; treat the old one as leaked'),
    _r('api-key', 'secret', 'API 金鑰或 token', 'API key or token',
       '別人拿到就能用你的帳號、花你的錢', 'Anyone holding it can use your account and spend your money',
       '改用環境變數或 .env 檔（記得把 .env 加進 .gitignore），並到服務網站撤銷這把金鑰、換新的',
       'Read it from an environment variable or a .env file (add .env to .gitignore), then revoke the key on the service and make a new one'),
    _r('password', 'secret', '寫死的密碼', 'Password written in the code',
       '密碼公開後，任何人都能登入', 'Once public, anyone can log in with it',
       '改用環境變數或 .env 檔，並把密碼換掉', 'Read it from an environment variable or a .env file, and change the password'),
    _r('url-credentials', 'secret', '網址裡帶著帳號密碼', 'User name and password inside a URL',
       '網址裡的帳號密碼公開後，任何人都能登入', 'Anyone can log in with the user name and password in this URL',
       '把帳號密碼拿出網址，改用環境變數', 'Take the user name and password out of the URL and read them from environment variables'),
    _r('webhook', 'secret', 'Webhook 網址', 'Webhook URL',
       '有了這個網址，任何人都能往你的頻道發訊息', 'Anyone with this URL can post to your channel',
       '改用環境變數，並到 Discord／Slack 重新產生一個網址', 'Read it from an environment variable and create a new URL in Discord/Slack'),
    _r('high-entropy', 'secret', '看起來像金鑰的字串', 'Something that looks like a key',
       '這個值很長又像亂碼，又放在 key、token、secret 這類名稱後面，很可能是真的金鑰',
       'This long random-looking value is assigned to a name like key, token or secret, so it is probably a real key',
       '如果是真的金鑰，改用環境變數並換一把新的；如果只是範例，改成 your-key-here',
       'If it is a real key, read it from an environment variable and replace it; if it is an example, write your-key-here'),
    _r('gitleaks', 'secret', 'gitleaks 找到的金鑰', 'Secret found by gitleaks',
       'gitleaks 判斷這裡有金鑰或密碼', 'gitleaks thinks this is a key or password',
       '改用環境變數，並到服務網站撤銷、換新', 'Read it from an environment variable, then revoke it and make a new one'),
    # ---- files ----
    _r('sensitive-file', 'file', '不該公開的檔案', 'A file that should not be public',
       '這種檔案通常裝著密碼、金鑰或登入資訊', 'Files like this usually hold passwords, keys or login details',
       '把它移出 repo，檔名加進 .gitignore；已經 commit 的用 git rm --cached 檔名',
       'Move it out of the repo and add its name to .gitignore; if already committed, run git rm --cached <file>'),
    _r('large-file', 'file', '很大的檔案', 'Very large file',
       '大檔案會讓 repo 變慢、難以下載，GitHub 超過 100 MB 會直接拒收；也常常是不小心放進來的資料或模型',
       'Large files slow the repo down and GitHub refuses anything over 100 MB; they are often data or models added by accident',
       '改放到 GitHub Release、雲端硬碟，或用 Git LFS', 'Put it in a GitHub Release or cloud storage, or use Git LFS'),
    # ---- commit details ----
    _r('commit-identity', 'commit', 'commit 的作者資訊', 'Commit author details',
       'commit 的作者名字和 email 會跟著公開，每個人都看得到', 'The author name and email of every commit are public',
       '用 git config --global user.name 和 user.email 改成要公開的名字和 GitHub 的隱藏 email，再重做這個 commit（git commit --amend --reset-author）',
       'Set the name and the private GitHub email you want public with git config --global user.name / user.email, then redo the commit (git commit --amend --reset-author)'),
    _r('commit-message', 'commit', 'commit 訊息', 'Commit message',
       'commit 訊息會跟著公開', 'Commit messages are public',
       '用 git commit --amend 改訊息（已經推出去的要改寫歷史）', 'Edit it with git commit --amend (already pushed messages need a history rewrite)'),
    # ---- hidden file details ----
    _r('media-gps', 'media', '照片裡的 GPS 位置', 'GPS location inside a photo',
       '照片裡記著拍攝地點，可能是你家或公司', 'The photo records where it was taken, which may be your home or office',
       '用相簿的「移除位置資訊」或修圖軟體另存一份不含位置的照片', 'Save a copy without location (most photo apps have "remove location")'),
    _r('media-owner', 'media', '照片裡的擁有者或序號', 'Owner name or serial number inside a photo',
       '照片記著相機擁有者、作者或機身序號', 'The photo records the camera owner, author or serial number',
       '用修圖軟體另存一份，不要保留中繼資料（metadata）', 'Save a copy without metadata'),
    _r('media-device', 'media', '照片裡的相機或手機型號', 'Camera or phone model inside a photo',
       '照片記著是用哪支手機或相機拍的', 'The photo records which phone or camera took it',
       '不在意可以放行；要拿掉就另存一份不含中繼資料的照片', 'Fine to allow if you do not mind; otherwise save a copy without metadata'),
    _r('media-text', 'media', '圖片裡夾帶的文字', 'Text hidden inside an image',
       'PNG 圖片可以夾帶文字（作者、說明、AI 繪圖的提示詞等），看圖片時看不到', 'PNG files can carry hidden text (author, comments, AI image prompts) that you do not see in the picture',
       '用修圖軟體另存一份，不要保留中繼資料', 'Save a copy without metadata'),
    _r('document-author', 'media', '文件裡的作者資訊', 'Author details inside a document',
       'Word、Excel、PowerPoint、PDF 會記著作者、最後修改的人和公司名稱', 'Word, Excel, PowerPoint and PDF files record the author, last editor and company',
       '在 Office 用「檢查文件」移除個人資訊，PDF 另存時不保留文件資訊', 'In Office use "Inspect Document" to remove personal info; for PDF, save without document properties'),
    # ---- AI traces ----
    _r('ai-config', 'ai', 'AI 工具的設定檔', 'AI tool settings file',
       '這類檔案是給 AI 工具看的筆記，常寫著機器名稱、內部流程和私人習慣', 'These notes are for AI tools and often mention machine names, internal steps and private habits',
       '留在你的電腦上就好：git rm --cached 檔名，再把檔名寫進 .git/info/exclude（這個檔不會被推上去）',
       'Keep it on your computer only: git rm --cached <file>, then list it in .git/info/exclude (that file is never pushed)'),
    _r('ai-signature', 'ai', 'AI 工具的署名', 'AI tool signature',
       'commit 訊息裡註明了 AI 工具或共同作者是 AI', 'The commit message credits an AI tool',
       '用 git commit --amend 拿掉那一行；也可以在 AI 工具的設定裡關掉自動署名', 'Remove the line with git commit --amend; most AI tools can stop adding it in their settings'),
    _r('ai-note', 'ai', '寫給 AI 看的決策註記', 'A note written for an AI assistant',
       '把作者寫成「使用者」（例如「使用者決定」「the user picked」），一看就知道是 AI 工具幫忙寫的紀錄',  # open-pushscan: allow
       'The author is called "the user" ("the user picked…"), which reads like an AI assistant\'s log',  # open-pushscan: allow
       '直接寫內容，不寫是誰決定的', 'Just state the content, not who decided it'),
    _r('ai-generated', 'ai', '註明是 AI 產生的', 'Says an AI tool wrote it',
       '檔案裡寫著這段是 AI 工具產生或寫的，看的人會覺得這個專案不是你自己寫的',
       'The file says an AI tool generated or wrote this, so readers take the project as not your own work',
       '拿掉那一行；工具會自動加上這類註記的話，在它的設定裡關掉',
       'Remove the line; if a tool adds it automatically, switch that off in its settings'),
    # ---- writing rules you turned on in config.ini ----
    _r('subject-length', 'commit', 'commit 標題太長', 'Commit subject line is too long',
       '你設定了 commit 標題的長度上限（config.ini 的 commit_subject_max）；標題太長，在 GitHub 的列表裡會被截斷，別人很難一眼看懂',
       'You set a limit for commit subject lines (commit_subject_max in config.ini); long subjects are cut off in GitHub\'s lists and hard to take in',
       '標題只寫一件事、控制在上限內，細節寫在空一行之後的內文：最後一個 commit 用 git commit --amend，更早的還沒推的 commit 用 git rebase -i 再選 reword',
       'Say one thing within the limit and put the details in the body after a blank line: git commit --amend for the last commit, git rebase -i and "reword" for earlier unpushed ones'),
    _r('message-language', 'commit', 'commit 訊息不是英文', 'Commit message is not in English',
       '你設定了 commit 訊息一律用英文（config.ini 的 commit_language = en）',
       'You set commit messages to be in English (commit_language = en in config.ini)',
       '用英文重寫：最後一個 commit 用 git commit --amend，更早的還沒推的 commit 用 git rebase -i 再選 reword',
       'Rewrite it in English: git commit --amend for the last commit, git rebase -i and "reword" for earlier unpushed ones'),
]}


# ---------------------------------------------------------------- text rules

def _tw_id_ok(s: str) -> bool:
    """Checksum of a Taiwan ID / residence permit number (A123456789, A800000014)."""  # open-pushscan: allow
    letters = 'ABCDEFGHJKLMNPQRSTUVXYWZIO'
    s = s.upper()
    if len(s) != 10 or s[0] not in letters or not s[1:].isdigit():
        return False
    code = letters.index(s[0]) + 10
    digits = [code // 10, code % 10] + [int(c) for c in s[1:]]
    weights = [1, 9, 8, 7, 6, 5, 4, 3, 2, 1, 1]
    return sum(d * w for d, w in zip(digits, weights)) % 10 == 0


def _not_example_mac(s: str) -> bool:
    v = re.sub(r'[:-]', '', s.lower())
    return v not in ('000000000000', 'ffffffffffff', '001122334455', 'aabbccddeeff', '0123456789ab', '112233445566')


def _host_ip(s: str) -> bool:
    """A network (x.x.x.0) or broadcast (x.x.x.255) address names no machine."""
    return not s.endswith(('.0', '.255'))


def _entropy(s: str) -> float:
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    return -sum(c / len(s) * math.log2(c / len(s)) for c in counts.values())


def _looks_random(value: str) -> bool:
    if len(value) < 20 or ' ' in value:
        return False
    kinds = sum(bool(re.search(p, value)) for p in (r'[a-z]', r'[A-Z]', r'\d'))
    return kinds >= 2 and _entropy(value) >= 3.8


# (rule id, regex, group to report or 0, validator or None). Text rules run on file contents and commit messages.
TEXT_RULES = [
    ('private-ip', re.compile(r'(?<![\d.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}'
                              r'|192\.168\.\d{1,3}\.\d{1,3}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}'
                              r')(?![\d.]*\d)'), 0, _host_ip),
    ('private-ipv6', re.compile(r'(?i)(?<![0-9a-f:])f[cd][0-9a-f]{2}(?::[0-9a-f]{0,4}){2,7}(?![0-9a-f:])'), 0, None),
    ('internal-host', re.compile(r'(?i)\b[a-z0-9-]+\.(?:tail[0-9a-f]{6}|[a-z]+-[a-z]+)\.ts\.net\b'), 0, None),
    ('internal-host', re.compile(r'(?i)(?:(?<=://)|(?<=@))[a-z0-9.-]+\.(?:local|internal|lan|corp|intranet|home\.arpa)\b'), 0, None),
    ('mac-address', re.compile(r'(?i)(?<![0-9a-f:-])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f:-])'), 0, _not_example_mac),
    ('local-path', re.compile(r'/home/[A-Za-z_][\w.-]*/|/Users/[A-Za-z][\w.-]*/|[A-Za-z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)[^\\/\s"\'<>|*?]+'), 0, None),
    ('email', re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b'), 0, None),
    ('tw-id', re.compile(r'(?<![A-Za-z0-9])[A-Za-z][1289]\d{8}(?![A-Za-z0-9])'), 0, _tw_id_ok),
    ('tw-mobile', re.compile(r'(?<![\d+])(?:\+886[- ]?|0)9\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)'), 0, None),
    ('private-key', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----'), 0, None),
    ('api-key', re.compile(r'\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}|AIza[0-9A-Za-z_-]{35}'
                           r'|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|[sr]k_live_[0-9A-Za-z]{20,}'
                           r'|hf_[A-Za-z0-9]{30,}|npm_[A-Za-z0-9]{36}|pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}|glpat-[A-Za-z0-9_-]{20,})\b'), 0, None),
    ('api-key', re.compile(r'\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}'), 0, None),
    ('api-key', re.compile(r'(?<![\d:])\d{8,10}:AA[A-Za-z0-9_-]{33}\b'), 0, None),
    ('webhook', re.compile(r'https://(?:discord(?:app)?\.com/api/webhooks/\d+/[\w-]+|hooks\.slack\.com/services/[\w/]+)'), 0, None),
    ('url-credentials', re.compile(r'(?i)\b[a-z][a-z0-9+.-]*://[^\s/:@"\'<>]+:([^\s/@"\'<>]{3,})@[\w.-]+'), 0, None),
    ('password', re.compile(r'(?i)\b(?:password|passwd|pwd|secret|api_?key|access_?key|auth_?token|token)\b\s*[:=]\s*["\']([^"\'\s]{6,})["\']'), 0, None),
    ('high-entropy', re.compile(r'(?i)\b[\w.-]*(?:key|secret|token|passw(?:or)?d|credential|auth)[\w.-]*\b\s*[:=]\s*["\']([A-Za-z0-9+/=_.-]{20,})["\']'), 1, _looks_random),
    ('high-entropy', re.compile(r'^\s*(?:export\s+)?[A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|AUTH)[A-Z0-9_]*\s*=\s*([A-Za-z0-9+/=_.-]{20,})\s*$'), 1, _looks_random),
]

# Things that are clearly examples or public, so a match on them is not reported.
BUILTIN_ALLOW = [re.compile(p) for p in [
    r'[\w.+-]+@users\.noreply\.github\.com', r'noreply@[\w.-]+', r'[\w.+-]+@(?:example|test|localhost)\.(?:com|org|net|local)?',
    r'[\w.+-]+@example\.(?:com|org|net)', r'(?i)git@[\w.-]+', r'[\w.+-]+@localhost',
    r'/home/(?:user|you|me|runner|username|yourname|name|example|ubuntu|vscode|codespace)/',
    r'/Users/(?:user|you|me|runner|username|yourname|name|example|Shared)/',
    r'(?i)[A-Za-z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)(?:user|you|me|username|yourname|name|example|runneradmin|Public|Default|你|<[^>]*>)',
    r'(?i).*\b(?:change-?me|your[_-]?\w*|example|placeholder|xxx+|dummy|sample|fake|redacted|test[_-]\w+|\*{3,})\b.*',
    r'0900[- ]?000[- ]?000', r'(?i)[a-z][12]23456789',
]]

# A file whose path matches is not looked at (lock files hold other people's package data).
SKIP_PATHS = re.compile(r'(?:^|/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|go\.sum|Cargo\.lock|poetry\.lock|uv\.lock|Pipfile\.lock'
                        r'|composer\.lock|Gemfile\.lock|tokenizer\.json|vocab\.(?:json|txt)|merges\.txt|[\w.-]+\.vocab)$')

# Rules that are relaxed in some files: version numbers in dependency lists look like addresses; licences and
# third-party notices carry public contact addresses; example config files hold made-up addresses.
DEPENDENCY_FILES = re.compile(r'(?i)(?:^|/)(?:requirements[\w.-]*\.txt|environment[\w.-]*\.ya?ml|constraints[\w.-]*\.txt|Pipfile|setup\.cfg)$')
LEGAL_FILES = re.compile(r'(?i)(?:^|/)(?:LICEN[CS]E|COPYING|NOTICE|AUTHORS|CONTRIBUTORS|THIRD[_-]PARTY|USE[_-]POLICY|CODE[_-]OF[_-]CONDUCT)[\w.-]*$')
EXAMPLE_FILES = re.compile(r'(?i)(?:\.(?:example|sample|template|dist|tmpl)$|(?:^|/)examples?/)')
ROLE_EMAIL = re.compile(r'(?i)^(?:support|info|contact|help|hello|admin|webmaster|security|privacy|legal|abuse|press|sales|team|'
                        r'feedback|opensource|licensing|noreply|no-reply|donotreply|do-not-reply|notifications|github|bugs)[\w.+-]*@'
                        r'|@[\w.-]*(?:meta|google|microsoft|apple|github|gitlab|openai|anthropic|nvidia|huggingface)\.(?:com|co|org)$')

# ---------------------------------------------------------------- file name rules

SENSITIVE_FILES = re.compile(
    r'(?i)(?:^|/)(?:\.env(?!\.(?:example|sample|template|dist|defaults?)$)(?:\.[\w.-]+)?'
    r'|id_(?:rsa|dsa|ecdsa|ed25519)|[\w.-]+\.(?:pem|p12|pfx|keystore|jks|ppk|kdbx|ovpn)'
    r'|(?:credentials|client_secrets?[\w-]*|service[-_]account[\w-]*)\.json|kubeconfig|\.kube/config'
    r'|\.netrc|\.git-credentials|\.pgpass|\.htpasswd|claude_desktop_config\.json)$')

AI_FILES = re.compile(r'(?:^|/)(?:CLAUDE\.md|CLAUDE\.local\.md|AGENTS\.md|GEMINI\.md|\.cursorrules|\.windsurfrules|\.clinerules'
                      r'|copilot-instructions\.md|\.aider[^/]*)$'
                      r'|(?:^|/)\.(?:claude|codex|cursor|windsurf|gemini|aider)/')

# ---------------------------------------------------------------- AI wording

AI_MESSAGE = [
    re.compile(r'(?i)co-authored-by:.*(?:claude|anthropic|codex|openai|chatgpt|copilot|cursor|gemini|aider)'),
    re.compile(r'(?i)generated (?:with|by) \[?(?:claude|codex|chatgpt|copilot|cursor|gemini|aider|ai)\b'),
    re.compile('\N{ROBOT FACE}'),
    re.compile(r'(?i)\bclaude code\b|\banthropic\b'),
    re.compile(r'(?i)\b(?:CLAUDE|AGENTS|GEMINI)\.md\b|\.claude/'),
]
# "the user" meaning the app's user is fine; only notes that call the author "the user" are flagged.
AI_CONTENT = [
    re.compile(r'[（(][^）)\n]*使用者(?:決定|挑|選(?!擇|項|單|取))[^）)\n]*[）)]'),
    re.compile(r'使用者決定(?:不做|要做|先做|改成)'),  # open-pushscan: allow
    re.compile(r'使用者(?:選|挑)了?\s*[A-Za-z0-9](?![\w])'),
    re.compile(r'(?i)\b(?:decided|chosen|picked|approved) by the user\b'),
    re.compile(r'(?i)\bthe user (?:picked|chose|decided|approved)\b(?! not\b| to\b)'),
    re.compile(r"(?i)\buser'?s (?:decision|call)\b"),
    # notes that read like an assistant reporting back: "asked me to", "as requested"
    re.compile(r'使用者(?:要我|叫我|請我|跟我說)'),
    re.compile(r'(?:應|照|依|依照|按照)使用者(?:的)?(?:要求|指示)'),
    re.compile(r'(?:照|依|依照|按照)你(?:的)?(?:要求|指示)'),
    re.compile(r'(?i)\bthe user (?:asked|told) me\b'),
    re.compile(r'(?i)\bas (?:the user|you) (?:asked|requested)\b'),
    re.compile(r"(?i)\bper (?:the )?user'?s (?:request|instructions?)\b"),
    re.compile(r'(?i)\byou asked me to\b'),
]
# A file that says an AI tool wrote it. A plain mention of a tool (install guides, comparisons) is fine.
AI_STAMP = [
    re.compile(r'(?i)\b(?:generated|written|created|authored|made) (?:with|by|using) \[?(?:claude(?: code)?|chatgpt|gpt-[\d.o]+'
               r'|copilot|cursor|gemini|codex|aider|windsurf)\b'),
    re.compile(r'(?:由|用|使用|透過)\s*(?:Claude(?: Code)?|ChatGPT|Copilot|Cursor|Gemini|Codex)\s*(?:產生|生成|撰寫|寫成|寫的)'),
]
# Characters that are not English: Chinese, Japanese, Korean and full-width signs. Used when commit_language = en.
NOT_ENGLISH = re.compile('[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff01-\uff60\u3000-\u303f]')

MEDIA_EXT = re.compile(r'(?i)\.(?:jpe?g|png|webp|tiff?|heic|heif|avif|pdf|docx|docm|xlsx|xlsm|pptx|pptm|odt|ods|odp)$')
