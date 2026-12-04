"""Find the names and addresses that identify this computer and this person, with no setup.

Each value found is a "fingerprint": if it shows up in something about to be made public, it is reported.
"""
from __future__ import annotations

import getpass
import ipaddress
import json
import os
import platform
import re
import shutil
import socket
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Fingerprint:
    value: str
    label: str  # where it came from, shown to people


# Values too common to report (they would match ordinary words or examples).
COMMON = {
    'localhost', 'localdomain', 'user', 'users', 'admin', 'administrator', 'root', 'ubuntu', 'debian', 'pi', 'home', 'desktop',
    'laptop', 'windows', 'linux', 'default', 'test', 'dev', 'git', 'guest', 'public', 'workgroup', 'me', 'you', 'runner',
    'vscode', 'codespace', 'docker', 'server', 'computer', 'pc', 'mac', 'macbook', 'github', 'origin', 'main', 'master',
}
# Public services often appear in ssh config ("Host github.com"); they say nothing about you.
PUBLIC_HOSTS = ('github.com', 'gitlab.com', 'bitbucket.org', 'codeberg.org', 'sr.ht', 'azure.com', 'visualstudio.com',
                'huggingface.co', 'hf.co', 'gitee.com', 'sourceforge.net', 'amazonaws.com', 'googlesource.com', 'gitea.com')
LABELS = {
    'host': {'zh': '主機名稱', 'en': 'host name'},
    'domain': {'zh': 'Windows 網域', 'en': 'Windows domain'},
    'account': {'zh': '帳號名稱', 'en': 'account name'},
    'home': {'zh': '家目錄', 'en': 'home folder'},
    'ip': {'zh': '這台電腦的網路位址', 'en': "this computer's address"},
    'tailscale': {'zh': 'Tailscale 位址或名稱', 'en': 'Tailscale address or name'},
    'ssh': {'zh': 'ssh 設定裡的主機', 'en': 'host from ssh config'},
    'email': {'zh': 'git 設定的 email', 'en': 'email from git config'},
    'added': {'zh': '你自己加的', 'en': 'added by you'},
}


def _run(args, timeout=4):
    if not shutil.which(args[0]):
        return ''
    try:
        out = subprocess.run(args, capture_output=True, timeout=timeout)
        return out.stdout.decode('utf-8', 'replace') if out.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def public_host(value: str) -> bool:
    v = value.lower().strip('.')
    return any(v == h or v.endswith('.' + h) for h in PUBLIC_HOSTS)


def usable(value: str) -> bool:
    v = value.strip().strip('.')
    return len(v) >= 3 and v.lower() not in COMMON and not v.isdigit() and not public_host(v)


def _ip_ok(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text.split('%')[0])
    except ValueError:
        return False
    return not (ip.is_loopback or ip.is_unspecified or ip.is_multicast or str(ip).startswith('255.') or str(ip).endswith('.255'))


def detect() -> list:
    found = []

    def add(value, label):
        value = (value or '').strip().rstrip('.')
        if value and usable(value) and all(f.value.lower() != value.lower() for f in found):
            found.append(Fingerprint(value, label))

    # host and account
    for name in {socket.gethostname(), platform.node(), os.environ.get('COMPUTERNAME', ''), os.environ.get('HOSTNAME', '')}:
        if name:
            add(name, 'host')
            add(name.split('.')[0], 'host')
    domain = os.environ.get('USERDOMAIN', '')
    if domain and domain.upper() != os.environ.get('COMPUTERNAME', '').upper():
        add(domain, 'domain')
    try:
        add(getpass.getuser(), 'account')
    except Exception:
        pass
    home = os.path.expanduser('~')
    if home and home not in ('/', '~') and usable(os.path.basename(home)):
        add(home, 'home')
        add(os.path.basename(home), 'account')

    # network addresses
    text = _run(['ip', '-o', 'addr', 'show']) or _run(['ipconfig']) or _run(['ifconfig'])
    for m in re.finditer(r'(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])', text):
        if _ip_ok(m.group(1)) and not m.group(1).startswith(('255.', '0.')):
            add(m.group(1), 'ip')
    for m in re.finditer(r'inet6 ([0-9a-f:]+)', text):
        ip = m.group(1)
        if _ip_ok(ip) and not ip.startswith('fe80'):
            add(ip, 'ip')

    # Tailscale: this machine and the other machines in the same tailnet
    ts = _run(['tailscale', 'status', '--json'])
    if ts:
        try:
            data = json.loads(ts)
        except ValueError:
            data = {}
        suffix = (data.get('MagicDNSSuffix') or '').strip('.')
        if suffix:
            add(suffix, 'tailscale')
            add(suffix.split('.')[0], 'tailscale')
        nodes = [data.get('Self') or {}] + list((data.get('Peer') or {}).values())
        for node in nodes:
            for ip in node.get('TailscaleIPs') or []:
                add(ip, 'tailscale')
            dns = (node.get('DNSName') or '').strip('.')
            if dns:
                add(dns, 'tailscale')
                add(dns.split('.')[0], 'tailscale')
            add(node.get('HostName') or '', 'tailscale')

    # ssh config
    cfg = os.path.join(home, '.ssh', 'config')
    try:
        with open(cfg, encoding='utf-8', errors='replace') as f:
            for line in f:
                parts = line.strip().split(None, 1)
                if len(parts) == 2 and parts[0].lower() in ('host', 'hostname'):
                    for v in parts[1].split():
                        if not any(c in v for c in '*?!'):
                            add(v, 'ssh')
    except OSError:
        pass

    # git email (the GitHub private address is fine)
    for scope in ('--global', '--system'):
        for email in _run(['git', 'config', scope, '--get-all', 'user.email']).split():
            if 'noreply' not in email:
                add(email, 'email')
    return found


def label_text(label: str, lang: str) -> str:
    return LABELS.get(label, LABELS['added'])[lang]
