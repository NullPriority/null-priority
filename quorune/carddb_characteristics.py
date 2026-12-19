from __future__ import annotations

import copy
from typing import Any, Mapping

from .carddb import CardRecord, PhysicalLayout, library_uses_front, split_rules_fields
from .card_printing import canonical_printing_name, normalized_printing_name
from .cast_face_offers import CURRENT_CAST_FACE_OFFERS_VERSION
from .model import CardInstance
from .shared_type_doors import printed_shared_type_faces
from .omen import omen_characteristic_face, omen_faces
from .rules.face_characteristic_values import (
    current_face_mana_value,
    printed_face_colors,
    printed_face_mana_value,
)
from .defined_token_faces import (
    DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_IDENTITY_FIELD, defined_token_characteristic_values,
    defined_token_current_characteristics, defined_token_copiable_characteristics,
)


def _custom_object_characteristics(card: CardInstance) -> Mapping[str, Any]:
    values = dict(defined_token_characteristic_values(card))
    if DEFINED_TOKEN_FACES_FIELD in values:
        return defined_token_current_characteristics(card, values)
    return values


def is_normal_printing(record: Any, oracle_id: str) -> bool:
    return type(record) is CardRecord and record.layout == "normal" and not record.faces and record.oracle_id == oracle_id


def separate_custom_display_text(
    card: CardInstance,
    characteristics: Mapping[str, Any],
) -> dict[str, Any]:
    """Keep current custom-object display prose out of execution inputs."""

    result = dict(characteristics)
    custom = (
        card.annotations.get("object_characteristics")
        or card.annotations.get("token_characteristics")
        or card.annotations.get("copy_overrides")
        or {}
    )
    if type(custom) is dict and not custom:
        return result
    from .rules.copied_flip_faces import current_flip_copy_values
    custom = current_flip_copy_values(card, custom)
    from .entry_copy import COPIABLE_ORACLE_FIELD, COPIABLE_FACE_FIELD
    for field in (COPIABLE_ORACLE_FIELD, COPIABLE_FACE_FIELD):
        if field in custom:
            result[field] = custom[field]
    if "display_text" in custom:
        result["display_oracle_text"] = str(
            result.get("oracle_text") or ""
        )
        result["oracle_text"] = str(
            result.get("executable_oracle_text") or ""
        )
    return result


# CR 200.1-3, 206 and 207. Keep copy provenance and internal ability
# descriptors intact while excluding physical printing and decoration data.
_PRINT_ONLY = frozenset({
    "illustration", "illustration_id", "image_uris", "artist", "artist_ids",
    "illustration_credit", "legal_text", "collector_number", "set", "set_name",
    "expansion_symbol", "rarity", "watermark", "flavor_text", "flavor_name",
    "printed_name", "printed_type_line", "printed_text", "frame", "border_color",
    "raw", "printing", "card_back_id", "set_code", "scryfall_id", "provider_id",
    "language", "lang", "finish", "finishes", "marks", "credit", "legal",
    "security_stamp", "holofoil_stamp", "stamp", "foil", "nonfoil", "oversized",
    "promo", "promo_types", "variation", "variation_of", "border", "released_at",
    "full_art", "textless", "highres_image", "printed_mana_cost", "illustration_artist",
    "promotion", "frame_effects", "image_status", "set_id", "set_type",
    "artist_id", "illustrator", "artist_credit", "art_crop", "image_uri",
    "collector_info", "collector_number_sort", "flavor", "flavour_text",
    "printed_power", "printed_toughness", "printed_loyalty", "printed_defense",
    "printed_colors", "printed_keywords", "printed_oracle_text", "printed_language",
    "printed_color_indicator", "printing_id", "set_symbol", "expansion",
})


def _copy_values(values: Mapping[str, Any]) -> dict[str, Any]:
    # Both the token and spell capture paths pass through this boundary.
    # Leave nested compiled program payloads and rules provenance intact.
    def physical(key: str) -> bool:
        key = str(key).casefold().replace("-", "_")
        return (key in _PRINT_ONLY or "copyright" in key
                or key.startswith(("printing_", "expansion_symbol_", "collector_", "illustration_"))
                or (key.startswith("printed_") and key not in {"printed_face_id", "printed_identity"}))

    from .rules.copied_flip_faces import COPIED_FLIP_FACES, CopiedFlipFaces

    from .defined_token_faces import (
        DefinedTransformingToken, DEFINED_TOKEN_UNIFORM_COPY_FIELD,
    )

    def characteristics(fields):
        return {key: value for key, value in fields.items() if not physical(key)}

    result = characteristics(values)
    if DEFINED_TOKEN_FACES_FIELD in result:
        descriptor = DefinedTransformingToken.from_dict(result[DEFINED_TOKEN_FACES_FIELD]).to_dict()
        if descriptor["schema_version"] == 2:
            for side in ("front", "back"):
                face = descriptor[side]
                face["characteristics"] = characteristics(face["characteristics"])
        result[DEFINED_TOKEN_FACES_FIELD] = descriptor
    if DEFINED_TOKEN_UNIFORM_COPY_FIELD in result:
        result[DEFINED_TOKEN_UNIFORM_COPY_FIELD] = characteristics(result[DEFINED_TOKEN_UNIFORM_COPY_FIELD])
    if COPIED_FLIP_FACES in result:
        # Recopy and subsequent flips can expose either face. Filter just the
        # typed characteristic maps, never unrelated compiled ability payloads.
        descriptor = CopiedFlipFaces.from_dict(result[COPIED_FLIP_FACES]).to_dict()
        for side in ("normal", "alternative"):
            face = descriptor[side]
            descriptor[side] = characteristics(face)
        result[COPIED_FLIP_FACES] = descriptor
    return copy.deepcopy(result)


def custom_copyable_characteristics(card: CardInstance) -> dict[str, Any]:
    """Return isolated custom-object copiable values with typed text roles."""

    values = card.annotations.get("token_characteristics") or {}
    if DEFINED_TOKEN_FACES_FIELD in values:
        values = defined_token_current_characteristics(card)
    result = _copy_values(values)
    result.setdefault("name", card.printed_name)
    result.setdefault("mana_cost", "")
    result.setdefault("mana_value", 0)
    result.setdefault("type_line", "Token")
    if "display_text" in result:
        result.setdefault("executable_oracle_text", "")
    else:
        result.setdefault("oracle_text", "")
    result.setdefault("keywords", [])
    result.setdefault("colors", [])
    result.setdefault("produced_mana", [])
    return result


def copiable_card_characteristics(card, record, base, *, host=None):
    """Capture copiable values while keeping a derived original value separate."""
    from .card_program_faces import selected_face_id
    from .rules.copied_flip_faces import current_flip_copy_values
    result = _copy_values(base)
    overrides = current_flip_copy_values(card, card.annotations.get("copy_overrides") or {})
    result.update(_copy_values(overrides))
    if host is not None:
        from .rules.prototype import prototype_copy_fields

        result.update(prototype_copy_fields(host, card, record, overrides))
    if DEFINED_TOKEN_FACES_FIELD in result or DEFINED_TOKEN_IDENTITY_FIELD in card.annotations:
        # Creation identity may restore dormant physical faces after capture.
        result = _copy_values(defined_token_copiable_characteristics(card, result))
    # A replacement without provenance (such as a single-faced creature)
    # must not regain the physical printing's dormant faces on recopy.
    original = (card.annotations.get("copy_overrides") is None
                and card.annotations.get("token_characteristics") is None and not card.face_down)
    if original and record is not None and record.faces:
        from .entry_copy import COPIABLE_ORACLE_FIELD, COPIABLE_FACE_FIELD
        result.setdefault(COPIABLE_ORACLE_FIELD, record.oracle_id)
        # A combined split view has no selected face. The oracle identifies
        # both descriptors without binding a stale or first printed half.
        if record.layout != "split" or result.get("name") != record.name:
            result.setdefault(COPIABLE_FACE_FIELD, selected_face_id(record, card))
    if (original and record is not None and record.layout == 'transform' and len(record.faces) == 2
            and selected_face_id(record, card) == record.faces[1].get('name')):
        # Mana value is derived, rather than itself copied. The back face's
        # own copiable mana cost remains empty under CR 202.3b and 707.2.
        result['mana_value'] = printed_face_mana_value({'mana_cost': result.get('mana_cost') or ''})
    return result


def _library_front(record: CardRecord) -> Mapping[str, Any]:
    frame = omen_faces(record)
    return frame.main if frame is not None else record.faces[0]


def library_reveal_printed_identity(record: CardRecord) -> tuple[str, str]:
    """Read the public identity of the physical card before it changes zones."""
    if record.faces and (library_uses_front(record.layout) or record.layout == "battle"):
        front = _library_front(record)
        return str(front["name"]), str(front["type_line"])
    return record.name, record.type_line


def _shared_type_split_characteristics(card: CardInstance, record: CardRecord) -> dict[str, Any] | None:
    if (card.shared_type_doors is None or not card.shared_type_doors.printed
            or card.annotations.get("copy_overrides") is not None):
        return None
    faces = printed_shared_type_faces(record)
    doors = card.shared_type_doors.rebind(tuple(face["name"] for face in faces))
    unlocked = tuple(face for face in faces if face["name"] in doors.unlocked)
    from .rules.room_copy_values import combine_room_faces

    selected = tuple({
        "name": face["name"], "mana_cost": str(face.get("mana_cost") or ""),
        "mana_value": printed_face_mana_value(face), "colors": printed_face_colors(face),
        "display_text": str(face.get("oracle_text") or ""),
    } for face in unlocked)
    fields = combine_room_faces(selected, faces[0]["type_line"])
    text = fields.pop("display_text")
    fields.pop("activated_abilities")
    return {
        **fields, "oracle_text": text, "executable_oracle_text": text,
        "keywords": list(record.keywords) if unlocked else [],
        "produced_mana": [], "ability_fragments": [],
    }


def shared_type_copy_display_values(values: Mapping[str, Any]) -> dict[str, Any]:
    """Keep copied door text as display data beside its typed ability catalog."""
    result = dict(values)
    result["display_text"] = result.pop("oracle_text", "")
    result["executable_oracle_text"] = ""
    return result


def _rules_name_keys(names: tuple[str, ...]) -> set[str]:
    return {key for name in names if name.strip() and (key := normalized_printing_name(name))}


def choose_rules_name(record: CardRecord, name: str) -> str | None:
    """Resolve exactly one English Oracle face, including reviewed alternate names."""
    from .rules.fuse import single_rules_name, split_face_names

    if type(name) is not str or not single_rules_name(name.strip()):
        return None
    if getattr(record, "layout", None) == "split" and split_face_names(record) is None:
        return None
    candidates = [face.get("name") for face in record.faces] if record.faces else [record.name]
    key = normalized_printing_name(name.strip())
    matches = [label for label in candidates
               if key and single_rules_name(label) and normalized_printing_name(label) == key]
    return matches[0] if len(matches) == 1 else None


def same_rules_name(first: tuple[str, ...], second: tuple[str, ...], *others: tuple[str, ...]) -> bool:
    """CR 201.2a requires a single name common to the entire group."""
    shared = _rules_name_keys(first)
    for names in (second, *others):
        shared.intersection_update(_rules_name_keys(names))
        if not shared:
            return False
    return True


def different_rules_names(*groups: tuple[str, ...]) -> bool:
    """CR 201.2b permits an empty selection, but no nameless member."""
    seen: set[str] = set()
    for group in groups:
        keys = _rules_name_keys(group)
        if not keys or not seen.isdisjoint(keys):
            return False
        seen.update(keys)
    return True


def public_object_rules_names(
    card: CardInstance, effective: Mapping[str, Any], record: CardRecord | None = None,
) -> tuple[str, ...]:
    """Read public rules names from the current object and its typed face data."""

    if getattr(card, "object_kind", None) == "emblem":
        if card.zone != "command" or card.face_down or card.phased_out:
            return ()
        # Never promote a creator's display label to a rules name.
        name = _emblem_name(card)
        return (name,) if name and effective.get("name") == name else ()
    if card.zone not in {"battlefield", "graveyard"} or card.face_down or card.phased_out:
        return ()
    if card.zone == "graveyard" and record is not None and record.faces:
        if library_uses_front(record.layout) or record.layout in {"split", "omen", "battle"}:
            return library_card_rules_names(record)

    name = effective.get("name")
    if type(name) is not str or not name.strip():
        return ()
    if card.zone == "battlefield":
        from .rules.room_copy_values import current_room_rules_names

        room_names = current_room_rules_names(card, name)
        primary = (name,) if room_names is None else room_names
        additional = effective.get("additional_rules_names", ())
        if type(additional) not in (tuple, list) or any(
            type(part) is not str or not part.strip() or part != part.strip()
            for part in additional
        ):
            raise ValueError("Invalid additional battlefield rules names")
        return tuple(dict.fromkeys(canonical_printing_name(part)
                                   for part in (*primary, *additional)))
    return (canonical_printing_name(name),)


def public_stack_rules_names(card: CardInstance, effective: Mapping[str, Any],
        record: CardRecord | None = None) -> tuple[str, ...]:
    """Read current public spell names, retaining typed fused split names."""
    if card.zone != 'stack' or card.face_down or card.phased_out:
        return ()
    name = effective.get('name')
    if type(name) is not str or not name or name != name.strip():
        raise ValueError('A visible spell requires explicit current public rules names')
    return cast_spell_rules_names(name, record)


def cast_spell_rules_names(name: str, record: CardRecord | None) -> tuple[str, ...]:
    """Read an announced spell's name or the names of its fused split halves."""
    if not name:
        return ()
    if record is not None and record.faces and record.layout == 'split' and name == record.name:
        return library_card_rules_names(record)
    return (canonical_printing_name(name),)


def public_exile_rules_names(card: CardInstance, record: CardRecord | None) -> tuple[str, ...]:
    """Read outside-stack rules names of a current face-up card in exile."""
    if card.zone != "exile" or card.face_down or record is None:
        return ()
    return library_card_rules_names(record)


def public_revealed_library_rules_names(card: CardInstance, record: CardRecord | None) -> tuple[str, ...]:
    """Read typed outside-stack names only for an already authorized library reveal."""
    if card.zone != 'library' or record is None:
        raise ValueError('Revealed library names require the original library card and record')
    return library_card_rules_names(record)


def library_card_rules_names(record: CardRecord) -> tuple[str, ...]:
    """Read an outside-stack library card's typed rules names inside its owner."""
    if record.layout == "split":
        from .rules.fuse import split_face_names
        names = split_face_names(record)
        if names is None:
            raise ValueError("Invalid split printing")
        return tuple(canonical_printing_name(name) for name in names)
    if record.faces:
        return (canonical_printing_name(_library_front(record)["name"]),)
    if type(record.name) is not str or not record.name:
        raise ValueError('A revealed library card lost its rules name')
    return (canonical_printing_name(record.name),)


def _emblem_name(card: CardInstance) -> str:
    from .ring_state import RING_STATE_ANNOTATION, _owned_emblem_identity
    from .ring_model import RingEmblemState, RingStateError

    if RING_STATE_ANNOTATION not in card.annotations:
        return ""
    state = RingEmblemState.from_dict(card.annotations[RING_STATE_ANNOTATION])
    if state.emblem != _owned_emblem_identity(card, state.player):
        raise RingStateError("Ring name requires its retained emblem identity")
    return "The Ring"


def _double_faced_keywords(face: Mapping[str, Any], record: CardRecord, text: str) -> list[str]:
    """Derive a DFC face's own printed keywords when Scryfall stores keywords only on the card."""
    explicit = face.get("keywords")
    if explicit is not None:
        return list(explicit)
    from .compiler.oracle_source_text import without_parenthetical_reminder

    clauses = set()
    for line in without_parenthetical_reminder(text).splitlines():
        parts = [part.strip().casefold() for part in line.split(",") if part.strip()]
        if parts:
            clauses.update(parts)
    return [kw for kw in record.keywords if kw.casefold() in clauses]


def _optional_parts(values: Mapping[str, Any]) -> dict[str, Any]:
    """CR 109.3. Preserve represented modifiers and indicators without copying decoration."""
    return {key: copy.deepcopy(values[key])
            for key in ("hand_modifier", "life_modifier", "color_indicator")
            if values.get(key) is not None}


def base_card_characteristics(
    card: CardInstance,
    record: CardRecord | None,
    *,
    cast_face_version: int | None = CURRENT_CAST_FACE_OFFERS_VERSION,
    public_zone_front_faces: bool = False,
    split_permanent_face_values_version: int | None = 1,
) -> dict[str, Any]:
    """Adapt printed or custom object data to the shared evaluator schema."""

    values = _custom_object_characteristics(card)
    if card.object_kind == "emblem":
        # Both compiled and linked emblems provide only abilities and a
        # display label. Only retained Ring identity supplies a rules name.
        record = None
        values = {key: values[key] for key in ("oracle_text", "display_text", "ability_fragments")
                  if key in values}
        values["type_line"] = ""
    if record is None or "display_text" in values:
        legacy_text = str(values.get("oracle_text", ""))
        display_text = str(
            values.get(
                "display_text",
                legacy_text or (record.oracle_text if record else ""),
            )
        )
        return {
            "name": _emblem_name(card) if card.object_kind == "emblem" else values.get('name',card.printed_name) if DEFINED_TOKEN_FACES_FIELD in values or DEFINED_TOKEN_IDENTITY_FIELD in card.annotations else card.printed_name,
            "mana_cost": str(
                values.get("mana_cost", record.mana_cost if record else "")
            ),
            "mana_value": values.get(
                "mana_value", record.mana_value if record else 0
            ),
            "type_line": str(
                values.get(
                    "type_line", record.type_line if record else "Token"
                )
            ),
            **_optional_parts(values),
            "oracle_text": display_text,
            "executable_oracle_text": legacy_text,
            "power": values.get("power"),
            "toughness": values.get("toughness"),
            "loyalty": values.get("loyalty"),
            "defense": values.get("defense"),
            "keywords": list(
                values.get("keywords", record.keywords if record else [])
            ),
            "colors": list(
                values.get("colors", record.colors if record else [])
            ),
            "produced_mana": list(
                values.get(
                    "produced_mana",
                    record.produced_mana if record else [],
                )
            ),
            "ability_fragments": list(
                values.get("ability_fragments", [])
            ),
        }

    shared_type_values = _shared_type_split_characteristics(card, record)
    if shared_type_values is not None:
        return shared_type_values
    from .card_program_faces import retained_printed_flip_face

    face = retained_printed_flip_face(record, card)
    if (record.layout == "adventure" and cast_face_version is not None
            and card.zone != "stack" and not card.face_down
            and card.annotations.get("prospective_cast_face") is not True):
        from .characteristic_evaluation import type_parts
        normal = [f for f in record.faces if "adventure" not in type_parts(str(f.get("type_line") or ""))[1]]
        if len(normal) == 1:
            face = normal[0]
    if face is None:
        face = omen_characteristic_face(card, record, cast_face_version=cast_face_version)
    if (face is None and PhysicalLayout.read(record.layout).double_faced
            and cast_face_version is not None and len(record.faces) == 2
            and card.zone in {"hand", "library", "outside_game", "outside"}
            and not card.face_down and card.annotations.get("prospective_cast_face") is not True):
        face = record.faces[0]
    elif (face is None and public_zone_front_faces and PhysicalLayout.read(record.layout).double_faced
            and len(record.faces) == 2
            and (card.zone in {'graveyard', 'exile', 'command'} or (card.zone == 'battlefield' and not card.active_face))
            and not card.face_down and card.annotations.get('prospective_cast_face') is not True):
        face = record.faces[0]
    elif face is None and card.active_face:
        face = next(
            (
                value
                for value in record.faces
                if str(value.get("name") or "") == card.active_face
            ),
            None,
        )
    if record.layout=='prepare' and not values.get('is_prepare_spell'):
        face=record.faces[0]
    selected = face is not None and (
        record.layout != "split" or card.zone == "stack"
        or card.annotations.get("prospective_cast_face") is True
        or (
            split_permanent_face_values_version is not None and card.zone == "battlefield"
            and printed_shared_type_faces(record)
        )
    )
    # Selection governs every face characteristic. A residual active_face
    # cannot narrow the name, cost, types or text of a combined split card.
    if not selected:
        face = None
    # Split and flip printings can index both halves together. Never
    # infer a selected half's keyword or production from its sibling.
    indexes = face if selected and record.layout in {"split", "flip"} else None
    if selected and PhysicalLayout.read(record.layout).double_faced and cast_face_version is not None:
        if card.zone not in {"stack", "battlefield"} and card.annotations.get("prospective_cast_face") is not True:
            indexes = face
    cost_face = record.faces[0] if selected and record.layout == "flip" else face
    text = str(face.get("oracle_text") or "") if face else record.oracle_text
    type_line = str(face.get("type_line") or "") if face else record.type_line
    if record.layout == "split" and face is None:
        from .rules.fuse import split_face_names
        if split_face_names(record) is None:
            raise ValueError("Invalid split printing")
        type_line, text = split_rules_fields(record.faces, type_line, text)
    return {
        "name": str(face.get("name")) if face else record.name,
        "mana_cost": str(cost_face.get("mana_cost") or "") if cost_face else record.mana_cost,
        "mana_value": current_face_mana_value(record, cost_face) if selected else record.mana_value,
        "type_line": type_line,
        "oracle_text": text,
        "executable_oracle_text": text,
        **_optional_parts(face if face else {}),
        "power": face.get("power") if face else record.power,
        "toughness": face.get("toughness") if face else record.toughness,
        "loyalty": face.get("loyalty") if face else record.loyalty,
        "defense": face.get("defense") if face else record.defense,
        "keywords": (
            _double_faced_keywords(indexes, record, text)
            if indexes is not None and PhysicalLayout.read(record.layout).double_faced
            else list(indexes.get("keywords") or ()) if indexes is not None else list(record.keywords)
        ),
        "colors": (list(record.colors) if record.layout == "flip" else
                   printed_face_colors(cost_face) if selected else list(record.colors)),
        "produced_mana": list(indexes.get("produced_mana") or ()) if indexes is not None else list(record.produced_mana),
        "ability_fragments": [],
    }


__all__ = [
    "base_card_characteristics",
    "public_object_rules_names",
    "custom_copyable_characteristics",
    "copiable_card_characteristics",
    "separate_custom_display_text",
]
