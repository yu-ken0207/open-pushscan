"""Turn findings into a short report people can act on, and remember it for `open-pushscan allow N`."""
from __future__ import annotations

import os
import re
import unicodedata

from . import config
from .fingerprints import label_text
from .i18n import t
from .rules import CATEGORIES, RULES
from .scanner import SECRET_RULES

SHOW_MAX = 20


def group(findings: list) -> list:
    """One item per (rule, text); later places are counted, not repeated. File contents come first."""
    from .scanner import ORDER
    items, index = [], {}
    for f in sorted(findings, key=lambda f: ORDER.get(f.where, 9)):
        key = (f.rule, f.text)
        if key in index:
            items[index[key]]['others'] += 1
            continue
        index[key] = len(items)
        d = f.to_dict()
        d['others'] = 0
        items.append(d)
    for n, d in enumerate(items, 1):
        d['n'] = n
    return items


def split(findings: list) -> tuple:
    """(findings, reminders): lines skipped with "open-pushscan: allow" are only reminders, never stop anything."""
    return [f for f in findings if f.rule != 'inline-allow'], [f for f in findings if f.rule == 'inline-allow']


def render_notes(notes: list, l: str) -> str:
    rows = []
    for f in notes:
        row = f"  {_where(f.to_dict(), l)}{'：' if l == 'zh' else ': '}{f.text if len(f.text) <= 100 else f.text[:97] + '…'}"
        if row not in rows:
            rows.append(row)
    if not rows:
        return ''
    more = [t('more', l, n=len(rows) - SHOW_MAX)] if len(rows) > SHOW_MAX else []
    return '\n'.join([t('notes', l, n=len(rows))] + rows[:SHOW_MAX] + more) + '\n'


def _shown(item: dict) -> str:
    text = item['text']
    if item['rule'] in SECRET_RULES and len(text) > 10:
        return text[:4] + '…' + text[-2:]
    return text if len(text) <= 160 else text[:157] + '…'


def _detail(item: dict, l: str) -> str:
    rule, detail = item['rule'], item.get('detail') or ''
    if rule == 'fingerprint':
        return label_text(detail, l)
    if rule == 'commit-identity':
        if detail in ('fingerprint',) or detail in ('host', 'domain', 'account', 'home', 'ip', 'tailscale', 'ssh', 'email', 'added'):
            what = label_text(detail, l) if detail != 'email' else ('個人 email' if l == 'zh' else 'a personal email')
        elif detail in RULES:
            what = RULES[detail].title[l]
        else:
            what = detail
        return t('contains', l, what=what)
    if rule in ('team', 'personal') and detail and detail.lower() != item['text'].lower():
        return detail
    if rule == 'gitleaks':
        return detail
    return ''


def _where(item: dict, l: str) -> str:
    w = item['where']
    if w == 'content':
        s = t('line', l, path=item['path'], line=item['line'])
    elif w in ('filename', 'file', 'metadata'):
        s = t(w, l, path=item['path'])
    else:
        s = t(w, l)
    if item.get('commit'):
        s += t('in_commit', l, sha=item['commit'])
    return s


def brief(item: dict, l: str) -> list:
    """The first two lines of an item: number, place and what it is; then the text found."""
    rule = RULES.get(item['rule'])
    title = rule.title[l] if rule else item['rule']
    extra = _detail(item, l)
    if extra:
        title += f'（{extra}）' if l == 'zh' else f' ({extra})'
    head = f"{item['n']}. {_where(item, l)}｜{title}" if l == 'zh' else f"{item['n']}. {_where(item, l)} | {title}"
    return [head, f'   {_shown(item)}']


def render(items: list, header: str, footer: list, l: str, limit: int = SHOW_MAX) -> str:
    out = [header, '']
    explained = {}
    for item in items[:limit]:
        rule = RULES.get(item['rule'])
        out += brief(item, l)
        if rule and rule.id in explained:
            out.append('   ' + t('same_as', l, n=explained[rule.id]))
        elif rule:
            explained[rule.id] = item['n']
            out.append(f"   {t('why', l)}：{rule.why[l]}" if l == 'zh' else f"   {t('why', l)}: {rule.why[l]}")
            out.append(f"   {t('fix', l)}：{rule.fix[l]}" if l == 'zh' else f"   {t('fix', l)}: {rule.fix[l]}")
        if item.get('others'):
            out.append('   ' + t('also', l, n=item['others']))
        out.append('')
    if len(items) > limit:
        out.append(t('more', l, n=len(items) - limit))
        out.append('')
    out += footer
    return '\n'.join(out).rstrip() + '\n'


LABEL = re.compile(r'(\s*)(\d+\. |[^\s:：]{1,6}(?:: |：))?')
NO_LINE_START = set('，。、；：！？）」』》,.;:!?)]}…')
NO_LINE_END = set('（「『《')


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)


def _tokens(line: str) -> list:
    """Words, runs of spaces, and single wide (CJK) characters: the places a line may break."""
    out = []
    for c in line:
        kind = 'space' if c == ' ' else 'wide' if unicodedata.east_asian_width(c) in 'WF' else 'word'
        if out and kind != 'wide' and out[-1][0] == kind:
            out[-1][1] += c
        else:
            out.append([kind, c])
    return [text for _, text in out]


def wrap_line(line: str, cols: int) -> list:
    """Break a line between words (or between CJK characters) so it fits in `cols`. Continuation lines are
    indented under the text after the label (`Why: `, `1. `), so a wrapped item still reads as one block."""
    if _width(line) <= cols:
        return [line]
    lead = LABEL.match(line).group(0)
    indent = ' ' * (_width(lead) if _width(lead) <= cols // 3 else len(lead) - len(lead.lstrip()))
    rows, cur = [], ''
    for tok in _tokens(line):
        if not cur.strip() or _width(cur) + _width(tok) <= cols:
            cur += tok
            continue
        if tok.isspace():
            rows.append(cur.rstrip())
            cur = indent
            continue
        k = len(cur)  # break before cur[k:]; move back so no line starts with ），。 or ends with （
        if tok[0] in NO_LINE_START:
            while k and cur[k - 1] in NO_LINE_START:
                k -= 1
            if k and _width(cur[k - 1]) == 2:
                k -= 1
        while k and cur[k - 1] in NO_LINE_END:
            k -= 1
        if not cur[:k].strip():
            k = len(cur)
        rows.append(cur[:k].rstrip())
        cur = indent + cur[k:] + tok
    if cur.strip():
        rows.append(cur.rstrip())
    return rows


def fit(text: str, stream) -> str:
    """Wrap a report for the terminal it is shown in; text going to a file or a log is left as it is."""
    try:
        if not stream.isatty():
            return text
        cols = os.get_terminal_size(stream.fileno()).columns - 1  # a full-width line makes some terminals add a blank one
    except (AttributeError, OSError, ValueError):
        return text
    if cols < 40:
        return text
    return '\n'.join(row for line in text.split('\n') for row in wrap_line(line, cols))


def save(repo: str, items: list) -> None:
    config.save_report(repo, items)


def category_counts(items: list, l: str) -> dict:
    counts = {}
    for item in items:
        rule = RULES.get(item['rule'])
        cat = CATEGORIES[rule.category][l] if rule else item['rule']
        counts[cat] = counts.get(cat, 0) + 1
    return counts
