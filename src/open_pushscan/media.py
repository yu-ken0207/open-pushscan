"""Details hidden inside images and documents: photo EXIF (GPS, owner, device), text inside PNG files,
and author fields of PDF and Office files. Only the Python standard library is used.

inspect(name, data) returns (findings, texts): findings are (rule id, what was found); texts are metadata
strings that the ordinary text rules (paths, host names, emails…) also look at.
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
import zlib

# ---------------------------------------------------------------- EXIF (TIFF structure)

TAG_NAMES = {
    0x010F: 'Make', 0x0110: 'Model', 0x013B: 'Artist', 0x8298: 'Copyright', 0x013C: 'HostComputer',
    0x9C9D: 'XPAuthor', 0xA430: 'CameraOwnerName', 0xA431: 'BodySerialNumber', 0xA435: 'LensSerialNumber',
}
OWNER_TAGS = {'Artist', 'Copyright', 'HostComputer', 'XPAuthor', 'CameraOwnerName', 'BodySerialNumber', 'LensSerialNumber'}
TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}


def _tiff(data: bytes) -> dict:
    """Read the fields we care about from TIFF-structured EXIF data."""
    out = {}
    if len(data) < 8 or data[:2] not in (b'II', b'MM'):
        return out
    end = '<' if data[:2] == b'II' else '>'

    def u16(o):
        return struct.unpack_from(end + 'H', data, o)[0]

    def u32(o):
        return struct.unpack_from(end + 'I', data, o)[0]

    def value(typ, count, voff):
        size = TYPE_SIZE.get(typ, 1) * count
        if size > 4:
            off = u32(voff)
            raw = data[off:off + size]
        else:
            raw = data[voff:voff + size]
        if typ == 2:
            return raw.split(b'\0')[0].decode('utf-8', 'replace').strip()
        if typ in (1, 7):
            return raw
        if typ == 5:
            return [struct.unpack_from(end + 'II', raw, i * 8) for i in range(count) if (i + 1) * 8 <= len(raw)]
        if typ == 3:
            return [struct.unpack_from(end + 'H', raw, i * 2)[0] for i in range(count) if (i + 1) * 2 <= len(raw)]
        if typ == 4:
            return [struct.unpack_from(end + 'I', raw, i * 4)[0] for i in range(count) if (i + 1) * 4 <= len(raw)]
        return raw

    def ifd(offset, kind, depth=0):
        if depth > 4 or offset <= 0 or offset + 2 > len(data):
            return
        n = u16(offset)
        for i in range(min(n, 512)):
            e = offset + 2 + i * 12
            if e + 12 > len(data):
                return
            tag, typ, count = u16(e), u16(e + 2), u32(e + 4)
            try:
                if kind == 'gps':
                    if tag in (1, 3):
                        out['gps_' + ('lat_ref' if tag == 1 else 'lon_ref')] = value(typ, count, e + 8)
                    elif tag in (2, 4):
                        out['gps_' + ('lat' if tag == 2 else 'lon')] = value(typ, count, e + 8)
                    continue
                if tag == 0x8769:
                    ifd(u32(e + 8), 'exif', depth + 1)
                elif tag == 0x8825:
                    out['gps_present'] = True
                    ifd(u32(e + 8), 'gps', depth + 1)
                elif tag in TAG_NAMES:
                    v = value(typ, count, e + 8)
                    if tag == 0x9C9D and isinstance(v, bytes):
                        v = v.decode('utf-16-le', 'replace').strip('\0').strip()
                    if isinstance(v, str) and v:
                        out[TAG_NAMES[tag]] = v
            except (struct.error, IndexError):
                continue

    try:
        ifd(u32(4), 'main')
    except struct.error:
        pass
    return out


def _deg(v):
    try:
        d, m, s = [a / b if b else 0 for a, b in v[:3]]
        return d + m / 60 + s / 3600
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _exif_findings(fields: dict):
    found = []
    lat, lon = _deg(fields.get('gps_lat')), _deg(fields.get('gps_lon'))
    if lat or lon:
        if str(fields.get('gps_lat_ref', 'N')).startswith('S'):
            lat = -lat if lat else lat
        if str(fields.get('gps_lon_ref', 'E')).startswith('W'):
            lon = -lon if lon else lon
        found.append(('media-gps', f'{lat or 0:.2f}, {lon or 0:.2f}'))
    owner = [f'{k}={v}' for k, v in fields.items() if k in OWNER_TAGS]
    if owner:
        found.append(('media-owner', ', '.join(owner)))
    device = ' '.join(v for k, v in fields.items() if k in ('Make', 'Model'))
    if device:
        found.append(('media-device', device))
    return found


# ---------------------------------------------------------------- XMP

XMP_CREATOR = re.compile(rb'<dc:creator>.*?</dc:creator>', re.S)
XMP_GPS = re.compile(rb'exif:GPSLatitude')
TAG = re.compile(rb'<[^>]+>')


def _xmp(blob: bytes):
    found, texts = [], []
    m = XMP_CREATOR.search(blob)
    if m:
        name = TAG.sub(b' ', m.group(0)).decode('utf-8', 'replace').split()
        if name:
            found.append(('media-owner', 'creator=' + ' '.join(name)))
    if XMP_GPS.search(blob):
        found.append(('media-gps', 'XMP GPS'))
    texts.append(TAG.sub(b' ', blob).decode('utf-8', 'replace'))
    return found, texts


# ---------------------------------------------------------------- image containers

def _jpeg(data: bytes):
    found, texts = [], []
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):  # end of image, start of scan
            break
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:
            i += 2
            continue
        length = struct.unpack_from('>H', data, i + 2)[0]
        seg = data[i + 4:i + 2 + length]
        if marker == 0xE1 and seg.startswith(b'Exif\0\0'):
            found += _exif_findings(_tiff(seg[6:]))
        elif marker == 0xE1 and seg.startswith(b'http://ns.adobe.com/xap/1.0/'):
            f, t = _xmp(seg)
            found += f
            texts += t
        elif marker == 0xFE:  # comment
            texts.append(seg.decode('utf-8', 'replace'))
        i += 2 + length
    return found, texts


PNG_REPORT = {'author', 'comment', 'description', 'copyright', 'source', 'disclaimer', 'warning', 'parameters', 'prompt', 'workflow', 'title'}


def _png(data: bytes):
    found, texts = [], []
    i = 8
    while i + 8 <= len(data):
        length, kind = struct.unpack_from('>I4s', data, i)
        body = data[i + 8:i + 8 + length]
        i += 12 + length
        try:
            if kind == b'eXIf':
                found += _exif_findings(_tiff(body))
            elif kind in (b'tEXt', b'zTXt', b'iTXt'):
                key, _, rest = body.partition(b'\0')
                if kind == b'zTXt':
                    rest = zlib.decompress(rest[1:])
                elif kind == b'iTXt':
                    flag, rest = rest[0], rest[2:]
                    _lang, _, rest = rest.partition(b'\0')
                    _tkey, _, rest = rest.partition(b'\0')
                    if flag:
                        rest = zlib.decompress(rest)
                keyname = key.decode('latin-1')
                if keyname == 'XML:com.adobe.xmp':
                    f, t = _xmp(rest)
                    found += f
                    texts += t
                    continue
                text = rest.decode('utf-8', 'replace')
                texts.append(text)
                if keyname.lower() in PNG_REPORT and text.strip():
                    found.append(('media-text', f'{keyname}: {text.strip()[:80]}'))
        except (zlib.error, IndexError, ValueError):
            continue
        if kind == b'IEND':
            break
    return found, texts


def _webp(data: bytes):
    found, texts = [], []
    i = 12
    while i + 8 <= len(data):
        kind, length = data[i:i + 4], struct.unpack_from('<I', data, i + 4)[0]
        body = data[i + 8:i + 8 + length]
        if kind == b'EXIF':
            found += _exif_findings(_tiff(body[6:] if body.startswith(b'Exif\0\0') else body))
        elif kind == b'XMP ':
            f, t = _xmp(body)
            found += f
            texts += t
        i += 8 + length + (length & 1)
    return found, texts


def _search_exif(data: bytes):
    """HEIC/AVIF and anything else: find an EXIF block by its header."""
    found, texts = [], []
    k = data.find(b'Exif\0\0')
    if k >= 0:
        found += _exif_findings(_tiff(data[k + 6:]))
    k = data.find(b'<x:xmpmeta')
    if k >= 0:
        f, t = _xmp(data[k:k + 200_000])
        found += f
        texts += t
    return found, texts


# ---------------------------------------------------------------- documents

PDF_AUTHOR = re.compile(rb'/Author\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>)')


def _pdf_string(raw: bytes) -> str:
    if raw.startswith(b'<'):
        b = bytes.fromhex(re.sub(rb'\s', b'', raw[1:-1]).decode())
    else:
        b = re.sub(rb'\\(.)', rb'\1', raw[1:-1])
    if b.startswith(b'\xfe\xff'):
        return b[2:].decode('utf-16-be', 'replace')
    return b.decode('latin-1')


def _pdf(data: bytes):
    found, texts = [], []
    for m in PDF_AUTHOR.finditer(data):
        try:
            name = _pdf_string(m.group(1)).strip()
        except ValueError:
            continue
        if name:
            found.append(('document-author', 'Author=' + name))
            texts.append(name)
            break
    k = data.find(b'<x:xmpmeta')
    if k >= 0:
        f, t = _xmp(data[k:k + 200_000])
        found += [('document-author', d) if r == 'media-owner' else (r, d) for r, d in f]
        texts += t
    return found, texts


OOXML_FIELDS = {
    'docProps/core.xml': [rb'<dc:creator>(.*?)</dc:creator>', rb'<cp:lastModifiedBy>(.*?)</cp:lastModifiedBy>'],
    'docProps/app.xml': [rb'<Company>(.*?)</Company>', rb'<Manager>(.*?)</Manager>'],
    'meta.xml': [rb'<meta:initial-creator>(.*?)</meta:initial-creator>', rb'<dc:creator>(.*?)</dc:creator>'],
}


def _office(data: bytes):
    found, texts = [], []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return found, texts
    values = []
    for part, pats in OOXML_FIELDS.items():
        try:
            xml = z.read(part)
        except KeyError:
            continue
        for p in pats:
            m = re.search(p, xml, re.S)
            if m and m.group(1).strip():
                values.append(m.group(1).decode('utf-8', 'replace').strip())
    if values:
        found.append(('document-author', ', '.join(dict.fromkeys(values))))
        texts += values
    return found, texts


def inspect(name: str, data: bytes):
    lower = name.lower()
    try:
        if data[:3] == b'\xff\xd8\xff':
            return _jpeg(data)
        if data[:8] == b'\x89PNG\r\n\x1a\n':
            return _png(data)
        if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
            return _webp(data)
        if data[:4] in (b'II*\0', b'MM\0*'):
            return _exif_findings(_tiff(data)), []
        if data[:5] == b'%PDF-':
            return _pdf(data)
        if data[:2] == b'PK' and re.search(r'\.(?:docx|docm|xlsx|xlsm|pptx|pptm|odt|ods|odp)$', lower):
            return _office(data)
        if re.search(r'\.(?:heic|heif|avif)$', lower):
            return _search_exif(data)
    except (struct.error, IndexError, ValueError):
        pass
    return [], []
