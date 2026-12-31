from __future__ import annotations

import base64
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Lock, Timer
from typing import Literal
import zlib

from quorune.carddb import PrintedCardFace

from .deck_artwork_portrait_text import (
    DISPLAY_NAME_LIMIT,
    FULL_CARD_KIND,
    _LAYOUT_DIRECTIONS,
    _LAYOUT_NAMES,
    _OCR_GLYPH_FRAGMENT,
    _PUNCTUATION_SPACING,
    _SHARED_PRINTED_LAYOUTS,
    _SYMBOL,
    _bracketed_type,
    _cost_matches,
    _glyph,
    _matches_type,
    _normal_text,
    _prose,
    _proxy_rules_text,
    _rules_match,
    _stats,
    _transcript_matches,
    _without_shared_rules,
    checked_display_name,
    portrait_cache_key,
    portrait_face_digest,
    portrait_mana_symbols,
    portrait_prompt,
    portrait_review_faces,
    portrait_rules_symbols,
    portrait_shared_rules,
    printed_layout,
)


MAX_ARTWORK_BYTES = 5 * 1024 * 1024
ArtworkPreviewWidth = Literal[488, 976]
_PREVIEW_CACHE_LIMIT = 192 * 1024 * 1024
_preview_cache: OrderedDict[tuple[str, ArtworkPreviewWidth], bytes] = OrderedDict()
_preview_cache_size = 0
_preview_cache_lock = Lock()
_preview_encoders = tuple(Lock() for _ in range(4))
PRINT_CARD_MM = (63, 88)
PRINT_PIXELS_PER_MM = 24
PRINT_TRIM_PROMPT = (
    "Set the output canvas to 1008 pixels wide by 1408 pixels high (width:height 63:88). "
    "The four card edges coincide with the four image edges. Keep the title and rules area full width. "
    "All composition, silhouette and style instructions apply inside this fixed frame. "
)
_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def preview_cached(asset: str, width: ArtworkPreviewWidth) -> bool:
    with _preview_cache_lock:
        return (asset, width) in _preview_cache


def artwork_preview_webp(png: bytes, digest: str | None = None, *, width: ArtworkPreviewWidth = 976) -> bytes:
    """Encode a display preview after the caller authorizes access to the original."""
    from PIL import Image

    global _preview_cache_size
    asset = digest or sha256(png).hexdigest()
    key = (asset, width)
    with _preview_encoders[int(asset[0], 16) % len(_preview_encoders)]:
        with _preview_cache_lock:
            cached = _preview_cache.get(key)
            if cached is not None:
                _preview_cache.move_to_end(key)
                return cached
        output = BytesIO()
        with Image.open(BytesIO(png)) as image:
            image.thumbnail((width, round(width * 88 / 63)), Image.Resampling.LANCZOS)
            image.save(output, "WEBP", quality=90)
        preview = output.getvalue()
        with _preview_cache_lock:
            _preview_cache[key] = preview
            _preview_cache_size += len(preview)
            while _preview_cache_size > _PREVIEW_CACHE_LIMIT:
                _, evicted = _preview_cache.popitem(last=False)
                _preview_cache_size -= len(evicted)
        return preview


def artwork_pixels(png: bytes, preview: bool, digest: str | None = None, *, width: ArtworkPreviewWidth = 976) -> dict[str, str]:
    if preview:
        return {"webp": base64.b64encode(artwork_preview_webp(png, digest, width=width)).decode("ascii")}
    return {"png": base64.b64encode(png).decode("ascii")}


def clean_artwork_png(raw: bytes, *, normalize_palette: bool = False) -> bytes:
    """Clean bounded truecolor PNG pixels, optionally expanding a catalog palette."""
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
    palette = normalize_palette and color == 3 and depth in {1, 2, 4, 8}
    if (
        not 0 < width <= 4096 or not 0 < height <= 4096 or width * height > 8_000_000
        or (not palette and (depth != 8 or color not in {2, 6})) or compression or filter_method or interlace
    ):
        raise ValueError("Use a noninterlaced RGB or RGBA PNG with up to 8 million pixels.")
    row_bytes = (width * depth + 7) // 8 if palette else width * (4 if color == 6 else 3)
    stride = row_bytes + 1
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

    if palette:
        from PIL import Image

        output = BytesIO()
        with Image.open(BytesIO(raw)) as image:
            mode = "RGBA" if "transparency" in image.info else "RGB"
            image.convert(mode).save(output, format="PNG", optimize=True)
        return clean_artwork_png(output.getvalue())

    def chunk(kind: bytes, value: bytes) -> bytes:
        return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))

    return _SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", bytes(compressed)) + chunk(b"IEND", b"")



_OCR_MAX_OUTPUT = 64 * 1024
_OCR_TIMEOUT_SECONDS = 15


class PortraitVerificationUnavailable(ValueError):
    """The server could not read this portrait locally."""


@dataclass(frozen=True, slots=True)
class PortraitReading:
    png_sha256: str
    dimensions: tuple[int, int]
    lines: tuple[str, ...]
    line_y: tuple[float, ...] = ()
    line_x: tuple[float, ...] = ()
    line_height: tuple[float, ...] = ()
    line_right: tuple[float, ...] = ()


PortraitReader = Callable[[bytes], PortraitReading]


class PortraitLayoutMismatch(ValueError):
    """The renderer returned a canvas too far from Magic print trim."""


def portrait_retry_canvas(raw: bytes) -> bytes:
    """Keep the whole failed draft as a guide, without repeating its canvas shape."""
    from PIL import Image, ImageOps

    with Image.open(BytesIO(clean_artwork_png(raw))) as source:
        size = tuple(mm * 16 for mm in PRINT_CARD_MM)
        guide = ImageOps.pad(source.convert("RGB"), size, method=Image.Resampling.LANCZOS, color="#808080")
        output = BytesIO()
        guide.save(output, format="PNG")
        return output.getvalue()


_PORTRAIT_FITS = BoundedSemaphore(4)


def fit_generated_portrait(raw: bytes) -> bytes:
    """Bound local pixel buffers even when many remote renders finish together."""
    with _PORTRAIT_FITS:
        return _fit_generated_portrait(raw)


def _fit_generated_portrait(raw: bytes) -> bytes:
    """Fit a generated portrait to Magic trim without clipping any printed fields."""
    from PIL import Image, ImageOps

    png = clean_artwork_png(raw)
    width, height = struct.unpack_from(">II", png, 16)
    if not 63 * height <= 100 * width <= 80 * height:
        raise PortraitLayoutMismatch("Generate a portrait card before fitting to 63 × 88 mm print trim.")
    with Image.open(BytesIO(png)) as image:
        if image.mode == "RGBA":
            opaque = Image.new("RGB", image.size, "#111827")
            opaque.paste(image, mask=image.getchannel("A"))
        else:
            opaque = image
        # The print size stays fixed when dense PNG artwork needs fewer pixels.
        for density in (PRINT_PIXELS_PER_MM, 20, 16, 12):
            size = (PRINT_CARD_MM[0] * density, PRINT_CARD_MM[1] * density)
            fitted = ImageOps.pad(opaque, size, method=Image.Resampling.LANCZOS, color="#111827")
            output = BytesIO()
            dpi = density * 25.4
            fitted.save(output, format="PNG", dpi=(dpi, dpi), optimize=True)
            if output.tell() <= MAX_ARTWORK_BYTES:
                return output.getvalue()
    raise ValueError("The fitted print PNG exceeds 5 MiB.")


def portrait_size(png: bytes) -> tuple[int, int]:
    """Check the dimensions of a cleaned, complete card PNG."""
    width, height = struct.unpack_from(">II", png, 16)
    legacy_trim = width * 7 == height * 5
    # Allow rounding to the nearest pixel when scaling the 63 × 88 mm print size.
    card_width, card_height = PRINT_CARD_MM
    print_trim = 2 * abs(width * card_height - height * card_width) <= card_height
    if width >= height or not (legacy_trim or print_trim):
        raise ValueError("Choose a complete portrait PNG sized to 63:88 print trim or 5:7.")
    return width, height


def portrait_text_matches(png: bytes, face: PrintedCardFace, reader: PortraitReader, display_name: str | None = None, *,
                          review_isolated_mana: bool = False, overart_rows: tuple[float, float] | None = None,
                          overart_subtitle: tuple[float, float] | None = None,
                          overart_title_columns: tuple[float, float] | None = None,
                          overart_rules_top: float | None = None, flavor_text: str = "") -> bool:
    """Compare the OCR transcript for these exact portrait pixels with the canonical face."""
    width, height = portrait_size(png)
    observed = reader(png)
    if observed.png_sha256 != sha256(png).hexdigest() or observed.dimensions != (width, height):
        raise PortraitVerificationUnavailable("The text check did not match these image bytes.")
    matches = _transcript_matches(observed.lines, face, display_name, review_isolated_mana=review_isolated_mana,
                                  flavor_text=flavor_text)
    if not matches and review_isolated_mana and overart_rows and isinstance(reader, _WindowsPortraitReader):
        matches = reader.read_overart(png, observed, face, display_name, overart_rows, overart_subtitle,
                                     overart_title_columns, overart_rules_top)
    return matches


def windows_portrait_reader() -> PortraitReader | None:
    """Opt in to a bounded Windows OCR worker. No image leaves this host."""
    if os.name != "nt" or os.environ.get("QUORUNE_FULL_CARD_OCR", "").strip().lower() != "windows":
        return None
    exe = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not exe.is_file():
        return None
    command = base64.b64encode(_WINDOWS_OCR.encode("utf-16-le")).decode("ascii")
    return _WindowsPortraitReader(exe, command)


# Shared across gameplay text checks and typography proofs, including distinct reader instances.
_OCR_SLOTS = BoundedSemaphore(2)


class _WindowsPortraitReader:
    def __init__(self, exe: Path, command: str) -> None:
        self.exe = exe
        self.command = command
        self.slots = _OCR_SLOTS

    def __call__(self, png: bytes) -> PortraitReading:
        return self._read(png)

    def _read(self, png: bytes, region: tuple[float, float, float, float, bool | str] | None = None) -> PortraitReading:
        # Each subprocess has its own hard timeout. Waiting for a slot is not a failed scan.
        with self.slots:
            if region is None:
                return _run_windows_ocr(self.exe, self.command, png)
            return _run_windows_ocr(self.exe, self.command, png, region)

    def read_overart(self, png: bytes, whole: PortraitReading, face: PrintedCardFace, title: str | None,
                     rows: tuple[float, float], subtitle: tuple[float, float] | None,
                     title_columns: tuple[float, float] | None = None, rules_top: float | None = None) -> bool:
        expected_title = _prose(title or face.name).casefold()
        title_top, type_top = (value / 100 for value in rows)
        width, pixels = whole.dimensions
        anchors = list(zip(whole.lines, whole.line_y, strict=True))
        header = [(line, y, x) for (line, y), x in zip(anchors, whole.line_x, strict=True)
                  if (title_top + .039) * pixels <= y < (type_top - .008) * pixels]
        middle = [line for line, _, _ in header]
        canonical = _prose(face.name).casefold()
        if title and not any(_prose(line).casefold().startswith(canonical) for line in middle):
            if subtitle is None:
                return False
            left, center = (value / 100 for value in subtitle)
            scanned = self._read(png, (left - .007, center - .013, .31, .024, False))
            if _prose(" ".join(scanned.lines)).casefold() != canonical:
                scanned = self._read(png, (left - .00575, center - .013, .2912, .0232, "ivory"))
            recovered = " ".join(scanned.lines)
            if (scanned.png_sha256 != whole.png_sha256 or scanned.dimensions != whole.dimensions
                    or _prose(recovered).casefold() != canonical):
                return False
            middle = [recovered, *(line for line, y, x in header
                                   if abs(y / pixels - center) > .017 or x / width >= left + .303)]
        left, right = (value / 100 for value in title_columns) if title_columns else (.055, .865)
        x = max(0, left - .009)
        title_scan = self._read(png, (x, title_top - .008, min(1, right + .009) - x, .053, True))
        if (title_scan.png_sha256 != whole.png_sha256 or title_scan.dimensions != whole.dimensions
                or _prose(" ".join(title_scan.lines)).casefold() != expected_title):
            return False
        body_start = (rules_top / 100 - .0025) if rules_top is not None else type_top + .026
        type_label = next((line for line, y in anchors if (type_top - .008) * pixels <= y < body_start * pixels
                           and _matches_type(line, face, True)), None)
        if type_label is None:
            type_scan = self._read(png, (.054, type_top - .01, .915, .056, False))
            if type_scan.png_sha256 != whole.png_sha256 or type_scan.dimensions != whole.dimensions or not type_scan.lines:
                return False
            type_label = type_scan.lines[0]
        body = [line for line, y in anchors if y >= body_start * pixels]
        return _transcript_matches((" ".join(title_scan.lines), *middle, type_label, *body),
                                   face, title, review_isolated_mana=True)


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


def _run_windows_ocr(exe: Path, command: str, png: bytes,
                     region: tuple[float, float, float, float, bool | str] | None = None) -> PortraitReading:
    try:
        with TemporaryDirectory(prefix="quorune-portrait-") as scratch:
            image = Path(scratch) / "portrait.png"
            image.write_bytes(png)
            # The child only needs a small Windows environment. It receives no provider secrets or deck fields.
            environment = {
                key: os.environ[key] for key in ("SystemRoot", "SystemDrive", "TEMP", "TMP") if key in os.environ
            }
            environment["QUORUNE_OCR_IMAGE"] = str(image)
            if region is not None:
                environment["QUORUNE_OCR_REGION"] = json.dumps(region)
            output = _read_bounded_ocr_output(
                [str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                environment, image.parent,
            )
        data = json.loads(output)
        lines = sorted(data["lines"], key=lambda line: (line["y"], line["x"]))
        return PortraitReading(data["png_sha256"], (data["width"], data["height"]),
                               tuple(line["text"] for line in lines), tuple(line["y"] for line in lines),
                               tuple(line["x"] for line in lines),
                               tuple(line.get("height", 0) for line in lines),
                               tuple(line["right"] for line in lines) if all("right" in line for line in lines) else ())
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
$inputPath = $env:QUORUNE_OCR_IMAGE
$original = $null
if ($env:QUORUNE_OCR_REGION) {
    Add-Type -AssemblyName System.Drawing
    Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;

public static class OverartTextRegion {
    public static void Save(string source, string output, double[] zone, string mode) {
        using (var image = new Bitmap(source)) {
            int x = Math.Max(0, (int)(image.Width * zone[0]));
            int y = Math.Max(0, (int)(image.Height * zone[1]));
            int w = Math.Min(image.Width - x, (int)(image.Width * zone[2]));
            int h = Math.Min(image.Height - y, (int)(image.Height * zone[3]));
            using (var crop = image.Clone(new Rectangle(x, y, w, h), PixelFormat.Format24bppRgb)) {
                bool gold = mode == "gold", ivory = mode == "ivory";
                if (gold || ivory) {
                    for (int iy = 0; iy < h; iy++) {
                        for (int ix = 0; ix < w; ix++) {
                            Color pixel = crop.GetPixel(ix, iy);
                            int yellow = pixel.G - pixel.B;
                            bool ink = gold ? pixel.R >= 135 && pixel.G >= 112 && yellow >= 40 &&
                                pixel.R - pixel.G <= yellow * .68
                                : Math.Abs(pixel.R - 255) + Math.Abs(pixel.G - 242) + Math.Abs(pixel.B - 203) <= 46;
                            crop.SetPixel(ix, iy, ink ? Color.Black : Color.White);
                        }
                    }
                }
                int targetW = Math.Min(1950, (int)(w * (ivory ? 2 : gold ? 1.8 : 1.3)));
                int targetH = Math.Min(750, (int)(h * (ivory ? 2 : 1.5)));
                int pad = ivory ? 20 : 12;
                using (var tile = new Bitmap(targetW + 2 * pad, targetH + 2 * pad, PixelFormat.Format24bppRgb)) {
                    using (var draw = Graphics.FromImage(tile)) {
                        draw.Clear(Color.White);
                        draw.InterpolationMode = InterpolationMode.HighQualityBicubic;
                        draw.DrawImage(crop, new Rectangle(pad, pad, targetW, targetH));
                    }
                    tile.Save(output, ImageFormat.Png);
                }
            }
        }
    }
}
'@
    $zone = $env:QUORUNE_OCR_REGION | ConvertFrom-Json
    $original = [System.Drawing.Bitmap]::new($inputPath)
    $originalWidth = $original.Width
    $originalHeight = $original.Height
    $original.Dispose()
    $inputPath = Join-Path (Split-Path $inputPath) 'lettering-region.png'
    $mode = if ($zone[4] -is [string]) { $zone[4] } elseif ($zone[4]) { 'gold' } else { 'raw' }
    [OverartTextRegion]::Save($env:QUORUNE_OCR_IMAGE, $inputPath, [double[]] @($zone[0],$zone[1],$zone[2],$zone[3]), $mode)
}
$file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($inputPath)) ([Windows.Storage.StorageFile])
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
                height = ($bounds | Measure-Object -Property Height -Maximum).Maximum
                right = ($bounds | ForEach-Object { $_.X + $_.Width } | Measure-Object -Maximum).Maximum
            }
        }
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new()
        $width = if ($env:QUORUNE_OCR_REGION) { $originalWidth } else { $decoder.PixelWidth }
        $height = if ($env:QUORUNE_OCR_REGION) { $originalHeight } else { $decoder.PixelHeight }
        [ordered]@{width=$width;height=$height;lines=@($lines);engine='Windows.Media.Ocr en-US';png_sha256=(Get-FileHash -LiteralPath $env:QUORUNE_OCR_IMAGE -Algorithm SHA256).Hash.ToLowerInvariant()} | ConvertTo-Json -Depth 4
    }
    finally { $bitmap.Dispose() }
}
finally { $stream.Dispose() }
"""
