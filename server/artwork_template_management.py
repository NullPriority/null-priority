"""Administrator settings and approval for artwork template gallery previews."""

from __future__ import annotations

import asyncio
from functools import partial
import json
import logging
from typing import Callable

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from quorune.card_printing import CardPrinting
from quorune.carddb import CardDatabase, PrintedCardFace

from . import artwork_type_policy as typography
from .artwork_recipe_library import ArtworkRecipeLibrary
from .artwork_recovery import DraftCheckpoint
from .artwork_studio_direction import ArtworkDirection
from .artwork_template_catalog import load_artwork_recipes, register_artwork_recipe_catalog
from .artwork_template_models import (
    Approval,
    CollectionApproval,
    DiscardCollection,
    DraftImage,
    DraftRecipeEdit,
    DraftRevision,
    GenerateTemplate,
    GenerateTemplates,
    Printing,
    Source,
    TemplateApproval,
    TemplateEdit,
    _CARD_NAME,
    _DIGEST,
    _ID,
    _INGREDIENT_GROUP,
    _NAME,
    _ORACLE,
    _PERMISSION,
    _PNG_LIMIT,
    _QUEUE_KEY,
    _RECIPE,
    _RUN_ID,
    _SCHEMA,
    _STYLE_PREVIEWS,
    _UUID,
    _VERSION,
    _approve_draft,
    _canonical_source,
    _changed,
    _discard_drafts,
    _failed_templates,
    _manager,
    _payload,
    _queue_status,
    _require_version,
    _store_draft,
    _style_reference as _style_reference_impl,
    _template_prompt,
    deck_frame_reference as _deck_frame_reference_impl,
)
from .artwork_template_routes import (
    _edit_settings,
    _register_template_images,
    _register_template_queue,
    _register_template_revisions,
)
from .artwork_typography import TypographyProfile
from .codex_artwork_auth import CodexArtworkPairing
from .deck_artwork import ArtworkStorageBusy, ArtworkStore
from .deck_artwork_faces import artwork_creation_fields
from .deck_artwork_media import MAX_ARTWORK_BYTES, clean_artwork_png, fit_generated_portrait
from .deck_artwork_queue import ArtworkRenderQueue, retry_storage, run_recipe_workers
from .permissions import has_permission
from .request_auth import RequestRuntime, _guest, _runtime, private_json as _private

_LOG = logging.getLogger(__name__)


def _style_reference(artwork: ArtworkStore, template: str, published: str | None) -> bytes | None:
    return _style_reference_impl(artwork, template, published, style_previews=_STYLE_PREVIEWS)


def deck_frame_reference(artwork: ArtworkStore, direction: ArtworkDirection) -> bytes | None:
    """Match saved briefs (including older ones without a preset ID) to one public example."""
    return _deck_frame_reference_impl(artwork, direction, style_previews=_STYLE_PREVIEWS)


def _draft_is_current(db, template: str, inputs: dict) -> bool:
    row = db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone()
    version, draft, published = (row["version"], row["draft"], row["published"]) if row else (0, None, None)
    return (version, draft, published) == (inputs["version"], inputs["prior_draft"], inputs["prior_published"])


def _settle_draft_item(
    library: ArtworkRecipeLibrary, run: str, lease: str, template: str,
    inputs: dict, result: tuple[bytes, dict] | None, outcome: str,
) -> str:
    with library.store.connection(write=True) as db:
        digest = None
        if not library.item_run_active(db, run, lease):
            state = "cancelled"
        elif not _draft_is_current(db, template, inputs):
            state = "superseded"
        elif result is None:
            state = outcome
        else:
            row = _require_version(db, template, inputs["version"])
            png, check = result
            digest = _store_draft(db, template, row, png, inputs["source"])
            db.execute("UPDATE art_gallery_templates SET draft_typography=? WHERE template=?",
                       (json.dumps(check), template))
            state = "ready"
        library.settle_item(db, run, lease, template, 0, digest, state)
        return state


async def _render_draft_item(
    request: Request, cards: CardDatabase, queue: ArtworkRenderQueue, library: ArtworkRecipeLibrary,
    edit_portrait: Callable[..., bytes], edit_styled_portrait: Callable[..., bytes] | None,
    claim: Callable[[str, dict], bool], template: str, inputs: dict, checkpoint: DraftCheckpoint,
) -> tuple[bytes, dict] | None:
    source = inputs["source"]
    oracle, face = source["oracle"], source["face"]
    fields = await run_in_threadpool(artwork_creation_fields, cards, oracle, face)
    printed = PrintedCardFace.from_view(fields)
    direction = ArtworkDirection.from_brief(inputs["recipe"])
    profile = (direction.typography or TypographyProfile()).resolved(direction.integrated_lettering)

    if not checkpoint.path.is_file():
        path, _ = await request.app.state.images.get(oracle, face=face, size="png",
                                                      printing=CardPrinting.from_dict(source["printing"]))

        def generate() -> bool:
            if not claim(template, inputs):
                return False
            with path.open("rb") as stream:
                original = clean_artwork_png(stream.read(MAX_ARTWORK_BYTES + 1), normalize_palette=True)
            style = _style_reference(library.store, template, inputs["prior_published"]) if edit_styled_portrait else None
            prompt = _template_prompt(printed, inputs["recipe"], has_style_reference=style is not None)
            if edit_styled_portrait and style:
                edited, attached = typography.render(edit_styled_portrait, profile, prompt, image=original, style=style)
            else:
                edited, attached = typography.render(edit_portrait, profile, prompt, image=original)
            checkpoint.save(edited, attached)
            return True

        if not await queue.run_provider(generate):
            return None

    def verify():
        if not claim(template, inputs):
            return None
        saved = checkpoint.read()
        if saved is None:
            raise OSError("Missing gallery checkpoint")
        edited, attached = saved
        png = fit_generated_portrait(edited)
        return png, typography.proof(profile, png, printed, None, attached=attached)

    return await queue.run_proof(verify)


async def _generate_drafts(
    request: Request, cards: CardDatabase, queue: ArtworkRenderQueue, library: ArtworkRecipeLibrary,
    run: str, lease: str, edit_portrait: Callable[..., bytes], authorize: Callable[[], None],
    edit_styled_portrait: Callable[..., bytes] | None,
) -> None:
    def claim(template, inputs) -> bool:
        authorize()
        with library.store.connection() as db:
            return library.item_run_active(db, run, lease) and _draft_is_current(db, template, inputs)

    completed = asyncio.Queue(maxsize=min(queue.workers, 8))

    async def persist():
        while (row := await completed.get()) is not None:
            template, inputs, result, outcome, checkpoint = row
            try:
                state = await queue.write(_settle_draft_item, library, run, lease, template, inputs, result, outcome)
                if state in {"ready", "superseded", "cancelled"}:
                    await run_in_threadpool(checkpoint.discard)
            except ArtworkStorageBusy:
                # Unsettled rows surface as interrupted. The exact retry can use the checkpoint.
                _LOG.warning("Draft persistence interrupted template=%s", template)
            except OSError:
                _LOG.warning("Draft checkpoint cleanup deferred template=%s", template)
            finally:
                completed.task_done()

    async def render_items() -> None:
        while True:
            try:
                item = await queue.write(library.next_face, _QUEUE_KEY, run, lease)
                if not item:
                    return
                _, template, _ = item
                inputs = json.loads(await retry_storage(partial(library.item_input, run, template)))
            except ArtworkStorageBusy:
                _LOG.warning("Gallery admission paused by storage contention")
                await asyncio.sleep(1)
                continue
            checkpoint = DraftCheckpoint(library.store.path, run, template, inputs)
            result, outcome = None, "failed"
            try:
                async def admit(_start: bool) -> bool:
                    return await retry_storage(partial(claim, template, inputs))

                result = await queue.admit(
                    partial(_render_draft_item, request, cards, queue, library, edit_portrait,
                            edit_styled_portrait, claim, template, inputs, checkpoint),
                    claim=admit,
                )
                await run_in_threadpool(authorize)
            except HTTPException:
                result = None
                await retry_storage(partial(library.stop, _QUEUE_KEY, cancel_waiting=True, expected=(run, lease)))
            except ArtworkStorageBusy:
                result, outcome = None, "interrupted"
            except Exception as exc:
                _LOG.warning("Template render failed template=%s error_type=%s", template, type(exc).__name__)
            if completed.full():
                queue.admission.congestion()
            await completed.put((template, inputs, result, outcome, checkpoint))

    async def drain_and_release():
        await completed.join()
        return await queue.write(library.release_if_idle, run, lease)

    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(persist())
            await run_recipe_workers(queue.workers, render_items, partial(library.renew, run, lease), drain_and_release)
            await completed.put(None)
    finally:
        await retry_storage(partial(library.release, run, lease))


def register_artwork_template_management(
    app: FastAPI, artwork: ArtworkStore, *, queue: ArtworkRenderQueue | None = None,
    edit_portrait: Callable[..., bytes] | None = None, pairing: CodexArtworkPairing | None = None,
    edit_styled_portrait: Callable[..., bytes] | None = None,
) -> None:
    library = ArtworkRecipeLibrary(artwork)
    with artwork.connection(write=True) as db:
        db.executescript(_SCHEMA)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(art_gallery_templates)")}
        for column in ("published_card", "draft_source", "draft_settings", "previous_published", "draft_typography"):
            if column not in columns:
                db.execute(f"ALTER TABLE art_gallery_templates ADD COLUMN {column} TEXT")

    public = APIRouter(prefix="/api/v1/artwork/templates")
    admin = APIRouter(prefix="/api/v1/admin/artwork/templates")

    def templates(private: bool) -> dict:
        with artwork.connection() as db:
            return {"templates": [_payload(row, private=private) for row in db.execute(
                "SELECT * FROM art_gallery_templates ORDER BY template"
            )]}

    @public.get("")
    def list_public_templates() -> JSONResponse:
        return JSONResponse(templates(False), headers={"Cache-Control": "no-cache"})

    @admin.get("")
    def list_managed_templates(request: Request, guest: dict = Depends(_guest),
                               runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        available = queue is not None and callable(edit_portrait)
        if available and pairing is not None:
            available = has_permission(runtime.store, guest["guest_id"], "deck.codex_artwork")
        return _private({"run": _queue_status(library), **templates(True), "generation_available": available})

    @admin.get("/showcase")
    def showcase_templates(request: Request, guest: dict = Depends(_guest),
                           runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        root = runtime.settings.proxy_showcase_dir
        if root is None:
            return _private({"templates": []})
        try:
            text = (root / "artwork-templates" / "recipes.js").read_text(encoding="utf-8").strip()
            rows = json.loads(text.removeprefix("window.templateGalleryRecipes = ").removesuffix(";"))
            identifiers = [row["id"] for row in rows]
            catalog = load_artwork_recipes(artwork.path.parent)
            if (not catalog or not identifiers or len(set(identifiers)) != len(identifiers)
                    or not set(identifiers) <= {preset.id for preset in catalog.presets}):
                raise ValueError
        except (KeyError, TypeError, OSError, ValueError) as exc:
            raise HTTPException(409, "Check the public showcase list against the current artwork catalog.") from exc
        return _private({"templates": identifiers})

    register_artwork_recipe_catalog(public, artwork.path.parent)
    _register_template_queue(admin, artwork, library, queue, edit_portrait, edit_styled_portrait, pairing, _generate_drafts)
    _register_template_revisions(admin, artwork, store_draft=lambda *args: _store_draft(*args))
    _register_template_images(public, admin, artwork)
    app.include_router(public)
    app.include_router(admin)
