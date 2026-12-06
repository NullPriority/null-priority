"""Image-model prompts and alpha compositing for layered card drafts."""

from collections.abc import Callable
from io import BytesIO

from PIL import Image, ImageOps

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


def _image_layer(raw: bytes, *, needs_alpha: bool) -> bytes:
    png = clean_artwork_png(raw)
    with Image.open(BytesIO(png)) as source:
        if not .63 <= source.width / source.height <= .80:
            raise ValueError("The artwork proof has an incompatible canvas ratio.")
        if needs_alpha:
            if source.mode != "RGBA":
                raise ValueError("The generated layer does not contain real alpha.")
            histogram = source.getchannel("A").histogram()
            area = source.width * source.height
            if histogram[0] < area * .15 or sum(histogram[16:]) < area * .002:
                raise ValueError("The generated layer is empty or obscures the illustration.")
        image = ImageOps.fit(source.convert("RGBA"), _CANVAS, method=Image.Resampling.LANCZOS)
    with BytesIO() as buffer:
        image.save(buffer, format="PNG", optimize=True)
        return clean_artwork_png(buffer.getvalue())


def _composite(illustration: bytes, frame: bytes, foreground: bytes) -> bytes:
    with Image.open(BytesIO(illustration)) as base, Image.open(BytesIO(frame)) as border, \
            Image.open(BytesIO(foreground)) as overlap:
        merged = Image.alpha_composite(Image.alpha_composite(base, border), overlap)
    with BytesIO() as buffer:
        merged.convert("RGB").save(buffer, format="PNG", optimize=True)
        return clean_artwork_png(buffer.getvalue())


def render_layered_card(
    *, render: Callable[..., bytes], edit: Callable[..., bytes], original: bytes | None,
    subject: str, direction: str, lettering: str, save_proof: Callable[[str, bytes], None],
) -> bytes:
    art_prompt = (
        _LAYER_SETTINGS + "Paint only the full-bleed illustration, extending the real scene to trim. "
        "Use one strong, legible silhouette. Plan the best object or effect to cross a side frame. "
        "Leave the central text-safe area quiet. When a printing is attached, identify the figure and visual cues "
        "from its illustration and create the requested new interpretation without reproducing its frame or text. "
        f"Subject: {subject}\nDirection: {direction}"
    )
    art_raw = edit(image=original, prompt=art_prompt) if original is not None else render(prompt=art_prompt)
    illustration = _image_layer(art_raw, needs_alpha=False)
    save_proof("illustration", illustration)

    frame = _image_layer(edit(image=illustration, prompt=(
        _ALPHA + _LAYER_SETTINGS + "Generate the decorative frame and rules surface only. "
        "The attached illustration is a registration guide, and must remain fully transparent in the art window. "
        "Create a quiet, print-legible rules surface, honoring requested translucency in that panel only. "
        "Leave the window open, keep the side rails narrow and keep the printed zones clear. "
        f"Direction: {direction}"
    )), needs_alpha=True)
    save_proof("frame", frame)

    foreground = _image_layer(edit(image=illustration, prompt=(
        _ALPHA + _LAYER_SETTINGS + "Keep the illustration precisely registered. Isolate only one or two segments of "
        "the existing object or coherent effect that should cross in front of the side rails. "
        "Match their exact shape, angle, light and position. Leave other sections transparent so they can pass behind "
        "the frame and return on the other side. Fade an effect only at its natural edges. "
        "All letter and mana zones, most of the image, and the solid background must be transparent. "
        f"Direction: {direction}"
    )), needs_alpha=True)
    save_proof("foreground", foreground)

    composite = _composite(illustration, frame, foreground)
    save_proof("composite", composite)
    return letter_layered_card(edit=edit, composite=composite, lettering=lettering)


def letter_layered_card(*, edit: Callable[..., bytes], composite: bytes, lettering: str) -> bytes:
    return edit(image=composite, prompt=(
        "Finish the attached composed proof. Keep its exact portrait orientation and framing. The entire card must "
        "occupy one portrait PNG, 63:88 aspect ratio, flat to camera, with all four edges and every printed field visible. "
        "Keep the illustration, registered foreground overlaps, panel material and crop. Add the exact high-contrast "
        "printed fields below on the top plane. A lightly printed figure or effect beneath rules must remain faint and "
        "even in strength throughout the panel. A crossing must connect to one visible object or light source. "
        "Do not redraw the character or the frame geometry. "
        + PRINT_TRIM_PROMPT + "\n" + lettering
    ))
