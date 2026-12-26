from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Protocol

from fastapi import HTTPException
from pydantic import Field, StringConstraints, TypeAdapter

from quorune.carddb import CardDatabase, PrintedCardFace
from quorune.card_printing import CardPrinting
from quorune.deck import DeckDefinition

from .artwork_frames import ARTWORK_MAX_ZOOM, ARTWORK_MIN_ZOOM
from .artwork_recipe_library import RecipeScope
from .artwork_studio_direction import ArtworkDirection, StudioFocus
from .artwork_typography import TypographyProfile
from .deck_artwork import (
    ARTWORK_REFERENCE_LIMIT, ARTWORK_TEXT_LIMIT, ARTWORK_THEME_LENGTH_LIMIT,
    ArtworkConflict, ArtworkDeck, ArtworkNotFound, ArtworkPresentation, checked_theme_brief,
)
from .deck_artwork_faces import _face_fields
from .deck_artwork_media import (
    DISPLAY_NAME_LIMIT, FULL_CARD_KIND, MAX_ARTWORK_BYTES,
    checked_display_name, portrait_face_digest, printed_layout,
)
from .deck_tokens import saved_deck_artwork_faces
from .permissions import has_permission
from .request_auth import HexId32, OracleUuid, RequestRuntime, RevisionCheck, Sha256Hex, StrictModel


_ID = HexId32
_DECK_REVISION = Sha256Hex
_ORACLE = OracleUuid
_THEME_BRIEF = Annotated[str, StringConstraints(strip_whitespace=True, max_length=ARTWORK_THEME_LENGTH_LIMIT)]
_THEME_REFERENCE = Annotated[str, StringConstraints(strip_whitespace=True, max_length=ARTWORK_REFERENCE_LIMIT)]
_MAX_BASE64 = ((MAX_ARTWORK_BYTES + 2) // 3) * 4
_MAX_IMPORT_REQUEST = _MAX_BASE64 + 1024


class ArtworkProvider(Protocol):
    def generate(self, *, theme: str, subject: str, reference: str = "") -> bytes:
        """Return original PNG art using only the approved prompt text."""
        ...


class ArtworkRuntime(RequestRuntime, Protocol):
    @property
    def card_db(self) -> CardDatabase: ...



class TypographyRequest(RevisionCheck):
    profile: TypographyProfile


class RestoreArtwork(RevisionCheck):
    previous_selection: _ID


class RemoveUnusedArtwork(RevisionCheck):
    candidates: list[_ID] = Field(min_length=1, max_length=200)


class KeepArtworkCandidate(RevisionCheck):
    keep: bool = Field(strict=True)


class ThemeRequest(RevisionCheck):
    theme: _THEME_BRIEF
    reference: _THEME_REFERENCE | None = None


class FaceRequest(RevisionCheck):
    oracle: _ORACLE
    face: int = Field(strict=True, ge=0, le=15)
    display_name: str | None = Field(default=None, max_length=DISPLAY_NAME_LIMIT)


ReviewedPortraitKey = tuple[str, str, str, int, str, str, str | None]


class ReviewedPortraitProof(StrictModel):
    deck: _ID
    deck_revision: _DECK_REVISION
    oracle: _ORACLE
    face: int = Field(strict=True, ge=0, le=15)
    face_digest: _DECK_REVISION
    image_sha256: _DECK_REVISION
    display_name: str | None = Field(max_length=DISPLAY_NAME_LIMIT)

    def key(self) -> ReviewedPortraitKey:
        return (self.deck, self.deck_revision, self.oracle, self.face,
                self.face_digest, self.image_sha256, self.display_name)


def load_reviewed_portrait_proofs(path: Path) -> frozenset[ReviewedPortraitKey]:
    """Load an operator-reviewed allowlist of exact finished card images."""
    with path.open("rb") as source:
        payload = source.read(512 * 1024 + 1)
    if len(payload) > 512 * 1024:
        raise ValueError("The reviewed artwork manifest exceeds 512 KiB.")
    records = TypeAdapter(list[ReviewedPortraitProof]).validate_json(payload)
    return frozenset(record.key() for record in records)


class OverartProofRows(StrictModel):
    title_top: float = Field(ge=.5, le=11)
    title_left: float = Field(default=5.5, ge=0, le=98)
    title_right: float = Field(default=86.5, ge=2, le=100)
    type_top: float = Field(ge=64, le=85)
    rules_top: float | None = Field(default=None, ge=65, le=89)
    subtitle_left: float = Field(default=7, ge=4.5, le=78)
    subtitle_center: float | None = Field(default=None, ge=8, le=25)


class ImportRequest(FaceRequest):
    kind: Literal["illustration", "full_card"] = "illustration"
    png: str = Field(min_length=1, max_length=_MAX_BASE64)
    overart_source: Literal["printing", "cropped"] | None = None
    lettered_from: _ID | None = None
    lettering_rows: OverartProofRows | None = None
    art_direction: _THEME_BRIEF | None = None


class ArtworkStyleRequest(RevisionCheck):
    png: str = Field(min_length=1, max_length=_MAX_BASE64)


class StudioLetteringRequest(RevisionCheck):
    image_sha256: _DECK_REVISION
    png: str = Field(min_length=1, max_length=_MAX_BASE64)


class SourcePrinting(StrictModel):
    set_code: str | None = Field(default=None, max_length=16)
    collector_number: str | None = Field(default=None, max_length=25)
    language: str | None = Field(default=None, max_length=12)
    scryfall_id: str | None = Field(default=None, max_length=36)


class RecipeSourcePrinting(StrictModel):
    copy_number: int | None = Field(default=None, ge=1, strict=True)
    oracle: _ORACLE
    face: int = Field(ge=0, le=15, strict=True)
    source_printing: SourcePrinting


class RecipeFace(StrictModel):
    copy_number: int | None = Field(default=None, ge=1, strict=True)
    oracle: _ORACLE
    face: int = Field(ge=0, le=15, strict=True)


class DiscardDrafts(RevisionCheck):
    candidates: list[_ID] | None = Field(default=None, min_length=1, max_length=2048)


class QueueRecipeRequest(RevisionCheck):
    missing_only: bool = Field(default=False, strict=True)
    faces: list[RecipeFace] | None = Field(default=None, min_length=1, max_length=512)
    preview_only: bool = Field(default=False, strict=True)
    scope: RecipeScope
    selected_recipe: _THEME_BRIEF | None = None
    source_printings: list[RecipeSourcePrinting] = Field(default_factory=list, max_length=512)


class GenerateRequest(FaceRequest):
    copy_number: int | None = Field(default=None, ge=1, strict=True)
    submission_id: _ID | None = None
    flavor_text: str = Field(default="", max_length=160)
    source_printing: SourcePrinting | None = None
    source_png: str | None = Field(default=None, min_length=1, max_length=_MAX_BASE64)
    source_revision: _ID | None = None
    art_direction: _THEME_BRIEF | None = None
    layered: bool = Field(default=False, strict=True)
    subject: str = Field(default="", max_length=ARTWORK_TEXT_LIMIT)
    kind: Literal["illustration", "full_card"] = "illustration"
    use_original_printing: bool = Field(default=False, strict=True)


class IllustrationSourceRequest(FaceRequest):
    candidate: _ID | None = None
    revision: _ID | None = None
    image_sha256: _DECK_REVISION


class ForegroundPlacement(StrictModel):
    opacity: int = Field(strict=True, ge=0, le=100)
    horizontal: int = Field(strict=True, ge=-10, le=10)
    vertical: int = Field(strict=True, ge=-10, le=10)


class FeedbackRequest(IllustrationSourceRequest):
    focus: StudioFocus | None = None
    foreground_placement: ForegroundPlacement | None = None
    art_direction: _THEME_BRIEF | None = None
    kind: Literal["illustration", "full_card"] | None = None
    layout: Literal["overframe_title_band", "text_free_backing", "yugioh_overart_blank"] | None = None
    overart_source: Literal["printing", "cropped", "blank"] | None = None
    overart_bleed: bool = Field(default=False, strict=True)
    overframe_row_percent: int | None = Field(default=None, strict=True, ge=8, le=25)
    feedback: str = Field(min_length=1, max_length=ARTWORK_THEME_LENGTH_LIMIT)
    correction_recipe: _THEME_BRIEF | None = None


class ArtworkCropInput(StrictModel):
    x: int = Field(strict=True, ge=0, le=100)
    y: int = Field(strict=True, ge=0, le=100)
    zoom: int = Field(strict=True, ge=ARTWORK_MIN_ZOOM, le=ARTWORK_MAX_ZOOM)


class ArtworkAdjustmentRequest(IllustrationSourceRequest):
    crop: ArtworkCropInput | None = None


class UseFeedbackRequest(FaceRequest):
    source: _ID
    candidate: _ID


class BatchFeedbackRequest(UseFeedbackRequest):
    batch: _ID


class ReviewRequest(RevisionCheck):
    approved: bool = Field(strict=True)
    image_sha256: _DECK_REVISION | None = None
    glyphs_confirmed: bool = Field(default=False, strict=True)
    legibility_confirmed: bool = Field(default=False, strict=True)
    accept_text_check_warning: bool = Field(default=False, strict=True)
    display_name: str | None = Field(default=None, max_length=DISPLAY_NAME_LIMIT)
    mana_symbols: str = Field(default="", max_length=2048)
    rules_symbols: str = Field(default="", max_length=2048)


class CreateRevisionRequest(RevisionCheck):
    name: str = Field(min_length=1, max_length=80)
    candidates: list[_ID] = Field(max_length=512)


class SelectFaceArtworkRequest(FaceRequest):
    source: _ID | None
    candidate: _ID | None
    copy_number: int | None = Field(default=None, ge=1, strict=True)


class ReadyArtworkDraft(StrictModel):
    reviewed_image_sha256: _DECK_REVISION | None = None
    candidate: _ID
    attempt: int = Field(ge=1, strict=True)


class ApplyReadyArtworkRequest(RevisionCheck):
    source: _ID | None
    candidates: list[ReadyArtworkDraft] = Field(min_length=1, max_length=512)
    override_manual_review: bool = Field(default=False, strict=True)


class SelectRevisionRequest(RevisionCheck):
    revision: _ID | None


class BatchRequest(RevisionCheck):
    batch: _ID


class SampleBatchRequest(RevisionCheck):
    theme: _THEME_BRIEF | None = None
    reference: _THEME_REFERENCE | None = None
    reference_image_sha256: _DECK_REVISION | None = None
    previous_sample: _ID | None = None
    display_name: str | None = Field(default=None, max_length=DISPLAY_NAME_LIMIT)


class SampleTitleRequest(BatchRequest):
    sample: _ID
    display_name: str | None = Field(max_length=DISPLAY_NAME_LIMIT)


class ApplyBatchRequest(BatchRequest):
    name: str = Field(min_length=1, max_length=80)


@dataclass(frozen=True, slots=True)
class OwnedArtworkDeck:
    key: ArtworkDeck
    definition: DeckDefinition
    cards: CardDatabase

    def face_choices(self) -> list[dict]:
        choices = saved_deck_artwork_faces(self.cards, self.definition.entries)
        for card in choices:
            card["copy_count"] = sum(self.definition.entries[i].quantity for i in card["entry_indices"])
        return choices

    def artwork_card_choices(self) -> list[dict]:
        choices = self.face_choices()
        commander_names = set(self.definition.commanders)
        for card in choices:
            indices = card.get("entry_indices") or []
            entries = [self.definition.entries[index] for index in indices]
            if entries and entries[0].printing:
                card["printing"] = entries[0].printing.to_dict()
            faces = [_face_fields(self.cards, card["oracle"], index) for index in range(len(card["faces"]))]
            card["type_lines"] = [face["type_line"] for face in faces]
            card["boards"] = list(dict.fromkeys(entry.board for entry in entries))
            card["mana_value"] = self.cards.by_oracle_id(card["oracle"]).mana_value
            card["layout_names"] = [face["layout_name"] for face in faces]
            if faces and faces[0]["shared_print"]:
                card["shared_print"] = True
            if card["name"] in commander_names or any(entry.board == "commander" for entry in entries):
                card["commander"] = True
        return choices

    def require_face(self, oracle: str, face: int, copy_number: int | None = None) -> None:
        card = next((choice for choice in self.face_choices() if choice["oracle"] == oracle), None)
        if card is None or not 0 <= face < len(card["faces"]):
            raise ArtworkNotFound("This card face is outside the saved deck.")
        if copy_number is not None:
            count = card["copy_count"]
            if count < 2 or not 1 <= copy_number <= count:
                raise ArtworkNotFound("This card copy is outside the saved deck.")

    def check_revision(self, submitted: RevisionCheck) -> None:
        if submitted.deck_revision != self.key.digest:
            raise ArtworkConflict("The deck revision changed. Reopen the artwork workspace.")


def _display_name(value: str | None, fields: dict) -> str | None:
    try:
        return checked_display_name(value, fields["name"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _theme_brief(value: str) -> str:
    try:
        return checked_theme_brief(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _presentation(oracle: str, fields: dict, kind: str, display_name: str | None) -> ArtworkPresentation | None:
    if kind == FULL_CARD_KIND or display_name is not None:
        return ArtworkPresentation(kind, portrait_face_digest(oracle, PrintedCardFace.from_view(fields)), display_name)
    return None


def _manual_text_review(face: PrintedCardFace, direction: ArtworkDirection) -> bool:
    return bool(printed_layout(face) or direction.integrated_lettering)


def _source_printing(value: SourcePrinting) -> CardPrinting:
    printing = CardPrinting.from_dict(value.model_dump(exclude_none=True))
    if printing is None or not (printing.scryfall_id or (printing.set_code and printing.collector_number)):
        raise ArtworkConflict("Choose a recognized base printing.")
    return printing


def _artwork_queue_limit(runtime: ArtworkRuntime, owner: str) -> int | None:
    return None if has_permission(runtime.store, owner, "deck.artwork_unlimited") else 5
