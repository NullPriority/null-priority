"""HTTP route registrars for artwork template queue, revisions, and previews."""

from __future__ import annotations

import base64
import binascii
from io import BytesIO
import json
from typing import Annotated, Callable

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from PIL import Image
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool

from quorune.card_printing import CardPrinting

from .release_runtime import add_artwork_task
from .artwork_recipe_library import ArtworkRecipeLibrary
from .artwork_template_catalog import artwork_recipe_brief, load_artwork_recipes
from .artwork_template_models import (
    Approval,
    CollectionApproval,
    DiscardCollection,
    DraftImage,
    DraftRecipeEdit,
    DraftRevision,
    GenerateTemplates,
    TemplateEdit,
    _DIGEST,
    _ID,
    _ORACLE,
    _PNG_LIMIT,
    _QUEUE_KEY,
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
)
from .codex_artwork_auth import CodexArtworkPairing, _codex_authorizer
from .deck_artwork import ArtworkConflict, ArtworkNotFound, ArtworkStore
from .deck_artwork_faces import artwork_creation_fields
from .deck_artwork_media import artwork_pixels, artwork_preview_webp, clean_artwork_png, portrait_size
from .deck_artwork_queue import ArtworkRenderQueue
from .request_auth import RequestRuntime, _csrf, _guest, _runtime, private_json as _private


def _register_template_queue(
    admin: APIRouter, artwork: ArtworkStore, library: ArtworkRecipeLibrary,
    queue: ArtworkRenderQueue | None, edit_portrait: Callable[..., bytes] | None,
    edit_styled_portrait: Callable[..., bytes] | None,
    pairing: CodexArtworkPairing | None,
    generate_drafts_task: Callable[..., object],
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

            add_artwork_task(background, generate_drafts_task, request, runtime.card_db, queue, library,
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


def _register_template_approvals(admin: APIRouter, artwork: ArtworkStore) -> None:
    write = [Depends(_csrf)]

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


def _register_template_revisions(
    admin: APIRouter, artwork: ArtworkStore, *, store_draft: Callable[..., str] = _store_draft,
) -> None:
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
                store_draft(db, template, existing, image, source)
                return _payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone(), private=True)

        return _private(await run_in_threadpool(replace))

    _register_template_approvals(admin, artwork)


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
