from __future__ import annotations

"""Card face views and shared printed artwork identity."""

from quorune.carddb import CardDatabase, PrintedCardFace

from .deck_artwork import ArtworkConflict, ArtworkImage, ArtworkNotFound, ArtworkPresentation
from .deck_artwork_media import (
    FULL_CARD_KIND, ArtworkPreviewWidth, artwork_pixels, portrait_face_digest, portrait_review_faces, portrait_shared_rules, printed_layout,
)


def _face_fields(cards: CardDatabase, oracle: str, face: int) -> dict:
    try:
        card = cards.by_oracle_id(oracle)
        fields = card.presentation_face(face)
        fields["layout"] = card.layout
        fields["related_faces"] = [card.presentation_face(index) for index in range(fields["count"]) if index != face]
        printed = PrintedCardFace.from_view(fields)
        fields["layout_name"] = printed_layout(printed)
        fields["shared_print"] = len(portrait_review_faces(printed)) > 1
        if shared_rules := portrait_shared_rules(printed):
            fields["shared_rules"] = shared_rules
        return fields
    except (KeyError, IndexError) as exc:
        raise ArtworkNotFound("This card face is unavailable.") from exc



def artwork_creation_fields(cards: CardDatabase, oracle: str, face: int) -> dict:
    fields = _face_fields(cards, oracle, face)
    if face != 0 and fields["layout"] == "flip" and fields["shared_print"]:
        return _face_fields(cards, oracle, 0)
    return fields


def apply_artwork_presentation(oracle: str, fields: dict, presentation: ArtworkPresentation) -> bool:
    if portrait_face_digest(oracle, PrintedCardFace.from_view(fields)) != presentation.face_digest:
        return False
    if presentation.kind == FULL_CARD_KIND:
        fields["artwork_kind"] = FULL_CARD_KIND
    if presentation.display_name:
        fields["display_name"] = presentation.display_name
    return True


def _artwork_image(cards: CardDatabase, image: ArtworkImage, *, preview: bool = False,
                   preview_width: ArtworkPreviewWidth = 976) -> dict:
    fields = _face_fields(cards, image.oracle, image.face)
    if image.presentation is not None:
        if not apply_artwork_presentation(image.oracle, fields, image.presentation):
            raise ArtworkConflict("The canonical face changed. Import and review this artwork again.")
    payload = {"card": fields, **artwork_pixels(image.png, preview, image.asset, width=preview_width), "image_sha256": image.asset}
    if fields.get("artwork_kind") != FULL_CARD_KIND:
        if image.frame is not None:
            payload["frame"] = image.frame.payload()
        if image.crop is not None:
            payload["crop"] = image.crop.payload()
    return payload
