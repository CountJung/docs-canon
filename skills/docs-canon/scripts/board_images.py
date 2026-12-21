"""Offline screenshot validation. Accept only inline PNG and JPEG, never paths or URLs."""
import base64
import binascii
from collections.abc import Sequence
import re
import struct
import zlib


MAX_IMAGES = 4
MAX_BYTES = 2 * 1024 * 1024
MAX_TOTAL = 5 * 1024 * 1024
MAX_SIDE = 8000
MAX_PIXELS = 16 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8"


def supports(vendor, model):
    """Explicit image routes only. Subscription checks remain in the chat launcher."""
    return ((vendor == "codex" and model in ("default", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6.3-astra"))
            or (vendor == "claude" and model in ("default", "sonnet", "haiku", "opus")))


def _require(valid):
    if not valid:
        raise ValueError("Invalid screenshot")


def _dimensions(width, height):
    _require(0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE and width * height <= MAX_PIXELS)


def _png_rows(data, width, height, bits, interlace):
    # Limit expansion to the exact scanlines of the image, in batches of at most 1 MiB.
    passes = ((0, 0, 1, 1),) if not interlace else (
        (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
        (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
    stream = zlib.decompressobj()
    for x, y, dx, dy in passes:
        cols = len(range(x, width, dx))
        if not cols:
            continue
        rows = len(range(y, height, dy))
        stride = 1 + (cols * bits + 7) // 8
        while rows:
            batch = min(rows, 1048576 // stride)
            block = stream.decompress(data, batch * stride)
            _require(len(block) == batch * stride and max(block[::stride]) <= 4)
            data = stream.unconsumed_tail
            rows -= batch
    _require(not stream.decompress(data, 1) and stream.eof and not stream.unused_data)


def _png(raw):
    pos = len(PNG)
    clean = bytearray(PNG)
    compressed = bytearray()
    palette = 0
    transparency = started = ended = False
    for index in range(4096):
        _require(pos + 12 <= len(raw))
        size, kind = struct.unpack_from(">I4s", raw, pos)
        end = pos + 12 + size
        _require(end <= len(raw) and re.fullmatch(rb"[A-Za-z]{2}[A-Z][A-Za-z]", kind))
        _require(zlib.crc32(raw[pos+4:end-4]) == struct.unpack_from(">I", raw, end-4)[0])
        body = raw[pos+8:end-4]
        keep = True
        if not index:
            _require(kind == b"IHDR" and size == 13)
            w, h, depth, color, method, filtering, interlace = struct.unpack(">IIBBBBB", body)
            _dimensions(w, h)
            depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
            _require(depth in depths.get(color, ()) and method == filtering == 0 and interlace <= 1)
            bits = depth * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
        elif kind == b"PLTE":
            _require(not (palette or transparency or started) and color in (2, 3, 6))
            _require(0 < size <= 768 and size % 3 == 0)
            palette = size // 3
            _require(color != 3 or palette <= 1 << depth)
            keep = color == 3
        elif kind == b"tRNS":
            _require(not (transparency or started))
            _require((color == 3 and 0 < size <= palette) or (color == 0 and size == 2)
                     or (color == 2 and size == 6))
            transparency = True
        elif kind == b"IDAT":
            _require(not ended and (color != 3 or palette))
            started = True
            compressed.extend(body)
        elif kind == b"IEND":
            _require(size == 0 and end == len(raw) and started)
            _png_rows(compressed, w, h, bits, interlace)
            clean.extend(raw[pos:end])
            return bytes(clean)
        else:
            # Discard ancillary chunks without interpreting profiles, text or embedded links.
            _require(kind[0] & 32 and kind not in (b"acTL", b"fcTL", b"fdAT"))
            ended = started
            keep = False
        if keep:
            clean.extend(raw[pos:end])
        pos = end
    raise ValueError("Too many PNG chunks")


def _jpeg_tables(body, huffman, tables):
    _require(body)
    pos = 0
    while pos < len(body):
        key = body[pos]
        pos += 1
        _require(key & 15 <= 3)
        if huffman:
            _require(key >> 4 <= 1 and pos + 16 <= len(body))
            counts = body[pos:pos+16]
            pos += 16
            space = 1
            for count in counts:
                space = 2 * space - count
                _require(space > 0)
            n = sum(counts)
            _require(0 < n <= 256 and pos + n <= len(body))
            if key < 16:
                _require(max(body[pos:pos+n]) <= 11)
        else:
            n = 64  # 8-bit quantization tables
            _require(key < 4 and pos + n <= len(body) and 0 not in body[pos:pos+n])
        tables.add(key)
        pos += n


_MARKER = re.compile(rb"\xff[^\x00]")


def _scan_end(raw, start, interval):
    # FF00 encodes a literal FF. Restart markers belong to the scan. Every other
    # marker must go back through the segment parser, including APP/COM after SOS.
    restart = 0
    for match in _MARKER.finditer(raw, start):
        _require(match.start() > start)
        marker = raw[match.start()+1]
        if not 0xd0 <= marker <= 0xd7:
            return match.start()
        _require(interval and marker == 0xd0 + restart)
        restart = (restart + 1) % 8
        start = match.end()
    raise ValueError("Incomplete JPEG scan")


def _jpeg(raw):
    """Check 8-bit Huffman JPEG framing and scan headers, without rendering pixels."""
    pos = len(JPEG)
    clean = bytearray(JPEG)
    components = {}
    quant, huffman, seen = set(), set(), set()
    interval = scans = 0
    for _ in range(4096):
        _require(pos + 2 <= len(raw) and raw[pos] == 0xff)
        marker = raw[pos+1]
        if marker == 0xd9:
            _require(pos + 2 == len(raw) and scans and seen == components.keys())
            clean.extend(raw[pos:])
            return bytes(clean)
        _require(pos + 4 <= len(raw))
        size = struct.unpack_from(">H", raw, pos+2)[0]
        end = pos + 2 + size
        _require(size >= 2 and end <= len(raw))
        body = raw[pos+4:end]
        if 0xe0 <= marker <= 0xef or marker == 0xfe:
            pos = end  # Strip APP0..15 (including thumbnails, EXIF, ICC, XMP) and comments.
            continue
        if marker in (0xc0, 0xc2):
            _require(not components and len(body) >= 6)
            precision, height, width, count = struct.unpack_from(">BHHB", body)
            _dimensions(width, height)
            _require(precision == 8 and count in (1, 3) and len(body) == 6 + 3 * count)
            progressive = marker == 0xc2
            blocks = 0
            for ident, sampling, table in struct.iter_unpack("BBB", body[6:]):
                x, y = divmod(sampling, 16)
                _require(ident not in components and 1 <= x <= 4 and 1 <= y <= 4 and table <= 3)
                blocks += x * y
                components[ident] = table
            _require(blocks <= 10)
        elif marker == 0xdb:
            _jpeg_tables(body, False, quant)
        elif marker == 0xc4:
            _jpeg_tables(body, True, huffman)
        elif marker == 0xdd:
            _require(len(body) == 2)
            interval = int.from_bytes(body, "big")
        elif marker == 0xda:
            scans += 1
            _require(scans <= 64 and body and 0 < body[0] <= len(components) and len(body) == 4 + 2 * body[0])
            first, last, approx = body[-3:]
            high, low = divmod(approx, 16)
            if progressive:
                _require((first == last == 0 or (body[0] == 1 and 0 < first <= last <= 63))
                         and low <= 13 and high in (0, low + 1))
            else:
                _require((first, last, approx) == (0, 63, 0))
            ids = body[1:-3:2]
            _require(len(set(ids)) == len(ids))
            for ident, selector in struct.iter_unpack("BB", body[1:-3]):
                _require(components.get(ident) in quant)
                dc, ac = divmod(selector, 16)
                if not first and not high:
                    _require(ident not in seen and dc in huffman)
                    seen.add(ident)
                _require(ident in seen and (not last or (16 + ac) in huffman))
            end = _scan_end(raw, end, interval)
        else:
            raise ValueError("Unsupported JPEG segment")
        clean.extend(raw[pos:end])
        pos = end
    raise ValueError("Too many JPEG segments")


def _sanitize(raw):
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES)
    if raw.startswith(PNG):
        try:
            return "image/png", _png(raw)
        except zlib.error:
            raise ValueError("Invalid PNG stream") from None
    if raw.startswith(JPEG):
        return "image/jpeg", _jpeg(raw)
    raise ValueError("Unsupported screenshot")


def _batch(items):
    _require(isinstance(items, Sequence) and not isinstance(items, (str, bytes, bytearray, memoryview))
             and len(items) <= MAX_IMAGES)
    return tuple(items)


def decode_many(data_urls):
    """Apply the aggregate limit to original binary sizes, before metadata removal."""
    images = []
    total = 0
    for url in _batch(data_urls):
        _require(isinstance(url, str) and len(url) <= 23 + 4 * ((MAX_BYTES + 2) // 3))
        header, _, data = url.partition(",")
        _require(header in ("data:image/png;base64", "data:image/jpeg;base64") and data)
        try:
            raw = base64.b64decode(data, validate=True)
        except (ValueError, binascii.Error):
            raise ValueError("Invalid screenshot encoding") from None
        total += len(raw)
        _require(total <= MAX_TOTAL and base64.b64encode(raw).decode("ascii") == data)
        mime, clean = _sanitize(raw)
        _require(header == "data:" + mime + ";base64")
        images.append(clean)
    return tuple(images)


def decode(data_url):
    """Return sanitized image bytes, or raise ValueError for invalid input."""
    return decode_many((data_url,))[0]


def checked(images):
    """Validate the exact sanitized bytes to be delivered, including after storage."""
    result = []
    total = 0
    for raw in _batch(images):
        _require(type(raw) is bytes)
        total += len(raw)
        _require(total <= MAX_TOTAL)
        mime, clean = _sanitize(raw)
        _require(clean == raw)
        result.append((mime, raw))
    return tuple(result)
