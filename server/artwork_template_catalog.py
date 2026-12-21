"""Load the public artwork recipes from a replaceable JSON catalog."""

from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import Field, StringConstraints, model_validator

from .request_auth import StrictModel
from .artwork_typography import TypographyProfile

_BUNDLED = Path(__file__).resolve().parents[1] / "web/src/artwork-recipe-catalog.json"
_OVERRIDE = "artwork-recipe-catalog.json"
_TEMPLATE_SOURCES = _BUNDLED.with_name("artworkTemplateSources.json")
_MAX_BYTES = 1024 * 1024
_ID = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)]
_LABEL = Annotated[str, StringConstraints(min_length=1, max_length=160, pattern=r"^[^\r\n]+$")]
_DIRECTION = Annotated[str, StringConstraints(min_length=1, max_length=2000, pattern=r"^[^\r\n]+$")]
Integration = Annotated[int, Field(strict=True, ge=0, le=100)]
_Groups = Literal["medium", "composition", "frame", "panel", "lettering", "overlap", "palette", "lighting", "surface"]
_BACKGROUND_EFFECTS = {"ember-depth", "weather", "rim-light", "cast-shadow", "soft-fog"}
_GROUP_LABELS = {
    "medium": "Illustration", "composition": "Composition", "frame": "Frame", "panel": "Rules panel",
    "lettering": "Lettering", "overlap": "Overart effects", "palette": "Palette", "lighting": "Lighting",
    "surface": "Surface",
}


class Ingredient(StrictModel):
    id: _ID
    group: _Groups
    title: _LABEL
    direction: _DIRECTION
    description: _DIRECTION | None = None
    specialty: bool = False


class OverartEffect(StrictModel):
    id: _ID
    depth: Literal["behind", "front", "weave"]
    strength: Literal["subtle", "balanced", "bold"]
    edge: Literal["auto", "left", "right", "top", "bottom"]


class StyleBlend(StrictModel):
    id: _ID
    target: Literal["background", "subject", "texture"]


class Recipe(StrictModel):
    choices: dict[_Groups, _ID]
    override: Annotated[str, StringConstraints(max_length=1800)] = ""
    creativeDistance: Literal["restyle", "recompose", "new-scene", "interpretive"] | None = None
    letteringIntegration: Integration | None = None
    typography: TypographyProfile | None = None
    subjectDirection: _DIRECTION | None = None
    deckStyle: _DIRECTION | None = None
    blend: StyleBlend | None = None
    effects: list[OverartEffect] | None = Field(default=None, max_length=3)


class Preset(StrictModel):
    id: _ID
    name: _LABEL
    legacyName: _LABEL
    family: _LABEL
    card: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    caption: _DIRECTION | None = None
    recipe: Recipe


class RecipeCatalog(StrictModel):
    schema_version: Literal[1]
    collections: list[_LABEL] = Field(min_length=1, max_length=64)
    ingredients: list[Ingredient] = Field(min_length=1, max_length=4096)
    presets: list[Preset] = Field(min_length=1, max_length=512)

    @model_validator(mode="after")
    def validate_references(self):
        keys = {(item.group, item.id) for item in self.ingredients}
        if (len(keys) != len(self.ingredients) or len(set(self.collections)) != len(self.collections)
                or len({preset.id for preset in self.presets}) != len(self.presets)):
            raise ValueError("Artwork catalog entries must be unique.")
        families = set(self.collections)
        with _TEMPLATE_SOURCES.open(encoding="utf-8") as stream:
            cards = json.load(stream)
        for preset in self.presets:
            recipe = preset.recipe
            choices = set(recipe.choices.items())
            choices.update(("overlap", effect.id) for effect in recipe.effects or ())
            if recipe.blend:
                choices.add(("medium", recipe.blend.id))
            if preset.family not in families or not choices <= keys or preset.card not in cards:
                raise ValueError(f"Artwork preset {preset.id} has an unknown collection, ingredient, or example card.")
        return self


@lru_cache(maxsize=4)
def _read_catalog(path: Path, modified_ns: int, size: int) -> tuple[RecipeCatalog, bytes, str]:
    with path.open("rb") as stream:
        raw = stream.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("Artwork catalog is larger than 1 MiB.")
    catalog = RecipeCatalog.model_validate_json(raw)
    return catalog, raw, '"' + sha256(raw).hexdigest() + '"'


def _catalog_file(directory: Path) -> tuple[RecipeCatalog, bytes, str]:
    override = directory / _OVERRIDE
    try:
        info = override.stat()
        path = override
    except FileNotFoundError:
        path = _BUNDLED
        info = path.stat()
    return _read_catalog(path, info.st_mtime_ns, info.st_size)


def load_artwork_recipes(directory: Path) -> RecipeCatalog | None:
    try:
        return _catalog_file(directory)[0]
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "The artwork recipe catalog is unavailable. Check the runtime JSON catalog.") from exc


def register_artwork_recipe_catalog(router: APIRouter, directory: Path) -> None:
    @router.get("/recipe-catalog", response_class=Response, responses={200: {"content": {"application/json": {}}}})
    def recipe_catalog(request: Request) -> Response:
        try:
            _, raw, etag = _catalog_file(directory)
        except FileNotFoundError as exc:
            raise HTTPException(404, "No artwork recipe catalog is configured.") from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(503, "The artwork recipe catalog is unavailable. Check the runtime JSON catalog.") from exc
        headers = {"Cache-Control": "no-cache", "ETag": etag}
        if request.headers.get("If-None-Match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(raw, media_type="application/json", headers=headers)


def artwork_recipe_brief(preset: Preset, ingredients: dict[tuple[str, str], str], settings: dict) -> str:
    recipe = preset.recipe
    overrides = settings.get("ingredients", {})
    choices = dict(recipe.choices)
    for group, choice in overrides.items():
        if choice is None:
            choices.pop(group, None)
        elif (group, choice) in ingredients:
            choices[group] = choice
    lines = ["Template recipe:"]
    if recipe.deckStyle and not overrides:
        lines.append("Deck style: " + recipe.deckStyle)
    subject = settings.get("subject_direction", recipe.subjectDirection)
    if subject:
        lines.append("Subject direction: " + subject)
    for group, label in _GROUP_LABELS.items():
        choice = choices.get(group)
        if choice and group != "overlap":
            lines.append(f"{label} [{choice}]: {ingredients[group, choice]}")
    if recipe.blend and recipe.blend.id != choices.get("medium"):
        blend = recipe.blend
        lines.append(f"Style blend [{blend.id}]: {blend.target}; {ingredients['medium', blend.id]}")
    effects = recipe.effects
    if effects is None and choices.get("overlap"):
        effect_id = choices["overlap"]
        depth = "behind" if effect_id in _BACKGROUND_EFFECTS else "weave"
        effects = [OverartEffect(id=effect_id, depth=depth, strength="balanced", edge="auto")]
    for effect in effects or ():
        lines.append(f"Overart effects [{effect.id}]: {effect.depth}/{effect.strength}/{effect.edge}; "
                     f"{ingredients['overlap', effect.id]}")
    integration = settings.get("lettering_integration", recipe.letteringIntegration)
    if integration is not None:
        lines.append(f"Lettering integration: {integration}")
    distance = settings.get("creative_distance", recipe.creativeDistance)
    if distance:
        lines.append("Creative distance: " + distance)
    profile = settings.get("typography", recipe.typography)
    if profile is not None:
        profile = TypographyProfile.model_validate(profile)
        lines.append("Typography: " + profile.model_dump_json())
    override = settings.get("direction", recipe.override).strip()
    if override:
        lines.append("Custom direction (takes precedence over template styling): " + override)
    return "\n".join(lines)
