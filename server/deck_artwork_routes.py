from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass, field
from hashlib import sha256
import hmac
from pathlib import Path
import re
from typing import Annotated, Callable, Literal, Protocol

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import Field, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from quorune.carddb import CardDatabase, CardRecord, PrintedCardFace
from quorune.deck import DeckDefinition

from .artwork_frames import ARTWORK_MAX_ZOOM, ARTWORK_MIN_ZOOM, ArtworkCrop
from .deck_artwork import (
    ARTWORK_REFERENCE_LIMIT, ARTWORK_TEXT_LIMIT, ARTWORK_THEME_LENGTH_LIMIT, ArtworkConflict, ArtworkDeck, ArtworkImage,
    ArtworkNotFound, ArtworkPresentation, ArtworkStore, checked_theme_brief,
)
from .deck_artwork_batch import DEFAULT_BATCH_REQUEST_LIMIT, BatchFace, DeckArtworkBatches, batch_faces
from .deck_artwork_direction_routes import register_artwork_direction_routes
from .deck_artwork_media import (
    DISPLAY_NAME_LIMIT, FULL_CARD_KIND, MAX_ARTWORK_BYTES, PortraitReader, PortraitVerificationUnavailable, checked_display_name,
    clean_artwork_png, portrait_face_digest, portrait_prompt, portrait_rules_symbols, verify_portrait, windows_portrait_reader,
)
from .deck_artwork_publication import (
    artwork_publication_status, public_artwork_faces, public_artwork_image, set_artwork_publication,
)
from .request_auth import COOKIE_NAME, RequestRuntime, StrictModel, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreNotFound


_ID = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
_DECK_REVISION = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_ORACLE = Annotated[str, StringConstraints(pattern=r"^[0-9a-f-]{36}$")]
_THEME_BRIEF = Annotated[str, StringConstraints(strip_whitespace=True, max_length=ARTWORK_THEME_LENGTH_LIMIT)]
_THEME_REFERENCE = Annotated[str, StringConstraints(strip_whitespace=True, max_length=ARTWORK_REFERENCE_LIMIT)]
_MAX_BASE64 = ((MAX_ARTWORK_BYTES + 2) // 3) * 4
_MAX_IMPORT_REQUEST = _MAX_BASE64 + 1024
_PAIRING_CODE = r"[A-Za-z0-9_-]{32,128}"
_PAIRING_COOKIE = f"{COOKIE_NAME}_codex_artwork"
_PAIRING_COOKIE_PATH = "/api/v1/me/decks"
_PAIRING_CONTEXT = b"quorune:codex-artwork:guest:v1\x00"
_PAIRING_REJECTION = "Connect this browser to Codex artwork first."


class ArtworkProvider(Protocol):
    def generate(self, *, theme: str, subject: str, reference: str = "") -> bytes:
        """Return original PNG art using only the approved prompt text."""
        ...


@dataclass(frozen=True, slots=True)
class CodexArtworkPairing:
    key: bytes = field(repr=False)

    @classmethod
    def from_file(cls, path: Path) -> CodexArtworkPairing:
        try:
            if not path.is_file():
                raise ValueError
            with path.open("rb") as source:
                raw = source.read(131)
            code = raw.rstrip(b"\r\n").decode("ascii")
            if len(raw) > 130 or not re.fullmatch(_PAIRING_CODE, code):
                raise ValueError
        except (OSError, ValueError):
            raise ValueError("QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE must contain a valid pairing code.") from None
        return cls(sha256(code.encode("ascii")).digest())

    def proof_for(self, guest_id: str) -> str:
        return hmac.digest(self.key, _PAIRING_CONTEXT + guest_id.encode("ascii"), "sha256").hex()

    def paired(self, request: Request, guest_id: str) -> bool:
        proof = request.cookies.get(_PAIRING_COOKIE, "")
        return (
            "authorization" not in request.headers and bool(re.fullmatch(r"[0-9a-f]{64}", proof))
            and hmac.compare_digest(proof, self.proof_for(guest_id))
        )

    async def authorize(self, request: Request, owned: OwnedArtworkDeck, *, secure: bool) -> JSONResponse:
        if "authorization" in request.headers:
            raise HTTPException(403, _PAIRING_REJECTION)
        body = await _read_pairing_request(request)
        owned.check_revision(body)
        if not hmac.compare_digest(self.key, sha256(body.code.encode("ascii")).digest()):
            raise HTTPException(403, "The Codex artwork pairing code is invalid.")
        response = _private({"connected": True})
        response.set_cookie(
            _PAIRING_COOKIE, self.proof_for(owned.key.owner), path=_PAIRING_COOKIE_PATH,
            httponly=True, secure=secure, samesite="strict",
        )
        return response


class ArtworkRuntime(RequestRuntime, Protocol):
    @property
    def card_db(self) -> CardDatabase: ...


class RevisionCheck(StrictModel):
    deck_revision: _DECK_REVISION


class CodexPairingRequest(RevisionCheck):
    code: Annotated[str, StringConstraints(min_length=32, max_length=128, pattern=rf"^{_PAIRING_CODE}$")]


async def _read_pairing_request(request: Request) -> CodexPairingRequest:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1024:
            raise HTTPException(413, "The Codex artwork pairing request exceeds the supported size.")
        raw.extend(chunk)
    # Keep the supplied code out of FastAPI's input-bearing validation response.
    try:
        return CodexPairingRequest.model_validate_json(bytes(raw))
    except ValidationError:
        raise HTTPException(422, "The Codex artwork pairing request is invalid.") from None


class ThemeRequest(RevisionCheck):
    theme: _THEME_BRIEF
    reference: _THEME_REFERENCE | None = None


class FaceRequest(RevisionCheck):
    oracle: _ORACLE
    face: int = Field(strict=True, ge=0, le=15)
    display_name: str | None = Field(default=None, max_length=DISPLAY_NAME_LIMIT)


class ImportRequest(FaceRequest):
    kind: Literal["illustration", "full_card"] = "illustration"
    png: str = Field(min_length=1, max_length=_MAX_BASE64)


class GenerateRequest(FaceRequest):
    subject: str = Field(default="", max_length=ARTWORK_TEXT_LIMIT)
    kind: Literal["illustration", "full_card"] = "illustration"


class IllustrationSourceRequest(FaceRequest):
    candidate: _ID | None = None
    revision: _ID | None = None
    image_sha256: _DECK_REVISION


class FeedbackRequest(IllustrationSourceRequest):
    feedback: str = Field(min_length=1, max_length=ARTWORK_THEME_LENGTH_LIMIT)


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
    display_name: str | None = Field(default=None, max_length=DISPLAY_NAME_LIMIT)
    mana_symbols: str = Field(default="", max_length=2048)
    rules_symbols: str = Field(default="", max_length=2048)


class CreateRevisionRequest(RevisionCheck):
    name: str = Field(min_length=1, max_length=80)
    candidates: list[_ID] = Field(max_length=512)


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
        choices: dict[str, CardRecord] = {}
        for name in dict.fromkeys(entry.name for entry in self.definition.entries):
            try:
                card = self.cards.lookup(name, fuzzy=False)
            except KeyError:
                continue
            choices.setdefault(card.oracle_id, card)
        return [
            {
                "oracle": card.oracle_id, "name": card.name,
                "faces": [str(face.get("name") or card.name) for face in card.faces] or [card.name],
            }
            for card in choices.values()
        ]

    def require_face(self, oracle: str, face: int) -> None:
        if not any(card["oracle"] == oracle and 0 <= face < len(card["faces"]) for card in self.face_choices()):
            raise ArtworkNotFound("This card face is outside the saved deck.")

    def check_revision(self, submitted: RevisionCheck) -> None:
        if submitted.deck_revision != self.key.digest:
            raise ArtworkConflict("The deck revision changed. Reopen the artwork workspace.")


def _face_fields(cards: CardDatabase, oracle: str, face: int) -> dict:
    try:
        return cards.by_oracle_id(oracle).presentation_face(face)
    except (KeyError, IndexError) as exc:
        raise ArtworkNotFound("This card face is unavailable.") from exc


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


def apply_artwork_presentation(oracle: str, fields: dict, presentation: ArtworkPresentation) -> bool:
    if portrait_face_digest(oracle, PrintedCardFace.from_view(fields)) != presentation.face_digest:
        return False
    if presentation.kind == FULL_CARD_KIND:
        fields["artwork_kind"] = FULL_CARD_KIND
    if presentation.display_name:
        fields["display_name"] = presentation.display_name
    return True


def _artwork_image(cards: CardDatabase, image: ArtworkImage) -> dict:
    fields = _face_fields(cards, image.oracle, image.face)
    payload = {"card": fields, "png": base64.b64encode(image.png).decode("ascii"), "image_sha256": image.asset}
    if image.presentation is not None:
        if not apply_artwork_presentation(image.oracle, fields, image.presentation):
            raise ArtworkConflict("The canonical face changed. Import and review this artwork again.")
    if fields.get("artwork_kind") != FULL_CARD_KIND:
        if image.frame is not None:
            payload["frame"] = image.frame.payload()
        if image.crop is not None:
            payload["crop"] = image.crop.payload()
    return payload


def _reviewed_exact_symbols(body: ReviewRequest, face: PrintedCardFace) -> bool:
    return (
        body.glyphs_confirmed
        and "".join(body.mana_symbols.split()) == face.mana_cost
        and "".join(body.rules_symbols.split()) == portrait_rules_symbols(face)
    )


def _private(payload: dict, *, status: int = 200) -> JSONResponse:
    return JSONResponse(payload, status_code=status, headers={"Cache-Control": "private, no-store"})


def _register_batch_routes(
    router: APIRouter, batches: DeckArtworkBatches, owned_deck: Callable[..., OwnedArtworkDeck],
    *, provider: ArtworkProvider | None, codex_pairing: CodexArtworkPairing | None,
) -> None:
    write = [Depends(_csrf)]
    provider_name = "codex" if codex_pairing is not None else "openai"

    def generator(request: Request, owned: OwnedArtworkDeck) -> ArtworkProvider:
        if codex_pairing is not None and not codex_pairing.paired(request, owned.key.owner):
            raise HTTPException(403, _PAIRING_REJECTION)
        if provider is None:
            raise ArtworkConflict("Artwork generation is unavailable.")
        return provider

    def queue_work(background: BackgroundTasks, deck: ArtworkDeck, lease: str, art: ArtworkProvider) -> None:
        # Only explicitly implemented adapter methods may interrupt one invocation.
        method = getattr(type(art), "generate_cancelable", None)
        cancelable = getattr(art, "generate_cancelable") if callable(method) else None
        reference_method = getattr(type(art), "generate_with_reference", None)
        with_reference = getattr(art, "generate_with_reference") if callable(reference_method) else None
        background.add_task(batches.work, deck, lease, art.generate, cancelable, with_reference)

    def workspace(owned: OwnedArtworkDeck) -> dict:
        plan, problem = None, None
        if owned.definition.commanders:
            try:
                plan = batch_faces(owned.cards, owned.definition)
            except ArtworkConflict as exc:
                problem = str(exc)
        result = batches.workspace(owned.key, plan, provider_name)
        if problem:
            result["plan_problem"] = problem
        return result

    def commander_display_name(
        owned: OwnedArtworkDeck, body: SampleBatchRequest | SampleTitleRequest, plan: list[BatchFace],
    ) -> str | None:
        return _display_name(body.display_name, _face_fields(owned.cards, plan[0].oracle, plan[0].face))

    @router.get("/batch")
    def read_batch(owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        return _private(workspace(owned))

    @router.post("/batch/sample", dependencies=write)
    def sample_batch(
        body: SampleBatchRequest, request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        owned.check_revision(body)
        if (body.theme is None) != (body.previous_sample is None) or (body.reference is not None and body.theme is None):
            raise HTTPException(422, "Preview the current commander sample to revise its theme.")
        art = generator(request, owned)
        if body.reference_image_sha256 is not None and not callable(getattr(type(art), "generate_with_reference", None)):
            raise ArtworkConflict("This artwork provider cannot use a reference image.")
        plan = batch_faces(owned.cards, owned.definition)
        lease = batches.sample(owned.key, plan, provider_name,
                               revised_theme=_theme_brief(body.theme) if body.theme is not None else None,
                               revised_reference=body.reference, previous_sample=body.previous_sample,
                               display_name=commander_display_name(owned, body, plan),
                               title_explicit="display_name" in body.model_fields_set,
                               reference_image_sha256=body.reference_image_sha256)
        queue_work(background, owned.key, lease, art)
        return _private(workspace(owned), status=202)

    @router.put("/batch/sample/title", dependencies=write)
    def update_sample_title(body: SampleTitleRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        plan = batch_faces(owned.cards, owned.definition)
        candidate = batches.update_sample_title(owned.key, plan, body.batch, body.sample,
                                               commander_display_name(owned, body, plan))
        return _private({"candidate": candidate, **workspace(owned)})

    @router.post("/batch/run", dependencies=write)
    def run_batch(
        body: BatchRequest, request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        owned.check_revision(body)
        art = generator(request, owned)
        lease = batches.resume(owned.key, batch_faces(owned.cards, owned.definition), provider_name, body.batch)
        queue_work(background, owned.key, lease, art)
        return _private(workspace(owned), status=202)

    @router.post("/batch/pause", dependencies=write)
    def pause_batch(body: BatchRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        batches.pause(owned.key, body.batch)
        return _private(workspace(owned))

    @router.post("/batch/cancel", dependencies=write)
    def cancel_batch(body: BatchRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        batches.cancel(owned.key, body.batch)
        return _private(workspace(owned))

    @router.put("/batch/edited-face", dependencies=write)
    def replace_batch_face(body: BatchFeedbackRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face)
        printed = PrintedCardFace.from_view(_face_fields(owned.cards, body.oracle, body.face))
        batches.adopt_edited_face(owned.key, body.batch, body.source, body.candidate, body.oracle, body.face,
                                 portrait_face_digest(body.oracle, printed))
        return _private(workspace(owned))

    @router.post("/batch/apply", dependencies=write)
    def apply_batch(body: ApplyBatchRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        name = body.name.strip()
        if not name:
            raise ArtworkConflict("Enter a name for the artwork revision.")
        revision = batches.apply(owned.key, batch_faces(owned.cards, owned.definition), body.batch, name)
        return _private({"revision": revision, **workspace(owned)})


def _register_generation_routes(
    router: APIRouter, store: ArtworkStore, owned_deck: Callable[..., OwnedArtworkDeck],
    *, provider: ArtworkProvider | None, codex_pairing: CodexArtworkPairing | None,
    read_portrait: PortraitReader | None,
    generate_portrait: Callable[..., bytes] | None,
) -> None:
    write = [Depends(_csrf)]

    def require_pairing(request: Request, owned: OwnedArtworkDeck) -> None:
        if codex_pairing is not None and not codex_pairing.paired(request, owned.key.owner):
            raise HTTPException(403, _PAIRING_REJECTION)

    def require_format(kind: str) -> None:
        if kind == FULL_CARD_KIND and (generate_portrait is None or read_portrait is None):
            raise ArtworkConflict("Complete card generation requires the Codex provider and local text check.")

    def generate(
        owned: OwnedArtworkDeck, generation: tuple[str, int, str, str, str],
        *, printed: PrintedCardFace, kind: str, name: str | None,
    ) -> JSONResponse:
        candidate, attempt, theme, reference, subject = generation
        assert provider is not None
        failure = "generation_failed"
        try:
            if kind == FULL_CARD_KIND:
                assert generate_portrait is not None and read_portrait is not None
                prompt = (
                    "Use the native image generation tool to return exactly one finished card PNG. "
                    "The canvas should have a 5:7 ratio, for example 1000 by 1400 pixels. "
                    "Use a flat, straight-on view, high text contrast, and no background outside the frame. "
                    "Keep all the text inside the frame, with the type, punctuation, numbers, and mana symbols readable. "
                    "Style direction can guide the art, frame, and type treatment. The printed fields below are fixed.\n\n"
                    + portrait_prompt(printed, theme, name)
                )
                if reference:
                    prompt += "\nReference or franchise direction: " + reference
                if subject:
                    prompt += "\nArt subject only: " + subject
                png = clean_artwork_png(generate_portrait(prompt=prompt))
                failure = "text_check_failed"
                verify_portrait(png, printed, read_portrait, name)
            else:
                kwargs = {"theme": theme, "subject": subject}
                if reference:
                    kwargs["reference"] = reference
                png = clean_artwork_png(provider.generate(**kwargs))
        except TimeoutError:
            png = None
            failure = "generation_timeout"
        except PortraitVerificationUnavailable:
            png = None
            failure = "text_check_unavailable"
        except Exception:
            # Provider details can contain private prompt text or credentials.
            png = None
        store.finish_generation(
            owned.key, candidate, attempt, png, failure=failure if kind == FULL_CARD_KIND else None,
        )
        result = {"candidate": candidate, "status": "ready" if png else "failed"}
        if png is None and kind == FULL_CARD_KIND:
            result["failure"] = failure
        return _private(result)

    @router.post("/candidates/generate", dependencies=write)
    def generate_candidate(
        body: GenerateRequest, request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        require_pairing(request, owned)
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face)
        if provider is None:
            raise ArtworkConflict("Generation is unavailable. You can import original artwork.")
        require_format(body.kind)
        fields = _face_fields(owned.cards, body.oracle, body.face)
        name = _display_name(body.display_name, fields)
        presentation = _presentation(body.oracle, fields, body.kind, name)
        generation = store.begin_generation(owned.key, body.oracle, body.face, body.subject.strip(),
                                            presentation=presentation)
        printed = PrintedCardFace.from_view(fields)
        if body.kind == FULL_CARD_KIND:
            background.add_task(generate, owned, generation, printed=printed, kind=body.kind, name=name)
            return _private({"candidate": generation[0], "status": "pending"}, status=202)
        return generate(owned, generation, printed=printed, kind=body.kind, name=name)

    @router.post("/candidates/{candidate}/retry", dependencies=write)
    def retry(
        candidate: _ID, body: RevisionCheck, request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        require_pairing(request, owned)
        owned.check_revision(body)
        if provider is None:
            raise ArtworkConflict("Generation is unavailable.")
        oracle, face, presentation = store.candidate_presentation(owned.key, candidate)
        owned.require_face(oracle, face)
        printed = PrintedCardFace.from_view(_face_fields(owned.cards, oracle, face))
        kind = presentation.kind if presentation else "illustration"
        name = presentation.display_name if presentation else None
        require_format(kind)
        if presentation and presentation.face_digest != portrait_face_digest(oracle, printed):
            raise ArtworkConflict("The card face details changed. Generate a new candidate.")
        generation = store.begin_generation(owned.key, "", 0, "", candidate=candidate)
        if kind == FULL_CARD_KIND:
            background.add_task(generate, owned, generation, printed=printed, kind=kind, name=name)
            return _private({"candidate": candidate, "status": "pending"}, status=202)
        return generate(owned, generation, printed=printed, kind=kind, name=name)

    @router.get("/candidates/{candidate}/status")
    def generation_status(candidate: _ID, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        return _private(store.generation_status(owned.key, candidate))


def _register_feedback_routes(
    router: APIRouter, store: ArtworkStore, owned_deck: Callable[..., OwnedArtworkDeck],
    *, edit_illustration: Callable[..., bytes] | None, codex_pairing: CodexArtworkPairing | None,
) -> None:
    def source_illustration(body: IllustrationSourceRequest, owned: OwnedArtworkDeck) -> tuple[ArtworkImage, dict, str]:
        if (body.candidate is None) == (body.revision is None):
            raise ArtworkConflict("Open the exact illustration you want to edit.")
        source = (store.image(owned.key, body.candidate) if body.candidate is not None else
                  store.image(owned.key, body.revision, face=(body.oracle, body.face)))
        if (source.oracle, source.face, source.asset) != (body.oracle, body.face, body.image_sha256):
            raise ArtworkConflict("The source image changed. Reopen its preview before editing it.")
        fields = _face_fields(owned.cards, body.oracle, body.face)
        digest = portrait_face_digest(body.oracle, PrintedCardFace.from_view(fields))
        presentation = source.presentation
        if presentation is not None and (presentation.kind != "illustration" or presentation.face_digest != digest):
            raise ArtworkConflict("Open a current illustration to request an image edit.")
        return source, fields, digest

    @router.post("/candidates/adjustment", dependencies=[Depends(_csrf)])
    def adjust_candidate(
        body: ArtworkAdjustmentRequest, owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face)
        source, fields, digest = source_illustration(body, owned)
        existing_name = source.presentation.display_name if source.presentation is not None else None
        name = _display_name(body.display_name, fields) if "display_name" in body.model_fields_set else existing_name
        crop = source.crop
        if "crop" in body.model_fields_set:
            crop = ArtworkCrop(**body.crop.model_dump()) if body.crop is not None else None
            if crop == ArtworkCrop():
                crop = None
        if (name, crop) == (existing_name, source.crop):
            raise ArtworkConflict("Change the title or illustration placement before saving.")
        presentation = ArtworkPresentation("illustration", digest, name)
        candidate = store.add_upload(
            owned.key, body.oracle, body.face, source.png, presentation=presentation, crop=crop, origin="adjustment",
        )
        return _private({"candidate": candidate}, status=201)

    @router.post("/candidates/feedback", dependencies=[Depends(_csrf)])
    def feedback_candidate(
        body: FeedbackRequest, request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        if codex_pairing is not None and not codex_pairing.paired(request, owned.key.owner):
            raise HTTPException(403, _PAIRING_REJECTION)
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face)
        feedback = body.feedback.strip()
        if not feedback:
            raise ArtworkConflict("Describe the change you want in the illustration.")
        if edit_illustration is None:
            raise ArtworkConflict("The artwork provider cannot edit illustrations.")
        source, fields, digest = source_illustration(body, owned)
        presentation = source.presentation
        candidate, attempt, theme, reference, _ = store.begin_generation(
            owned.key, body.oracle, body.face, feedback, presentation=presentation, feedback_face_digest=digest,
            crop=source.crop,
        )

        def generate_edit() -> None:
            failure = "generation_failed"
            try:
                png = clean_artwork_png(edit_illustration(image=source.png, feedback=feedback, theme=theme,
                                                         reference=reference, subject=fields["name"]))
            except TimeoutError:
                png = None
                failure = "generation_timeout"
            except Exception:
                png = None
            store.finish_generation(owned.key, candidate, attempt, png, failure=failure)

        background.add_task(generate_edit)
        return _private({"candidate": candidate, "status": "pending"}, status=202)

    @router.put("/selection/edited-face", dependencies=[Depends(_csrf)])
    def replace_selected_face(body: UseFeedbackRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face)
        printed = PrintedCardFace.from_view(_face_fields(owned.cards, body.oracle, body.face))
        revision = store.replace_selected_illustration(
            owned.key, body.source, body.candidate, body.oracle, body.face, portrait_face_digest(body.oracle, printed),
            f"Artwork update for {printed.name}"[:80],
        )
        return _private({"revision": revision})


def _register_publication_routes(
    app: FastAPI, router: APIRouter, owned_deck: Callable[..., OwnedArtworkDeck],
) -> None:
    @router.put("/publication", dependencies=[Depends(_csrf)])
    def change_publication(
        body: SelectRevisionRequest, owned: OwnedArtworkDeck = Depends(owned_deck),
        runtime: ArtworkRuntime = Depends(_runtime),
    ) -> JSONResponse:
        owned.check_revision(body)
        return _private({"publication": set_artwork_publication(runtime.store, owned.key, owned.cards, body.revision)})

    @app.get("/api/v1/public/decks/{deck_id}/artwork")
    def published_faces(deck_id: _ID, runtime: ArtworkRuntime = Depends(_runtime)) -> JSONResponse:
        return _private({"faces": public_artwork_faces(runtime.store, runtime.card_db, deck_id)})

    @app.get("/api/v1/public/decks/{deck_id}/artwork/{token}/faces/{oracle}/{face}/image")
    def published_image(
        deck_id: _ID, token: _ID, oracle: _ORACLE, face: int, runtime: ArtworkRuntime = Depends(_runtime),
    ) -> Response:
        png = public_artwork_image(runtime.store, runtime.card_db, deck_id, token, oracle, face)
        return Response(png, media_type="image/png", headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        })


def register_deck_artwork_routes(
    app: FastAPI, storage: Path, *, provider: ArtworkProvider | None = None,
    codex_pairing: CodexArtworkPairing | None = None, secure_cookies: bool = False,
    batch_request_limit: int = DEFAULT_BATCH_REQUEST_LIMIT,
) -> None:
    store = ArtworkStore(storage)
    batches = DeckArtworkBatches(store, request_limit=batch_request_limit)
    read_portrait = windows_portrait_reader()
    generate_portrait = getattr(provider, "generate_full_card", None)
    router = APIRouter(prefix="/api/v1/me/decks/{deck_id}/artwork")
    write = [Depends(_csrf)]

    def owned_deck(
        deck_id: _ID,
        guest: dict = Depends(_guest),
        runtime: ArtworkRuntime = Depends(_runtime),
    ) -> OwnedArtworkDeck:
        try:
            definition = runtime.store.saved_deck(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        return OwnedArtworkDeck(ArtworkDeck.from_deck(guest["guest_id"], deck_id, definition), definition, runtime.card_db)

    async def not_found(_request: Request, exc: ArtworkNotFound) -> JSONResponse:
        return _private({"detail": str(exc)}, status=404)

    async def conflict(_request: Request, exc: ArtworkConflict) -> JSONResponse:
        return _private({"detail": str(exc)}, status=409)

    app.add_exception_handler(ArtworkNotFound, not_found)
    app.add_exception_handler(ArtworkConflict, conflict)

    @router.get("")
    def read(
        request: Request, owned: OwnedArtworkDeck = Depends(owned_deck), runtime: ArtworkRuntime = Depends(_runtime),
    ) -> JSONResponse:
        data = store.read(owned.key)
        workspace = {
            **data, "cards": owned.face_choices(), "generation_available": provider is not None,
            "full_card_verification_available": read_portrait is not None,
            "full_card_generation_available": read_portrait is not None and generate_portrait is not None,
            "publication": artwork_publication_status(runtime.store, owned.key),
        }
        if codex_pairing is not None:
            paired = codex_pairing.paired(request, owned.key.owner)
            workspace.update(generation_provider="codex", codex_pairing_required=not paired,
                             generation_available=provider is not None and paired)
        elif provider is not None:
            workspace["generation_provider"] = "openai"
        workspace["editing_available"] = workspace["generation_available"] and callable(getattr(provider, "edit_illustration", None))
        return _private(workspace)

    @router.post("/codex/authorize", dependencies=write)
    async def authorize_codex(request: Request, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        if codex_pairing is None:
            raise HTTPException(404, "Codex artwork is unavailable.")
        return await codex_pairing.authorize(request, owned, secure=secure_cookies)

    @router.get("/faces/{oracle}/{face}")
    def read_face(
        oracle: _ORACLE, face: int, display_name: Annotated[str | None, Query(max_length=DISPLAY_NAME_LIMIT)] = None,
        owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        owned.require_face(oracle, face)
        fields = _face_fields(owned.cards, oracle, face)
        prompt = portrait_prompt(PrintedCardFace.from_view(fields), store.read(owned.key)["theme"], _display_name(display_name, fields))
        return _private({"card": fields, "prompt": prompt})

    @router.put("/theme", dependencies=write)
    def save_theme(body: ThemeRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        store.theme(owned.key, _theme_brief(body.theme), reference=body.reference)
        return _private({"ok": True})

    @router.post("/candidates/import", dependencies=write)
    async def upload(request: Request, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > _MAX_IMPORT_REQUEST:
                raise HTTPException(413, "Choose a PNG image up to 5 MiB.")
            raw.extend(chunk)
        try:
            body = ImportRequest.model_validate_json(bytes(raw))
        except ValidationError as exc:
            raise HTTPException(422, "The artwork upload is invalid.") from exc

        def import_candidate() -> str:
            owned.check_revision(body)
            owned.require_face(body.oracle, body.face)
            try:
                png = clean_artwork_png(base64.b64decode(body.png, validate=True))
            except (ValueError, binascii.Error) as exc:
                raise HTTPException(422, "The artwork upload must be a supported PNG.") from exc
            fields = _face_fields(owned.cards, body.oracle, body.face)
            name = _display_name(body.display_name, fields)
            if body.kind == FULL_CARD_KIND:
                if read_portrait is None:
                    raise HTTPException(503, "Full-card text verification is unavailable on this server.")
                try:
                    verify_portrait(png, PrintedCardFace.from_view(fields), read_portrait, name)
                except PortraitVerificationUnavailable as exc:
                    raise HTTPException(503, str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
            presentation = _presentation(body.oracle, fields, body.kind, name)
            return store.add_upload(owned.key, body.oracle, body.face, png, presentation=presentation)

        return _private({"candidate": await run_in_threadpool(import_candidate)}, status=201)

    _register_generation_routes(
        router, store, owned_deck, provider=provider, codex_pairing=codex_pairing,
        read_portrait=read_portrait, generate_portrait=generate_portrait,
    )
    _register_batch_routes(router, batches, owned_deck, provider=provider, codex_pairing=codex_pairing)
    register_artwork_direction_routes(router, store, owned_deck)

    @router.put("/candidates/{candidate}/review", dependencies=write)
    def review(candidate: _ID, body: ReviewRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        attestation = None
        plain_face_digest = None
        if body.approved:
            oracle, face, presentation = store.candidate_presentation(owned.key, candidate)
            fields = _face_fields(owned.cards, oracle, face)
            printed = PrintedCardFace.from_view(fields)
            digest = portrait_face_digest(oracle, printed)
            if presentation is None:
                plain_face_digest = digest
            elif (body.image_sha256 and body.legibility_confirmed
                  and (presentation.kind != FULL_CARD_KIND or _reviewed_exact_symbols(body, printed))):
                attestation = body.image_sha256, digest, _display_name(body.display_name, fields)
        store.review(owned.key, candidate, body.approved, presentation_review=attestation,
                     plain_face_digest=plain_face_digest)
        return _private({"ok": True})

    @router.delete("/candidates/{candidate}", dependencies=write)
    def remove(candidate: _ID, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        store.remove(owned.key, candidate)
        return _private({"ok": True})

    @router.get("/candidates/{candidate}/image")
    def candidate_image(candidate: _ID, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        return _private(_artwork_image(owned.cards, store.image(owned.key, candidate)))

    @router.post("/revisions", dependencies=write)
    def create_revision(body: CreateRevisionRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        name = body.name.strip()
        if not name:
            raise ArtworkConflict("Name the artwork revision before saving.")
        return _private({"revision": store.create_revision(owned.key, name, body.candidates)}, status=201)

    @router.put("/selection", dependencies=write)
    def select_revision(body: SelectRevisionRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        store.select_revision(owned.key, body.revision)
        return _private({"ok": True})

    @router.get("/revisions/{revision}/faces/{oracle}/{face}/image")
    def revision_image(revision: _ID, oracle: _ORACLE, face: int, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.require_face(oracle, face)
        image = store.image(owned.key, revision, face=(oracle, face))
        return _private(_artwork_image(owned.cards, image))

    editor = getattr(provider, "edit_illustration", None)
    _register_feedback_routes(router, store, owned_deck, edit_illustration=editor if callable(editor) else None,
                              codex_pairing=codex_pairing)
    _register_publication_routes(app, router, owned_deck)
    app.include_router(router)
