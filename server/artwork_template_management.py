"""Administrator settings and approval for artwork template gallery previews."""

from __future__ import annotations

import base64
import binascii
from hashlib import sha256
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import Field, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from quorune.card_printing import CardPrinting

from .deck_artwork import ArtworkStore
from .deck_artwork_media import MAX_ARTWORK_BYTES, clean_artwork_png, portrait_size
from .permissions import require_live_permission
from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime

_PERMISSION = "artwork.manage_templates"
_ID = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
_DIGEST = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_UUID = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]
_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
_CARD_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_ORACLE = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(?:(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?$")]
_VERSION = Annotated[int, Field(ge=0)]
_INGREDIENT_GROUP = Literal["medium", "composition", "frame", "panel", "lettering", "palette", "lighting", "surface"]
_PNG_LIMIT = 4 * ((MAX_ARTWORK_BYTES + 2) // 3)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS art_gallery_templates (
    template TEXT PRIMARY KEY, version INTEGER NOT NULL DEFAULT 0, settings TEXT NOT NULL DEFAULT '{}',
    draft TEXT, draft_version INTEGER, published TEXT, published_card TEXT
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
    source: Source | None = None
    ingredients: dict[_INGREDIENT_GROUP, _ID | None] = Field(default_factory=dict)


class DraftImage(StrictModel):
    version: _VERSION
    png: Annotated[str, StringConstraints(min_length=1, max_length=_PNG_LIMIT)]


class Approval(StrictModel):
    version: _VERSION
    digest: _DIGEST
    reviewed: Literal[True]


def _manager(request: Request, guest: dict, runtime: RequestRuntime) -> None:
    require_live_permission(runtime.store, guest["guest_id"], _bearer(request) or "", _PERMISSION)


def _private(result: dict) -> JSONResponse:
    return JSONResponse(result, headers={"Cache-Control": "private, no-store"})


def _changed() -> HTTPException:
    return HTTPException(409, "This template changed. Reload it before continuing.")


def _require_version(db, template: str, version: int):
    row = db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone()
    if (row["version"] if row else 0) != version:
        raise _changed()
    return row


def _payload(row, *, private: bool) -> dict:
    value = dict(template=row["template"], settings=json.loads(row["settings"]),
                 published=row["published"], published_card=row["published_card"])
    if private:
        value.update(version=row["version"], draft=row["draft"], draft_version=row["draft_version"])
    return value


def register_artwork_template_management(app: FastAPI, artwork: ArtworkStore) -> None:
    with artwork.connection(write=True) as db:
        db.executescript(_SCHEMA)
        if not any(row["name"] == "published_card" for row in db.execute("PRAGMA table_info(art_gallery_templates)")):
            db.execute("ALTER TABLE art_gallery_templates ADD COLUMN published_card TEXT")

    public = APIRouter(prefix="/api/v1/artwork/templates")
    admin = APIRouter(prefix="/api/v1/admin/artwork/templates")
    write = [Depends(_csrf)]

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
        return _private(templates(True))

    @admin.put("/{template}", dependencies=write)
    async def save_template(template: _ID, body: TemplateEdit, request: Request, guest: dict = Depends(_guest),
                            runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        await run_in_threadpool(_manager, request, guest, runtime)
        settings = body.model_dump(exclude={"version"}, exclude_none=True)
        if body.source:
            source = body.source
            try:
                if source.card_name:
                    card = await run_in_threadpool(runtime.card_db.lookup, source.card_name, fuzzy=False, nameable_only=True)
                    if not card.oracle_id.startswith(source.oracle):
                        raise ValueError("The source Oracle identity changed.")
                else:
                    card = await run_in_threadpool(runtime.card_db.by_oracle_id, source.oracle)
                await request.app.state.images.get(card.oracle_id, face=source.face, size="png",
                    printing=CardPrinting.from_dict(source.printing.model_dump(exclude_none=True)))
            except (KeyError, OSError, ValueError) as exc:
                raise HTTPException(422, "Choose a printing that matches this source card and face.") from exc
            settings["source"].update(oracle=card.oracle_id, card_name=card.name)

        def save() -> dict:
            _manager(request, guest, runtime)
            with artwork.connection(write=True) as db:
                _require_version(db, template, body.version)
                db.execute(
                    """INSERT INTO art_gallery_templates (template,version,settings) VALUES (?,?,?)
                       ON CONFLICT(template) DO UPDATE SET version=excluded.version,settings=excluded.settings""",
                    (template, body.version + 1, json.dumps(settings)),
                )
                return _payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone(), private=True)

        return _private(await run_in_threadpool(save))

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
            digest = sha256(image).hexdigest()
            with artwork.connection(write=True) as db:
                existing = _require_version(db, template, body.version)
                db.execute("INSERT OR IGNORE INTO art_gallery_templates (template) VALUES (?)", (template,))
                db.execute("INSERT OR IGNORE INTO art_gallery_template_images (template,digest,png) VALUES (?,?,?)",
                           (template, digest, image))
                db.execute("UPDATE art_gallery_templates SET draft=?, draft_version=version WHERE template=?", (digest, template))
                if existing and existing["draft"] != digest:
                    db.execute("DELETE FROM art_gallery_template_images WHERE template=? AND digest=? AND was_published=0",
                               (template, existing["draft"]))
                return _payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone(), private=True)

        return _private(await run_in_threadpool(replace))

    @admin.post("/{template}/approve", dependencies=write)
    def approve_template(template: _ID, body: Approval, request: Request, guest: dict = Depends(_guest),
                         runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        with artwork.connection(write=True) as db:
            row = _require_version(db, template, body.version)
            if not row or row["draft"] != body.digest or row["draft_version"] != body.version:
                raise _changed()
            db.execute("UPDATE art_gallery_template_images SET was_published=1 WHERE template=? AND digest=?", (template, body.digest))
            source = json.loads(row["settings"]).get("source", {})
            db.execute(
                "UPDATE art_gallery_templates SET published=draft, published_card=?, draft=NULL, draft_version=NULL WHERE template=?",
                (source.get("card_name"), template),
            )
            return _private(_payload(db.execute("SELECT * FROM art_gallery_templates WHERE template=?", (template,)).fetchone(), private=True))

    def image_response(template: str, digest: str, *, private: bool) -> Response:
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
        return Response(image["png"], media_type="image/png", headers={
            "Cache-Control": "private, no-store" if private else "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        })

    @public.get("/{template}/{digest}.png")
    def public_preview(template: _ID, digest: _DIGEST) -> Response:
        return image_response(template, digest, private=False)

    @admin.get("/{template}/draft/{digest}")
    def draft_preview(template: _ID, digest: _DIGEST, request: Request, guest: dict = Depends(_guest),
                      runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        _manager(request, guest, runtime)
        preview = image_response(template, digest, private=True)
        return _private({"png": base64.b64encode(preview.body).decode("ascii")})

    app.include_router(public)
    app.include_router(admin)
