"""Administrator settings and approval for artwork template gallery previews."""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections import Counter
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
import logging
from pathlib import Path
from time import time
from typing import Annotated, Callable, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from PIL import Image
from pydantic import Field, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from quorune.card_printing import CardPrinting
from quorune.carddb import CardDatabase, PrintedCardFace

from . import artwork_type_policy as typography
from .artwork_typography import TypographyProfile
from .artwork_recovery import DraftCheckpoint
from .artwork_recipe_library import ArtworkRecipeLibrary
from .artwork_studio_direction import ARTWORK_DIRECTION_PRIORITY, ArtworkDirection
from .artwork_template_catalog import Integration, artwork_recipe_brief, load_artwork_recipes, register_artwork_recipe_catalog
from .codex_artwork_auth import CodexArtworkPairing, _codex_authorizer
from .deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkNotFound, ArtworkStorageBusy, ArtworkStore
from .deck_artwork_faces import artwork_creation_fields
from .deck_artwork_media import (
    MAX_ARTWORK_BYTES, artwork_pixels, artwork_preview_webp, clean_artwork_png, fit_generated_portrait,
    portrait_prompt, portrait_size,
)
from .deck_artwork_queue import ArtworkRenderQueue, retry_storage, run_recipe_workers
from .permissions import has_permission, require_live_permission
from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime

_PERMISSION = "artwork.manage_templates"
_ID = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
_DIGEST = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_UUID = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]
_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
_CARD_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_ORACLE = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(?:(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?$")]
_VERSION = Annotated[int, Field(ge=0)]
_RUN_ID = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
_INGREDIENT_GROUP = Literal["medium", "composition", "frame", "panel", "lettering", "palette", "lighting", "surface"]
_QUEUE_KEY = ArtworkDeck("artwork-template-management", "collection", "gallery-previews")
_RECIPE = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
_LOG = logging.getLogger(__name__)
_STYLE_PREVIEWS = Path(__file__).resolve().parents[1] / "web/src/assets/artwork-recipe-previews"
_PNG_LIMIT = 4 * ((MAX_ARTWORK_BYTES + 2) // 3)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS art_gallery_templates (
    template TEXT PRIMARY KEY, version INTEGER NOT NULL DEFAULT 0, settings TEXT NOT NULL DEFAULT '{}',
    draft TEXT, draft_version INTEGER, draft_source TEXT, draft_settings TEXT,
    published TEXT, published_card TEXT, previous_published TEXT
);
CREATE TABLE IF NOT EXISTS art_gallery_template_images (
    template TEXT NOT NULL REFERENCES art_gallery_templates(template),
    digest TEXT NOT NULL, png BLOB NOT NULL, was_published INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (template, digest)
);
"""


class Printing(StrictModel):
    scryfall_id: _UUID
    set_code: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]{1,16}$")] | None = None
    collector_number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=25)] | None = None
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,12}$")] | None = None


class Source(StrictModel):
    oracle: _ORACLE
    card_name: _CARD_NAME | None = None
    face: Annotated[int, Field(ge=0, le=9)] = 0
    printing: Printing


class TemplateEdit(StrictModel):
    version: _VERSION
    name: _NAME
    direction: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1800)] = ""
    creative_distance: Literal["restyle", "recompose", "new-scene", "interpretive"]
    lettering_integration: Integration | None = None
    typography: TypographyProfile | None = None
    subject_direction: Annotated[str, StringConstraints(strip_whitespace=True, max_length=800, pattern=r"^[^\r\n]*$")] | None = None
    source: Source | None = None
    recipe: _RECIPE | None = None
    ingredients: dict[_INGREDIENT_GROUP, _ID | None] = Field(default_factory=dict)


class GenerateTemplate(StrictModel):
    template: _ID
    version: _VERSION
    recipe: _RECIPE
    source: Source


class GenerateTemplates(StrictModel):
    templates: list[GenerateTemplate] = Field(min_length=1, max_length=512)
    collection: bool = False
    failed_run: _RUN_ID | None = None


class DiscardCollection(StrictModel):
    run: _RUN_ID | None


class DraftRecipeEdit(TemplateEdit):
    digest: _DIGEST


class DraftImage(StrictModel):
    version: _VERSION
    source: Source | None = None
    png: Annotated[str, StringConstraints(min_length=1, max_length=_PNG_LIMIT)]


class DraftRevision(StrictModel):
    version: _VERSION
    digest: _DIGEST


class Approval(DraftRevision):
    reviewed: Literal[True]


class TemplateApproval(Approval):
    template: _ID


class CollectionApproval(StrictModel):
    templates: list[TemplateApproval] = Field(min_length=1, max_length=512)


def _manager(request: Request, guest: dict, runtime: RequestRuntime) -> None:
    require_live_permission(runtime.store, guest["guest_id"], _bearer(request) or "", _PERMISSION)


def _private(result: dict, *, status: int = 200) -> JSONResponse:
    return JSONResponse(result, status_code=status, headers={"Cache-Control": "private, no-store"})


def _changed() -> HTTPException:
    return HTTPException(409, "This template changed. Reload it before continuing.")


def _require_version(db, template: str, version: int):
    row = db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone()
    if (row["version"] if row else 0) != version:
        raise _changed()
    return row


def _payload(row, *, private: bool) -> dict:
    settings = json.loads(row["settings"])
    if not private:
        settings.pop("recipe", None)
    value = dict(template=row["template"], settings=settings,
                 published=row["published"], published_card=row["published_card"])
    if private:
        if row["draft"] and row["draft_typography"]:
            value["typography_check"] = json.loads(row["draft_typography"])
        value.update(version=row["version"], draft=row["draft"], draft_version=row["draft_version"],
                     draft_source=json.loads(row["draft_source"]) if row["draft_source"] else None,
                     draft_settings=json.loads(row["draft_settings"]) if row["draft_settings"] else None,
                     previous_published=row["previous_published"])
    return value


def _canonical_source(cards: CardDatabase, source: Source) -> dict:
    if len(source.oracle) == 36:
        card = cards.by_oracle_id(source.oracle)
        if source.card_name and card.name.casefold() != source.card_name.casefold():
            raise ValueError("The source card name changed.")
    elif source.card_name:
        card = cards.lookup(source.card_name, fuzzy=False, nameable_only=True)
        if not card.oracle_id.startswith(source.oracle):
            raise ValueError("The source Oracle identity changed.")
    else:
        card = cards.by_oracle_id(source.oracle)
    card.presentation_face(source.face)
    return {**source.model_dump(exclude_none=True), "oracle": card.oracle_id, "card_name": card.name}


def _store_draft(db, template: str, existing, image: bytes, source: dict | None) -> str:
    digest = sha256(image).hexdigest()
    db.execute("INSERT OR IGNORE INTO art_gallery_templates (template) VALUES (?)", (template,))
    db.execute("INSERT OR IGNORE INTO art_gallery_template_images (template,digest,png) VALUES (?,?,?)",
               (template, digest, image))
    db.execute("UPDATE art_gallery_templates SET draft=?,draft_version=version,draft_source=?,draft_typography=NULL WHERE template=?",
               (digest, json.dumps(source) if source else None, template))
    if existing and existing["draft"] != digest:
        db.execute("DELETE FROM art_gallery_template_images WHERE template=? AND digest=? AND was_published=0",
                   (template, existing["draft"]))
    return digest


def _approve_draft(db, template: str, body: Approval) -> dict:
    row = _require_version(db, template, body.version)
    if not row or row["draft"] != body.digest or row["draft_version"] != body.version:
        raise _changed()
    db.execute("UPDATE art_gallery_template_images SET was_published=1 WHERE template=? AND digest=?", (template, body.digest))
    source = (json.loads(row["draft_source"]) if row["draft_source"]
              else json.loads(row["settings"]).get("source", {}))
    previous = row["previous_published"] if row["published"] == body.digest else row["published"]
    db.execute(
        """UPDATE art_gallery_templates SET published=draft,published_card=?,previous_published=?,
           settings=COALESCE(draft_settings,settings),version=version+(draft_settings IS NOT NULL),
           draft=NULL,draft_version=NULL,draft_source=NULL,draft_settings=NULL WHERE template=?""",
        (source.get("card_name"), previous, template),
    )
    db.execute(
        "DELETE FROM art_gallery_template_images WHERE template=? AND digest<>? AND digest IS NOT ?",
        (template, body.digest, previous),
    )
    return _payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone(), private=True)


def _discard_drafts(db, template: str | None = None) -> None:
    criteria = " WHERE draft IS NOT NULL"
    bindings = ()
    if template is not None:
        criteria += " AND template=?"
        bindings = (template,)
    db.execute(
        """UPDATE art_gallery_templates SET draft=NULL,draft_version=NULL,draft_source=NULL,
           version=version+(draft_settings IS NOT NULL),draft_settings=NULL""" + criteria, bindings,
    )
    scope = "" if template is None else " AND template=?"
    db.execute("DELETE FROM art_gallery_template_images WHERE was_published=0" + scope, bindings)


def _failed_templates(db, library: ArtworkRecipeLibrary, run: str) -> set[str]:
    current = library.current_run(db, _QUEUE_KEY)
    if not current or current["id"] != run:
        raise HTTPException(409, "The batch changed. Refresh it before retrying.")
    expired = not current["lease"] or (current["lease_until"] or 0) <= time()
    return {row["oracle"] for row in db.execute(
        "SELECT oracle,state FROM art_recipe_run_faces WHERE run=?", (run,),
    ) if row["state"] in {"failed", "interrupted"} or (expired and row["state"] == "working")}


def _style_reference(artwork: ArtworkStore, template: str, published: str | None) -> bytes | None:
    if published:
        with artwork.connection() as db:
            row = db.execute(
                "SELECT png FROM art_gallery_template_images WHERE template=? AND digest=? AND was_published=1",
                (template, published),
            ).fetchone()
        if row is None:
            return None
        source = BytesIO(row["png"])
    else:
        source = _STYLE_PREVIEWS / (template + ".webp")
        if not source.is_file():
            return None
    output = BytesIO()
    with Image.open(source) as image:
        image.thumbnail((630, 880), Image.Resampling.LANCZOS)
        image.convert("RGB").save(output, format="PNG")
    return output.getvalue()


def deck_frame_reference(artwork: ArtworkStore, direction: ArtworkDirection) -> bytes | None:
    """Match saved briefs (including older ones without a preset ID) to one public example."""
    groups = {"Frame": "frame", "Lettering": "lettering", "Rules panel": "panel",
              "Illustration": "medium", "Palette": "palette", "Composition": "composition"}
    choices = {groups[label]: key for label, key, _ in direction.parts if label in groups and key}
    if not {"frame", "panel", "lettering"} <= choices.keys():
        return None
    catalog = load_artwork_recipes(artwork.path.parent)
    if not catalog:
        return None
    with artwork.connection() as db:
        managed = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='art_gallery_templates'").fetchone()
        rows = {row["template"]: row for row in db.execute(
            "SELECT template, published, settings FROM art_gallery_templates"
        )} if managed else {}
    matches = []
    for preset in catalog.presets:
        row = rows.get(preset.id)
        settings = json.loads(row["settings"]) if row else {}
        values = {**preset.recipe.choices, **settings.get("ingredients", {})}
        if all(values.get(group) == value for group, value in choices.items()):
            reference = (preset.id, row["published"] if row else None)
            if direction.deck_style and preset.recipe.deckStyle == direction.deck_style:
                return _style_reference(artwork, *reference)
            matches.append(reference)
    return _style_reference(artwork, *matches[0]) if len(matches) == 1 else None


def _template_prompt(printed: PrintedCardFace, brief: str, *, has_style_reference: bool = False) -> str:
    direction = ArtworkDirection.from_brief(brief)
    return "\n\n".join(part for part in (
        "Use the attached Scryfall printing as the image reference for this artwork transformation. "
        "Return one complete, straight-on card PNG with legible printed fields.",
        "Use the second image to match the gallery example’s card-wide treatment: how the medium forms the "
        "subject, border, lower reading area, and stat badge. Match materials, not the example’s bottom gap or stat position. "
        "Use the selected card for its identity and printed fields, with new scene geometry where the recipe asks for it. "
        "Preserve the gallery example’s focal subject category when the recipe leaves it open. A landscape stays "
        "a landscape, an object study stays an object study, and an abstract spell stays an abstract spell. "
        "Any figure in the source printing is incidental unless a figure belongs to the recipe or gallery example."
        if has_style_reference else "",
        ARTWORK_DIRECTION_PRIORITY if direction.parts else "",
        direction.composition_guidance,
        portrait_prompt(printed, direction.for_pass(), borderless=direction.borderless,
                        integrated_lettering=direction.integrated_lettering),
    ) if part)


def _queue_status(library: ArtworkRecipeLibrary) -> dict | None:
    status = library.queue_status(_QUEUE_KEY)
    if status:
        items = status.pop("faces")
        unfinished = {"working": "interrupted", "waiting": "cancelled"}
        status["templates"] = [
            {"template": item["oracle"],
             "state": item["state"] if status["active"] or status["stopping"] else unfinished.get(item["state"], item["state"])}
            for item in items
        ]
        status["counts"] = dict(Counter(item["state"] for item in status["templates"]))
    return status


async def _generate_drafts(
    request: Request, cards: CardDatabase, queue: ArtworkRenderQueue, library: ArtworkRecipeLibrary,
    run: str, lease: str, edit_portrait: Callable[..., bytes], authorize: Callable[[], None],
    edit_styled_portrait: Callable[..., bytes] | None,
) -> None:
    def current(db, template, inputs) -> bool:
        row = db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone()
        version, draft, published = (row["version"], row["draft"], row["published"]) if row else (0, None, None)
        return (version, draft, published) == (inputs["version"], inputs["prior_draft"], inputs["prior_published"])

    def claim(template, inputs) -> bool:
        authorize()
        with library.store.connection() as db:
            return library.item_run_active(db, run, lease) and current(db, template, inputs)

    def settle(template, inputs, result, outcome) -> str:
        with library.store.connection(write=True) as db:
            digest = None
            if not library.item_run_active(db, run, lease):
                state = "cancelled"
            elif not current(db, template, inputs):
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

    async def render(template: str, inputs: dict, checkpoint: DraftCheckpoint) -> tuple[bytes, dict] | None:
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

    completed = asyncio.Queue(maxsize=min(queue.workers, 8))

    async def persist():
        while (row := await completed.get()) is not None:
            template, inputs, result, outcome, checkpoint = row
            try:
                state = await queue.write(settle, template, inputs, result, outcome)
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

                result = await queue.admit(partial(render, template, inputs, checkpoint), claim=admit)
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


def _register_template_queue(
    admin: APIRouter, artwork: ArtworkStore, library: ArtworkRecipeLibrary,
    queue: ArtworkRenderQueue | None, edit_portrait: Callable[..., bytes] | None,
    edit_styled_portrait: Callable[..., bytes] | None,
    pairing: CodexArtworkPairing | None,
) -> None:
    write = [Depends(_csrf)]

    @admin.post("/queue", dependencies=write)
    def generate_drafts(body: GenerateTemplates, request: Request, background: BackgroundTasks,
                        guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        if queue is None or not callable(edit_portrait):
            raise HTTPException(409, "Complete-card image generation is unavailable.")
        authorize_provider = _codex_authorizer(request, guest["guest_id"], pairing)
        if len({job.template for job in body.templates}) != len(body.templates) or (
            not body.collection and body.failed_run is None and len(body.templates) != 1
        ) or (body.collection and body.failed_run is not None):
            raise HTTPException(422, "Choose a single template, the full collection, or failed templates from one batch.")
        catalog = load_artwork_recipes(artwork.path.parent)
        presets = {preset.id: preset for preset in catalog.presets} if catalog else {}
        ingredients = {(item.group, item.id): item.direction for item in catalog.ingredients} if catalog else {}
        inputs = {}
        with artwork.connection(write=True) as db:
            if body.failed_run is not None:
                failed = _failed_templates(db, library, body.failed_run)
                if not {job.template for job in body.templates} <= failed:
                    raise HTTPException(409, "Only failed templates from the current batch can be retried.")
            for job in body.templates:
                row = _require_version(db, job.template, job.version)
                settings = json.loads(row["draft_settings"] or row["settings"]) if row else {}
                source = settings.get("source")
                if source is None:
                    try:
                        source = _canonical_source(runtime.card_db, job.source)
                    except (KeyError, IndexError, ValueError) as exc:
                        raise HTTPException(422, f"Choose a source card and face for {job.template}.") from exc
                preset = presets.get(job.template)
                brief = artwork_recipe_brief(preset, ingredients, settings) if preset else settings.get("recipe", job.recipe)
                if len(brief) > 6000:
                    raise HTTPException(422, f"The recipe for {job.template} is too long. Shorten its direction.")
                inputs[job.template] = json.dumps({
                    "version": job.version, "source": source, "recipe": brief,
                    "prior_draft": row["draft"] if row else None, "prior_published": row["published"] if row else None,
                })
            try:
                run, lease = library.queue_items(db, _QUEUE_KEY, inputs, replace_run=body.collection)
            except ArtworkConflict as exc:
                raise HTTPException(409, str(exc)) from exc
        if lease is not None:
            def authorize() -> None:
                _manager(request, guest, runtime)
                authorize_provider()

            background.add_task(_generate_drafts, request, runtime.card_db, queue, library,
                                run, lease, edit_portrait, authorize, edit_styled_portrait)
        return _private({"run": _queue_status(library)}, status=202)

    @admin.post("/queue/stop", dependencies=write)
    def stop_generation(request: Request, guest: dict = Depends(_guest),
                        runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        library.stop(_QUEUE_KEY, cancel_waiting=True)
        return _private({"run": _queue_status(library)})

    @admin.post("/discard-all", dependencies=write)
    def discard_collection(body: DiscardCollection, request: Request, guest: dict = Depends(_guest),
                           runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        with artwork.connection(write=True) as db:
            current = library.current_run(db, _QUEUE_KEY)
            if (current["id"] if current else None) != body.run:
                raise HTTPException(409, "The batch changed. Refresh it before discarding drafts.")
            if current:
                db.execute("UPDATE art_recipe_runs SET stopped=1 WHERE id=?", (body.run,))
                db.execute("UPDATE art_recipe_run_faces SET state='cancelled' WHERE run=? AND state='waiting'",
                           (body.run,))
            _discard_drafts(db)
            rows = db.execute("SELECT * FROM art_gallery_templates ORDER BY template").fetchall()
        return _private({"run": _queue_status(library), "templates": [_payload(row, private=True) for row in rows]})

    @admin.get("/source/{oracle}/{face}")
    def source_fields(oracle: _ORACLE, face: Annotated[int, Field(ge=0, le=9)], request: Request,
                      guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        try:
            fields = artwork_creation_fields(runtime.card_db, oracle, face)
        except ArtworkNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        return _private({"card": fields})


async def _edit_settings(body: TemplateEdit, request: Request, runtime: RequestRuntime) -> dict:
    settings = body.model_dump(exclude={"version", "digest"}, exclude_none=True)
    if body.source:
        source = body.source
        try:
            settings["source"] = await run_in_threadpool(_canonical_source, runtime.card_db, source)
            await request.app.state.images.get(settings["source"]["oracle"], face=source.face, size="png",
                printing=CardPrinting.from_dict(source.printing.model_dump(exclude_none=True)))
        except (KeyError, IndexError, OSError, ValueError) as exc:
            raise HTTPException(422, "Choose a printing that matches this source card and face.") from exc

    return settings


def _register_template_revisions(admin: APIRouter, artwork: ArtworkStore) -> None:
    write = [Depends(_csrf)]

    @admin.put("/{template}", dependencies=write)
    async def save_template(template: _ID, body: TemplateEdit, request: Request, guest: dict = Depends(_guest),
                            runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        await run_in_threadpool(_manager, request, guest, runtime)
        settings = await _edit_settings(body, request, runtime)

        def save() -> dict:
            _manager(request, guest, runtime)
            with artwork.connection(write=True) as db:
                _require_version(db, template, body.version)
                db.execute(
                    """INSERT INTO art_gallery_templates (template,version,settings) VALUES (?,?,?)
                       ON CONFLICT(template) DO UPDATE SET version=excluded.version,settings=excluded.settings,draft_settings=NULL""",
                    (template, body.version + 1, json.dumps(settings)),
                )
                return _payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone(), private=True)

        return _private(await run_in_threadpool(save))

    @admin.put("/{template}/draft/recipe", dependencies=write)
    async def stage_draft_recipe(template: _ID, body: DraftRecipeEdit, request: Request, guest: dict = Depends(_guest),
                                 runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        await run_in_threadpool(_manager, request, guest, runtime)
        settings = await _edit_settings(body, request, runtime)

        def stage() -> dict:
            _manager(request, guest, runtime)
            with artwork.connection(write=True) as db:
                row = _require_version(db, template, body.version)
                if not row or row["draft"] != body.digest or row["draft_version"] != body.version:
                    raise _changed()
                db.execute("UPDATE art_gallery_templates SET draft_settings=?,version=?,draft_version=? WHERE template=?",
                           (json.dumps(settings), body.version + 1, body.version + 1, template))
                return _payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?",
                                           (template,)).fetchone(), private=True)

        return _private(await run_in_threadpool(stage))

    @admin.put("/{template}/draft", dependencies=write)
    async def replace_draft(template: _ID, request: Request, guest: dict = Depends(_guest),
                            runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        await run_in_threadpool(_manager, request, guest, runtime)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > _PNG_LIMIT + 1024:
                raise HTTPException(413, "Choose a PNG under 5 MiB.")
            raw.extend(chunk)

        def replace() -> dict:
            _manager(request, guest, runtime)
            try:
                body = DraftImage.model_validate_json(raw)
                image = clean_artwork_png(base64.b64decode(body.png, validate=True))
                portrait_size(image)
            except (ValidationError, ValueError, binascii.Error) as exc:
                raise HTTPException(422, "Choose a valid portrait PNG under 5 MiB.") from exc
            with artwork.connection(write=True) as db:
                existing = _require_version(db, template, body.version)
                source = json.loads(existing["draft_settings"] or existing["settings"]).get("source") if existing else None
                if source is None and body.source is not None:
                    try:
                        source = _canonical_source(runtime.card_db, body.source)
                    except (KeyError, IndexError, ValueError) as exc:
                        raise HTTPException(422, "Choose a source card and face for this preview.") from exc
                _store_draft(db, template, existing, image, source)
                return _payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone(), private=True)

        return _private(await run_in_threadpool(replace))

    @admin.post("/{template}/approve", dependencies=write)
    def approve_template(template: _ID, body: Approval, request: Request, guest: dict = Depends(_guest),
                         runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        with artwork.connection(write=True) as db:
            return _private(_approve_draft(db, template, body))

    @admin.post("/{template}/discard", dependencies=write)
    def discard_template(template: _ID, body: DraftRevision, request: Request, guest: dict = Depends(_guest),
                         runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        with artwork.connection(write=True) as db:
            row = _require_version(db, template, body.version)
            if not row or row["draft"] != body.digest:
                raise _changed()
            _discard_drafts(db, template)
            return _private(_payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?",
                                               (template,)).fetchone(), private=True))

    @admin.post("/approve", dependencies=write)
    def approve_collection(body: CollectionApproval, request: Request, guest: dict = Depends(_guest),
                           runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        if len({entry.template for entry in body.templates}) != len(body.templates):
            raise HTTPException(422, "Choose each template once.")
        with artwork.connection(write=True) as db:
            return _private({"templates": [_approve_draft(db, entry.template, entry) for entry in body.templates]})


def _register_template_images(public: APIRouter, admin: APIRouter, artwork: ArtworkStore) -> None:
    def image_response(template: str, digest: str, *, private: bool, preview: bool = False, thumbnail: bool = False) -> Response:
        with artwork.connection() as db:
            if private:
                image = db.execute(
                    """SELECT png FROM art_gallery_template_images i JOIN art_gallery_templates t USING (template)
                       WHERE i.template=? AND i.digest=? AND t.draft=i.digest""", (template, digest),
                ).fetchone()
            else:
                image = db.execute(
                    "SELECT png FROM art_gallery_template_images WHERE template=? AND digest=? AND was_published=1",
                    (template, digest),
                ).fetchone()
        if not image:
            raise HTTPException(404, "Preview unavailable.")
        body = artwork_preview_webp(image["png"], digest, width=488 if thumbnail else 976) if preview else image["png"]
        return Response(body, media_type="image/webp" if preview else "image/png", headers={
            "Cache-Control": "private, no-store" if private else "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        })

    @public.get("/{template}/{digest}.png")
    def public_preview(template: _ID, digest: _DIGEST, preview: bool = False, thumbnail: bool = False) -> Response:
        return image_response(template, digest, private=False, preview=preview, thumbnail=thumbnail)

    @admin.get("/{template}/draft/{digest}")
    def draft_preview(template: _ID, digest: _DIGEST, request: Request, preview: bool = False, guest: dict = Depends(_guest),
                      runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        image = image_response(template, digest, private=True)
        return _private(artwork_pixels(image.body, preview, digest))

    @admin.get("/{template}/draft/{digest}/thumbnail", response_class=Response,
               responses={200: {"content": {"image/webp": {}}}})
    def draft_thumbnail(template: _ID, digest: _DIGEST, request: Request, guest: dict = Depends(_guest),
                        runtime: RequestRuntime = Depends(_runtime)) -> Response:
        _manager(request, guest, runtime)
        preview = image_response(template, digest, private=True)
        output = BytesIO()
        with Image.open(BytesIO(preview.body)) as image:
            image.thumbnail((252, 352), Image.Resampling.LANCZOS)
            image.save(output, format="WEBP", quality=82)
        return Response(output.getvalue(), media_type="image/webp", headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })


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
    _register_template_queue(admin, artwork, library, queue, edit_portrait, edit_styled_portrait, pairing)
    _register_template_revisions(admin, artwork)
    _register_template_images(public, admin, artwork)
    app.include_router(public)
    app.include_router(admin)
