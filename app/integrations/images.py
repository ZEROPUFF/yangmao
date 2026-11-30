"""读图片的宽高：只下载文件开头一小段，从文件头里解析，不需要图片库。支持 JPEG / PNG / GIF / WebP。"""

import struct

HEAD_BYTES = 256 * 1024


def parse_size(data):
    """返回 (宽, 高)，认不出返回 None。"""
    if len(data) < 30:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return w, h
    if data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return w, h
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            b = data[21:25]
            w = 1 + (((b[1] & 0x3F) << 8) | b[0])
            h = 1 + (((b[3] & 0x0F) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
            return w, h
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
        return None
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + seg_len
    return None


async def image_size(http, url, timeout=8):
    """下载图片开头一段，读出宽高；失败返回 None。"""
    try:
        async with http.stream("GET", url, timeout=timeout) as resp:
            if resp.status_code != 200:
                return None
            buf = b""
            async for chunk in resp.aiter_bytes():
                buf += chunk
                size = parse_size(buf)
                if size or len(buf) >= HEAD_BYTES:
                    return size
            return parse_size(buf)
    except Exception:  # noqa: BLE001
        return None


def fit(size, width, max_height):
    """按原比例缩到指定宽度；太高的按最大高度再缩。认不出尺寸时按正方形。"""
    w, h = size if size and size[0] > 0 and size[1] > 0 else (1, 1)
    dw, dh = width, round(width * h / w)
    if dh > max_height:
        dw, dh = round(max_height * w / h), max_height
    return max(dw, 1), max(dh, 1)
