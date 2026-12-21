"""Image-model prompts and alpha compositing for layered card drafts."""

from collections.abc import Callable
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .artwork_studio_direction import ArtworkDirection, StudioFocus, studio_edit_direction
from .deck_artwork_media import clean_artwork_png

LAYER_ROLES = ("illustration", "frame", "foreground", "composite")
_CANVAS = (1008, 1408)

_LAYER_SETTINGS = (
    "Use identical 63:88 portrait registration for each layer, with trim at the four image edges and "
    "no drop shadow around the card. Keep the top 14% free for title and mana. Reserve the bottom 26% "
    "for type, rules, and stats. Extend the reading surface or ornament to the bottom trim. "
    "Keep the lower-right area clear through 98% of card height. Do not add a blank footer. "
    "There must be no words, mana, watermarks, or set marks in this proof. "
)
_ALPHA = (
    "Set transparent_background to true. Return a transparent RGBA PNG with actual alpha; "
    "transparent areas must have zero alpha, not a painted checkerboard or a solid background. "
)


def _image_layer(raw: bytes, *, needs_alpha: bool, allow_empty: bool = False, registered: bool = False) -> bytes:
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
            image = source.convert("RGBA")
            if registered:
                image = image.resize(_CANVAS, Image.Resampling.LANCZOS)
            else:
                image = ImageOps.fit(image, _CANVAS, method=Image.Resampling.LANCZOS)
    return _save_png(image)


def _save_png(image: Image.Image) -> bytes:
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
    subject: str, direction: ArtworkDirection, notes: str,
    save_proof: Callable[[str, bytes], None],
) -> bytes:
    art_notes = direction.for_pass("Illustration", "Style blend", "Composition", "Overart effects", "Palette", "Lighting", "Surface")
    boundary = "the cut edge or an existing inset" if direction.borderless else "an existing side rail or inset"
    reading_areas = direction.for_pass("Rules panel", include_base=False) if direction.art_led_panel else ""
    art_prompt = (
        _LAYER_SETTINGS + "Paint only the full-bleed illustration, extending the real scene to trim. "
        "Make one legible focal subject. A place, object, or spell effect can be the entire subject. "
        + (f"Plan a crossing of {boundary} using something already present in the scene. " if direction.needs_foreground
           else "All requested effects stay within the illustrated scene behind the frame. ")
        +
        "Continue subdued background material behind the reading zones. With an attached printing, use its visual "
        "cues without copying its frame or text. "
        f"{direction.composition_guidance}\nSubject: {subject}\nIllustration direction: {art_notes}"
        f"\nQuiet artwork for reading areas: {reading_areas}\nCard notes: {notes}"
    )
    art_raw = edit(image=original, prompt=art_prompt) if original is not None else render(prompt=art_prompt)
    illustration = _image_layer(art_raw, needs_alpha=False)
    save_proof("illustration", illustration)

    frame = render_studio_frame(edit=edit, illustration=illustration, direction=direction, notes=notes)
    save_proof("frame", frame)

    framed = _composite(illustration, frame)
    guide = render_foreground(edit=edit, framed=framed, direction=direction, notes=notes)
    foreground = _reveal_source(illustration, frame, guide, rigid=direction.rigid_foreground)
    save_proof("foreground", foreground)

    composite = _composite(framed, foreground)
    save_proof("composite", composite)
    return composite


def render_studio_frame(
    *, edit: Callable[..., bytes], illustration: bytes, direction: ArtworkDirection, notes: str,
) -> bytes:
    geometry = ("Keep trim rail-free and supply only quiet printed surfaces. Leave the layer transparent if the "
                "illustration already supplies them. " if direction.borderless else "Keep the side rails narrow. ")
    art_led = direction.art_led_panel
    if art_led and direction.borderless:
        return _save_png(Image.new("RGBA", _CANVAS))
    if art_led:
        geometry += "Leave the lower artwork open through the rules area. Do not paint a separate paper text box. "
    notes_for_frame = direction.for_pass("Frame", "Rules panel", "Palette", include_base=not direction.parts)
    frame = _image_layer(edit(image=illustration, prompt=(
        _ALPHA + _LAYER_SETTINGS + "Generate the decorative frame and rules surface only. The illustration is a "
        "registration guide. Leave the entire art opening transparent and keep the printed zones clear. "
        + geometry + f"Frame and rules surface direction: {notes_for_frame}\nCard notes: {notes}"
    )), needs_alpha=True, allow_empty=direction.borderless, registered=True)
    opacity = direction.glass_opacity
    return _respect_glass_panel(frame, opacity) if opacity is not None else frame

def render_foreground(
    *, edit: Callable[..., bytes], framed: bytes, direction: ArtworkDirection, notes: str,
) -> bytes:
    if not direction.needs_foreground:
        with BytesIO() as buffer:
            Image.new("RGBA", _CANVAS).save(buffer, format="PNG", optimize=True)
            return buffer.getvalue()
    boundary = "the cut edge or an existing inset" if direction.borderless else "an existing rail or inset"
    foreground_notes = direction.for_pass("Overart effects", include_base=not direction.parts, foreground_only=True)
    return _image_layer(edit(image=framed, prompt=(
        _ALPHA + _LAYER_SETTINGS + "The attached proof shows the real frame boundaries and existing light sources. "
        f"Use {boundary} only where the requested effect can connect to the scene. "
        "For each requested foreground effect, isolate its connected front part at the original coordinates. "
        "Include a short continuation along the exact same contour on the inside of the rail so the join is continuous. "
        "A sword must keep one taper, edge width, and angle across the entire crossing, with no gap at the rail. "
        "Keep rear effects inside the original illustration, and leave behind-frame sections transparent. "
        "The pixels will come from the original illustration. Return only a guide to the opaque parts of each source "
        "contour, at the same coordinates. Do not copy the frame, redraw the object, or terminate at the edge of a rail. "
        "For an explicit edit use the notes to add, reduce, or remove the affected foreground parts. "
        "Keep the printed zones and the rest of the image transparent. A genuinely empty layer is allowed. "
        f"Foreground direction: {foreground_notes}\nCard notes: {notes}"
    )), needs_alpha=True, allow_empty=True, registered=True)

def revise_studio_layers(
    *, edit: Callable[..., bytes], layers: dict[str, bytes], direction: ArtworkDirection, notes: str,
    focus: StudioFocus, save_proof: Callable[[str, bytes], None],
    placement: tuple[int, int, int] | None = None,
) -> bytes:
    illustration, frame, foreground = (layers[role] for role in ("illustration", "frame", "foreground"))
    instructions = studio_edit_direction(focus, direction) + "\nSpecific edit: " + notes
    if focus in {"style", "lighting", "composition", "effects"}:
        illustration = _image_layer(edit(image=illustration, prompt=(
            _LAYER_SETTINGS + "Edit only the illustration. Fit the whole scene to the existing portrait trim; "
            "leave out all frame elements and lettering. " + instructions
        )), needs_alpha=False, registered=True)
    elif focus == "frame":
        frame = render_studio_frame(edit=edit, illustration=illustration, direction=direction, notes=notes)
    save_proof("illustration", illustration)
    save_proof("frame", frame)
    framed = _composite(illustration, frame)
    if placement is not None:
        selected = _place_foreground(foreground, *placement)
        foreground = _reveal_source(
            illustration, frame, selected, expand=False, rigid=direction.rigid_foreground, solid_core=False,
        )
    elif focus != "lettering":
        reference = _composite(framed, foreground) if focus == "foreground" else framed
        guide = render_foreground(edit=edit, framed=reference, direction=direction,
                                  notes=notes if focus in {"foreground", "effects"} else "Retain the existing crossings.")
        foreground = _reveal_source(illustration, frame, guide, rigid=direction.rigid_foreground)
    save_proof("foreground", foreground)
    composite = _composite(framed, foreground)
    save_proof("composite", composite)
    return composite

def _rigid_highlight(art: Image.Image, mask: Image.Image) -> Image.Image:
    """Refine a bright, narrow source edge inside the guide when the contrast supports it."""
    luminance = art.convert("L")
    samples = luminance.histogram(mask.point(lambda value: 255 if value >= 64 else 0))
    total = sum(samples)
    if not total:
        return mask
    median, light = 0, 0
    count = 0
    for value, pixels in enumerate(samples):
        count += pixels
        if count * 2 < total:
            median = value
        if count * 10 >= total * 9:
            light = value
            break
    contrast = light - median
    if light < 160 or contrast < 65:
        return mask
    low = median + contrast * .30
    high = median + contrast * .66
    content = luminance.point(lambda value: round(max(0, min(1, (value - low) / (high - low))) * 255))
    ridge = ImageChops.multiply(mask, content)
    # Keep the real shadowed bevel adjacent to the highlight, inside the registered guide.
    edge = max(1, round(art.width * .002))
    return ImageChops.darker(mask, ridge.filter(ImageFilter.MaxFilter(2 * edge + 1)))


def _reveal_source(
    illustration: bytes, frame: bytes, guide: bytes, *, expand: bool = True, rigid: bool = False, solid_core: bool = True,
) -> bytes:
    """Lift registered illustration pixels through the frame, without a second painted edge."""
    with Image.open(BytesIO(illustration)) as art, Image.open(BytesIO(frame)) as border, \
            Image.open(BytesIO(guide)) as selection:
        overlay = art.convert("RGBA")
        # Carry the selection a few pixels beyond the AI mask's tip so the rail cannot leave a notch.
        alpha = selection.getchannel("A")
        expanded = alpha.filter(ImageFilter.MaxFilter(13)) if expand else alpha
        rail = border.getchannel("A").point(lambda value: 255 if value >= 16 else 0)
        mask = ImageChops.multiply(expanded, rail)
        width, height = mask.size
        mask.paste(0, (0, 0, width, round(height * .14)))
        mask.paste(0, (0, round(height * .74), width, height))
        if rigid:
            mask = _rigid_highlight(overlay, mask)
            if solid_core:
                # Solid metal hides the rail entirely. Keep fractional alpha only at its antialiased edge.
                mask = mask.point(lambda value: value if value <= 180 else min(255, round(180 + (value - 180) * 75 / 55)))
        overlay.putalpha(ImageChops.multiply(overlay.getchannel("A"), mask))
    return _save_png(overlay)


def _place_foreground(png: bytes, opacity: int, horizontal: int, vertical: int) -> bytes:
    with Image.open(BytesIO(png)) as source:
        layer = source.convert("RGBA")
    layer.putalpha(layer.getchannel("A").point(lambda alpha: (alpha * opacity + 50) // 100))
    width, height = layer.size
    left = round(width * horizontal / 100)
    top = round(height * vertical / 100)
    if bounds := layer.getchannel("A").getbbox():
        x0, y0, x1, y1 = bounds
        # Keep the actual reveal within the available artwork and print-safe region.
        left = max(-x0, min(left, width - x1))
        top = max(round(height * .14) - y0, min(top, round(height * .74) - y1))
    placed = Image.new("RGBA", layer.size)
    placed.paste(layer, (left, top))
    with BytesIO() as output:
        placed.save(output, format="PNG", optimize=True)
        return clean_artwork_png(output.getvalue())


def apply_registered_lettering(composite: bytes, ink: bytes) -> bytes:
    """Apply a text-only plate with the same bounds, as in the Overframe editor."""
    with Image.open(BytesIO(clean_artwork_png(ink))) as image, Image.open(BytesIO(composite)) as backing:
        if image.mode != "RGBA" or image.size != backing.size:
            raise ValueError("The lettering must be a transparent PNG at exactly the artwork proof's dimensions.")
        alpha = image.getchannel("A")
        width, height = alpha.size
        middle = alpha.crop((0, round(height * .14), width, round(height * .74)))
        if middle.getbbox() is not None:
            raise ValueError("Lettering must stay in the title and rules areas.")
        count = sum(alpha.histogram()[16:])
        if not 0 < count <= width * height * .2:
            raise ValueError("The lettering PNG must contain ink only, with no painted background.")
    return _composite(composite, ink)
