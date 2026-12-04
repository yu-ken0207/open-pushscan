"""Test helpers: build small images and documents with hidden details, using only the standard library,
and run open-pushscan in an isolated home folder so nothing on the real computer is touched."""
import io
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')


def tiff_exif(make='Phone Maker', model='Phone 9', artist='Jane Doe', gps=(25, 2, 30, 121, 33, 0)) -> bytes:
    """Little-endian TIFF/EXIF block: IFD0 (Make, Model, Artist, GPS pointer) + GPS IFD."""
    entries, extra = [], b''
    ascii_vals = [(0x010F, make), (0x0110, model), (0x013B, artist)]
    n0 = len(ascii_vals) + 1
    ifd0_size = 2 + n0 * 12 + 4
    data_off = 8 + ifd0_size
    for tag, text in ascii_vals:
        raw = text.encode() + b'\0'
        if len(raw) <= 4:
            entries.append(struct.pack('<HHI', tag, 2, len(raw)) + raw.ljust(4, b'\0'))
        else:
            entries.append(struct.pack('<HHII', tag, 2, len(raw), data_off + len(extra)))
            extra += raw + (b'\0' if len(raw) % 2 else b'')
    gps_off = data_off + len(extra)
    entries.append(struct.pack('<HHII', 0x8825, 4, 1, gps_off))
    ifd0 = struct.pack('<H', n0) + b''.join(entries) + struct.pack('<I', 0)
    # GPS IFD: LatRef, Lat, LonRef, Lon
    gps_entries = 4
    gps_size = 2 + gps_entries * 12 + 4
    rat_off = gps_off + gps_size
    lat = b''.join(struct.pack('<II', v, 1) for v in gps[:3])
    lon = b''.join(struct.pack('<II', v, 1) for v in gps[3:])
    g = struct.pack('<H', gps_entries)
    g += struct.pack('<HHI', 1, 2, 2) + b'N\0\0\0'
    g += struct.pack('<HHII', 2, 5, 3, rat_off)
    g += struct.pack('<HHI', 3, 2, 2) + b'E\0\0\0'
    g += struct.pack('<HHII', 4, 5, 3, rat_off + 24)
    g += struct.pack('<I', 0)
    return b'II*\0' + struct.pack('<I', 8) + ifd0 + extra + g + lat + lon


def jpeg(exif: bytes = None) -> bytes:
    out = b'\xff\xd8'
    if exif:
        seg = b'Exif\0\0' + exif
        out += b'\xff\xe1' + struct.pack('>H', len(seg) + 2) + seg
    return out + b'\xff\xda\x00\x08\x01\x01\x00\x00?\x00' + b'\x00' * 16 + b'\xff\xd9'


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)


def png(texts=None, exif: bytes = None) -> bytes:
    out = b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
    for key, value in (texts or {}).items():
        out += _chunk(b'tEXt', key.encode('latin-1') + b'\0' + value.encode('latin-1'))
    if exif:
        out += _chunk(b'eXIf', exif)
    out += _chunk(b'IDAT', zlib.compress(b'\0\0\0\0')) + _chunk(b'IEND', b'')
    return out


def webp(exif: bytes) -> bytes:
    body = b'WEBP' + b'EXIF' + struct.pack('<I', len(exif)) + exif + (b'\0' if len(exif) % 2 else b'')
    return b'RIFF' + struct.pack('<I', len(body)) + body


def heic(exif: bytes) -> bytes:
    return b'\x00\x00\x00\x18ftypheic' + b'\x00' * 12 + b'\x00\x00\x00\x06Exif\x00\x00' + exif


def docx(creator='Jane Doe', modified_by='jdoe', company='Example Corp') -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('docProps/core.xml', f'<cp:coreProperties><dc:creator>{creator}</dc:creator>'
                                        f'<cp:lastModifiedBy>{modified_by}</cp:lastModifiedBy></cp:coreProperties>')
        z.writestr('docProps/app.xml', f'<Properties><Company>{company}</Company></Properties>')
    return buf.getvalue()


def pdf(author='Jane Doe') -> bytes:
    return b'%PDF-1.4\n1 0 obj\n<< /Author (' + author.encode() + b') /Producer (Writer) >>\nendobj\n%%EOF\n'


class Sandbox:
    """A temporary home: its own git config and open-pushscan settings."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.root, 'home')
        os.makedirs(self.home)
        self.env = dict(os.environ)
        self.env.update({
            'HOME': self.home, 'USERPROFILE': self.home,
            'GIT_CONFIG_GLOBAL': os.path.join(self.home, '.gitconfig'), 'GIT_CONFIG_NOSYSTEM': '1',
            'OPEN_PUSHSCAN_HOME': os.path.join(self.home, 'ops'), 'OPEN_PUSHSCAN_LANG': 'en',
            'PYTHONPATH': SRC + os.pathsep + self.env.get('PYTHONPATH', ''),
        })
        # nothing from the real computer: not its AI assistants' settings, not the assistant running these tests
        for var in ('OPEN_PUSHSCAN_VISIBILITY', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'XDG_CONFIG_HOME', 'APPDATA',
                    'CLAUDECODE', 'CODEX_THREAD_ID', 'CODEX_TOOL_CALL_ID'):
            self.env.pop(var, None)
        for k, v in (('user.name', 'Tester'), ('user.email', '1+tester@users.noreply.github.com'), ('init.defaultBranch', 'main')):
            self.git('config', '--global', k, v)
        os.makedirs(self.env['OPEN_PUSHSCAN_HOME'])
        # fixed fingerprints so tests do not depend on this computer
        with open(os.path.join(self.env['OPEN_PUSHSCAN_HOME'], 'fingerprints.txt'), 'w', encoding='utf-8') as f:
            f.write('laptop-jane    # host\njdoe    # account\n/home/jdoe    # home\n')

    def git(self, *args, cwd=None, input=None, env=None):
        e = dict(self.env, **(env or {}))
        return subprocess.run(['git', *args], cwd=cwd or self.root, env=e, capture_output=True, input=input)

    def ops(self, *args, cwd=None, env=None, input=None):
        e = dict(self.env, **(env or {}))
        return subprocess.run([sys.executable, '-m', 'open_pushscan', *args], cwd=cwd or self.root, env=e,
                              capture_output=True, input=input)

    def ops_tty(self, *args, cwd=None, answer='y'):
        """Run open-pushscan in a terminal (POSIX only) and type an answer. Returns (exit code, everything shown)."""
        import pty
        master, slave = pty.openpty()
        p = subprocess.Popen([sys.executable, '-m', 'open_pushscan', *args], cwd=cwd or self.root, env=self.env,
                             stdin=slave, stdout=slave, stderr=slave, close_fds=True)
        os.close(slave)
        os.write(master, answer.encode() + b'\n')
        out = b''
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
        p.wait()
        os.close(master)
        return p.returncode, out.decode('utf-8', 'replace')

    def repo(self, name='demo', remote='https://github.com/someone/demo.git'):
        path = os.path.join(self.root, name)
        self.git('init', '-q', path)
        if remote:
            self.git('remote', 'add', 'origin', remote, cwd=path)
        return path

    def close(self):
        self.tmp.cleanup()
