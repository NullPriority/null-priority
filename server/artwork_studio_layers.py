"""Image-model prompts and alpha compositing for layered card drafts."""

from collections.abc import Callable
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageOps

from .artwork_studio_direction import ArtworkDirection
from .deck_artwork_media import PRINT_TRIM_PROMPT, clean_artwork_png

LAYER_ROLES = ("illustration", "frame", "foreground", "composite")
_CANVAS = (1008, 1408)

_LAYER_SETTINGS = (
    "Use identical 63:88 portrait registration for each layer, with trim at the four image edges and "
    "no drop shadow around the card. Keep the top 14% free for title and mana. Reserve the bottom 26% "
    "for type, rules, and stats. There must be no words, mana, watermarks, or set marks in this proof. "
)
_ALPHA = (
    "Set transparent_background to true. Return a transparent RGBA PNG with actual alpha; "
    "transparent areas must have zero alpha, not a painted checkerboard or a solid background. "
)


def _image_layer(raw: bytes, *, needs_alpha: bool, allow_empty: bool = False) -> bytes:
    png = clean_artwork_png(raw)
    with Image.open(BytesIO(png)) as source:
        empty = False
        if needs_alpha:
            if source.mode != "RGBA":
                raise ValueError("The generated layer does not contain real alpha.")
            histogram = source.getchannel("A").histogram()
            area = source.width * source.height
            visible = sum(histogram[16:])
            empty = allow_empty and not visible
            if not empty and (histogram[0] < area * .15 or not visible):
                raise ValueError("The generated layer is empty or obscures the illustration.")
        if empty:
            image = Image.new("RGBA", _CANVAS)
        else:
            if not .63 <= source.width / source.height <= .80:
                raise ValueError("The artwork proof has an incompatible canvas ratio.")
            image = ImageOps.fit(source.convert("RGBA"), _CANVAS, method=Image.Resampling.LANCZOS)
    with BytesIO() as buffer:
        image.save(buffer, format="PNG", optimize=True)
        return clean_artwork_png(buffer.getvalue())


def _respect_glass_panel(frame: bytes, opacity: int) -> bytes:
    """Correct an opaque fill only if a continuous bounded glass pane is identifiable."""
    with Image.open(BytesIO(frame)) as source:
        layer = source.convert("RGBA")
    width, height = layer.size
    top = round(height * .67)
    lower_panel = (0, top, width, height)
    sample = layer.crop(lower_panel)
    interior = (width // 2, round(height * .85) - top)
    if sample.getpixel(interior)[3] <= opacity + 8:
        return frame

    # Follow the generated material to its real boundaries. Never apply a rectangular fade.
    marker = (1, 253, 3)
    background = Image.new("RGB", sample.size, marker)
    for tolerance in (28, 20, 14):
        fill = sample.convert("RGB")
        ImageDraw.floodfill(fill, interior, marker, thresh=tolerance)
        red, green, blue = ImageChops.difference(fill, background).split()
        maximum = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        mask = maximum.point(lambda value: 0 if value else 255)
        bounds = mask.getbbox()
        if bounds is None:
            continue
        left, upper, right, bottom = bounds
        if (0 < left < right < width and 0 < upper < bottom < sample.height and right - left >= width * .65
                and mask.histogram()[255] >= sample.width * sample.height * .45):
            break
    else:
        return frame

    alpha = layer.getchannel("A")
    current = alpha.crop(lower_panel)
    cap = Image.new("L", sample.size, opacity)
    alpha.paste(ImageChops.darker(current, cap), (0, top), mask)
    layer.putalpha(alpha)
    with BytesIO() as buffer:
        layer.save(buffer, format="PNG", optimize=True)
        return clean_artwork_png(buffer.getvalue())


def _composite(backing: bytes, overlay: bytes) -> bytes:
    with Image.open(BytesIO(backing)) as base, Image.open(BytesIO(overlay)) as front:
        merged = Image.alpha_composite(base.convert("RGBA"), front.convert("RGBA"))
    with BytesIO() as buffer:
        merged.convert("RGB").save(buffer, format="PNG", optimize=True)
        return clean_artwork_png(buffer.getvalue())


def render_layered_card(
    *, render: Callable[..., bytes], edit: Callable[..., bytes], original: bytes | None,
    subject: str, direction: ArtworkDirection, notes: str, lettering: str,
    save_proof: Callable[[str, bytes], None],
) -> bytes:
    art_notes = direction.for_pass("Illustration", "Composition", "Overart effects", "Palette")
    frame_notes = direction.for_pass("Frame", "Rules panel", "Palette", include_base=not direction.parts)
    foreground_notes = direction.for_pass("Overart effects", include_base=not direction.parts)
    boundary = "the cut edge or an existing inset" if direction.borderless else "an existing side rail or inset"
    frame_geometry = (
        "Keep the outside trim rail-free. Supply only quiet surfaces or small details for the printed fields. "
        "If the picture supplies every reading surface, leave this layer transparent. "
        if direction.borderless else "Keep the side rails narrow. "
    )
    art_prompt = (
        _LAYER_SETTINGS + "Paint only the full-bleed illustration, extending the real scene to trim. "
        "Make one legible focal subject. A place, object, or spell effect can be the entire subject. "
        f"Plan a crossing of {boundary} using something already present in the scene. "
        "Continue subdued background material behind the reading zones. With an attached printing, use its visual "
        "cues without copying its frame or text. "
        f"Subject: {subject}\nIllustration direction: {art_notes}\nCard notes: {notes}"
    )
    art_raw = edit(image=original, prompt=art_prompt) if original is not None else render(prompt=art_prompt)
    illustration = _image_layer(art_raw, needs_alpha=False)
    save_proof("illustration", illustration)

    frame = _image_layer(edit(image=illustration, prompt=(
        _ALPHA + _LAYER_SETTINGS + "Generate the decorative frame and rules surface only. "
        "The attached illustration is a registration guide, and must remain fully transparent in the art window. "
        "Create a quiet, print-legible rules surface, honoring requested translucency in that panel only. "
        "Leave the art area transparent and keep the printed zones clear. "
        + frame_geometry + f"Frame and rules surface direction: {frame_notes}\nCard notes: {notes}"
    )), needs_alpha=True, allow_empty=direction.borderless)
    if (glass_opacity := direction.glass_opacity) is not None:
        frame = _respect_glass_panel(frame, glass_opacity)
    save_proof("frame", frame)

    framed = _composite(illustration, frame)
    foreground = _image_layer(edit(image=framed, prompt=(
        _ALPHA + _LAYER_SETTINGS + "The attached proof shows actual frame boundaries over the illustration. "
        f"Trace the existing object or effect to {boundary}. Isolate only its registered front-crossing segment. "
        "Match its exact shape, angle, lighting and position. Leave behind-frame segments transparent. "
        "Use one connected source; omit detached copies or fragments. Fade only at natural edges. "
        "All printed zones and the rest of the image must be transparent. "
        "If nothing genuinely crosses the boundary, return a fully transparent layer. "
        f"Foreground direction: {foreground_notes}\nCard notes: {notes}"
    )), needs_alpha=True, allow_empty=True)
    save_proof("foreground", foreground)

    composite = _composite(framed, foreground)
    save_proof("composite", composite)
    return letter_layered_card(edit=edit, composite=composite, lettering=lettering)


def letter_layered_card(*, edit: Callable[..., bytes], composite: bytes, lettering: str) -> bytes:
    return edit(image=composite, prompt=(
        "Finish the attached composed proof. Keep its exact portrait orientation and framing. The entire card must "
        "occupy one portrait PNG, 63:88 aspect ratio, flat to camera, with all four edges and every printed field visible. "
        "Keep the illustration, registered foreground overlaps, panel material and crop. Add the exact high-contrast "
        "printed fields below on the top plane. Honor the supplied rules surface and preserve only existing artwork "
        "beneath translucent panels. Do not introduce a new effect, title backing, or decoration in the text area. "
        "Do not redraw the character or the frame geometry. "
        + PRINT_TRIM_PROMPT + "\n" + lettering
    ))
