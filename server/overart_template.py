"""Reusable text-free layout reference for the cropped-art Overframe workflow."""

from functools import lru_cache
import struct
import zlib

from .deck_artwork_media import PRINT_CARD_MM


def _chunk(name: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


@lru_cache(maxsize=1)
def amber_overart_template() -> bytes:
    width, height = (millimeters * 8 for millimeters in PRINT_CARD_MM)
    rows = bytearray()
    for row in range(height):
        y = row * 700 // height
        rows.append(0)
        for column in range(width):
            x = column * 500 // width
            edge = min(x, 499 - x, y, 699 - y)
            tone = (x * 11 + y * 17) % 13 - 6
            color = (169 + tone, 88 + tone, 43 + tone)
            if edge < 5:
                color = (45, 31, 32)
            elif edge < 8:
                color = (211, 139, 79)
            # Shallow title emboss with a separate quiet row beneath it.
            elif 22 <= x < 478 and 25 <= y < 75:
                if y < 28 or x < 25:
                    color = (223, 164, 105)
                elif y >= 71 or x >= 475:
                    color = (106, 50, 33)
                else:
                    color = (188 + tone, 104 + tone, 60 + tone)
            elif 26 <= x < 474 and 107 <= y < 516:
                color = (63, 72, 85) if (x < 30 or x >= 470 or y < 111 or y >= 512) else (36, 44, 59)
            elif 28 <= x < 472 and 516 <= y < 672:
                if x < 33 or x >= 467 or y < 521 or y >= 667:
                    color = (125, 71, 35) if (x < 30 or x >= 470 or y < 518 or y >= 670) else (209, 149, 83)
                elif 639 <= y < 641 and 37 <= x < 463:
                    color = (77, 59, 48)
                else:
                    color = (242 + tone // 2, 220 + tone // 2, 189 + tone // 2)
            rows.extend(color)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(rows)) + _chunk(b"IEND", b"")
