"""Deck typography targets, shared type specimen and local advisory proof checks."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import re
from statistics import median
from typing import Literal

from PIL import Image, ImageChops, ImageDraw, ImageFont
from pydantic import BaseModel, ConfigDict, Field

from quorune.carddb import PrintedCardFace
from .deck_artwork_media import PortraitReading, PortraitVerificationUnavailable, printed_layout, windows_portrait_reader


class TypographyProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    mode: Literal["auto", "strict", "balanced", "expressive"] = "auto"
    family: Literal["serif", "sans", "mono"] = "serif"
    title_case: Literal["canonical", "upper", "small_caps"] = "canonical"
    title_size: int = Field(72, ge=48, le=96)
    type_size: int = Field(48, ge=32, le=64)
    rules_size: int = Field(44, ge=32, le=60)
    stats_size: int = Field(68, ge=44, le=88)
    line_height: float = Field(1.12, ge=1, le=1.5)
    weight: Literal[400, 500, 600, 700, 800] = 600
    max_reduction: int = Field(12, ge=0, le=25)

    def resolved(self, integrated: bool) -> TypographyProfile:
        if self.mode != "auto":
            return self
        return self.model_copy(update={"mode": "strict" if integrated else "balanced"})


_FAMILIES = {"serif": "classical humanist serif", "sans": "humanist sans serif", "mono": "monospaced"}
_CASE = {"canonical": "preserve exact source case", "upper": "uppercase",
         "small_caps": "small capitals, with taller initials where capitalized in the source"}


# Fractions of final trim, shared with the generated specimen and OCR.
_STATS_CENTER = .957
_STATS_RIGHT = .942


def typography_prompt(profile: TypographyProfile) -> str:
    p = profile
    policy = {
        "strict": "Match the specimen closely. Typography overrides conflicting style cues. Never enlarge short text.",
        "balanced": "Keep the proportions consistent while adapting letterforms to the recipe.",
        "expressive": "Use the specimen as a scale guide. Allow expressive material and letterform variations.",
    }[p.mode]
    return (
        f"Deck typography ({p.mode}). {policy} The specimen fixes glyph scale and the lower anchor. "
        "Never copy sample words, colors or guides. Keep the specified artwork integration. "
        "Build the lower composition upward from the actual bottom trim. Carry art or frame to the edge. "
        "No empty footer, inset card, second bottom border or unused strip below the final ornament. "
        "On a standard upright card with power/toughness, place it once at bottom right, "
        f"ink centered vertically at {_STATS_CENTER:.1%} of card height, right edge at {_STATS_RIGHT:.1%} of width. "
        "Keep the badge close around the numbers, fully inside trim. This overrides the sample printing and "
        "gallery image positions. Grow the rules and type area upward for long text. Keep the anchor fixed "
        "for short text and let the illustration fill the extra space above. Without stats omit the badge "
        "and use its space for the lower reading surface. Preserve specialized panel layouts and orientation. "
        "Shape the surface around the text, including any weaving, carving or light effects. "
        "Preserve readable, nearly face-on gameplay lettering and the canonical fields. "
        f"Use {_FAMILIES[p.family]} scaled proportionally from 1008 × 1408 px. "
        f"Title {p.title_size}px weight {p.weight}, {_CASE[p.title_case]}. "
        f"Type line {p.type_size}px semibold, rules {p.rules_size}px regular with {p.line_height:g}× leading, "
        f"stats {p.stats_size}px bold. Preserve source case outside the title. "
        "Keep standard mana glyphs (58px in costs, body scale inline). Italicize only reminder text, "
        f"flavor and ability words. For overflow expand the reading surface first, then reduce size by at most "
        f"{p.max_reduction}%. Do not print instructions or measurements."
    )


# Use explicit installed faces, with Pillow's built-in typeface on minimal hosts.
_FONTS = {"serif": ("georgia", "DejaVuSerif"), "sans": ("arial", "DejaVuSans"),
          "mono": ("cour", "DejaVuSansMono")}


def _font(p, size, bold=False):
    windows, portable = _FONTS[p.family]
    for name in (windows + ("b" if bold else "") + ".ttf", portable + ("-Bold" if bold else "") + ".ttf"):
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _title_runs(p, title):
    for token in re.findall(r"[a-z]+|[^a-z]+", title):
        small = p.title_case == "small_caps" and token.islower()
        yield token if p.title_case == "canonical" else token.upper(), _font(
            p, round(p.title_size * (.77 if small else 1)), p.weight >= 600
        )


@lru_cache(maxsize=32)
def reference_png(profile: TypographyProfile) -> bytes:
    """Generate the same neutral, deck-independent specimen for every face."""
    p = profile
    sheet = Image.new("RGB", (1008, 1408), "#152332")
    draw = ImageDraw.Draw(sheet)
    ink = "#fff6df"

    def line(y, text, size, bold=False):
        draw.text((64, y), text, font=_font(p, size, bold), fill=ink, anchor="ls")

    # One actual-size specimen, with nothing below the last gameplay field.
    x = 64
    for word, font in _title_runs(p, "Iron Vale"):
        draw.text((x, 126), word, font=font, fill=ink, anchor="ls",
                  stroke_width={400: 0, 500: 1, 600: 0, 700: 1, 800: 2}[p.weight], stroke_fill=ink)
        x += draw.textlength(word, font=font)
    stat = "2/2"
    font = _font(p, p.stats_size, True)
    # Font metrics include side bearings. Anchor the painted pixels so a
    # fallback face on another host cannot move the badge inward.
    mask = Image.new("L", (sheet.width, p.stats_size * 3))
    ImageDraw.Draw(mask).text((p.stats_size, p.stats_size), stat, font=font, fill=255)
    glyph = mask.crop(mask.getbbox())
    x = round(sheet.width * _STATS_RIGHT) - glyph.width
    y = round(sheet.height * _STATS_CENTER - glyph.height / 2)
    sheet.paste(ink, (x, y, x + glyph.width, y + glyph.height), glyph)
    draw.line((64, round(sheet.height * _STATS_CENTER), x - 28,
               round(sheet.height * _STATS_CENTER)), fill="#8094a7", width=2)
    pitch = round(p.rules_size * p.line_height)
    last = y - 48
    type_y = last - 2 * pitch - p.rules_size - 28
    line(type_y, "Creature — Elf", p.type_size, True)
    draw.line((64, type_y + 19, 944, type_y + 19), fill="#8094a7", width=2)
    for index, text in enumerate(("Draw a card.", "Each player gains", "two life.")):
        line(last - (2 - index) * pitch, text, p.rules_size)
    output = BytesIO()
    sheet.save(output, format="PNG")
    return output.getvalue()


@lru_cache(maxsize=1)
def _reader():
    return windows_portrait_reader()


def _title_band(image):
    """Estimate bright neutral ink on dark art. Never infer content or a pass from this."""
    crop = image.crop((0, 0, image.width, round(image.height * .21))).convert("RGB").resize((504, 148))
    r, g, b = crop.split()
    mask = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda v: 255 if v > 194 else 0)
    raw = mask.tobytes()
    counts = [row.count(255) for row in (raw[i:i+430] for i in range(16, len(raw), 504))]
    bands = []
    start = 0
    for y, count in enumerate(counts):
        if count < 7:
            if 10 <= y - start <= 52 and start > 0 and max(counts[start:y]) >= 30:
                bands.append((sum(counts[start:y]), (y - start) * 2))
            start = y + 1
    return max(bands)[1] if bands else None


def _ink_height(font, text):
    _, top, _, bottom = font.getbbox(text)
    return max(1, bottom - top)


def validate_typography(profile: TypographyProfile, png: bytes, face: PrintedCardFace,
                        display_name: str | None = None, *, reading: PortraitReading | None = None) -> dict:
    """Return a diagnostic for the candidate, separate from gameplay and transcript verification."""
    p = profile
    warnings = []
    measurements = {}
    result = {"mode": p.mode, "status": "unverified", "warnings": warnings, "measurements": measurements}
    title = display_name or face.name
    expected = title if p.title_case == "canonical" else title.upper()
    target = max(_ink_height(font, token) for token, font in _title_runs(p, title))
    tolerance = {"strict": .07, "balanced": .15, "expressive": .25}[p.mode]

    def check(label, height, nominal):
        key = label.replace(" ", "_")
        measurements[key + "_ink_px"] = round(height, 1)
        measurements[key + "_target_px"] = nominal
        if height > nominal * (1 + tolerance) or height < nominal * (1 - p.max_reduction / 100 - tolerance):
            warnings.append(f"Check {label} height. Measured about {height:.0f}px against {nominal}px target ink.")

    try:
        with Image.open(BytesIO(png)) as image:
            if image.width * image.height > 8_000_000:
                raise ValueError
            dims = image.size
            estimate = _title_band(image)
    except (OSError, ValueError, Image.DecompressionBombError):
        warnings.append("Cannot inspect the image. Verify the printed face manually.")
        return result
    if reading is None and (reader := _reader()) is not None:
        try:
            reading = reader(png)
        except PortraitVerificationUnavailable:
            pass
    if not reading or reading.png_sha256 != sha256(png).hexdigest() or reading.dimensions != dims:
        if estimate:
            check("title estimate", estimate, target)
        warnings.append("No matching local text scan. Check case, type and rules manually. Any title estimate may include artwork.")
        return result

    scale = 1408 / dims[1]
    lines = [(line.strip(), h * scale) for line, h in zip(reading.lines, reading.line_height)]
    for label, text, nominal in (("title", expected, target),
                                  ("type", face.type_line, _ink_height(_font(p, p.type_size, True), face.type_line))):
        if not text:
            continue
        matches = [(line, h) for line, h in lines if line.casefold().startswith(text.casefold()) and h > 0]
        if not matches:
            warnings.append(f"Check {label} manually. No matching measured line.")
            continue
        line, height = matches[0]
        check(label, height, nominal)
        if line[:len(text)] != text:
            warnings.append(f"Check {label} capitalization against the selected profile.")
    if p.title_case == "small_caps":
        warnings.append("Verify the relative heights of small capitals manually.")
    if face.rules:
        rules = " ".join(face.rules.split())
        samples = [(line, h) for line, h in lines if len(line) >= 8 and line.casefold() in rules.casefold() and h > 0
                   and line.casefold() not in (title.casefold(), face.type_line.casefold())]
        if samples:
            font = _font(p, p.rules_size)
            check("rules", median(h for _, h in samples), median(_ink_height(font, line) for line, _ in samples))
            if any(line not in rules for line, _ in samples):
                warnings.append("Check rules capitalization against the printed fields.")
        else:
            warnings.append("No measurable rules sample. Inspect body size and capitalization manually.")
    if face.power is not None and face.toughness is not None:
        stats = f"{face.power}/{face.toughness}"
        stat_lines = [i for i, (line, h) in enumerate(lines) if line.replace(" ", "") == stats and h > 0]
        if len(stat_lines) == 1:
            index = stat_lines[0]
            check("stats", lines[index][1], _ink_height(_font(p, p.stats_size, True), stats))
            if printed_layout(face) not in {"", "Token", "Vehicle", "Double-faced card", "Variable casting cost"}:
                warnings.append("Check stats in their dedicated panel for this layout.")
            elif index >= len(reading.line_y) or index >= len(reading.line_right):
                warnings.append("Verify bottom-right stat placement manually. No measured bounds.")
            else:
                center = (reading.line_y[index] + reading.line_height[index] / 2) / dims[1]
                edge = reading.line_right[index] / dims[0]
                measurements.update(stats_center_percent=round(center * 100, 2),
                                    stats_right_percent=round(edge * 100, 2))
                if abs(center - _STATS_CENTER) > .015:
                    warnings.append(f"Stats sit at {center:.1%} of card height. Target {_STATS_CENTER:.1%} from the top.")
                if abs(edge - _STATS_RIGHT) > .025:
                    warnings.append(f"Stats end at {edge:.1%} of card width. Target {_STATS_RIGHT:.1%} from the left.")
        else:
            warnings.append("Inspect power and toughness size manually. No isolated stat line.")
    elif face.loyalty is not None or face.defense is not None:
        warnings.append("Verify loyalty or defense lettering in its printed location.")
    result["status"] = "review" if warnings else "pass"
    return result
