"""Compose the full-card request and attach the source, style, and lettering references."""
from . import artwork_type_policy as typography
from .artwork_studio_direction import ARTWORK_DIRECTION_PRIORITY
from .artwork_studio_layers import render_layered_card
from .artwork_template_management import deck_frame_reference
from .deck_artwork_media import PRINT_TRIM_PROMPT, portrait_prompt


def render_portrait(store, provider, generate_portrait, edit_portrait, original,
                    printed, direction, profile, name, flavor, reference, subject):
    prompt = (
        "Use the native image generation tool to return exactly one finished card PNG. "
        + PRINT_TRIM_PROMPT
        + "Use a flat, straight-on view, high text contrast, and no background outside the frame. "
        "Keep all the text inside the card trim, with the type, punctuation, numbers, and mana symbols readable. "
        "Style direction can guide the art, frame, and type treatment. The printed fields below are fixed.\n\n"
        + (ARTWORK_DIRECTION_PRIORITY + "\n\n" if direction.parts else "")
        + (direction.composition_guidance + "\n\n" if direction.composition_guidance else "")
        + portrait_prompt(printed, direction.for_pass(), name, borderless=direction.borderless,
                          flavor_text=flavor, integrated_lettering=direction.integrated_lettering)
    )
    if reference:
        prompt += "\nReference or franchise direction: " + reference
    if subject:
        prompt += "\nVisual direction: " + subject
    if original is not None:
        assert edit_portrait is not None
        if direction.creative_distance is None:
            prompt += (
                "\nUse the attached original Magic printing to identify the character and composition. "
                "Reimagine the illustration, frame, and lettering together as one complete new card face."
            )
        prompt += (
            "\nUse only the pinned game fields above. The source may include flavor text, a set mark, "
            "or credits outside those fields."
        )
        edit_pair = getattr(provider, "edit_template_card", None)
        example = deck_frame_reference(store, direction) if callable(edit_pair) else None
        if example:
            prompt += (
                "\nImage 1 supplies the subject according to creative distance. Image 2 is the fixed frame "
                "and material example. Match its band shapes, fills, ornament and "
                "finish. The typography specimen governs type scale, case and bottom alignment. Ignore its scene, words, symbols and stats."
            )
            rendered, attached = typography.render(edit_pair, profile, prompt, image=original, style=example)
        else:
            rendered, attached = typography.render(edit_portrait, profile, prompt, image=original)
    else:
        rendered, attached = typography.render(generate_portrait, profile, prompt)
    return rendered, attached, prompt


def render_backing(store, deck, candidate, attempt, authorize, layers, generate_portrait, edit_portrait,
                   original, printed, name, direction, reference, subject):
    def authorized_render(**kwargs):
        authorize()
        return generate_portrait(**kwargs)

    def authorized_edit(**kwargs):
        authorize()
        return edit_portrait(**kwargs)

    if "composite" in layers:
        composite = store.studio_layer_image(deck, candidate, "composite")
    else:
        composite = render_layered_card(
            render=authorized_render, edit=authorized_edit, original=original,
            subject=f"{printed.name} ({printed.type_line})" + (f", reimagined as {name}" if name else ""),
            direction=direction,
            notes="\n".join(value for value in (reference, subject) if value),
            save_proof=lambda role, png: store.add_studio_layer(deck, candidate, attempt, role, png),
        )
    return composite
