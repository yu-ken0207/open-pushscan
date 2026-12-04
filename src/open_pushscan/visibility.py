"""Is the place a push goes to public? Ask GitHub without signing in, and remember the answer for a while.

When the answer cannot be found (no network, not GitHub, no remote), the last known answer is used; a repository
never checked before is treated as public, so nothing slips through.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

from . import config

PUBLIC, PRIVATE, UNKNOWN = 'public', 'private', 'unknown'
TTL = {PUBLIC: 86400, PRIVATE: 3600}


def github_repo(url: str):
    m = re.match(r'^(?:git@github\.com:|ssh://git@github\.com/|https?://(?:[^@/]+@)?github\.com/)([^/]+)/([^/]+?)(?:\.git)?/?$', url.strip())
    return (m.group(1), m.group(2)) if m else None


def _host(url: str) -> str:
    m = re.match(r'^(?:[\w+.-]+://)?(?:[^@/]+@)?([^/:]+)', url.strip())
    return m.group(1).lower() if m else ''


def _cache_path() -> str:
    return config.path('state', 'visibility.json')


def _cache() -> dict:
    try:
        with open(_cache_path(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def check(url: str) -> str:
    if os.environ.get('OPEN_PUSHSCAN_VISIBILITY') == PUBLIC:
        return PUBLIC  # only ever stricter: nothing can make a repository count as private this way
    if not url:
        return UNKNOWN
    if os.path.isdir(url) or url.startswith('file://'):
        return PRIVATE  # a folder on this computer is not published anywhere
    private_hosts = [h.strip().lower() for h in config.get('private_hosts').split(',') if h.strip()]
    if _host(url) in private_hosts:
        return PRIVATE
    gh = github_repo(url)
    if not gh:
        return UNKNOWN
    key = f'{gh[0]}/{gh[1]}'.lower()
    cache = _cache()
    hit = cache.get(key)
    if hit and time.time() - hit[1] < TTL.get(hit[0], 0):
        return hit[0]
    answer = UNKNOWN
    try:
        req = urllib.request.Request(f'https://api.github.com/repos/{gh[0]}/{gh[1]}',
                                     headers={'User-Agent': 'open-pushscan', 'Accept': 'application/vnd.github+json'})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = json.load(r)
            answer = PRIVATE if data.get('private') else PUBLIC
    except urllib.error.HTTPError as e:
        answer = PRIVATE if e.code == 404 else UNKNOWN  # 404 without signing in = private (or not created yet)
    except (urllib.error.URLError, OSError, ValueError):
        answer = UNKNOWN
    if answer == UNKNOWN and hit:
        return hit[0]  # offline: a repository rarely changes between public and private, so use the last answer
    if answer != UNKNOWN:
        cache[key] = [answer, time.time()]
        try:
            config.ensure()
            with open(_cache_path(), 'w', encoding='utf-8') as f:
                json.dump(cache, f)
        except OSError:
            pass
    return answer


def blocks(answer: str) -> bool:
    """Public and unknown destinations are blocked; private ones only get a reminder."""
    return answer != PRIVATE
