"""Bounded PNG decoding checks for the worker's non-interlaced 8-bit output."""
from pathlib import Path
import struct
import zlib
from .io import Error, read_limited

def png_info(path: Path) -> dict:
    raw = read_limited(path, 32_000_000)
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise Error("Invalid PNG signature")
    offset = 8
    header = None
    compressed = bytearray()
    data_ended = False
    ended = False
    while offset < len(raw):
        if offset + 12 > len(raw):
            raise Error("Truncated PNG chunk")
        length = struct.unpack_from(">I", raw, offset)[0]
        kind = raw[offset+4:offset+8]
        if offset + length + 12 > len(raw):
            raise Error("Truncated PNG payload")
        data = raw[offset+8:offset+8+length]
        crc = struct.unpack_from(">I", raw, offset+8+length)[0]
        if zlib.crc32(kind + data) & 0xffffffff != crc:
            raise Error("PNG CRC mismatch")
        if not all(65 <= c <= 90 or 97 <= c <= 122 for c in kind):
            raise Error("Invalid PNG chunk type")
        if kind == b"IHDR":
            if header is not None or offset != 8 or length != 13:
                raise Error("Invalid PNG header")
            header = struct.unpack(">IIBBBBB", data)
            width, height, depth, color, compression, filtering, interlace = header
            if not 1 <= width <= 4096 or not 1 <= height <= 4096:
                raise Error("PNG dimensions exceed profile limit")
            if depth != 8 or color not in (0, 2, 4, 6) or (compression, filtering, interlace) != (0, 0, 0):
                raise Error("Unsupported PNG encoding")
        elif header is None:
            raise Error("PNG must start with IHDR")
        elif kind == b"IDAT":
            if data_ended:
                raise Error("PNG data chunks must be contiguous")
            compressed.extend(data)
        elif kind == b"IEND":
            if length or offset + 12 != len(raw):
                raise Error("PNG trailing bytes")
            ended = True
        elif kind[0] < 97:
            raise Error("Unsupported critical PNG chunk")
        if compressed and kind not in (b"IHDR", b"IDAT"):
            data_ended = True
        offset += length + 12
    if not header or not ended or not compressed:
        raise Error("Incomplete PNG")
    width, height, _, color, *_ = header
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color]
    stride = width * channels + 1
    expected = stride * height
    decoder = zlib.decompressobj()
    try:
        pixels = decoder.decompress(compressed, expected + 1)
    except zlib.error as exc:
        raise Error("Invalid PNG compressed data") from exc
    if len(pixels) != expected or not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
        raise Error("PNG decoded length, stream or resource limit mismatch")
    if any(pixels[row * stride] > 4 for row in range(height)):
        raise Error("Invalid PNG scanline filter")
    return {"width": width, "height": height}
