"""Models, persistence helpers, and style-reference helpers for artwork templates."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import time
from typing import Annotated, Literal

from fastapi import HTTPException, Request
from PIL import Image
from pydantic import Field, StringConstraints

from quorune.carddb import CardDatabase, PrintedCardFace

from .artwork_recipe_library import ArtworkRecipeLibrary
from .artwork_studio_direction import ARTWORK_DIRECTION_PRIORITY, ArtworkDirection
from .artwork_template_catalog import Integration, load_artwork_recipes
from .artwork_typography import TypographyProfile
from .deck_artwork import ArtworkDeck, ArtworkStore
from .deck_artwork_media import MAX_ARTWORK_BYTES, portrait_prompt
from .permissions import require_live_permission
from .request_auth import HexId32, RequestRuntime, Sha256Hex, StrictModel, _bearer

_PERMISSION = "artwork.manage_templates"
_ID = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
_DIGEST = Sha256Hex
_UUID = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]
_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
_CARD_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_ORACLE = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(?:(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?$")]
_VERSION = Annotated[int, Field(ge=0)]
_RUN_ID = HexId32
_INGREDIENT_GROUP = Literal["medium", "composition", "frame", "panel", "lettering", "palette", "lighting", "surface"]
_QUEUE_KEY = ArtworkDeck("artwork-template-management", "collection", "gallery-previews")
_RECIPE = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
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


def _style_reference(
    artwork: ArtworkStore, template: str, published: str | None, *, style_previews: Path | None = None,
) -> bytes | None:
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
        source = (style_previews if style_previews is not None else _STYLE_PREVIEWS) / (template + ".webp")
        if not source.is_file():
            return None
    output = BytesIO()
    with Image.open(source) as image:
        image.thumbnail((630, 880), Image.Resampling.LANCZOS)
        image.convert("RGB").save(output, format="PNG")
    return output.getvalue()


def deck_frame_reference(
    artwork: ArtworkStore, direction: ArtworkDirection, *, style_previews: Path | None = None,
) -> bytes | None:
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
                return _style_reference(artwork, *reference, style_previews=style_previews)
            matches.append(reference)
    return _style_reference(artwork, *matches[0], style_previews=style_previews) if len(matches) == 1 else None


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
