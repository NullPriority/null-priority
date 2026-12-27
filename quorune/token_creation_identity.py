from __future__ import annotations

"""Read-only token identity and copiable-value planning.

No refs are allocated, live objects mutated or entry events dispatched here.
The creation transaction owns commitment of the returned values.
"""

import copy
from typing import Any, Mapping, Protocol

from .fixed_token_production import (
    PREDEFINED_TOKENS,
    TOKEN_LITERAL_NAME_VERSION_FIELD,
    predefined_token_identity,
    FixedTokenProductionError,
    literal_token_name_version,
    fixed_ordinary_token_name,
)
from .runtime_alias import lookup_runtime_alias
from .model import CardInstance
from .token_copy_value_model import predefined_token_name_mode
from .token_copy_value_model import token_copy_value_mode,token_copy_value_annotations
from .face_down_characteristics_model import face_down_characteristics_mode
from .face_down_copy import anonymous_face_down_values,token_snapshot_identity
from .defined_token_faces import (
    DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_ACTIVE_FACE_FIELD,
    DEFINED_TOKEN_IDENTITY_FIELD, defined_token_creation_identity,
)


class TokenIdentityHost(Protocol):
    card_db: Any
    state: Any

    @property
    def seats(self) -> list[str]: ...

    def _resolve_object(self, seat: str, ref: str, *, zones: set[str]) -> CardInstance: ...
    def _copyable_characteristics(self, card: CardInstance) -> Mapping[str, Any]: ...
    def _stable_runtime_id(self, namespace: str, value: str) -> str: ...
    def display_name(self, object_id: str) -> str: ...


class TokenCreationError(ValueError):
    pass


def token_copy_snapshot(
    host: TokenIdentityHost,
    source: CardInstance,
) -> dict[str, Any]:
    """Capture one public copiable-value snapshot for later token creation."""

    copyable = copy.deepcopy(dict(host._copyable_characteristics(source)))
    from .token_copy_faces import token_creation_copy_faces
    copyable=token_creation_copy_faces(host,source,copyable)
    from .entry_copy import COPIABLE_ORACLE_FIELD
    from .token_copy_faces import copied_object_name
    if anonymous_face_down_values(host,copyable):
        oracle_id,printed_name=token_snapshot_identity(host,source,copyable)
    else:
        anonymous=token_copy_value_mode(host)==1 and str(copyable.get(COPIABLE_ORACLE_FIELD) or '').startswith('custom-copy:')
        oracle_id=copyable[COPIABLE_ORACLE_FIELD] if anonymous else source.oracle_id
        printed_name=copied_object_name(host,source,copyable) if token_copy_value_mode(host)==1 else source.printed_name
    return {
        "oracle_id": oracle_id,
        "printed_name": printed_name,
        "annotations": {
            "copied_from": source.object_id,
            "copy_overrides": copyable,
        },
        "characteristics": copyable,
    }


def _validate_copy_snapshot(snapshot: Mapping[str, Any]) -> None:
    """Validate the envelope before disqualifying a model or applying exceptions."""
    if not isinstance(snapshot, Mapping) or set(snapshot) != {"oracle_id", "printed_name", "annotations", "characteristics"}:
        raise TokenCreationError("Token copy snapshot fields are closed")
    if (not isinstance(snapshot["annotations"], Mapping)
            or not isinstance(snapshot["characteristics"], Mapping)
            or type(snapshot["oracle_id"]) is not str or not snapshot["oracle_id"]
            or type(snapshot["printed_name"]) is not str):
        raise TokenCreationError("Malformed token copy snapshot")
    # Recipes, direct snapshots and no-exception batches consume the same
    # envelope. Aftercare is separate from the object's copiable values.
    _validate_token_projection(snapshot["characteristics"])
    _validate_token_projection(snapshot["annotations"])
    if "copy_overrides" in snapshot["annotations"]:
        _validate_token_projection(snapshot["annotations"]["copy_overrides"])


def _validate_token_projection(values: Mapping[str, Any]) -> None:
    from .copy_value_types import validate_copy_fields

    if not isinstance(values, Mapping):
        raise TokenCreationError("Expected projected token values")
    try:
        validate_copy_fields(values)
    except ValueError as exc:
        raise TokenCreationError(str(exc)) from exc


def _copied_token_identity(
    host: TokenIdentityHost,
    controller: str,
    *,
    copy_of: Any,
    name: str,
    characteristics: Mapping[str, Any],
    ref: str,
    copy_source_zone: str = "battlefield",
    copy_snapshot: Mapping[str, Any] | None = None,
) -> tuple[str, str, str, dict[str, Any]]:
    _validate_token_projection(characteristics)
    if copy_snapshot is not None:
        _validate_copy_snapshot(copy_snapshot)
        annotations = copy.deepcopy(dict(copy_snapshot["annotations"]))
        from .copy_value_types import require_copy_colors

        overrides = copy.deepcopy(dict(copy_snapshot["characteristics"]))
        if token_copy_value_mode(host) == 1:
            overrides = require_copy_colors(overrides)
        if name:
            if DEFINED_TOKEN_FACES_FIELD in overrides:
                from .token_copy_recipes import TokenCopyExceptionSpec, apply_copy_exception
                overrides = apply_copy_exception(overrides, TokenCopyExceptionSpec(name=name,schema_version=3))
            else:
                overrides["name"] = name
        overrides.update(copy.deepcopy(dict(characteristics)))
        annotations["copy_overrides"] = overrides
        annotations.update(token_copy_value_annotations(host))
        annotations.pop(DEFINED_TOKEN_IDENTITY_FIELD, None)
        annotations.update(defined_token_creation_identity(overrides))
        return (
            ref,
            str(copy_snapshot["oracle_id"]),
            name or str((overrides.get('name') if token_copy_value_mode(host)==1 else None)
                        or copy_snapshot["printed_name"]),
            annotations,
        )
    original = host._resolve_object(
        controller,
        str(copy_of),
        zones={copy_source_zone},
    )
    from .defined_token_faces import defined_token_definition,defined_token_characteristic_values
    if (token_copy_value_mode(host) is None and defined_token_definition(original) is None
            and not (original.face_down and face_down_characteristics_mode(host)==1)
            and DEFINED_TOKEN_FACES_FIELD not in defined_token_characteristic_values(original)):
        # Historical direct copies retain their original annotation payload.
        annotations = copy.deepcopy(original.annotations)
        annotations['copied_from'] = original.object_id
        overrides = dict(annotations.get('copy_overrides') or {})
        if name:overrides['name'] = name
        overrides.update(characteristics);annotations['copy_overrides'] = overrides
        return ref,original.oracle_id,name or host.display_name(original.object_id),annotations
    return _copied_token_identity(host, controller, copy_of=copy_of, name=name,
        characteristics=characteristics, ref=ref, copy_source_zone=copy_source_zone,
        copy_snapshot=token_copy_snapshot(host, original))


def _resolve_oracle_token_reference(host, name, characteristics):
    from .fixed_token_production import (
        ORACLE_TOKEN_ID, ORACLE_TOKEN_NAME, ORACLE_TOKEN_REFERENCE,
        oracle_reference_token_record, require_oracle_token_activations,
    )

    if name != ORACLE_TOKEN_NAME or characteristics != {ORACLE_TOKEN_REFERENCE: ORACLE_TOKEN_ID}:
        raise TokenCreationError("Expected an exact Oracle token reference without literal overrides")
    try:
        child = oracle_reference_token_record(host.card_db)
        if _token_catalog_record(host, name, {}) != child:
            raise TokenCreationError("The bare-name resolution differs from the admitted reference")
        require_oracle_token_activations(
            host.semantics.programs_for_oracle(child.oracle_id), host.semantic_program_is_current_trusted,
        )
    except FixedTokenProductionError as exc:
        raise TokenCreationError(str(exc)) from exc
    return child.name, {}


def _ordinary_token_inputs(
    host: TokenIdentityHost, name: str, characteristics: Mapping[str, Any] | None,
) -> tuple[str, dict[str, Any]]:
    """Use the same typed definitions as the fixed-token compiler for bare subtypes."""
    from .standard_token_abilities import standard_token_characteristics
    from .fixed_token_production import ORACLE_TOKEN_REFERENCE
    if ORACLE_TOKEN_REFERENCE in (characteristics or {}):
        return _resolve_oracle_token_reference(host, name, characteristics)

    # A color override or keyword rider modifies the predefined definition. An explicit
    # typed body (including a literal name) owns its own characteristics.
    if name and predefined_token_name_mode(host) == 1 and set(characteristics or ()) <= {"keywords", "colors"}:
        rider = (characteristics or {}).get("keywords", ())
        profile = PREDEFINED_TOKENS.get(f"{name.casefold()} token")
        if profile is not None:
            modifiers = characteristics or {}
            name, characteristics = predefined_token_identity(profile.name, profile.characteristics)
            if "colors" in modifiers:
                colors = modifiers["colors"]
                if (not isinstance(colors, (tuple, list))
                        or any(type(color) is not str or color not in "WUBRG" or len(color) != 1
                               for color in colors) or len(set(colors)) != len(colors)):
                    raise TokenCreationError("Expected distinct token colors")
                characteristics["colors"] = list(colors)
            if not isinstance(rider, (list, tuple)) or any(
                    type(word) is not str or not word.strip() for word in rider):
                raise TokenCreationError("Expected token keyword modifiers")
            if rider:
                keywords = list(characteristics.get("keywords", ()))
                seen = {word.casefold() for word in keywords}
                for word in rider:
                    if word.casefold() not in seen:
                        seen.add(word.casefold())
                        keywords.append(word)
                characteristics["keywords"] = keywords
        elif name.casefold() in {
            "incubator", "heartwood", "cursed role", "monster role", "royal role",
            "sorcerer role", "virtuous role", "wicked role", "young hero role",
        }:
            raise TokenCreationError("Predefined token needs its specialized definition")
    try:
        return name, standard_token_characteristics(characteristics)
    except ValueError as exc:
        raise TokenCreationError(str(exc)) from exc


def _token_catalog_record(host: TokenIdentityHost, name: str, values: Mapping[str, Any]):
    """CR 111.11. Only a bare name requests Oracle characteristics in current games."""
    try:
        literal = literal_token_name_version(values)
    except FixedTokenProductionError as exc:
        raise TokenCreationError(str(exc)) from exc
    if literal is not None and DEFINED_TOKEN_FACES_FIELD in values:
        raise TokenCreationError("A literal token name cannot override defined faces")
    if literal is not None or DEFINED_TOKEN_FACES_FIELD in values:
        return None
    if predefined_token_name_mode(host) == 1 and (values or not name):
        return None
    record = lookup_runtime_alias(host.card_db, name)
    if record is not None and predefined_token_name_mode(host) == 1:
        from .carddb import _NONCARD_LAYOUTS

        if getattr(record, "layout", None) in _NONCARD_LAYOUTS:
            try:
                return host.card_db.lookup(name, fuzzy=False, nameable_only=True, prefer_deck_cards=False)
            except KeyError as exc:
                raise TokenCreationError("Token name requires an Oracle card") from exc
    return record


def _new_token_definition(
    host: TokenIdentityHost,
    name: str,
    characteristics: Mapping[str, Any],
) -> tuple[str | None, str, dict[str, Any]]:
    """Share source-owned identity and historical lookup between preview and entry."""
    from .fixed_token_production import ORACLE_TOKEN_REFERENCE

    if ORACLE_TOKEN_REFERENCE in (characteristics or {}):
        name, values = _resolve_oracle_token_reference(host, name, characteristics)
    elif characteristics and set(characteristics) - {"keywords", "colors"}:
        values = dict(characteristics)
    else:
        name, values = _ordinary_token_inputs(host, name, characteristics)
    record = _token_catalog_record(host, name, values)
    values.pop(TOKEN_LITERAL_NAME_VERSION_FIELD, None)
    oracle_id = record.oracle_id if record is not None else None
    printed_name = record.name if record is not None else name
    if not printed_name:
        subtypes = str(values.get("type_line") or "").partition("—")[2].strip()
        printed_name = fixed_ordinary_token_name(subtypes)
    annotations = {
        "token_characteristics": copy.deepcopy(values),
        **defined_token_creation_identity(values),
        **token_copy_value_annotations(host),
    }
    if values:
        annotations["copy_overrides"] = copy.deepcopy(values)
    return oracle_id, printed_name, annotations


def _new_token_identity(
    host: TokenIdentityHost,
    *,
    name: str,
    characteristics: Mapping[str, Any],
    ref: str,
) -> tuple[str, str, str, dict[str, Any]]:
    oracle_id, printed_name, annotations = _new_token_definition(host, name, characteristics)
    return ref, _token_oracle_id(host, oracle_id, ref), printed_name, annotations


def _token_oracle_id(host: TokenIdentityHost, oracle_id: str | None, ref: str) -> str:
    if oracle_id is None:
        return "custom-token:" + host._stable_runtime_id("token-oracle", ref)
    return oracle_id


def _preview_token_object(
    host: TokenIdentityHost,
    controller: str,
    token_spec: Mapping[str, Any],
) -> CardInstance:
    preview, _ = _preview_token_for_preflight(host, controller, token_spec)
    return preview


def _preview_token_for_preflight(
    host: TokenIdentityHost,
    controller: str,
    token_spec: Mapping[str, Any],
) -> tuple[CardInstance, str | None]:
    """Build a nonauthoritative token object for entry preflight.

    No runtime IDs or refs are allocated here.  In particular, an Aura token
    prohibited by CR 303.4g must not consume object identity before the engine
    knows whether it can legally enter attached.
    """

    spec = dict(token_spec)
    characteristics = dict(spec.get("characteristics") or {})
    copy_of = spec.get("copy_of")
    raw_name = spec.get("name")
    name = str(raw_name) if raw_name is not None else ""
    if spec.get("copy_snapshot") is not None and not copy_of:
        raise TokenCreationError("Token copy snapshot requires a source reference")
    if copy_of:
        snapshot = spec.get("copy_snapshot")
        _,oracle_id,printed_name,annotations = _copied_token_identity(
            host,controller,copy_of=copy_of,name=name,characteristics=characteristics,
            ref='aura-entry-preview',copy_source_zone=str(spec.get('copy_source_zone') or 'battlefield'),
            copy_snapshot=snapshot)
        sealed_oracle_id = oracle_id
    else:
        if not name and predefined_token_name_mode(host) is None:
            name = "Token"
        oracle_id, printed_name, annotations = _new_token_definition(host, name, characteristics)
        sealed_oracle_id = oracle_id
        if oracle_id is None:
            oracle_id = "custom-token:aura-entry-preview"
    return (
        CardInstance(
            object_id="aura-entry-preview",
            ref="aura-entry-preview",
            oracle_id=oracle_id,
            printed_name=printed_name,
            owner=controller,
            controller=controller,
            zone="outside",
            is_token=True,
            active_face=(annotations.get('copy_overrides') or {}).get(DEFINED_TOKEN_ACTIVE_FACE_FIELD),
            annotations=annotations,
            known_to=list(host.seats),
            revealed_to=list(host.seats),
        ),
        sealed_oracle_id,
    )


def next_token_object_id_from_len(state: Any, prefix: str) -> str:
    """Return the next unused ``{prefix}_{seq}`` id starting at ``len(state.cards) + 1``."""
    cards = getattr(state, "cards", None) or {}
    seq = len(cards) + 1
    while f"{prefix}_{seq}" in cards:
        seq += 1
    return f"{prefix}_{seq}"


def create_clue_token_instance(
    state: Any,
    controller: str,
    *,
    oid_prefix: str,
    ref_prefix: str,
    oracle_id: str,
    type_line: str,
    extra_annotations: Mapping[str, Any],
    set_is_token_attr: bool = False,
) -> str:
    """Create a Clue token ``CardInstance`` directly in ``state.cards`` and controller's battlefield."""
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        return ""
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None and not set_is_token_attr:
        return ""
    seq = len(cards) + 1
    while f"{oid_prefix}{seq}" in cards:
        seq += 1
    oid = f"{oid_prefix}{seq}"
    ref = f"{ref_prefix}{seq}"
    annotations: dict[str, Any] = {"is_token": True, "type_line": type_line}
    annotations.update(extra_annotations)
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name="Clue",
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if set_is_token_attr and hasattr(token, "is_token"):
        try:
            token.is_token = True
        except Exception:
            pass
    cards[oid] = token
    if pstate is not None:
        pstate.zones.setdefault("battlefield", []).append(oid)
    return ref

