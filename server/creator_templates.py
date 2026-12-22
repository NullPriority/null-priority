"""Creator templates share a recipe and a small, independent sample, never a deck."""
from __future__ import annotations

from base64 import b64encode
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, Query
from fastapi.responses import JSONResponse
from pydantic import Field, StrictBool

from .artwork_recipe_library import Identifier, SavedRecipeRequest
from .deck_artwork import ArtworkConflict, ArtworkNotFound, ArtworkStore, checked_theme_brief
from .deck_artwork_faces import _face_fields
from .deck_artwork_media import FULL_CARD_KIND, artwork_preview_webp
from .request_auth import StrictModel, _csrf, _guest


class TemplateSave(SavedRecipeRequest):
    deck_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    public: StrictBool
    candidate: Identifier | None = None
    revision: Identifier | None = None
    oracle: str = Field(pattern=r"^[0-9a-f-]{36}$")
    face: int = Field(ge=0, le=9)
    copy_number: int | None = Field(default=None, ge=1)
    image_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class TemplateVisibility(StrictModel):
    public: StrictBool


def _result(value, status=200):
    return JSONResponse(value, status_code=status, headers={"Cache-Control": "private, no-store"})


def _listing(store, owner, query, offset, template):
    condition = "r.owner=?" if owner is not None else "t.public=1"
    terms = [owner] if owner is not None else []
    if template:
        condition += " AND r.id=?"
        terms.append(template)
    with store.connection() as db:
        rows = db.execute(f"""
            SELECT r.id,r.name,r.brief,t.creator,t.example,t.public,t.preview
            FROM art_creator_templates t JOIN art_saved_recipes r ON r.id=t.recipe
            WHERE {condition} AND instr(lower(r.name||' '||t.creator||' '||t.example),lower(?))>0
            ORDER BY t.rowid DESC LIMIT 13 OFFSET ?
        """, (*terms, query.strip(), offset)).fetchall()
    return _result({"templates": [
        {"id": row["id"], "name": row["name"], "creator": row["creator"], "example": row["example"],
         "brief": row["brief"], "public": bool(row["public"]), "preview": b64encode(row["preview"]).decode("ascii")}
        for row in rows[:12]
    ], "has_more": len(rows) > 12})


def register_creator_templates(app: FastAPI, router: APIRouter, store: ArtworkStore, owned_deck):
    write = [Depends(_csrf)]

    @router.post("/templates", dependencies=write)
    def create_template(body: TemplateSave, owned=Depends(owned_deck), guest=Depends(_guest)):
        if owned.key.digest != body.deck_revision:
            raise ArtworkConflict("The deck changed. Reopen Artwork before saving.")
        if bool(body.candidate) == bool(body.revision) or (body.candidate and body.copy_number):
            return _result({"detail": "Choose exactly one sample."}, 422)
        owned.require_face(body.oracle, body.face, body.copy_number)
        if body.candidate:
            with store.connection() as db:
                row = store._candidate(db, owned.key, body.candidate)
                if row["status"] != "ready":
                    raise ArtworkConflict("Wait for the sample to finish rendering.")
            image = store.image(owned.key, body.candidate)
        else:
            image = store.image(owned.key, body.revision, face=(body.oracle, body.face), copy_number=body.copy_number)
        if (image.oracle, image.face, image.asset) != (body.oracle, body.face, body.image_sha256):
            raise ArtworkConflict("The sample changed. Select it again.")
        if not image.presentation or image.presentation.kind != FULL_CARD_KIND:
            raise ArtworkConflict("Choose a completed card image.")
        brief = image.recipe_brief if body.candidate else store.applied_recipe(owned.key, image)
        if not brief or brief.strip() != body.brief:
            raise ArtworkConflict("The sample must use this recipe.")
        try:
            brief = checked_theme_brief(brief)
        except ValueError as exc:
            return _result({"detail": str(exc)}, 422)
        example = _face_fields(owned.cards, image.oracle, image.face)["name"]
        # Do not retain any source asset ID, owner ID in public output, or deck references.
        sample = artwork_preview_webp(image.png, image.asset, width=488)
        identifier = uuid4().hex
        with store.connection(write=True) as db:
            db.execute("INSERT INTO art_saved_recipes VALUES (?,?,?,?)",
                       (identifier, owned.key.owner, body.name, brief))
            db.execute("INSERT INTO art_creator_templates VALUES (?,?,?,?,?)",
                       (identifier, guest["display_name"], example, int(body.public), sample))
        return _result({"id": identifier, "public": body.public}, 201)

    @app.get("/api/v1/public/artwork/templates")
    def community_templates(template: Identifier | None = None, q: str = Query("", max_length=100), offset: int = Query(0, ge=0)):
        return _listing(store, None, q, offset, template)

    @app.get("/api/v1/me/artwork/templates")
    def my_templates(template: Identifier | None = None, q: str = Query("", max_length=100), offset: int = Query(0, ge=0), guest=Depends(_guest)):
        return _listing(store, guest["guest_id"], q, offset, template)

    @app.put("/api/v1/me/artwork/templates/{template}", dependencies=write)
    def visibility(template: Identifier, body: TemplateVisibility, guest=Depends(_guest)):
        with store.connection(write=True) as db:
            changed = db.execute("""UPDATE art_creator_templates SET public=?,creator=? WHERE recipe=?
                AND EXISTS (SELECT 1 FROM art_saved_recipes WHERE id=? AND owner=?)""",
                (int(body.public), guest["display_name"], template, template, guest["guest_id"]))
            if changed.rowcount != 1:
                raise ArtworkNotFound("Template unavailable.")
        return _result({"public": body.public})

    @app.delete("/api/v1/me/artwork/templates/{template}", dependencies=write)
    def delete_template(template: Identifier, guest=Depends(_guest)):
        with store.connection(write=True) as db:
            if db.execute("""DELETE FROM art_saved_recipes WHERE id=? AND owner=?
                    AND EXISTS (SELECT 1 FROM art_creator_templates WHERE recipe=?)""",
                    (template, guest["guest_id"], template)).rowcount != 1:
                raise ArtworkNotFound("Template unavailable.")
        return _result({"ok": True})
