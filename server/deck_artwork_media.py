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
import unicodedata
import zlib

from quorune.carddb import PrintedCardFace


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
    line_y: tuple[float, ...] = ()
    line_x: tuple[float, ...] = ()
    line_height: tuple[float, ...] = ()
    line_right: tuple[float, ...] = ()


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


_SHARED_PRINTED_LAYOUTS = {"adventure", "split", "flip"}
_LAYOUT_DIRECTIONS = {
    "Planeswalker": "Give every loyalty ability its own row with the exact signed cost. Separate passive abilities. Give starting loyalty its own numeral and omit an explanatory label.",
    "Saga": "Give each chapter a readable band in order. Preserve combined chapter numerals and chapter timing. Put opening text before the chapters.",
    "Level up": "Separate the level-up cost and base stats. Give each level range its own printed abilities and power and toughness.",
    "Class": "Keep the initial effect separate. Show every level number and unlock cost before its associated ability.",
    "Case": "Keep the initial text, To solve condition, and Solved reward in distinct regions in that order.",
    "Battle": "Show the printed defense in a distinct defense marker. Preserve Siege reminder text and keep the reverse-face reference separate.",
    "Adventure": "Give the main card and Adventure separate names, mana costs, types, and rules on the same card. Reserve stats for the creature panel.",
    "Split card": "Give both spell panels separate names, mana costs, types and rules in order. Shared text such as Fuse has its own band.",
    "Room": "Give both doors separate names, costs and abilities. Retain the Room type and any shared unlock reminder distinctly.",
    "Flip card": ("Use one portrait print with a shared illustration between opposing text blocks. "
                  "At the top, print part one upright. At the bottom, rotate every element of part two 180 degrees "
                  "as a unit, including title, type, rules, and stats. After the whole card is turned 180 degrees, "
                  "part two must be readable and spelled normally. Print the original mana cost once."),
    "Double-faced card": "Render the selected physical face only. Identify the other face in a separate reference and omit its game text.",
    "Prototype": "Keep the normal casting cost and stats. Group the prototype cost, power, and toughness in a clearly labeled inset.",
    "Aftermath": "Show both spells on the same card. Rotate the Aftermath panel by a quarter-turn inside the portrait trim, with its own name, cost, type and text.",
    "Omen": "Give the Omen spell its own named inset with its mana cost, type and full rules. Keep the main card's text and stats separate.",
    "Vehicle": "Keep the base power and toughness on the Vehicle and give Crew its own readable line.",
    "Spacecraft": "Set Station and its costs apart. Give the station threshold its own label with the exact associated abilities and any conditional stats.",
    "Spree": "Keep the casting cost separate from the optional additional costs. Align each Spree option with its own exact cost and effect.",
    "Mutate": "Keep the Mutate alternative cost and its reminder apart from the main casting cost and the ordinary rules.",
    "Fortification": "Keep Fortify and its attachment cost distinct from the other abilities. Retain the printed target wording.",
    "Cumulative upkeep": "Distinguish the printed casting cost from the repeating upkeep cost. Keep the upkeep line and remaining rules separate.",
    "Meld component": "Render the selected component, with its full printed game data and exact named meld partner. Omit the other component's game text.",
    "Transforming Saga": "Keep the numbered chapter order visible. Give the final transformation chapter its own band and retain the separate reverse name.",
    "Saga creature": "Keep each numbered chapter distinct. Print creature power and toughness in a separate marker clear of the chapter numerals.",
    "Token": "Keep the Token type and its printed rules or stats. Leave the casting cost absent.",
    "Suspend without cast cost": "Leave casting cost absent. Keep the time counters and alternate Suspend cost on a separate line.",
    "Dense hybrid mana": "Set the complete hybrid symbols at a readable size with distinct paired colors in every pip.",
    "Variable casting cost": "Keep every X in the printed mana cost. Keep the printed stats separate from any variable value created by the rules.",
}
_LAYOUT_NAMES = {"leveler": "Level up", "class": "Class", "case": "Case", "saga": "Saga", "prototype": "Prototype",
                 "adventure": "Adventure", "flip": "Flip card"}


def printed_layout(face: PrintedCardFace) -> str:
    types, _, subtypes = face.type_line.partition("—")
    if "Planeswalker" in types.split() or face.loyalty is not None:
        return "Planeswalker"
    if "Battle" in types.split() or face.defense is not None:
        return "Battle"
    if face.layout == "split":
        if "Room" in subtypes.split():
            return "Room"
        if any(part.rules.startswith("Aftermath") for part in (face, *face.related)):
            return "Aftermath"
        return "Split card"
    if face.layout == "adventure" and any(" — Omen" in part.type_line for part in (face, *face.related)):
        return "Omen"
    if "Saga" in subtypes.split():
        if face.layout == "transform":
            return "Transforming Saga"
        if "Creature" in types.split():
            return "Saga creature"
    if face.layout == "meld":
        return "Meld component"
    if face.layout == "mutate":
        return "Mutate"
    if "Token" in types.split() or face.layout == "token":
        return "Token"
    for subtype in ("Spacecraft", "Vehicle", "Fortification"):
        if subtype in subtypes.split():
            return subtype
    for ability in ("Spree", "Cumulative upkeep"):
        if face.rules.startswith(ability):
            return ability
    if not face.mana_cost and face.rules.startswith("Suspend"):
        return "Suspend without cast cost"
    if face.mana_cost.count("{X}") > 1:
        return "Variable casting cost"
    mana = _SYMBOL.findall(face.mana_cost)
    if len(mana) >= 4 and all("/" in token for token in mana):
        return "Dense hybrid mana"
    if face.layout in _LAYOUT_NAMES:
        return _LAYOUT_NAMES[face.layout]
    for subtype in ("Saga", "Class", "Case"):
        if subtype in subtypes.split():
            return subtype
    if face.layout in {"transform", "modal_dfc", "reversible_card", "meld", "double_faced_token"}:
        return "Double-faced card"
    return ""


def portrait_review_faces(face: PrintedCardFace) -> tuple[PrintedCardFace, ...]:
    if face.layout in _SHARED_PRINTED_LAYOUTS:
        return tuple(sorted((face, *face.related), key=lambda part: part.index))
    return (face,)


def portrait_mana_symbols(face: PrintedCardFace) -> str:
    return "".join(part.mana_cost for part in portrait_review_faces(face))


def portrait_shared_rules(face: PrintedCardFace) -> tuple[str, ...]:
    parts = portrait_review_faces(face)
    if face.layout != "split" or len(parts) < 2:
        return ()
    return tuple(line for line in parts[0].rules.splitlines()
                 if (line == "Fuse" or line.startswith("Fuse ("))
                 and all(line in part.rules.splitlines() for part in parts[1:]))


def _without_shared_rules(text: str, shared: tuple[str, ...]) -> str:
    return "\n".join(line for line in text.splitlines() if line not in shared)


def portrait_rules_symbols(face: PrintedCardFace) -> str:
    shared = portrait_shared_rules(face)
    blocks = [_without_shared_rules(part.rules, shared) for part in portrait_review_faces(face)]
    return "".join(match[0] for match in _SYMBOL.finditer("\n".join([*blocks, *shared])))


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
        # Windows OCR can read a colored symbol's circle or outline as a
        # rounded fragment. Approval still checks the exact visible symbols.
        fragment = rf"(?:{fragment}|[0Oo]|[Aa][Ee0Oo])"
    if numeric:
        # A split glyph can appear as its numeral plus one misread symbol.
        fragment = rf"(?:{fragment}|{numeric[0]}(?:[0-9]|{_OCR_GLYPH_FRAGMENT})?)"
    plain = "" if cost else f"|{literal}"
    return rf"(?:\{{{literal}\}}{plain}|{fragment})?"


def _cost_matches(value: str, cost: str) -> bool:
    expected = r"\s*".join(_glyph(token, cost=True) for token in _SYMBOL.findall(cost))
    return re.fullmatch(expected, value.strip()) is not None


def _proxy_rules_text(face: PrintedCardFace, title: str | None) -> str:
    if not title or title == face.name or any(symbol in title for symbol in "{}") or not face.name:
        return face.rules

    def spelling(name: str) -> str:
        return "['’]".join(re.escape(part) for part in re.split("['’]", name))

    short_name = face.name.split(",", 1)[0]
    names = [spelling(face.name)]
    if short_name != face.name:
        names.append(f"(?P<short>{spelling(short_name)})")
    references = re.compile(r"(?<!\w)(?:" + "|".join(names) + r")(?!\w)")

    def print_name(match: re.Match[str]) -> str:
        before = face.rules[:match.start()]
        if re.search(r'\b(?:named|name is)\s+["“]?$', before, re.IGNORECASE):
            return match[0]
        if match.lastgroup == "short":
            after = re.match(r",\s*(\w)", face.rules[match.end():])
            if after and after[1].isupper():
                return match[0]
        return title

    return references.sub(print_name, face.rules)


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


def _bracketed_type(type_line: str) -> str:
    return "[" + type_line.replace(" — ", "/", 1) + "]"


def _matches_type(value: str, face: PrintedCardFace, allow_trimmed_brackets: bool) -> bool:
    observed = _prose(value)
    compact = re.sub(r"\s*([\[\]/])\s*", r"\1", observed).casefold()
    bracketed = _bracketed_type(face.type_line).casefold()
    return observed == _prose(face.type_line) or compact == bracketed or (
        allow_trimmed_brackets and compact.removeprefix("[").removesuffix("]") == bracketed[1:-1]
    )


def _transcript_matches(lines: tuple[str, ...], face: PrintedCardFace, title: str | None, *,
                        review_isolated_mana: bool = False, flavor_text: str = "") -> bool:
    lines = tuple(_normal_text(line) for line in lines if _normal_text(line))
    if len(lines) < 2:
        return False
    printed_title = _prose(title or face.name)
    first = _prose(lines[0])
    tail = lines[1:]
    observed_cost = ""
    # Small caps can report letter case differently while leaving the name intact.
    if len(first) < len(printed_title) and printed_title.casefold().startswith(first.casefold()):
        # A mana cluster beside a two-line title may be read between the lines.
        if face.mana_cost and _cost_matches(tail[0], face.mana_cost):
            observed_cost, tail = tail[0], tail[1:]
        if not tail:
            return False
        first = _prose(first + " " + tail[0])
        tail = tail[1:]
    if first[:len(printed_title)].casefold() != printed_title.casefold():
        return False
    observed_cost += " " + first[len(printed_title):]
    if title:
        # A long alternate title can leave its mana pips beside the subtitle.
        # Windows OCR can also report the pips as a separate line.
        canonical = _prose(face.name)
        for position, line in enumerate(tail[:2]):
            normalized = _prose(line)
            if normalized[:len(canonical)].casefold() == canonical.casefold():
                observed_cost = " ".join((observed_cost, *tail[:position], normalized[len(canonical):]))
                tail = tail[position + 1:]
                break
        else:
            return False
    if face.mana_cost and tail and _cost_matches(observed_cost + " " + tail[0], face.mana_cost):
        tail = tail[1:]
    elif not _cost_matches(observed_cost, face.mana_cost) and not (
        review_isolated_mana and not observed_cost.strip() and re.search(r"\{[0-9]+\}", face.mana_cost or "")
    ):
        return False
    for index in range(1, len(tail) + 1):
        if _matches_type(" ".join(tail[:index]), face, review_isolated_mana):
            break
    else:
        return False
    rest = tail[index:]
    if stats := _stats(face):
        if not rest or _prose(rest[-1]) != _prose(stats):
            return False
        rest = rest[:-1]
    if flavor_text:
        # Flavor is an optional final paragraph. Only the approved literal quote may be separated from rules.
        prose_flavor = _prose(flavor_text).strip("“”\"").casefold()
        for amount in range(1, len(rest) + 1):
            tail_flavor = _prose(" ".join(rest[-amount:])).strip("“”\"").casefold()
            if tail_flavor == prose_flavor:
                rest = rest[:-amount]
                break
    rules = " ".join(rest)
    printed_rules = _proxy_rules_text(face, title)
    return _rules_match(rules, printed_rules) or (
        printed_rules != face.rules and _rules_match(rules, face.rules)
    )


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


def portrait_prompt(
    face: PrintedCardFace, theme: str, display_name: str | None = None, *, allow_bracketed_type: bool = False,
    overframe_title_band: bool = False, overframe_row_percent: int = 12,
    borderless: bool = False, preserve_frame: bool = False, flavor_text: str = "",
    integrated_lettering: bool = False,
) -> str:
    type_format = (
        f"If the requested edit calls for a bracketed type label, print exactly {_bracketed_type(face.type_line)} "
        "as the first line of the rules panel. If the attached card already has this exact label, keep it unless "
        "the edit requests a different format. Print only one type label. "
        if allow_bracketed_type and not overframe_title_band else ""
    )
    type_label = _bracketed_type(face.type_line) if overframe_title_band else face.type_line
    theme_text = f"Art direction: {theme}\n" if theme else ""
    subtitle = (f"Canonical subtitle: {face.name}\n" if display_name else "")
    title_rule = ("The alternate title can use two lines at a readable size. Put the smaller canonical subtitle directly beneath the complete alternate title in solid high-contrast lettering. "
                  if display_name else "")
    cost_layout = "Render the mana cost once to the right of the title or subtitle, using standard mana glyphs. "
    if overframe_title_band:
        cost_layout = (
            "Overframe title band layout. Keep the existing artwork and embossed title band fixed. If the "
            "source already spells the requested title exactly, retain the printed glyphs and their cap height. "
            "Keep the band fixed when asked to shift the separate subtitle and mana row. Set the entire "
            "display title across that band in one optically spaced line when it fits. Use the source's tall gold "
            "Roman small caps in the style of Matrix Regular Small Caps, with a fine ink edge and minimal shadow. "
            "Give the title the band's full usable width. Put the canonical subtitle on the left of a separate "
            "row below the title, outside the title band. Put the exact standard mana glyphs on the right of that "
            "lower row, replacing the former level-star symbols if present. Center the lower row about "
            f"{overframe_row_percent} percent down the card, allowing clearance from the embossed band. Print "
            "the mana cost only once. Print the subtitle directly on the existing artwork, with a thin "
            "glyph edge if needed for contrast. Keep the original backing and artwork visible behind the "
            "subtitle, with no added opaque plaque, label, strip, or color patch. Keep all ink and icons "
            "above the existing artwork. Keep the source's "
            "rules panel and any translucent wing detail beneath the rules ink. Set the bracketed type label "
            f"exactly as {_bracketed_type(face.type_line)} in compact ITC Stone Serif Semibold-style small caps. "
            "Use an upright Matrix Book-style serif for the complete rules, with close leading, a fine separator "
            "above any stats, and a compact right-aligned stat line. "
        )
    if preserve_frame:
        frame_layout = "keeping the existing framed or rail-free layout wherever the edit permits"
    elif borderless:
        frame_layout = "with illustration reaching trim and no outer rails"
    else:
        frame_layout = "with a distinct frame and illustration"
    design = ("Draw one complete trading card at 63 × 88 mm print trim, " + frame_layout
              + ", with a readable title and rules area and unobstructed room for stats. Keep the full card visible. ")
    layout = printed_layout(face)
    layout_text = f"Printed layout: {layout}. {_LAYOUT_DIRECTIONS[layout]}\n" if layout else ""
    if layout and face.related and face.layout not in _SHARED_PRINTED_LAYOUTS:
        layout_text += "Separate face reference: " + ", ".join(part.name for part in face.related) + ".\n"
    if integrated_lettering:
        layout_text += ("Apply the lettering treatment directly to quiet surfaces in the illustration. Build one expressive "
                        "display form and set gameplay text in a simpler solid face. Allow broad, quiet shapes around the words. "
                        "Keep every exact field, reading order and printed section boundary.\n")
    parts = portrait_review_faces(face)
    if len(parts) > 1 and (not overframe_title_band or face.layout == "flip"):
        fields = []
        shared = portrait_shared_rules(face)
        for part in parts:
            alias = display_name if part is face else None
            canonical = f"Canonical subtitle: {part.name}\n" if alias else ""
            orientation = ""
            if face.layout == "flip":
                orientation = "Orientation: upright (0 degrees).\n" if part.index == 0 else "Orientation: upside down (180 degrees).\n"
            fields.append(f"Part {part.index + 1}: {alias or part.name}\n{orientation}{canonical}Mana cost: {part.mana_cost}\n"
                          f"Type: {part.type_line}\nRules text: {_without_shared_rules(_proxy_rules_text(part, alias), shared)}\n"
                          f"Printed stats: {_stats(part)}")
        if shared:
            fields.append("Shared rules: " + "\n".join(shared))
        if flavor_text:
            fields.append(f"Optional flavor, separate from rules: {flavor_text}")
        return design + layout_text + theme_text + "\n\n".join(fields)
    return (
        design + layout_text + "Use the fields below exactly and in reading "
        "order. " + cost_layout + title_rule + type_format + "Preserve every word and punctuation mark. Use the inline mana and action glyphs indicated "
        "in braces. Omit any optional line with an empty value. Do not add branding, a footer, or other text.\n"
        + theme_text + f"Title: {display_name or face.name}\nMana cost: {face.mana_cost}\n" + subtitle
        + f"Type: {type_label}\nRules text: {_proxy_rules_text(face, display_name)}\n"
        + (f"Optional flavor, in a separate italic paragraph after the rules: {flavor_text}\n" if flavor_text else "")
        + f"Printed stats: {_stats(face)}"
    )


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
