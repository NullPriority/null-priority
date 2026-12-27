from __future__ import annotations

import asyncio
import base64
import binascii
from functools import partial
from hashlib import sha256
import logging
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from time import time
from typing import Annotated, Callable, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from quorune.carddb import PrintedCardFace

from .release_runtime import add_artwork_task
from . import artwork_type_policy as typography
from .artwork_typography import typography_prompt
from .artwork_recipe_library import register_recipe_library
from .artwork_frames import ArtworkCrop
from .artwork_studio_direction import ARTWORK_DIRECTION_PRIORITY, ArtworkDirection
from .artwork_studio_layers import LAYER_ROLES, apply_registered_lettering
from .codex_artwork_auth import CodexArtworkPairing, _codex_authorizer
from .deck_artwork import (
    ARTWORK_TEXT_LIMIT, ARTWORK_THEME_LENGTH_LIMIT, ArtworkCarry, ArtworkConflict, ArtworkDeck, ArtworkImage,
    ArtworkNotFound, ArtworkPresentation, ArtworkStorageBusy, ArtworkStore,
)
from .deck_artwork_batch import DEFAULT_BATCH_REQUEST_LIMIT, DeckArtworkBatches
from .deck_artwork_direction_routes import register_artwork_direction_routes
from .deck_artwork_generation_routes import (
    _generate_complete_candidate, _register_batch_routes,
    _register_recipe_generation_routes, _register_recipe_style_analysis,
)
from .artwork_portrait_render import render_backing, render_portrait
from .deck_artwork_feedback import FeedbackRender
from .deck_artwork_faces import _artwork_image, _face_fields, apply_artwork_presentation, artwork_creation_fields
from .deck_artwork_media import (
    DISPLAY_NAME_LIMIT, FULL_CARD_KIND, MAX_ARTWORK_BYTES, PortraitReader, artwork_preview_webp,
    PortraitLayoutMismatch, PortraitVerificationUnavailable, clean_artwork_png, fit_generated_portrait,
    portrait_face_digest, portrait_mana_symbols, portrait_prompt, portrait_rules_symbols,
    portrait_retry_canvas, portrait_size, portrait_text_matches,
    windows_portrait_reader,
)
from .deck_artwork_models import (
    ApplyBatchRequest, ApplyReadyArtworkRequest, ArtworkAdjustmentRequest, ArtworkCropInput,
    ArtworkProvider, ArtworkRuntime, ArtworkStyleRequest, BatchFeedbackRequest, BatchRequest,
    CreateRevisionRequest, DiscardDrafts, FaceRequest, FeedbackRequest, ForegroundPlacement,
    GenerateRequest, IllustrationSourceRequest, ImportRequest, KeepArtworkCandidate,
    OverartProofRows, OwnedArtworkDeck, QueueRecipeRequest, ReadyArtworkDraft,
    RecipeFace, RecipeSourcePrinting, RemoveUnusedArtwork, RestoreArtwork,
    ReviewedPortraitKey, ReviewedPortraitProof, ReviewRequest, RevisionCheck,
    SampleBatchRequest, SampleTitleRequest, SelectFaceArtworkRequest, SelectRevisionRequest,
    SourcePrinting, StudioLetteringRequest, ThemeRequest, TypographyRequest, UseFeedbackRequest,
    _DECK_REVISION, _ID, _MAX_BASE64, _MAX_IMPORT_REQUEST, _ORACLE, _THEME_BRIEF, _THEME_REFERENCE,
    _artwork_queue_limit, _display_name, _manual_text_review, _presentation, _source_printing,
    _theme_brief, load_reviewed_portrait_proofs,
)
from .deck_artwork_queue import ArtworkRenderQueue
from .deck_artwork_recovery import previous_artwork, recover_previous
from .deck_artwork_publication import (
    artwork_publication_status, public_artwork_faces, public_artwork_image, set_artwork_publication,
)
from .deck_tokens import artwork_deck_definition
from .openai_artwork_provider import ArtworkGenerationDeclined
from .permissions import has_permission
from .request_auth import (
    _csrf, _guest, _runtime, _translate_store_error,
    private_json as _private, private_no_store as _private_no_store,
)
from .store import StoreNotFound


def _reviewed_exact_symbols(body: ReviewRequest, face: PrintedCardFace) -> bool:
    return (
        body.glyphs_confirmed
        and "".join(body.mana_symbols.split()) == portrait_mana_symbols(face)
        and "".join(body.rules_symbols.split()) == portrait_rules_symbols(face)
    )


def _render_full_card_candidate(
    store: ArtworkStore, owned: OwnedArtworkDeck, candidate: str, attempt: int,
    direction: ArtworkDirection, flavor: str, reference: str, subject: str,
    *, printed: PrintedCardFace, name: str | None, authorize: Callable[[], None],
    provider: ArtworkProvider, read_portrait: PortraitReader | None,
    generate_portrait: Callable[..., bytes] | None, edit_portrait: Callable[..., bytes] | None,
    original: bytes | None,
) -> tuple[bytes | None, bytes | None, bool, dict | None, str]:
    profile = typography.pinned(store, owned.key, candidate)
    manual_review = _manual_text_review(printed, direction)
    assert generate_portrait is not None and (read_portrait is not None or manual_review)
    layers = store.studio_layers(owned.key, candidate)
    if layers is not None:
        assert edit_portrait is not None
        composite = render_backing(store, owned.key, candidate, attempt, authorize, layers,
                                   generate_portrait, edit_portrait, original, printed, name,
                                   direction, reference, subject)
        authorize()
        store.finish_generation(owned.key, candidate, attempt, None,
                                failure="lettering_required", draft_png=composite)
        return None, composite, False, None, "lettering_required"
    rendered, attached, prompt = render_portrait(
        store, provider, generate_portrait, edit_portrait, original, printed, direction,
        profile, name, flavor, reference, subject,
    )
    authorize()
    draft = clean_artwork_png(rendered)
    try:
        png = fit_generated_portrait(draft)
    except PortraitLayoutMismatch:
        correction = (
            "The previous image used the wrong canvas. Recompose the whole card at the specified dimensions. "
            + ("Keep the attached canvas size. Replace all gray margins by extending the artwork and "
               "reflowing the frame and text to the outer edges. " if edit_portrait else "")
            + "Preserve the complete card text and symbols.\n\n" + prompt
        )
        authorize()
        if edit_portrait:
            repaired, attached = typography.render(edit_portrait, profile, correction, image=portrait_retry_canvas(draft))
        else:
            repaired, attached = typography.render(generate_portrait, profile, correction)
        authorize()
        draft = clean_artwork_png(repaired)
        png = fit_generated_portrait(draft)
    reading = None

    def capture(image):
        nonlocal reading
        reading = read_portrait(image)
        return reading

    try:
        text_check_warning = manual_review or not (
            portrait_text_matches(png, printed, capture, name, flavor_text=flavor) if flavor
            else portrait_text_matches(png, printed, capture, name)
        )
    except PortraitVerificationUnavailable:
        text_check_warning = True
    check = typography.proof(profile, png, printed, name, attached=attached, reading=reading)
    text_check_warning = text_check_warning or typography.needs_review(check)
    return png, None, text_check_warning, check, "text_check_failed"


def _generate_candidate(
    store: ArtworkStore,
    owned: OwnedArtworkDeck, generation: tuple[str, int, str, str, str],
    *, printed: PrintedCardFace, kind: str, name: str | None, authorize: Callable[[], None],
    provider: ArtworkProvider | None, read_portrait: PortraitReader | None,
    generate_portrait: Callable[..., bytes] | None, edit_portrait: Callable[..., bytes] | None,
    original: bytes | None = None,
) -> JSONResponse:
    candidate, attempt, theme, reference, subject = generation
    assert provider is not None
    failure = "generation_failed"
    draft = None
    text_check_warning = False
    check = None
    try:
        authorize()
        direction = ArtworkDirection.from_brief(theme)
        flavor = store.studio_flavor(owned.key, candidate)
        if kind == FULL_CARD_KIND:
            failure = "layer_proof_failed" if store.studio_layers(owned.key, candidate) is not None else "text_check_failed"
            png, draft, text_check_warning, check, failure = _render_full_card_candidate(
                store, owned, candidate, attempt, direction, flavor, reference, subject,
                printed=printed, name=name, authorize=authorize, provider=provider,
                read_portrait=read_portrait, generate_portrait=generate_portrait,
                edit_portrait=edit_portrait, original=original,
            )
            if failure == "lettering_required":
                return _private({"candidate": candidate, "status": "failed", "failure": "lettering_required"})
        else:
            kwargs = {"theme": theme, "subject": subject or f"{printed.name} ({printed.type_line})"[:ARTWORK_TEXT_LIMIT]}
            if reference:
                kwargs["reference"] = reference
            png = clean_artwork_png(provider.generate(**kwargs))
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
        png = None
        failure = "portrait_out_of_ratio"
    except PortraitVerificationUnavailable:
        png = None
        failure = "text_check_unavailable"
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "Artwork render failed stage=%s error_type=%s candidate=%s", failure, type(exc).__name__, candidate,
        )
        png = None
    store.finish_generation(
        owned.key, candidate, attempt, png, failure=failure if kind == FULL_CARD_KIND else None,
        draft_png=draft, text_check_warning=text_check_warning, typography_check=check,
    )
    result = {"candidate": candidate, "status": "ready" if png else "failed"}
    if png and check:
        result["typography_check"] = check
    if png and text_check_warning:
        result["text_check_warning"] = True
    if png is None and kind == FULL_CARD_KIND:
        result["failure"] = failure
    return _private(result)


def _register_studio_proof_routes(
    router: APIRouter, store: ArtworkStore, owned_deck: Callable[..., OwnedArtworkDeck],
    *, read_portrait: PortraitReader | None,
) -> None:
    write = [Depends(_csrf)]

    @router.get("/candidates/{candidate}/lettering")
    def studio_lettering(candidate: _ID, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        theme, expected = store.studio_lettering_context(owned.key, candidate)
        image = store.image(owned.key, candidate)
        if image.asset != expected:
            raise ArtworkConflict("The artwork proof changed. Reopen it before adding lettering.")
        style = next((identifier for label, identifier, _ in ArtworkDirection.from_brief(theme).parts
                      if label == "Lettering"), "")
        layout = next((identifier for label, identifier, _ in ArtworkDirection.from_brief(theme).parts
                       if label == "Rules panel"), "")
        return _private({**_artwork_image(owned.cards, image), "lettering_style": style, "lettering_layout": layout,
                         "typography": typography.pinned(store, owned.key, candidate).model_dump(),
                         "flavor_text": store.studio_flavor(owned.key, candidate)})

    @router.put("/candidates/{candidate}/lettering", dependencies=write)
    async def finish_lettering(candidate: _ID, request: Request, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        incoming = bytearray()
        async for chunk in request.stream():
            if len(incoming) + len(chunk) > _MAX_IMPORT_REQUEST:
                raise HTTPException(413, "The lettering layer is too large.")
            incoming.extend(chunk)
        try:
            body = StudioLetteringRequest.model_validate_json(incoming)
        except ValidationError as exc:
            raise HTTPException(422, "Use the lettering PNG from this exact artwork proof.") from exc
        owned.check_revision(body)

        def apply() -> dict:
            theme, expected = store.studio_lettering_context(owned.key, candidate)
            image = store.image(owned.key, candidate)
            if image.asset != expected or body.image_sha256 != expected:
                raise ArtworkConflict("The artwork proof changed. Reopen it before adding lettering.")
            owned.require_face(image.oracle, image.face)
            printed = PrintedCardFace.from_view(_face_fields(owned.cards, image.oracle, image.face))
            name = image.presentation.display_name if image.presentation is not None else None
            try:
                ink = base64.b64decode(body.png, validate=True)
                result = apply_registered_lettering(image.png, ink)
                portrait_size(result)
                flavor = store.studio_flavor(owned.key, candidate)
                manual_review = _manual_text_review(printed, ArtworkDirection.from_brief(theme))
                warning = manual_review or read_portrait is None or not (
                    portrait_text_matches(result, printed, read_portrait, name, flavor_text=flavor)
                    if flavor else portrait_text_matches(result, printed, read_portrait, name)
                )
            except PortraitVerificationUnavailable:
                warning = True
            except (ValueError, binascii.Error) as exc:
                raise HTTPException(422, str(exc)) from exc
            check = typography.proof(typography.pinned(store, owned.key, candidate), result, printed, name)
            warning = warning or typography.needs_review(check)
            store.finish_studio_lettering(owned.key, candidate, expected, result, text_warning=warning, typography_check=check)
            return {"candidate": candidate, "status": "ready", "typography_check": check,
                    **({"text_check_warning": True} if warning else {})}

        return _private(await run_in_threadpool(apply))

    @router.get("/candidates/{candidate}/before")
    def before_image(candidate: _ID, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        png = store.studio_before_image(owned.key, candidate)
        return _private({"png": base64.b64encode(png).decode("ascii")})

    @router.get("/candidates/{candidate}/layers")
    def layer_index(candidate: _ID, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        proofs = store.studio_layers(owned.key, candidate) or ()
        return _private({"roles": [role for role in LAYER_ROLES if role in proofs]})

    @router.get("/candidates/{candidate}/layers/{role}")
    def layer_image(candidate: _ID, role: Literal["illustration", "frame", "foreground", "composite"],
                    owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        png = store.studio_layer_image(owned.key, candidate, role)
        return _private({"png": base64.b64encode(png).decode("ascii")})


async def _handle_generate_candidate(
    request: Request, background: BackgroundTasks, owned: OwnedArtworkDeck, runtime: ArtworkRuntime,
    store: ArtworkStore, *, provider: ArtworkProvider | None, codex_pairing: CodexArtworkPairing | None,
    edit_portrait: Callable[..., bytes] | None, require_format: Callable[[str, bool], None],
    dispatch: Callable,
) -> JSONResponse:
    authorize = _codex_authorizer(request, owned.key.owner, codex_pairing)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > _MAX_BASE64 + 12 * 1024:
            raise HTTPException(413, "The source image is too large.")
        raw.extend(chunk)
    try:
        body = GenerateRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(422, "Choose a saved card face and a supported artwork source.") from exc
    owned.check_revision(body)
    owned.require_face(body.oracle, body.face, body.copy_number)
    requested_face = body.face
    fields = artwork_creation_fields(owned.cards, body.oracle, requested_face)
    body = body.model_copy(update={"face": fields["index"]}) if fields["index"] != requested_face else body
    canonical = {"face": body.face} if body.face != requested_face else {}
    if body.submission_id:
        existing = store.generation_submission(owned.key, body.submission_id, body.oracle, body.face)
        if existing is not None:
            return _private({"candidate": body.submission_id, **existing, **canonical}, status=202)
    if provider is None:
        raise ArtworkConflict("Generation is unavailable. You can import original artwork.")
    source_options = (body.use_original_printing, body.source_printing, body.source_png, body.source_revision)
    if sum(bool(value) for value in source_options) > 1:
        raise ArtworkConflict("Choose one base image for this draft.")
    if any(source_options) and (body.kind != FULL_CARD_KIND or edit_portrait is None):
        raise ArtworkConflict("Starting from a printing requires a complete-card image-edit provider.")
    if body.layered and (body.kind != FULL_CARD_KIND or edit_portrait is None):
        raise ArtworkConflict("Layered generation requires complete-card generation and editing.")
    name = _display_name(body.display_name, fields)
    presentation = _presentation(body.oracle, fields, body.kind, name)
    direction = _theme_brief(body.art_direction) if body.art_direction is not None else store.read(owned.key)["theme"]
    printed = PrintedCardFace.from_view(fields)
    manual_review = _manual_text_review(printed, ArtworkDirection.from_brief(direction))
    require_format(body.kind, manual_review)
    if body.layered and manual_review:
        raise ArtworkConflict("Generate a complete draft to preserve this card's integrated lettering or printed layout.")
    source_png = None
    if body.source_png is not None:
        try:
            source_png = await run_in_threadpool(clean_artwork_png, base64.b64decode(body.source_png, validate=True))
        except (ValueError, binascii.Error) as exc:
            raise HTTPException(422, "Choose a supported PNG for the draft source.") from exc
    elif body.source_revision:
        try:
            source_png = store.image(owned.key, body.source_revision, face=(body.oracle, requested_face)).png
        except ArtworkNotFound:
            if fields.get("layout") != "flip":
                raise
            source_png = store.image(owned.key, body.source_revision, face=(body.oracle, 1 - requested_face)).png
    override = _source_printing(body.source_printing) if body.source_printing is not None else None
    limit = _artwork_queue_limit(runtime, owned.key.owner)
    try:
        generation = await run_in_threadpool(
            store.begin_generation, owned.key, body.oracle, body.face, body.subject.strip(), presentation=presentation,
            use_original_printing=body.use_original_printing, art_direction=direction, layered=body.layered,
            source_png=source_png, source_printing=override.to_dict() if override else None,
            copy_number=body.copy_number,
            flavor=" ".join(body.flavor_text.split()), submission_id=body.submission_id, pending_limit=limit, queued=True,
        )
    except ArtworkConflict:
        if body.submission_id:
            existing = store.generation_submission(owned.key, body.submission_id, body.oracle, body.face)
            if existing is not None:
                return _private({"candidate": body.submission_id, **existing, **canonical}, status=202)
        raise
    if body.kind == FULL_CARD_KIND or body.submission_id:
        add_artwork_task(background, dispatch, request, owned, generation, body.oracle, body.face, printed, body.kind, name, authorize)
        return _private({"candidate": generation[0], "status": "pending", "queue_state": "queued", **canonical}, status=202)
    result = await dispatch(request, owned, generation, body.oracle, body.face, printed, body.kind, name, authorize)
    return result or _private({"candidate": generation[0], **store.generation_status(owned.key, generation[0])})


def _register_generation_routes(
    router: APIRouter, store: ArtworkStore, owned_deck: Callable[..., OwnedArtworkDeck],
    *, provider: ArtworkProvider | None, codex_pairing: CodexArtworkPairing | None,
    read_portrait: PortraitReader | None,
    generate_portrait: Callable[..., bytes] | None, edit_portrait: Callable[..., bytes] | None,
    render_queue: ArtworkRenderQueue,
) -> None:
    write = [Depends(_csrf)]

    def require_format(kind: str, manual_review: bool) -> None:
        if kind == FULL_CARD_KIND and (generate_portrait is None or (read_portrait is None and not manual_review)):
            raise ArtworkConflict("Complete card generation requires the Codex provider and local text check.")

    generate = partial(
        _generate_candidate, store, provider=provider, read_portrait=read_portrait,
        generate_portrait=generate_portrait, edit_portrait=edit_portrait,
    )

    async def dispatch(request, owned, generation, oracle, face, printed, kind, name, authorize):
        async def render():
            if kind == FULL_CARD_KIND:
                await _generate_complete_candidate(store, edit_portrait, generate, render_queue, request, owned, generation,
                                                   oracle, face, printed, name, authorize)
                return None
            return await render_queue.run_provider(generate, owned, generation, printed=printed, kind=kind,
                                           name=name, authorize=authorize)

        return await render_queue.run(owned.key, *generation[:2], render)

    _register_recipe_generation_routes(
        router, store, owned_deck, provider=provider, codex_pairing=codex_pairing,
        require_format=require_format, edit_portrait=edit_portrait, dispatch=dispatch, render_workers=render_queue.workers,
    )
    _register_recipe_style_analysis(router, owned_deck, provider=provider, codex_pairing=codex_pairing)

    @router.post("/candidates/generate", dependencies=write)
    async def generate_candidate(
        request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck), runtime: ArtworkRuntime = Depends(_runtime),
    ) -> JSONResponse:
        return await _handle_generate_candidate(
            request, background, owned, runtime, store, provider=provider,
            codex_pairing=codex_pairing, edit_portrait=edit_portrait,
            require_format=require_format, dispatch=dispatch,
        )

    @router.post("/candidates/{candidate}/retry", dependencies=write)
    async def retry(
        candidate: _ID, body: RevisionCheck, request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck), runtime: ArtworkRuntime = Depends(_runtime),
    ) -> JSONResponse:
        authorize = _codex_authorizer(request, owned.key.owner, codex_pairing)
        owned.check_revision(body)
        if provider is None:
            raise ArtworkConflict("Generation is unavailable.")
        oracle, face, presentation = store.candidate_presentation(owned.key, candidate)
        owned.require_face(oracle, face)
        printed = PrintedCardFace.from_view(_face_fields(owned.cards, oracle, face))
        kind = presentation.kind if presentation else "illustration"
        name = presentation.display_name if presentation else None
        direction = ArtworkDirection.from_brief(store.candidate_theme(owned.key, candidate))
        require_format(kind, _manual_text_review(printed, direction))
        if store.studio_layers(owned.key, candidate) is not None and edit_portrait is None:
            raise ArtworkConflict("Layered generation requires complete-card editing.")
        if presentation and presentation.face_digest != portrait_face_digest(oracle, printed):
            raise ArtworkConflict("The card face details changed. Generate a new candidate.")
        generation = await run_in_threadpool(
            store.begin_generation, owned.key, "", 0, "", candidate=candidate,
            pending_limit=_artwork_queue_limit(runtime, owned.key.owner), queued=True,
        )
        if kind == FULL_CARD_KIND:
            add_artwork_task(background, dispatch, request, owned, generation, oracle, face, printed, kind, name, authorize)
            return _private({"candidate": candidate, "status": "pending", "queue_state": "queued"}, status=202)
        result = await dispatch(request, owned, generation, oracle, face, printed, kind, name, authorize)
        return result or _private({"candidate": candidate, **store.generation_status(owned.key, candidate)})

    @router.get("/candidates/{candidate}/status")
    def generation_status(candidate: _ID, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        # Keep polling compact and backward compatible. The owner workspace carries the proof.
        status = store.generation_status(owned.key, candidate)
        status.pop("typography_check", None)
        return _private(status)

    _register_studio_proof_routes(router, store, owned_deck, read_portrait=read_portrait)


def _artwork_edit_source(store: ArtworkStore, body: IllustrationSourceRequest, owned: OwnedArtworkDeck) -> tuple[ArtworkImage, dict, str]:
    if (body.candidate is None) == (body.revision is None):
        raise ArtworkConflict("Open the exact image you want to edit.")
    source = (store.image(owned.key, body.candidate) if body.candidate is not None else
              store.image(owned.key, body.revision, face=(body.oracle, body.face)))
    if (source.oracle, source.face, source.asset) != (body.oracle, body.face, body.image_sha256):
        raise ArtworkConflict("The source image changed. Reopen its preview before editing it.")
    fields = _face_fields(owned.cards, body.oracle, body.face)
    digest = portrait_face_digest(body.oracle, PrintedCardFace.from_view(fields))
    presentation = source.presentation
    if presentation is not None and presentation.face_digest != digest:
        raise ArtworkConflict("Open a current card face to request an image edit.")
    return source, fields, digest


def _register_adjustment_routes(
    router: APIRouter, store: ArtworkStore, owned_deck: Callable[..., OwnedArtworkDeck],
) -> None:
    @router.post("/candidates/adjustment", dependencies=[Depends(_csrf)])
    def adjust_candidate(
        body: ArtworkAdjustmentRequest, owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face)
        source, fields, digest = _artwork_edit_source(store, body, owned)
        if source.overart_blank or source.overart_source:
            raise ArtworkConflict("Use the Yu-Gi-Oh! overart workflow to change this image.")
        if source.presentation is not None and source.presentation.kind == FULL_CARD_KIND:
            raise ArtworkConflict("Use Codex feedback to change a complete card image.")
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

    @router.put("/selection/face", dependencies=[Depends(_csrf)])
    def select_face_artwork(body: SelectFaceArtworkRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face, body.copy_number)
        printed = PrintedCardFace.from_view(_face_fields(owned.cards, body.oracle, body.face))
        revision = store.replace_selected_face(
            owned.key, body.source, body.candidate, body.oracle, body.face, portrait_face_digest(body.oracle, printed),
            f"Artwork update for {printed.name}"[:80], copy_number=body.copy_number,
        )
        return _private({"revision": revision})


    @router.put("/selection/ready-drafts", dependencies=[Depends(_csrf)])
    def apply_ready_artwork(body: ApplyReadyArtworkRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        faces = {(card["oracle"], index) for card in owned.face_choices() for index in range(len(card["faces"]))}

        def face_review(oracle: str, index: int, theme: str) -> tuple[str, bool]:
            if (oracle, index) not in faces:
                raise ArtworkNotFound("This card face is outside the saved deck.")
            printed = PrintedCardFace.from_view(_face_fields(owned.cards, oracle, index))
            return portrait_face_digest(oracle, printed), _manual_text_review(printed, ArtworkDirection.from_brief(theme))

        reviewed = {row.candidate: row.reviewed_image_sha256 for row in body.candidates
                    if row.reviewed_image_sha256 is not None}
        return _private(store.apply_ready_faces(
            owned.key, body.source, [(row.candidate, row.attempt) for row in body.candidates], face_review,
            override_manual_review=body.override_manual_review, reviewed_images=reviewed or None,
        ))


def _feedback_format(
    body: FeedbackRequest, source: ArtworkImage, fields: dict, digest: str,
    *, edit_illustration: Callable[..., bytes] | None, edit_full_card: Callable[..., bytes] | None,
    read_portrait: PortraitReader | None, manual_review: bool,
) -> tuple[str, str, bool, bool, ArtworkPresentation | None, PrintedCardFace | None]:
    original = source.presentation
    printed = None
    original_kind = original.kind if original is not None else "illustration"
    overart_blank = body.layout == "yugioh_overart_blank"
    backing_only = overart_blank or body.layout == "text_free_backing"
    kind = "illustration" if backing_only else body.kind or original_kind
    if overart_blank != (body.overart_source is not None):
        raise ArtworkConflict("Choose the input format for the Yu-Gi-Oh! overart blank.")
    if body.overart_bleed and body.overart_source != "blank":
        raise ArtworkConflict("Review the overart blank before extending it beyond trim.")
    expected_source = "blank" if source.overart_blank else source.overart_source
    if expected_source is not None and body.overart_source != expected_source:
        raise ArtworkConflict("Open the matching overart source or blank before requesting the edit.")
    if body.overframe_row_percent is not None and body.layout != "overframe_title_band":
        raise ArtworkConflict("Row position is available with the Overframe title band.")
    if body.layout == "overframe_title_band" and kind != FULL_CARD_KIND:
        raise ArtworkConflict("The selected layout applies to complete cards.")
    if original_kind == FULL_CARD_KIND and kind != FULL_CARD_KIND and not backing_only:
        raise ArtworkConflict("A complete card edit must remain a complete card.")
    if backing_only:
        if edit_full_card is None:
            raise ArtworkConflict("Preparing a text-free backing requires Codex.")
        presentation = (ArtworkPresentation("illustration", digest, _display_name(body.display_name, fields))
                        if overart_blank else None)
    elif kind == FULL_CARD_KIND:
        if edit_full_card is None or (read_portrait is None and not manual_review):
            raise ArtworkConflict("Complete card edits require Codex and local text verification.")
        name = (_display_name(body.display_name, fields) if "display_name" in body.model_fields_set
                else original.display_name if original is not None else None)
        printed = PrintedCardFace.from_view(fields)
        presentation = ArtworkPresentation(FULL_CARD_KIND, digest, name)
    else:
        if edit_illustration is None:
            raise ArtworkConflict("The artwork provider cannot edit illustrations.")
        presentation = original
    if body.focus is not None and (
        body.layout is not None or original_kind != FULL_CARD_KIND or kind != FULL_CARD_KIND
    ):
        raise ArtworkConflict("Choose a complete-card draft for a studio adjustment.")
    if body.focus is None and body.art_direction is not None:
        raise ArtworkConflict("Choose an adjustment focus before applying a recipe.")
    return original_kind, kind, overart_blank, backing_only, presentation, printed


def _register_feedback_routes(
    router: APIRouter, store: ArtworkStore, owned_deck: Callable[..., OwnedArtworkDeck],
    *, edit_illustration: Callable[..., bytes] | None, edit_full_card: Callable[..., bytes] | None,
    read_portrait: PortraitReader | None, codex_pairing: CodexArtworkPairing | None,
    edit_with_template: Callable[..., bytes] | None, render_queue: ArtworkRenderQueue,
) -> None:
    @router.post("/candidates/feedback", dependencies=[Depends(_csrf)])
    def feedback_candidate(
        body: FeedbackRequest, request: Request, background: BackgroundTasks,
        owned: OwnedArtworkDeck = Depends(owned_deck), runtime: ArtworkRuntime = Depends(_runtime),
    ) -> JSONResponse:
        authorize = _codex_authorizer(request, owned.key.owner, codex_pairing)
        owned.check_revision(body)
        owned.require_face(body.oracle, body.face)
        feedback = body.feedback.strip()
        if not feedback:
            raise ArtworkConflict("Describe the change you want in the image.")
        source, fields, digest = _artwork_edit_source(store, body, owned)
        if body.candidate:
            source_theme = store.candidate_theme(owned.key, body.candidate)
        elif body.correction_recipe is not None:
            source_theme = store.applied_recipe(owned.key, source) or ""
        else:
            source_theme = store.read(owned.key)["theme"]
        revision_theme = _theme_brief(body.art_direction) if body.art_direction is not None else source_theme
        if body.correction_recipe is not None and not revision_theme:
            revision_theme = _theme_brief(body.correction_recipe)
        manual_review = _manual_text_review(PrintedCardFace.from_view(fields), ArtworkDirection.from_brief(revision_theme))
        original_kind, kind, overart_blank, backing_only, presentation, printed = _feedback_format(
            body, source, fields, digest, edit_illustration=edit_illustration,
            edit_full_card=edit_full_card, read_portrait=read_portrait, manual_review=manual_review,
        )
        name = presentation.display_name if presentation is not None else None
        placement = body.foreground_placement
        if placement is not None and body.focus != "foreground":
            raise ArtworkConflict("Place an existing foreground layer before adjusting its visibility.")
        adjustments = ArtworkDirection.from_brief(_theme_brief(body.art_direction or ""))
        layer_sources = None
        if body.focus is not None and body.candidate is not None and not manual_review:
            available = store.studio_layers(owned.key, body.candidate) or ()
            if {"illustration", "frame", "foreground"}.issubset(available):
                source_theme, layer_sources = store.studio_editable_layers(owned.key, body.candidate, source.asset)
                if body.focus != "lettering" or body.art_direction is None:
                    revision_theme = source_theme
        if body.focus == "foreground" and layer_sources is None:
            raise ArtworkConflict("Open a draft with image layers to adjust its foreground.")
        extended = overart_blank and (body.overart_bleed or source.overart_bleed)
        candidate, attempt, theme, reference, _ = store.begin_generation(
            owned.key, body.oracle, body.face, feedback, presentation=presentation, feedback_face_digest=digest,
            crop=None if kind == FULL_CARD_KIND or backing_only else source.crop, overart_blank=overart_blank,
            overart_bleed=extended, layered=layer_sources is not None,
            studio_adjustment=(body.focus, source.png) if body.focus is not None else None,
            art_direction=revision_theme, pending_limit=_artwork_queue_limit(runtime, owned.key.owner), queued=True,
            flavor=store.studio_flavor(owned.key, body.candidate) if body.candidate else "",
        )

        render = FeedbackRender(
            store=store, deck=owned.key, body=body, source=source, candidate=candidate, attempt=attempt,
            authorize=authorize, feedback=feedback, theme=theme, reference=reference, original_kind=original_kind,
            kind=kind, overart_blank=overart_blank, backing_only=backing_only, extended=extended,
            adjustments=adjustments, layer_sources=layer_sources, printed=printed, name=name,
            manual_review=manual_review, subject=fields["name"], edit_illustration=edit_illustration,
            edit_full_card=edit_full_card, edit_with_template=edit_with_template, read_portrait=read_portrait,
        )

        add_artwork_task(background, render_queue.run, owned.key, candidate, attempt, partial(render_queue.run_provider, render.run))
        return _private({"candidate": candidate, "status": "pending", "queue_state": "queued"}, status=202)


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
        deck_id: _ID, token: _ID, oracle: _ORACLE, face: int, request: Request, preview: bool = False,
        runtime: ArtworkRuntime = Depends(_runtime),
    ) -> Response:
        png = public_artwork_image(runtime.store, runtime.card_db, deck_id, token, oracle, face)
        preview = preview or request.headers.get("accept") == "image/webp"
        response = Response(
            artwork_preview_webp(png) if preview else png,
            media_type="image/webp" if preview else "image/png",
            headers={"X-Content-Type-Options": "nosniff", "Vary": "Accept"},
        )
        _private_no_store(response)
        return response


def _import_candidate_payload(
    store: ArtworkStore, owned: OwnedArtworkDeck, body: ImportRequest,
    *, read_portrait: PortraitReader | None, reviewed_portraits: frozenset[ReviewedPortraitKey],
) -> dict:
    owned.check_revision(body)
    owned.require_face(body.oracle, body.face)
    if body.overart_source is not None and body.kind != "illustration":
        raise ArtworkConflict("Import the Yu-Gi-Oh! source separately from the finished MTG card.")
    if body.lettering_rows is not None and body.lettered_from is None:
        raise ArtworkConflict("Choose the matching overart blank before verifying its lettering.")
    if body.lettered_from is not None:
        blank = store.image(owned.key, body.lettered_from)
        if body.kind != FULL_CARD_KIND or not blank.overart_blank or (blank.oracle, blank.face) != (body.oracle, body.face):
            raise ArtworkConflict("Apply lettering to the blank for this exact MTG face.")
    try:
        raw_png = base64.b64decode(body.png, validate=True)
        png = clean_artwork_png(raw_png)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "The artwork upload must be a supported PNG.") from exc
    fields = artwork_creation_fields(owned.cards, body.oracle, body.face)
    face = fields["index"]
    name = _display_name(body.display_name, fields)
    text_check_warning = False
    theme = ""
    if body.kind == FULL_CARD_KIND:
        printed = PrintedCardFace.from_view(fields)
        theme = _theme_brief(body.art_direction) if body.art_direction is not None else store.read(owned.key)["theme"]
        manual_review = _manual_text_review(printed, ArtworkDirection.from_brief(theme))
        proof = (owned.key.deck_id, owned.key.digest, body.oracle, face,
                 portrait_face_digest(body.oracle, printed), sha256(raw_png).hexdigest(), name)
        try:
            rows = body.lettering_rows
            if rows and rows.title_right - rows.title_left < 1:
                raise ValueError("Choose a valid title area before importing for text review.")
            if rows and rows.rules_top is not None and not rows.type_top < rows.rules_top <= rows.type_top + 5:
                raise ValueError("Place the rules below the type line before importing for text review.")
            if proof in reviewed_portraits:
                portrait_size(png)
            elif manual_review:
                portrait_size(png)
                text_check_warning = True
            elif read_portrait is None:
                raise HTTPException(503, "Full-card text verification is unavailable on this server.")
            else:
                text_check_warning = not portrait_text_matches(
                    png, printed, read_portrait, name,
                    review_isolated_mana=body.lettered_from is not None,
                    overart_rows=(rows.title_top, rows.type_top) if rows else None,
                    overart_title_columns=(rows.title_left, rows.title_right) if rows else None,
                    overart_rules_top=rows.rules_top if rows else None,
                    overart_subtitle=(rows.subtitle_left, rows.subtitle_center)
                    if rows and rows.subtitle_center is not None else None,
                )
        except PortraitVerificationUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    presentation = _presentation(body.oracle, fields, body.kind, name)
    candidate = store.add_upload(owned.key, body.oracle, face, png, presentation=presentation,
                                 overart_source=body.overart_source, text_check_warning=text_check_warning,
                                 art_direction=theme,
                                 reuse_exact=fields.get("layout") == "flip" and not (body.lettered_from or body.overart_source))
    canonical = {"face": face} if face != body.face else {}
    return {"candidate": candidate, **canonical, **({"text_check_warning": True} if text_check_warning else {})}


def _register_candidate_routes(
    router: APIRouter, store: ArtworkStore, owned_deck: Callable[..., OwnedArtworkDeck],
    *, read_portrait: PortraitReader | None, reviewed_portraits: frozenset[ReviewedPortraitKey],
) -> None:
    write = [Depends(_csrf)]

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
        return _private(await run_in_threadpool(
            _import_candidate_payload, store, owned, body,
            read_portrait=read_portrait, reviewed_portraits=reviewed_portraits,
        ), status=201)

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
                     plain_face_digest=plain_face_digest, accept_text_check_warning=body.accept_text_check_warning)
        return _private({"ok": True})

    @router.delete("/candidates/{candidate}", dependencies=write)
    def remove(candidate: _ID, draft_only: bool = False, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        store.remove(owned.key, candidate, draft_only=draft_only)
        return _private({"ok": True})

    @router.post("/candidates/discard-drafts", dependencies=write)
    def discard_card_drafts(body: DiscardDrafts, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        return _private({"discarded": store.discard_card_drafts(owned.key, set(body.candidates) if body.candidates else None)})

    @router.get("/candidates/{candidate}/image")
    def candidate_image(candidate: _ID, include_recipe: bool = False, preview: bool = False,
                        preview_width: Literal["488", "976"] = "976",
                        owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        payload = _artwork_image(owned.cards, store.image(owned.key, candidate), preview=preview,
                                 preview_width=488 if preview_width == "488" else 976)
        theme = store.candidate_theme(owned.key, candidate)
        direction = ArtworkDirection.from_brief(theme)
        if include_recipe:
            payload["recipe_sha256"] = sha256(theme.encode()).hexdigest()
        if payload["card"].get("artwork_kind") == FULL_CARD_KIND and _manual_text_review(
            PrintedCardFace.from_view(payload["card"]), direction,
        ):
            payload["card"]["manual_text_review"] = True
        return _private(payload)


def _register_storage_routes(router: APIRouter, store: ArtworkStore, owned_deck, write) -> None:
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
    def revision_image(revision: _ID, oracle: _ORACLE, face: int, include_recipe: bool = False, preview: bool = False,
                       preview_width: Literal["488", "976"] = "976",
                       copy_number: Annotated[int | None, Query(ge=1)] = None,
                       owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.require_face(oracle, face, copy_number)
        image = store.image(owned.key, revision, face=(oracle, face), copy_number=copy_number)
        payload = _artwork_image(owned.cards, image, preview=preview, preview_width=488 if preview_width == "488" else 976)
        if include_recipe:
            brief = store.applied_recipe(owned.key, image) or ""
            payload["recipe_sha256"] = sha256(brief.encode()).hexdigest()
            if brief and preview:
                payload["recipe_brief"] = brief
        return _private(payload)

    @router.get("/storage")
    def review_storage(owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        return _private(store.storage_review(owned.key))

    @router.post("/storage/remove-unused", dependencies=write)
    def remove_unused(body: RemoveUnusedArtwork, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        return _private({"removed": store.remove_unused_candidates(owned.key, body.candidates)})

    @router.put("/storage/candidates/{candidate}", dependencies=write)
    def keep_artwork_candidate(candidate: _ID, body: KeepArtworkCandidate,
                               owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        store.set_candidate_keep(owned.key, candidate, body.keep)
        return _private({"ok": True})

    @router.get("/storage/archive")
    def download_artwork_archive(guest: dict = Depends(_guest), owned: OwnedArtworkDeck = Depends(owned_deck)) -> FileResponse:
        with NamedTemporaryFile(suffix=".zip", prefix="null-priority-artwork-", delete=False) as stream:
            path = Path(stream.name)
        try:
            store.write_deck_archive(path, owned.key, guest["display_name"], owned.definition.name)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        response = FileResponse(
            path, media_type="application/zip", filename=f"deck-artwork-{owned.key.deck_id}.zip",
            background=BackgroundTask(path.unlink, missing_ok=True),
        )
        _private_no_store(response)
        return response


def _register_typography_routes(router: APIRouter, store: ArtworkStore, owned_deck, write) -> None:
    @router.get("/typography")
    def read_typography(owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        with store.connection() as db:
            profile = typography.current(db, owned.key)
        return _private(typography.view(profile))

    @router.post("/typography/preview", dependencies=write)
    def preview_typography(body: TypographyRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        return _private(typography.view(body.profile))

    @router.put("/typography", dependencies=write)
    def save_typography(body: TypographyRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        result = typography.view(body.profile)
        typography.save(store, owned.key, body.profile)
        return _private(result)


def _artwork_workspace_payload(
    store: ArtworkStore, storage: Path, owned: OwnedArtworkDeck, runtime: ArtworkRuntime,
    *, provider: ArtworkProvider | None, codex_pairing: CodexArtworkPairing | None,
    read_portrait: PortraitReader | None, reviewed_decks: set[tuple[str, str]],
    generate_portrait, edit_portrait,
) -> dict:
    data = store.read(owned.key, include_recipes=True)
    cards = owned.artwork_card_choices()
    represented = {index for card in cards for index in card["entry_indices"]}
    unresolved_tokens = [entry.name for index, entry in enumerate(owned.definition.entries)
                         if entry.board == "tokens" and index not in represented]
    workspace = {
        **data, "cards": cards, "unresolved_tokens": list(dict.fromkeys(unresolved_tokens)),
        "generation_available": provider is not None,
        "full_card_verification_available": read_portrait is not None or (owned.key.deck_id, owned.key.digest) in reviewed_decks,
        "full_card_generation_available": read_portrait is not None and generate_portrait is not None,
        "manual_card_generation_available": callable(generate_portrait),
        "parallel_artwork_limit": _artwork_queue_limit(runtime, owned.key.owner),
        "publication": artwork_publication_status(runtime.store, owned.key),
    }
    if codex_pairing is not None:
        allowed = bool(codex_pairing.key) and has_permission(runtime.store, owned.key.owner, "deck.codex_artwork")
        workspace.update(generation_provider="codex", generation_available=provider is not None and allowed)
    elif provider is not None:
        workspace["generation_provider"] = "openai"
    workspace["editing_available"] = workspace["generation_available"] and callable(getattr(provider, "edit_illustration", None))
    workspace["overart_editing_available"] = workspace["generation_available"] and callable(edit_portrait)
    workspace["full_card_editing_available"] = workspace["overart_editing_available"] and read_portrait is not None
    workspace["full_card_printing_reference_available"] = (
        workspace["full_card_editing_available"] and workspace["full_card_generation_available"]
    )
    workspace["style_analysis_available"] = workspace["generation_available"] and callable(getattr(provider, "analyze_artwork_style", None))
    # Recovery joins the library and its sibling artwork database. An
    # independent studio store must never read another store's revisions.
    if (not data["revisions"] and storage.resolve() == runtime.store.path.with_name("deck-artwork.sqlite3").resolve()
            and (prior := previous_artwork(runtime.store, owned.key))):
        workspace["previous_selection"] = prior.selected
    return workspace


async def _recover_previous_artwork(
    storage: Path, request: Request, owned: OwnedArtworkDeck, runtime: ArtworkRuntime, body: RestoreArtwork,
) -> dict:
    owned.check_revision(body)
    if storage.resolve() != runtime.store.path.with_name("deck-artwork.sqlite3").resolve():
        raise ArtworkConflict("Recovery requires the saved deck’s artwork store.")
    prior = await run_in_threadpool(previous_artwork, runtime.store, owned.key)
    if not prior or prior.selected != body.previous_selection:
        raise ArtworkConflict("The previous selection is unavailable. Reopen the artwork studio.")
    source = prior.definition
    images = getattr(request.app.state, "images", None)
    if images is not None:
        bulk = getattr(getattr(request.app.state, "data", None), "download_dir", None)
        source = await artwork_deck_definition(runtime.card_db, source, images, bulk)
    plan = await run_in_threadpool(ArtworkCarry.from_decks, prior.source.digest, prior.selected,
                                   runtime.card_db, source, owned.definition)
    return await run_in_threadpool(recover_previous, runtime.store, owned.key, plan)


def _read_face_prompt_payload(
    store: ArtworkStore, owned: OwnedArtworkDeck, oracle: str, face: int,
    display_name: str | None, art_direction: str | None,
) -> dict:
    owned.require_face(oracle, face)
    fields = _face_fields(owned.cards, oracle, face)
    theme = store.read(owned.key)["theme"] if art_direction is None else _theme_brief(art_direction)
    direction = ArtworkDirection.from_brief(theme)
    prompt = portrait_prompt(
        PrintedCardFace.from_view(fields), direction.for_pass(), _display_name(display_name, fields),
        borderless=direction.borderless, integrated_lettering=direction.integrated_lettering,
    )
    with store.connection() as db:
        profile = (direction.typography or typography.current(db, owned.key)).resolved(direction.integrated_lettering)
    prompt += "\n\n" + typography_prompt(profile)
    guidance = (ARTWORK_DIRECTION_PRIORITY if direction.parts else "", direction.composition_guidance)
    return {"card": fields, "prompt": "\n\n".join(filter(None, (*guidance, prompt)))}


def register_deck_artwork_routes(
    app: FastAPI, storage: Path, *, provider: ArtworkProvider | None = None,
    codex_pairing: CodexArtworkPairing | None = None,
    batch_request_limit: int = DEFAULT_BATCH_REQUEST_LIMIT,
    reviewed_portraits: frozenset[ReviewedPortraitKey] = frozenset(),
    render_workers: int = 2, render_queue: ArtworkRenderQueue | None = None,
) -> ArtworkStore:
    render_queue = render_queue or ArtworkRenderQueue(ArtworkStore(storage), workers=render_workers)
    store = render_queue.store
    batches = DeckArtworkBatches(store, request_limit=batch_request_limit)
    read_portrait = windows_portrait_reader()
    reviewed_decks = {(proof[0], proof[1]) for proof in reviewed_portraits}
    generate_portrait = getattr(provider, "generate_full_card", None)
    edit_portrait = getattr(provider, "edit_full_card", None)
    router = APIRouter(prefix="/api/v1/me/decks/{deck_id}/artwork")
    write = [Depends(_csrf)]

    async def owned_deck(
        deck_id: _ID, request: Request,
        guest: dict = Depends(_guest),
        runtime: ArtworkRuntime = Depends(_runtime),
    ) -> OwnedArtworkDeck:
        try:
            definition = await run_in_threadpool(runtime.store.saved_deck, guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        key = ArtworkDeck.from_deck(guest["guest_id"], deck_id, definition)
        images = getattr(request.app.state, "images", None)
        if images is not None:
            data = getattr(request.app.state, "data", None)
            definition = await artwork_deck_definition(runtime.card_db, definition, images, getattr(data, "download_dir", None))
        return OwnedArtworkDeck(key, definition, runtime.card_db)

    async def not_found(_request: Request, exc: ArtworkNotFound) -> JSONResponse:
        return _private({"detail": str(exc)}, status=404)

    async def conflict(_request: Request, exc: ArtworkConflict) -> JSONResponse:
        return _private({"detail": str(exc)}, status=409)

    async def storage_busy(_request: Request, exc: ArtworkStorageBusy) -> JSONResponse:
        response = JSONResponse({"detail": str(exc)}, status_code=503, headers={"Retry-After": "1"})
        _private_no_store(response)
        return response

    app.add_exception_handler(ArtworkNotFound, not_found)
    app.add_exception_handler(ArtworkConflict, conflict)
    app.add_exception_handler(ArtworkStorageBusy, storage_busy)

    @router.get("")
    def read(
        request: Request, owned: OwnedArtworkDeck = Depends(owned_deck), runtime: ArtworkRuntime = Depends(_runtime),
    ) -> JSONResponse:
        return _private(_artwork_workspace_payload(
            store, storage, owned, runtime, provider=provider, codex_pairing=codex_pairing,
            read_portrait=read_portrait, reviewed_decks=reviewed_decks,
            generate_portrait=generate_portrait, edit_portrait=edit_portrait,
        ))

    @router.post("/recover-previous", dependencies=write)
    async def recover(
        body: RestoreArtwork, request: Request, owned: OwnedArtworkDeck = Depends(owned_deck),
        runtime: ArtworkRuntime = Depends(_runtime),
    ) -> JSONResponse:
        return _private(await _recover_previous_artwork(storage, request, owned, runtime, body))

    @router.get("/faces/{oracle}/{face}")
    def read_face(
        oracle: _ORACLE, face: int, display_name: Annotated[str | None, Query(max_length=DISPLAY_NAME_LIMIT)] = None,
        art_direction: Annotated[str | None, Query(max_length=ARTWORK_THEME_LENGTH_LIMIT)] = None,
        owned: OwnedArtworkDeck = Depends(owned_deck),
    ) -> JSONResponse:
        return _private(_read_face_prompt_payload(store, owned, oracle, face, display_name, art_direction))

    _register_typography_routes(router, store, owned_deck, write)

    @router.put("/theme", dependencies=write)
    def save_theme(body: ThemeRequest, owned: OwnedArtworkDeck = Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        store.theme(owned.key, _theme_brief(body.theme), reference=body.reference)
        return _private({"ok": True})

    _register_candidate_routes(router, store, owned_deck, read_portrait=read_portrait, reviewed_portraits=reviewed_portraits)
    _register_generation_routes(
        router, store, owned_deck, provider=provider, codex_pairing=codex_pairing, render_queue=render_queue,
        read_portrait=read_portrait, generate_portrait=generate_portrait, edit_portrait=edit_portrait if callable(edit_portrait) else None,
    )
    _register_batch_routes(router, batches, owned_deck, provider=provider, codex_pairing=codex_pairing)
    register_artwork_direction_routes(router, store, owned_deck)
    register_recipe_library(router, store, owned_deck)
    from .creator_templates import register_creator_templates
    register_creator_templates(app, router, store, owned_deck)

    _register_storage_routes(router, store, owned_deck, write)
    editor = getattr(provider, "edit_illustration", None)
    template_editor = getattr(provider, "edit_overart_with_template", None)
    _register_feedback_routes(router, store, owned_deck, edit_illustration=editor if callable(editor) else None,
                              edit_full_card=edit_portrait if callable(edit_portrait) else None,
                              read_portrait=read_portrait, codex_pairing=codex_pairing,
                              edit_with_template=template_editor if callable(template_editor) else None, render_queue=render_queue)
    _register_adjustment_routes(router, store, owned_deck)
    _register_publication_routes(app, router, owned_deck)
    app.include_router(router)
    return store


async def maintain_unused_artwork(store: ArtworkStore) -> None:
    from . import release_runtime
    while release_runtime.current is not None and release_runtime.current.artwork is None:
        await asyncio.sleep(1)
    while True:
        try:
            await asyncio.to_thread(store.sweep_unused, int(time()))
        except sqlite3.Error:
            logging.getLogger(__name__).exception("Artwork retention sweep failed")
        await asyncio.sleep(24 * 60 * 60)
