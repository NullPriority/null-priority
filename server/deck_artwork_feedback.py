from __future__ import annotations

"""Render an authorized, image-bound artwork edit."""

from dataclasses import dataclass
import re
import struct
from typing import TYPE_CHECKING, Callable

from fastapi import HTTPException

from quorune.carddb import PrintedCardFace

from .artwork_studio_direction import ArtworkDirection, studio_edit_direction
from .artwork_studio_layers import revise_studio_layers
from . import artwork_type_policy as typography
from .deck_artwork import ArtworkDeck, ArtworkImage, ArtworkStore
from .deck_artwork_media import (
    FULL_CARD_KIND, PRINT_TRIM_PROMPT, PortraitLayoutMismatch, PortraitReader, PortraitVerificationUnavailable,
    clean_artwork_png, fit_generated_portrait, portrait_prompt, portrait_text_matches,
)
from .openai_artwork_provider import ArtworkGenerationDeclined
from .overart_template import amber_overart_template

if TYPE_CHECKING:
    from .deck_artwork_routes import FeedbackRequest


def _overart_blank_prompt(source: str, feedback: str, extend_beyond_trim: bool, already_extended: bool) -> str:
    instructions = {
        "printing": "Use the illustration within the attached standard card as the art to extend. Rebuild the card structure around that illustration and outpaint beyond its current picture window. Leave the original printed header, attribute, stars, set marks, rules and stats out of the new canvas.",
        "cropped": "Use the attached cropped illustration as the central art to extend. Outpaint beyond the crop. Build the frame and paper panel around it.",
        "blank": "Revise the attached overart blank. Keep its artwork, layout and lettering clearance wherever the visual edit below does not call for a change.",
    }
    foreground_scale = (
        "Scale the entire existing subject up uniformly about 25 percent relative to its conventional fit in the picture window. "
        "Keep its anatomy and relative proportions fixed. Let the larger silhouette deliberately eclipse the header or side rail. "
        if source != "blank" else "Preserve the current foreground scale unless the visual direction requests a change. "
    )
    finish = "Show only the finished blank with no surface or surrounding margin. "
    if already_extended:
        finish = "Preserve the existing extended art outside the inset physical card trim, without enlarging the canvas again. "
    elif extend_beyond_trim:
        finish = (
            "Outpaint the finished card to 110% of its original width and height overall. Center the old trim at 4.55% "
            "inside each edge of the new canvas, so the actual frame and rules panel are still in the old trim. Keep the "
            "source around that trim the same size relative to the trim. Continue the cropped subject and light streaks "
            "past the trim into the new outer area. Only the original card frame belongs inside the old trim. The added "
            "area must be illustrated extension, with no duplicate border, paper, black matte, or mockup. "
        )
    return (
        "Create one straight-on, edge-to-edge portrait card blank. The attached source is the edit target. "
        + PRINT_TRIM_PROMPT + instructions[source] + " The selected picture is the authority for the character. Keep its visible pose, "
        "anatomy, proportions, silhouette landmarks, ink, materials and palette. It should remain recognizable side by "
        "side with the original. Extend a clipped form only from its actual edge, following the existing centerline, "
        "perspective, taper and surface seams. Continue the scenery where the missing anatomy is ambiguous. "
        + foreground_scale + "Outpaint the surrounding scene. Bring at least one large recognizable part of the subject into the foreground so "
        "it physically covers part of the recessed picture molding and the visible copper-orange outer rail. Add another "
        "connected overlap at a different edge. The subject itself must break the frame. Let light or smaller forms support "
        "the main crossings. Use a sharp silhouette and local contact shadow to make the frame sit behind the art. "
        "The subject can cover part of the title band. Preserve a quiet area for lettering and exposed copper elsewhere. "
        "Keep a shallow embossed title strip behind the art at 4–10.5% of card height. On the left leave a clear "
        "lane about 3.5–4.5% of card height between its bottom bevel and the inner art window for the subtitle. "
        "The mana group uses the right end of that row. Put a wide cream rules field from 74% to 94% of card height. Keep its "
        "raised molding and corner mounts in front of the overart, including where the artwork crosses the panel. A faint "
        "foreground detail may continue over one corner of that paper as a translucent underprint beneath the future ink. "
        "Fade it into the paper as it enters the text area and keep that area pale. Put a fine horizontal separator at "
        "91% of card height and leave room below for stats. "
        "All lettering is added later. Leave zero letters, numbers, symbols, logos, badges, watermarks, or placeholder marks. "
        + finish + "Visual edit direction: " + feedback
    )

@dataclass(frozen=True, slots=True)
class FeedbackRender:
    store: ArtworkStore
    deck: ArtworkDeck
    body: FeedbackRequest
    source: ArtworkImage
    candidate: str
    attempt: int
    authorize: Callable[[], None]
    feedback: str
    theme: str
    reference: str
    original_kind: str
    kind: str
    overart_blank: bool
    backing_only: bool
    extended: bool
    adjustments: ArtworkDirection
    layer_sources: dict[str, bytes] | None
    printed: PrintedCardFace | None
    name: str | None
    manual_review: bool
    subject: str
    edit_illustration: Callable[..., bytes] | None
    edit_full_card: Callable[..., bytes] | None
    edit_with_template: Callable[..., bytes] | None
    read_portrait: PortraitReader | None

    def run(self) -> None:
        store, deck, body, source = self.store, self.deck, self.body, self.source
        candidate, attempt, authorize = self.candidate, self.attempt, self.authorize
        feedback, theme, reference = self.feedback, self.theme, self.reference
        original_kind, kind, overart_blank = self.original_kind, self.kind, self.overart_blank
        backing_only, extended = self.backing_only, self.extended
        adjustments, layer_sources, placement = self.adjustments, self.layer_sources, body.foreground_placement
        printed, name, manual_review = self.printed, self.name, self.manual_review
        edit_illustration, edit_full_card, edit_with_template = self.edit_illustration, self.edit_full_card, self.edit_with_template
        read_portrait = self.read_portrait
        png = None
        draft = None
        failure = "generation_failed"
        check = None
        text_check_warning = False
        try:
            authorize()
            if overart_blank:
                assert edit_full_card is not None and body.overart_source is not None
                prompt = _overart_blank_prompt(body.overart_source, feedback, extended, source.overart_bleed)
                if body.overart_source == "cropped" and edit_with_template is not None:
                    prompt += ("\nThe second image is the reusable Amber Overframe layout. Use its title and rules "
                               "geometry, matte copper, and raised paper lip. Subject, lighting, and color come from "
                               "the first image. Bring that original art across the template at selected edges.")
                    rendered = edit_with_template(image=source.png, template=amber_overart_template(), prompt=prompt)
                else:
                    rendered = edit_full_card(image=source.png, prompt=prompt)
                png = clean_artwork_png(rendered)
                width, height = struct.unpack_from(">II", png, 16)
                if width < 250 or height < 350 or not .63 <= width / height <= .80:
                    raise ValueError("The overart blank must use a portrait card canvas.")
            elif backing_only:
                assert edit_full_card is not None
                prompt = (
                    "Produce a text-free backing by editing the exact authorized attached card image. "
                    "Remove only the printed title and subtitle, mana and game symbols, type line, rules "
                    "and stats. Inpaint the continuous original illustration and paper where their ink "
                    "was visible. Preserve the composition, trim, title emboss, lightning, figure, wing "
                    "and frame with no repaint outside those small areas. Preserve the faint wing within "
                    "the rules paper and the panel dividers. Leave every type area blank for separate "
                    "transparent PNG overlays. Do not add lettering. " + feedback
                )
                png = clean_artwork_png(edit_full_card(image=source.png, prompt=prompt))
            elif kind == FULL_CARD_KIND:
                assert edit_full_card is not None and printed is not None and (manual_review or read_portrait is not None)
                if body.focus is not None:
                    edit_feedback = studio_edit_direction(body.focus, adjustments) + "\nSpecific edit: " + feedback
                else:
                    edit_feedback = feedback
                saved_direction = ArtworkDirection.from_brief(theme)
                creating_card = original_kind != FULL_CARD_KIND
                recipe_context = (
                    "Recipe context for the existing image. Use it to preserve the treatment outside the requested edit.\n"
                    + theme + "\n\n"
                ) if body.correction_recipe is not None and theme else ""
                prompt = (
                    "The attached PNG is the sole edit target. Preserve the supplied illustration and all "
                    "visual choices outside the requested changes. If the input is an illustration, build "
                    "a distinct complete card around it. Keep the visual subject central and use intentional "
                    "foreground overlap without obscuring the lettering. "
                    + PRINT_TRIM_PROMPT
                    + "Use clean edges and high title and rules contrast. Use artwork the owner "
                    "has permission to adapt.\n\nRequested visual edit: " + edit_feedback + "\n\n"
                    + recipe_context + portrait_prompt(
                        printed, saved_direction.for_pass() if creating_card else "", name,
                        allow_bracketed_type=bool(re.search(r"\bbracket(?:ed|s)?\b", feedback, re.I)),
                        overframe_title_band=body.layout == "overframe_title_band",
                        overframe_row_percent=body.overframe_row_percent or 12,
                        borderless=saved_direction.borderless, preserve_frame=not creating_card,
                        integrated_lettering=saved_direction.integrated_lettering,
                    )
                )
                if layer_sources is not None:
                    def authorized_edit(**kwargs) -> bytes:
                        authorize()
                        return edit_full_card(**kwargs)

                    failure = "layer_proof_failed"
                    result = revise_studio_layers(
                        edit=authorized_edit, layers=layer_sources, direction=adjustments, notes=feedback,
                        focus=body.focus,

                        placement=(placement.opacity, placement.horizontal, placement.vertical) if placement else None,
                        save_proof=lambda role, png: store.add_studio_layer(deck, candidate, attempt, role, png),
                    )
                    authorize()
                    store.finish_generation(deck, candidate, attempt, None,
                                            failure="lettering_required", draft_png=result)
                    return
                profile = typography.pinned(store, deck, candidate)
                result, attached = typography.render(edit_full_card, profile, prompt, image=source.png)
                draft = clean_artwork_png(result)
                authorize()
                failure = "text_check_failed"
                draft = fit_generated_portrait(draft)
                check = typography.proof(profile, draft, printed, name, attached=attached)
                text_check_warning = manual_review or not portrait_text_matches(draft, printed, read_portrait, name)
                png, draft = draft, None
            else:
                assert edit_illustration is not None
                png = clean_artwork_png(edit_illustration(image=source.png, feedback=feedback, theme=theme,
                                                         reference=reference, subject=self.subject))
            authorize()
        except HTTPException:
            png = draft = None
            failure = "generation_cancelled"
        except ArtworkGenerationDeclined:
            png = draft = None
            failure = "image_provider_declined"
        except TimeoutError:
            png = draft = None
            failure = "generation_timeout"
        except PortraitLayoutMismatch:
            failure = "portrait_out_of_ratio"
        except PortraitVerificationUnavailable:
            failure = "text_check_unavailable"
        except Exception:
            png = None
        store.finish_generation(deck, candidate, attempt, png, failure=failure, draft_png=draft,
                                text_check_warning=text_check_warning, typography_check=check)
