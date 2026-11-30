"""Authenticated private theme media and editable deck direction."""

from __future__ import annotations

import base64
import binascii
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import Field, StringConstraints

from .deck_artwork import ArtworkConflict, ArtworkStore
from .deck_artwork_batch import batch_faces
from .deck_artwork_direction import (
    ARTWORK_REFERENCE_NOTES_LIMIT, GUIDE_ROLE_LIMIT, GUIDE_STYLE_LIMIT, ArtworkDirectionStore, proposed_direction,
)
from .deck_artwork_media import MAX_ARTWORK_BYTES, clean_artwork_png
from .request_auth import StrictModel, _csrf


_Style = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=GUIDE_STYLE_LIMIT)]
_Role = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=GUIDE_ROLE_LIMIT)]
_PNG = Annotated[str, StringConstraints(max_length=((MAX_ARTWORK_BYTES + 2) // 3) * 4)]


class DirectionRevision(StrictModel):
    deck_revision: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Guide(StrictModel):
    palette: _Style
    motifs: _Style
    framing: _Style
    commander: _Role
    resources: _Role
    creatures: _Role
    spells: _Role


class GuideRequest(DirectionRevision):
    guide: Guide | None


class ReferenceRequest(DirectionRevision):
    png: _PNG | None = None
    notes: str = Field(default="", max_length=ARTWORK_REFERENCE_NOTES_LIMIT)


def _private(payload: dict) -> JSONResponse:
    return JSONResponse(payload, headers={"Cache-Control": "private, no-store"})


def register_artwork_direction_routes(router: APIRouter, store: ArtworkStore, owned_deck) -> None:
    directions = ArtworkDirectionStore(store)
    write = [Depends(_csrf)]

    @router.get("/theme/direction")
    def read(owned=Depends(owned_deck)) -> JSONResponse:
        try:
            proposal = proposed_direction(batch_faces(owned.cards, owned.definition, require_commander=False))
        except ArtworkConflict:
            proposal = proposed_direction([])
        return _private({**directions.read(owned.key).owner_view(), "proposal": proposal})

    @router.put("/theme/direction/guide", dependencies=write)
    def save_guide(body: GuideRequest, owned=Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        directions.set_guide(owned.key, body.guide.model_dump() if body.guide is not None else None)
        return _private({"ok": True})

    @router.get("/theme/direction/reference")
    def read_reference(owned=Depends(owned_deck)) -> JSONResponse:
        png = directions.image(owned.key)
        return _private({"png": base64.b64encode(png).decode("ascii")})

    @router.put("/theme/direction/reference", dependencies=write)
    def save_reference(body: ReferenceRequest, owned=Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        png = None
        if body.png is not None:
            try:
                png = clean_artwork_png(base64.b64decode(body.png, validate=True))
            except (ValueError, binascii.Error) as exc:
                raise HTTPException(422, "The reference must be a supported PNG.") from exc
        directions.set_reference(owned.key, png, body.notes.strip())
        return _private({"ok": True})

    @router.delete("/theme/direction/reference", dependencies=write)
    def remove_reference(body: DirectionRevision, owned=Depends(owned_deck)) -> JSONResponse:
        owned.check_revision(body)
        directions.remove_reference(owned.key)
        return _private({"ok": True})
