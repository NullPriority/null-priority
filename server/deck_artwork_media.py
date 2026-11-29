from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Timer
import unicodedata
import zlib

from quorune.carddb import PrintedCardFace


MAX_ARTWORK_BYTES = 5 * 1024 * 1024
_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def clean_artwork_png(raw: bytes) -> bytes:
    """Accept bounded truecolor PNG pixels and discard ancillary metadata."""
    if len(raw) > MAX_ARTWORK_BYTES or not raw.startswith(_SIGNATURE):
        raise ValueError("Choose a PNG image up to 5 MiB.")
    offset = len(_SIGNATURE)
    header = None
    compressed = bytearray()
    ended = False
    while offset + 12 <= len(raw):
        length, kind = struct.unpack_from(">I4s", raw, offset)
        next_offset = offset + length + 12
        if next_offset > len(raw):
            raise ValueError("The PNG image is incomplete.")
        value = raw[offset + 8:next_offset - 4]
        checksum, = struct.unpack_from(">I", raw, next_offset - 4)
        if zlib.crc32(kind + value) != checksum:
            raise ValueError("The PNG image has a damaged chunk.")
        if header is None:
            if kind != b"IHDR" or length != 13:
                raise ValueError("The PNG image has no valid header.")
            header = value
        elif kind == b"IDAT":
            compressed.extend(value)
        elif kind == b"IEND" and length == 0:
            ended = next_offset == len(raw)
            break
        elif kind[0] & 32 == 0 and kind != b"PLTE":
            raise ValueError("The PNG image has an unsupported critical chunk.")
        offset = next_offset
    if header is None or not compressed or not ended:
        raise ValueError("The PNG image is incomplete.")

    width, height, depth, color, compression, filter_method, interlace = struct.unpack(">IIBBBBB", header)
    if (
        not 0 < width <= 4096 or not 0 < height <= 4096 or width * height > 8_000_000
        or depth != 8 or color not in {2, 6} or compression or filter_method or interlace
    ):
        raise ValueError("Use a noninterlaced RGB or RGBA PNG with up to 8 million pixels.")
    stride = width * (4 if color == 6 else 3) + 1
    expected = height * stride
    decoder = zlib.decompressobj()
    try:
        pixels = decoder.decompress(compressed, expected + 1)
    except zlib.error as exc:
        raise ValueError("The PNG image has invalid pixel data.") from exc
    if (
        len(pixels) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
        or any(pixels[row] > 4 for row in range(0, expected, stride))
    ):
        raise ValueError("The PNG image has invalid pixel data.")

    def chunk(kind: bytes, value: bytes) -> bytes:
        return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))

    return _SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", bytes(compressed)) + chunk(b"IEND", b"")



FULL_CARD_KIND = "full_card"
DISPLAY_NAME_LIMIT = 80
_SYMBOL = re.compile(r"\{([^{}]+)\}")
_PUNCTUATION_SPACING = re.compile(r"\s*([,.;:()])\s*")
_OCR_GLYPH_FRAGMENT = r"[*'’°•·+%]"
_OCR_MAX_OUTPUT = 64 * 1024
_OCR_TIMEOUT_SECONDS = 15


class PortraitVerificationUnavailable(ValueError):
    """The server could not read this portrait locally."""


@dataclass(frozen=True, slots=True)
class PortraitReading:
    png_sha256: str
    dimensions: tuple[int, int]
    lines: tuple[str, ...]


PortraitReader = Callable[[bytes], PortraitReading]


def _normal_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _stats(face: PrintedCardFace) -> str:
    if face.power is not None and face.toughness is not None:
        return f"{face.power}/{face.toughness}"
    return str(face.loyalty if face.loyalty is not None else face.defense or "")


def checked_display_name(value: str | None, canonical: str) -> str | None:
    name = _normal_text(value or "")
    if len(name) > DISPLAY_NAME_LIMIT or any(unicodedata.category(letter).startswith("C") for letter in name):
        raise ValueError("Use a single printable alternate title of up to 80 characters.")
    return name if name and name != canonical else None


def portrait_rules_symbols(face: PrintedCardFace) -> str:
    return "".join(match[0] for match in _SYMBOL.finditer(face.rules))


def _prose(value: str) -> str:
    return _PUNCTUATION_SPACING.sub(r"\1", _normal_text(value))


def _glyph(token: str, *, cost: bool = False) -> str:
    literal = re.escape(token)
    if token.isdecimal():
        # An ordinary printed numeral has to be read even when encircled.
        return rf"(?:\{{{literal}\}}|{literal})"
    numeric = re.match(r"\d+(?=/)", token)
    fragment = rf"{_OCR_GLYPH_FRAGMENT}{{1,2}}"
    if cost and token in {"W", "U", "B", "R", "G", "C"}:
        # Windows OCR can read the circle around a colored icon as a zero.
        # Approval still checks the exact mana symbols against the printed face.
        fragment = rf"(?:{fragment}|[0Oo])"
    if numeric:
        # A split glyph can appear as its numeral plus one misread symbol.
        fragment = rf"(?:{fragment}|{numeric[0]}(?:[0-9]|{_OCR_GLYPH_FRAGMENT})?)"
    plain = "" if cost else f"|{literal}"
    return rf"(?:\{{{literal}\}}{plain}|{fragment})?"


def _cost_matches(value: str, cost: str) -> bool:
    expected = r"\s*".join(_glyph(token, cost=True) for token in _SYMBOL.findall(cost))
    return re.fullmatch(expected, value.strip()) is not None


def _rules_match(value: str, rules: str) -> bool:
    expected = _prose(rules)
    pattern = ""
    end = 0
    for token in _SYMBOL.finditer(expected):
        pattern += re.escape(expected[end:token.start()]) + _glyph(token[1])
        end = token.end()
    pattern += re.escape(expected[end:])
    return re.fullmatch(pattern, _prose(value)) is not None


def portrait_face_digest(oracle: str, face: PrintedCardFace) -> str:
    fields = [oracle, face.index, face.count]
    values = (face.name, face.mana_cost, face.type_line, face.rules, face.power, face.toughness, face.loyalty, face.defense)
    fields.extend(_normal_text(str(value)) if value is not None else None for value in values)
    fields.append(face.colors)
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def portrait_cache_key(asset: str, face_digest: str, kind: str, display_name: str | None) -> str:
    material = json.dumps([asset, face_digest, kind, display_name], ensure_ascii=False, separators=(",", ":"))
    return sha256(material.encode("utf-8")).hexdigest()


def _transcript_matches(lines: tuple[str, ...], face: PrintedCardFace, title: str | None) -> bool:
    lines = tuple(_normal_text(line) for line in lines if _normal_text(line))
    if len(lines) < 2:
        return False
    first = _prose(lines[0])
    printed_title = _prose(title or face.name)
    if not first.startswith(printed_title):
        return False
    if not _cost_matches(first[len(printed_title):], face.mana_cost):
        return False
    tail = lines[1:]
    if title:
        if len(tail) < 2 or _prose(tail[0]) != _prose(face.name):
            return False
        tail = tail[1:]
    for index in range(1, len(tail) + 1):
        if _prose(" ".join(tail[:index])) == _prose(face.type_line):
            break
    else:
        return False
    rest = tail[index:]
    if stats := _stats(face):
        if not rest or _prose(rest[-1]) != _prose(stats):
            return False
        rest = rest[:-1]
    return _rules_match(" ".join(rest), face.rules)


def verify_portrait(png: bytes, face: PrintedCardFace, reader: PortraitReader, display_name: str | None = None) -> None:
    """Read title, subtitle, type, rules and stats in order from the exact portrait."""
    width, height = struct.unpack_from(">II", png, 16)
    if width * 7 != height * 5:
        raise ValueError("Choose a complete portrait PNG with a 5:7 aspect ratio.")
    observed = reader(png)
    if observed.png_sha256 != sha256(png).hexdigest() or observed.dimensions != (width, height):
        raise PortraitVerificationUnavailable("The text check did not match these image bytes.")
    if not _transcript_matches(observed.lines, face, display_name):
        raise ValueError(
            "The text check could not match the titles, numbers, type, rules or stats. "
            "Check the lettering and try a corrected PNG."
        )


def portrait_prompt(face: PrintedCardFace, theme: str, display_name: str | None = None) -> str:
    theme_text = f"Art direction: {theme}\n" if theme else ""
    subtitle = (f"Canonical subtitle: {face.name}\n" if display_name else "")
    title_rule = ("Set the canonical subtitle in smaller, translucent lettering directly below the alternate title. "
                  if display_name else "")
    return (
        "Draw one complete 5:7 portrait fantasy card with a distinct frame, illustration, nameplate, rules box "
        "and applicable stat badge. Keep the whole frame visible. Use the fields below exactly and in reading "
        "order. Render the mana cost at the right of the title; use standard mana glyphs. "
        + title_rule + "Preserve every word and punctuation mark. Use the inline mana and action glyphs indicated "
        "in braces. Omit any optional line with an empty value. Do not add branding, a footer, or other text.\n"
        + theme_text + f"Title: {display_name or face.name}\nMana cost: {face.mana_cost}\n" + subtitle
        + f"Type: {face.type_line}\nRules text: {face.rules}\nPrinted stats: {_stats(face)}"
    )


def windows_portrait_reader() -> PortraitReader | None:
    """Opt in to a bounded Windows OCR worker. No image leaves this host."""
    if os.name != "nt" or os.environ.get("QUORUNE_FULL_CARD_OCR", "").strip().lower() != "windows":
        return None
    exe = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not exe.is_file():
        return None
    slots = BoundedSemaphore(2)
    command = base64.b64encode(_WINDOWS_OCR.encode("utf-16-le")).decode("ascii")

    def read(png: bytes) -> PortraitReading:
        if not slots.acquire(blocking=False):
            raise PortraitVerificationUnavailable("The local text check is busy. Try again.")
        try:
            return _run_windows_ocr(exe, command, png)
        finally:
            slots.release()

    return read


def _read_bounded_ocr_output(arguments: list[str], environment: dict[str, str], directory: Path) -> bytes:
    with (
        memoryview(bytearray(_OCR_MAX_OUTPUT + 1)) as output,
        subprocess.Popen(
            arguments, env=environment, cwd=directory, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as child,
    ):
        assert child.stdout is not None
        timed_out = Event()

        def expire() -> None:
            if child.poll() is None:
                timed_out.set()
                child.kill()

        deadline = Timer(_OCR_TIMEOUT_SECONDS, expire)
        size = 0
        try:
            deadline.start()
            while size < len(output):
                count = child.stdout.readinto(output[size:])
                if not count:
                    break
                size += count
            if size > _OCR_MAX_OUTPUT:
                raise ValueError("Invalid OCR result size")
            status = child.wait()
        finally:
            deadline.cancel()
            if deadline.is_alive():
                deadline.join()
            if child.poll() is None:
                child.kill()
        if timed_out.is_set():
            raise subprocess.TimeoutExpired(arguments, _OCR_TIMEOUT_SECONDS)
        if status:
            raise subprocess.CalledProcessError(status, arguments)
        if not size:
            raise ValueError("Invalid OCR result size")
        return bytes(output[:size])


def _run_windows_ocr(exe: Path, command: str, png: bytes) -> PortraitReading:
    try:
        with TemporaryDirectory(prefix="quorune-portrait-") as scratch:
            image = Path(scratch) / "portrait.png"
            image.write_bytes(png)
            # The child only needs a small Windows environment. It receives no provider secrets or deck fields.
            environment = {
                key: os.environ[key] for key in ("SystemRoot", "SystemDrive", "TEMP", "TMP") if key in os.environ
            }
            environment["QUORUNE_OCR_IMAGE"] = str(image)
            output = _read_bounded_ocr_output(
                [str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                environment, image.parent,
            )
        data = json.loads(output)
        lines = sorted(data["lines"], key=lambda line: (line["y"], line["x"]))
        return PortraitReading(data["png_sha256"], (data["width"], data["height"]),
                               tuple(line["text"] for line in lines))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        raise PortraitVerificationUnavailable("The local text check is unavailable. Try again.") from exc


_WINDOWS_OCR = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Media.Ocr, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-Result ($Operation, [type] $Type) {
    $task = $asTask.MakeGenericMethod($Type).Invoke($null, @($Operation))
    $task.GetAwaiter().GetResult()
}
$file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:QUORUNE_OCR_IMAGE)) ([Windows.Storage.StorageFile])
$stream = Wait-Result ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
try {
    $decoder = Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Wait-Result ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore)) ([Windows.Graphics.Imaging.SoftwareBitmap])
    try {
        $language = [Windows.Globalization.Language]::new('en-US')
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
        if ($null -eq $engine) { throw 'English Windows OCR is unavailable' }
        $ocr = Wait-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $lines = foreach ($line in $ocr.Lines) {
            $bounds = @($line.Words | ForEach-Object { $_.BoundingRect })
            [ordered]@{
                text = $line.Text
                x = ($bounds | Measure-Object -Property X -Minimum).Minimum
                y = ($bounds | Measure-Object -Property Y -Minimum).Minimum
            }
        }
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new()
        [ordered]@{width=$decoder.PixelWidth;height=$decoder.PixelHeight;lines=@($lines);engine='Windows.Media.Ocr en-US';png_sha256=(Get-FileHash -LiteralPath $env:QUORUNE_OCR_IMAGE -Algorithm SHA256).Hash.ToLowerInvariant()} | ConvertTo-Json -Depth 4
    }
    finally { $bitmap.Dispose() }
}
finally { $stream.Dispose() }
"""
