"""Raster images with the standard library only (a helper of `process_image`, not a body): decoders for PNG (all
non-interlaced colour types and bit depths), GIF (the first frame) and baseline JPEG, a crop, a triangle-filter resize
and encoders for PNG and baseline JPEG. Pixels are RGBA, 8 bits per channel."""
from __future__ import annotations

import base64
import math
import struct
import zlib


class ImageError(Exception):
    """The image cannot be read or made."""


class Img:
    def __init__(self, width: int, height: int, px: bytearray, alpha: bool):
        self.width, self.height, self.px, self.alpha = width, height, px, alpha


def sniff(data: bytes) -> str | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    return None


def decode(data: bytes) -> Img:
    kind = sniff(data)
    try:
        if kind == "png":
            return _decode_png(data)
        if kind == "gif":
            return _decode_gif(data)
        if kind == "jpeg":
            return _decode_jpeg(data)
    except ImageError:
        raise
    except (struct.error, zlib.error, IndexError, ValueError, KeyError) as e:
        raise ImageError(f"damaged {kind} data ({type(e).__name__})") from e
    raise ImageError("not a PNG, JPEG or GIF image")


# --------------------------------------------------------------------------------------------------------- PNG
def _decode_png(data: bytes) -> Img:
    pos, ihdr, idat, plte, trns = 8, None, bytearray(), None, None
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            plte = body
        elif kind == b"tRNS":
            trns = body
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    if ihdr is None:
        raise ImageError("PNG without a header")
    w, h, depth, ctype, _comp, _flt, interlace = ihdr
    if interlace:
        raise ImageError("interlaced PNG is not supported")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    bits = channels * depth
    stride = (w * bits + 7) // 8
    bpp = max(1, bits // 8)
    raw = zlib.decompress(bytes(idat))
    if len(raw) < (stride + 1) * h:
        raise ImageError("PNG data is cut short")
    rows, prev = [], bytearray(stride)
    for y in range(h):
        base = y * (stride + 1)
        ft, cur = raw[base], bytearray(raw[base + 1:base + 1 + stride])
        if ft == 1:
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + ((left + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[i] = (cur[i] + pred) & 255
        elif ft != 0:
            raise ImageError("PNG with an unknown filter")
        rows.append(cur)
        prev = cur

    def samples(row: bytearray) -> list[int]:
        if depth == 8:
            return list(row)
        if depth == 16:
            return [(row[i] << 8 | row[i + 1]) for i in range(0, len(row), 2)]
        out, mask = [], (1 << depth) - 1
        for byte in row:
            for shift in range(8 - depth, -1, -depth):
                out.append((byte >> shift) & mask)
        return out

    px, alpha = bytearray(w * h * 4), ctype in (4, 6) or trns is not None
    top = (1 << depth) - 1
    for y, row in enumerate(rows):
        s = samples(row)
        o = y * w * 4
        for x in range(w):
            if ctype == 3:
                idx = s[x]
                if plte is None or idx * 3 + 3 > len(plte):
                    raise ImageError("PNG palette is missing")
                r, g, b = plte[idx * 3], plte[idx * 3 + 1], plte[idx * 3 + 2]
                a = trns[idx] if trns and idx < len(trns) else 255
            else:
                v = s[x * channels:(x + 1) * channels]
                v = [c * 255 // top for c in v] if depth != 8 else v
                if ctype == 0:
                    r = g = b = v[0]
                    a = 255
                    if trns and len(trns) >= 2 and (trns[0] << 8 | trns[1]) * 255 // top == v[0]:
                        a = 0
                elif ctype == 4:
                    r = g = b = v[0]
                    a = v[1]
                elif ctype == 2:
                    r, g, b = v
                    a = 255
                else:
                    r, g, b, a = v
            px[o:o + 4] = bytes((r, g, b, a))
            o += 4
    return Img(w, h, px, alpha)


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def encode_png(img: Img) -> bytes:
    w, h = img.width, img.height
    rows = bytearray()
    for y in range(h):
        row = img.px[y * w * 4:(y + 1) * w * 4]
        rows.append(0)
        if img.alpha:
            rows += row
        else:
            for x in range(w):
                rows += row[x * 4:x * 4 + 3]
    head = struct.pack(">IIBBBBB", w, h, 8, 6 if img.alpha else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", head) + _chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + _chunk(b"IEND", b"")


# --------------------------------------------------------------------------------------------------------- GIF
def _decode_gif(data: bytes) -> Img:
    w, h, flags = struct.unpack("<HHB", data[6:11])
    pos = 13
    gct = None
    if flags & 0x80:
        n = 3 * (2 << (flags & 7))
        gct = data[pos:pos + n]
        pos += n
    transparent = None
    while pos < len(data):
        block = data[pos]
        pos += 1
        if block == 0x21:
            label = data[pos]
            pos += 1
            if label == 0xF9 and data[pos] >= 4:
                if data[pos + 1] & 1:
                    transparent = data[pos + 4]
            while data[pos]:
                pos += data[pos] + 1
            pos += 1
        elif block == 0x2C:
            ix, iy, iw, ih, f = struct.unpack("<HHHHB", data[pos:pos + 9])
            pos += 9
            table = gct
            if f & 0x80:
                n = 3 * (2 << (f & 7))
                table = data[pos:pos + n]
                pos += n
            if table is None:
                raise ImageError("GIF without a colour table")
            min_code = data[pos]
            pos += 1
            lzw = bytearray()
            while data[pos]:
                lzw += data[pos + 1:pos + 1 + data[pos]]
                pos += data[pos] + 1
            idx = _lzw(bytes(lzw), min_code, iw * ih)
            if f & 0x40:  # interlaced: rows come in four passes
                order = [y for start, step in ((0, 8), (4, 8), (2, 4), (1, 2)) for y in range(start, ih, step)]
                fixed = bytearray(iw * ih)
                for src, y in enumerate(order):
                    fixed[y * iw:(y + 1) * iw] = idx[src * iw:(src + 1) * iw]
                idx = fixed
            px = bytearray(w * h * 4)
            for y in range(ih):
                for x in range(iw):
                    c = idx[y * iw + x]
                    if y + iy >= h or x + ix >= w:
                        continue
                    o = ((y + iy) * w + x + ix) * 4
                    if c == transparent or c * 3 + 3 > len(table):
                        continue
                    px[o:o + 4] = bytes((table[c * 3], table[c * 3 + 1], table[c * 3 + 2], 255))
            return Img(w, h, px, transparent is not None)
        else:
            break
    raise ImageError("GIF without an image")


def _lzw(data: bytes, min_code: int, count: int) -> bytearray:
    clear, end = 1 << min_code, (1 << min_code) + 1
    size, nxt = min_code + 1, end + 1
    table = {i: bytes((i,)) for i in range(clear)}
    out, prev, bitbuf, bits = bytearray(), None, 0, 0
    for byte in data:
        bitbuf |= byte << bits
        bits += 8
        while bits >= size:
            code = bitbuf & ((1 << size) - 1)
            bitbuf >>= size
            bits -= size
            if code == clear:
                size, nxt, table, prev = min_code + 1, end + 1, {i: bytes((i,)) for i in range(clear)}, None
                continue
            if code == end:
                return out[:count] + bytearray(max(0, count - len(out)))
            if code in table:
                entry = table[code]
            elif prev is not None and code == nxt:
                entry = prev + prev[:1]
            else:
                raise ImageError("GIF data is damaged")
            out += entry
            if prev is not None and nxt < 4096:
                table[nxt] = prev + entry[:1]
                nxt += 1
                if nxt == (1 << size) and size < 12:
                    size += 1
            prev = entry
    return out[:count] + bytearray(max(0, count - len(out)))


# --------------------------------------------------------------------------------------------------------- JPEG
_ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14,
           21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53,
           60, 61, 54, 47, 55, 62, 63]
_COS = [[(math.sqrt(0.125) if u == 0 else 0.5) * math.cos((2 * x + 1) * u * math.pi / 16) for u in range(8)]
        for x in range(8)]


class _Bits:
    def __init__(self, data: bytes, pos: int):
        self.data, self.pos, self.buf, self.n = data, pos, 0, 0

    def bit(self) -> int:
        if self.n == 0:
            b = self.data[self.pos]
            self.pos += 1
            if b == 0xFF:
                nb = self.data[self.pos]
                if nb == 0:
                    self.pos += 1
                else:
                    raise ImageError("JPEG data ends early")
            self.buf, self.n = b, 8
        self.n -= 1
        return (self.buf >> self.n) & 1

    def receive(self, k: int) -> int:
        v = 0
        for _ in range(k):
            v = (v << 1) | self.bit()
        return v

    def reset(self) -> None:
        self.n = 0
        while self.pos + 1 < len(self.data) and not (self.data[self.pos] == 0xFF and 0xD0 <= self.data[self.pos + 1] <= 0xD7):
            self.pos += 1
        self.pos += 2


def _huff(counts: bytes, symbols: bytes) -> dict[tuple[int, int], int]:
    table, code, k = {}, 0, 0
    for length in range(1, 17):
        for _ in range(counts[length - 1]):
            table[(length, code)] = symbols[k]
            code += 1
            k += 1
        code <<= 1
    return table


def _decode_symbol(bits: _Bits, table: dict[tuple[int, int], int]) -> int:
    code = 0
    for length in range(1, 17):
        code = (code << 1) | bits.bit()
        if (length, code) in table:
            return table[(length, code)]
    raise ImageError("JPEG data is damaged")


def _extend(v: int, t: int) -> int:
    return v - (1 << t) + 1 if t and v < (1 << (t - 1)) else v


def _idct(block: list[float]) -> list[float]:
    tmp = [0.0] * 64
    for y in range(8):  # rows: over u
        row = block[y * 8:y * 8 + 8]
        for x in range(8):
            c = _COS[x]
            tmp[y * 8 + x] = sum(row[u] * c[u] for u in range(8))
    out = [0.0] * 64
    for x in range(8):
        col = [tmp[v * 8 + x] for v in range(8)]
        for y in range(8):
            c = _COS[y]
            out[y * 8 + x] = sum(col[v] * c[v] for v in range(8))
    return out


def _decode_jpeg(data: bytes) -> Img:
    pos, qt, dc_t, ac_t, frame, restart = 2, {}, {}, {}, None, 0
    while pos < len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        pos += 2
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            if marker == 0xFF:
                pos -= 1
            continue
        if marker == 0xD9:
            break
        length = struct.unpack(">H", data[pos:pos + 2])[0]
        seg = data[pos + 2:pos + length]
        pos += length
        if marker == 0xDB:
            i = 0
            while i < len(seg):
                pq, tq = seg[i] >> 4, seg[i] & 15
                i += 1
                vals = []
                for _ in range(64):
                    if pq:
                        vals.append(struct.unpack(">H", seg[i:i + 2])[0])
                        i += 2
                    else:
                        vals.append(seg[i])
                        i += 1
                qt[tq] = vals
        elif marker == 0xC4:
            i = 0
            while i < len(seg):
                tc, th = seg[i] >> 4, seg[i] & 15
                counts = seg[i + 1:i + 17]
                n = sum(counts)
                (ac_t if tc else dc_t)[th] = _huff(counts, seg[i + 17:i + 17 + n])
                i += 17 + n
        elif marker in (0xC0, 0xC1):
            prec, h, w, nc = struct.unpack(">BHHB", seg[:6])
            if prec != 8:
                raise ImageError("only 8-bit JPEG is supported")
            comps = [(seg[6 + 3 * k], seg[7 + 3 * k] >> 4, seg[7 + 3 * k] & 15, seg[8 + 3 * k]) for k in range(nc)]
            frame = (w, h, comps)
        elif marker in (0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            raise ImageError("progressive, lossless and arithmetic-coded JPEG are not supported")
        elif marker == 0xDD:
            restart = struct.unpack(">H", seg[:2])[0]
        elif marker == 0xDA:
            if frame is None:
                raise ImageError("JPEG scan before its frame")
            ns = seg[0]
            scan = [(seg[1 + 2 * k], seg[2 + 2 * k] >> 4, seg[2 + 2 * k] & 15) for k in range(ns)]
            return _jpeg_scan(data, pos, frame, scan, qt, dc_t, ac_t, restart)
    raise ImageError("JPEG without image data")


def _jpeg_scan(data, pos, frame, scan, qt, dc_t, ac_t, restart) -> Img:
    w, h, comps = frame
    if len(scan) != len(comps):
        raise ImageError("JPEG with several scans is not supported")
    hmax, vmax = max(c[1] for c in comps), max(c[2] for c in comps)
    mcux, mcuy = -(-w // (8 * hmax)), -(-h // (8 * vmax))
    planes = {c[0]: [bytearray(mcux * 8 * c[1]) for _ in range(mcuy * 8 * c[2])] for c in comps}
    bits, pred = _Bits(data, pos), {c[0]: 0 for c in comps}
    sel = {s[0]: (s[1], s[2]) for s in scan}
    count = 0
    for my in range(mcuy):
        for mx in range(mcux):
            if restart and count and count % restart == 0:
                bits.reset()
                pred = {k: 0 for k in pred}
            count += 1
            for cid, hs, vs, tq in comps:
                dct, act = dc_t[sel[cid][0]], ac_t[sel[cid][1]]
                q = qt[tq]
                for by in range(vs):
                    for bx in range(hs):
                        blk = [0.0] * 64
                        t = _decode_symbol(bits, dct)
                        pred[cid] += _extend(bits.receive(t), t) if t else 0
                        blk[0] = pred[cid] * q[0]
                        k = 1
                        while k < 64:
                            rs = _decode_symbol(bits, act)
                            r, s = rs >> 4, rs & 15
                            if s == 0:
                                if r != 15:
                                    break
                                k += 16
                                continue
                            k += r
                            if k > 63:
                                break
                            blk[_ZIGZAG[k]] = _extend(bits.receive(s), s) * q[k]
                            k += 1
                        out = _idct(blk)
                        px0, py0 = (mx * hs + bx) * 8, (my * vs + by) * 8
                        plane = planes[cid]
                        for yy in range(8):
                            row = plane[py0 + yy]
                            for xx in range(8):
                                v = int(round(out[yy * 8 + xx] + 128))
                                row[px0 + xx] = 0 if v < 0 else 255 if v > 255 else v
    px = bytearray(w * h * 4)
    chans = [(planes[c[0]], c[1], c[2]) for c in comps]
    for y in range(h):
        for x in range(w):
            v = [pl[y * vs // vmax][x * hs // hmax] for pl, hs, vs in chans]
            if len(v) == 1:
                r = g = b = v[0]
            else:
                yv, cb, cr = v[0], v[1] - 128, v[2] - 128
                r = yv + 1.402 * cr
                g = yv - 0.344136 * cb - 0.714136 * cr
                b = yv + 1.772 * cb
                r, g, b = (0 if t < 0 else 255 if t > 255 else int(round(t)) for t in (r, g, b))
            o = (y * w + x) * 4
            px[o:o + 4] = bytes((r, g, b, 255))
    return Img(w, h, px, False)


# ---------------------------------------------------------------------------------------------- crop and resize
def crop(img: Img, x: int, y: int, width: int, height: int) -> Img:
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > img.width or y + height > img.height:
        raise ImageError(f"the crop {x},{y} {width}x{height} lies outside the {img.width}x{img.height} image")
    px = bytearray()
    for row in range(y, y + height):
        px += img.px[(row * img.width + x) * 4:(row * img.width + x + width) * 4]
    return Img(width, height, px, img.alpha)


def _weights(src: int, dst: int) -> list[tuple[int, list[float]]]:
    scale = src / dst
    support = max(1.0, scale)
    out = []
    for i in range(dst):
        centre = (i + 0.5) * scale
        lo, hi = max(0, int(centre - support)), min(src, int(math.ceil(centre + support)))
        ws = [max(0.0, 1 - abs((j + 0.5 - centre) / support)) for j in range(lo, hi)]
        total = sum(ws) or 1.0
        out.append((lo, [w / total for w in ws]))
    return out


def resize(img: Img, width: int, height: int) -> Img:
    if (width, height) == (img.width, img.height):
        return img
    sw, sh = img.width, img.height
    hw, vw = _weights(sw, width), _weights(sh, height)
    mid = [[0.0] * (width * 4) for _ in range(sh)]
    for y in range(sh):
        base = y * sw * 4
        for x, (lo, ws) in enumerate(hw):
            for c in range(4):
                mid[y][x * 4 + c] = sum(w * img.px[base + (lo + k) * 4 + c] for k, w in enumerate(ws))
    px = bytearray(width * height * 4)
    for y, (lo, ws) in enumerate(vw):
        for i in range(width * 4):
            v = sum(w * mid[lo + k][i] for k, w in enumerate(ws))
            px[y * width * 4 + i] = 0 if v < 0 else 255 if v > 255 else int(round(v))
    return Img(width, height, px, img.alpha)


def target_size(width: int, height: int, resize_spec: dict) -> tuple[int, int]:
    """The size a `{"width": …}`, `{"height": …}` or both resize gives; one of them keeps the aspect ratio."""
    rw, rh = resize_spec.get("width"), resize_spec.get("height")
    if rw is None and rh is None:
        return width, height
    if rw is not None and rh is not None:
        w, h = int(rw), int(rh)
    elif rw is not None:
        w = int(rw)
        h = max(1, round(height * w / width))
    else:
        h = int(rh)
        w = max(1, round(width * h / height))
    if w <= 0 or h <= 0:
        raise ImageError(f"the resize {w}x{h} is not a size")
    return w, h


# --------------------------------------------------------------------------------------------------- JPEG encoder
_QL = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29,
       51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121,
       120, 101, 72, 92, 95, 98, 112, 100, 103, 99]
_QC = [17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99, 24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99,
       99, 99, 99, 99] + [99] * 32
_DC_L = ([0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0], list(range(12)))
_DC_C = ([0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0], list(range(12)))
_AC_L = ([0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7D], [
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14,
    0x32, 0x81, 0x91, 0xA1, 0x08, 0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0, 0x24, 0x33, 0x62, 0x72, 0x82, 0x09,
    0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A,
    0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65,
    0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88,
    0x89, 0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9,
    0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA,
    0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA,
    0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA])
_AC_C = ([0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 0x77], [
    0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71, 0x13, 0x22, 0x32,
    0x81, 0x08, 0x14, 0x42, 0x91, 0xA1, 0xB1, 0xC1, 0x09, 0x23, 0x33, 0x52, 0xF0, 0x15, 0x62, 0x72, 0xD1, 0x0A, 0x16,
    0x24, 0x34, 0xE1, 0x25, 0xF1, 0x17, 0x18, 0x19, 0x1A, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x35, 0x36, 0x37, 0x38, 0x39,
    0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64,
    0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x82, 0x83, 0x84, 0x85, 0x86,
    0x87, 0x88, 0x89, 0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7,
    0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8,
    0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9,
    0xEA, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA])


def _codes(spec: tuple[list[int], list[int]]) -> dict[int, tuple[int, int]]:
    table, code, k = {}, 0, 0
    for length in range(1, 17):
        for _ in range(spec[0][length - 1]):
            table[spec[1][k]] = (code, length)
            code += 1
            k += 1
        code <<= 1
    return table


def encode_jpeg(img: Img, quality: int = 90) -> bytes:
    scale = 5000 // quality if quality < 50 else 200 - 2 * quality
    ql = [min(255, max(1, (q * scale + 50) // 100)) for q in _QL]
    qc = [min(255, max(1, (q * scale + 50) // 100)) for q in _QC]
    w, h = img.width, img.height
    out = bytearray(b"\xff\xd8")

    def seg(marker: int, body: bytes) -> None:
        out.extend(b"\xff" + bytes((marker,)) + struct.pack(">H", len(body) + 2) + body)

    seg(0xDB, b"\x00" + bytes(ql[_ZIGZAG[i]] for i in range(64)))
    seg(0xDB, b"\x01" + bytes(qc[_ZIGZAG[i]] for i in range(64)))
    seg(0xC0, struct.pack(">BHHB", 8, h, w, 3) + b"\x01\x11\x00\x02\x11\x01\x03\x11\x01")
    for tc_th, spec in ((0x00, _DC_L), (0x10, _AC_L), (0x01, _DC_C), (0x11, _AC_C)):
        seg(0xC4, bytes((tc_th,)) + bytes(spec[0]) + bytes(spec[1]))
    seg(0xDA, b"\x03\x01\x00\x02\x11\x03\x11\x00\x3f\x00")
    tabs = [(_codes(_DC_L), _codes(_AC_L), ql), (_codes(_DC_C), _codes(_AC_C), qc)]
    acc, nacc, pred = 0, 0, [0, 0, 0]
    body = bytearray()

    def put(code: int, length: int) -> None:
        nonlocal acc, nacc
        acc = (acc << length) | code
        nacc += length
        while nacc >= 8:
            nacc -= 8
            b = (acc >> nacc) & 255
            body.append(b)
            if b == 0xFF:
                body.append(0)
        acc &= (1 << nacc) - 1

    def magnitude(v: int) -> tuple[int, int]:
        n = abs(v).bit_length()
        return n, (v if v >= 0 else v + (1 << n) - 1)

    for by in range(0, h, 8):
        for bx in range(0, w, 8):
            planes = ([], [], [])
            for yy in range(8):
                for xx in range(8):
                    o = (min(by + yy, h - 1) * w + min(bx + xx, w - 1)) * 4
                    r, g, b, a = img.px[o:o + 4]
                    if a != 255:  # over white
                        r, g, b = ((c * a + 255 * (255 - a)) // 255 for c in (r, g, b))
                    planes[0].append(0.299 * r + 0.587 * g + 0.114 * b - 128)
                    planes[1].append(-0.168736 * r - 0.331264 * g + 0.5 * b)
                    planes[2].append(0.5 * r - 0.418688 * g - 0.081312 * b)
            for ci, plane in enumerate(planes):
                dct, act, q = tabs[0 if ci == 0 else 1]
                tmp = [0.0] * 64
                for y in range(8):  # forward DCT, rows then columns
                    for u in range(8):
                        tmp[y * 8 + u] = sum(plane[y * 8 + x] * _COS[x][u] for x in range(8))
                coef = [0] * 64
                for u in range(8):
                    for v in range(8):
                        s = sum(tmp[y * 8 + u] * _COS[y][v] for y in range(8))
                        coef[v * 8 + u] = int(round(s / q[v * 8 + u]))
                diff = coef[0] - pred[ci]
                pred[ci] = coef[0]
                n, bitsv = magnitude(diff)
                put(*dct[n])
                if n:
                    put(bitsv, n)
                run = 0
                for k in range(1, 64):
                    c = coef[_ZIGZAG[k]]
                    if c == 0:
                        run += 1
                        continue
                    while run > 15:
                        put(*act[0xF0])
                        run -= 16
                    n, bitsv = magnitude(c)
                    put(*act[(run << 4) | n])
                    put(bitsv, n)
                    run = 0
                if run:
                    put(*act[0x00])
    if nacc:
        put((1 << (8 - nacc)) - 1, 8 - nacc)
    return bytes(out + body + b"\xff\xd9")


def encode(img: Img, fmt: str) -> bytes:
    return encode_jpeg(img) if fmt == "jpg" else encode_png(img)


def data_url(data: bytes, fmt: str) -> str:
    return f"data:image/{'jpeg' if fmt == 'jpg' else 'png'};base64," + base64.b64encode(data).decode("ascii")
