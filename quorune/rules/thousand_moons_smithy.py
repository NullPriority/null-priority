"""Thousand Moons Smithy // Barracks of the Thousand: Gnome Soldier token & transform."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..permanent_transform import transform_permanent
from ..token_creation import create_tokens


CAPABILITY_FRONT = "trigger.smithy.gnome_soldier_cda_and_tap_five_transform"
CAPABILITY_BACK = "trigger.barracks.mana_provenance_cast_gnome_token"
MARKER_ETB = "thousand_moons_smithy_etb_version"
MARKER_MAIN = "thousand_moons_smithy_main_version"
MARKER_BARRACKS = "barracks_of_the_thousand_cast_version"
TRANSFORM_OPERATION = "thousand_moons_smithy_tap_five_transform"
TRANSFORM_HANDLER_ID = "semantic_choice.thousand_moons_smithy_tap_five_transform"
MECHANIC_ETB = "thousand-moons-smithy-etb-gnome-token"
MECHANIC_MAIN = "thousand-moons-smithy-main-tap-five-transform"
MECHANIC_BARRACKS = "barracks-of-the-thousand-mana-cast-gnome-token"
REQUIRED_TAP_COUNT = 5
FRONT_FACE = "Thousand Moons Smithy"
BACK_FACE = "Barracks of the Thousand"

GNOME_TOKEN_NAME = "Gnome Soldier"
GNOME_TOKEN_TYPE_LINE = "Artifact Creature — Gnome Soldier"
GNOME_TOKEN_ORACLE_TEXT = (
    "This token's power and toughness are each equal to the number of artifacts and/or creatures you control."
)

BARRACKS_CAST_TRIGGER_TEXT = (
    "Whenever you cast an artifact or creature spell using mana produced by Barracks of the Thousand, "
    'create a white Gnome Soldier artifact creature token with '
    '"This token\'s power and toughness are each equal to the number of artifacts and/or creatures you control."'
)

DEPENDENCIES = (
    CAPABILITY_FRONT,
    "effect.choice.optional_fixed",
    "permanent.transform.face_change",
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)

DEPENDENCIES_BACK = (
    CAPABILITY_BACK,
    "mana.activated.fixed_output",
    "token.creation.fixed_definition",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)


def etb_effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_ETB: 1}


def main_phase_effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_MAIN: 1}


def barracks_trigger_effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_BARRACKS: 1}


_COMPILED_BARRACKS_CACHE: dict[tuple[str, str | None], bool] = {}


def _record_is_barracks_back_face(record: Any, active_face: Any) -> bool:
    if record is None:
        return False
    faces = getattr(record, "faces", None) or ()
    if len(faces) != 2 or not isinstance(faces[1], Mapping):
        return False
    back_name = faces[1].get("name")
    if not back_name or active_face != back_name:
        return False
    from ..oracle_ir import compile_oracle_card
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry()
    oracle_id = getattr(record, "oracle_id", None)
    cache_key = (
        (oracle_id, getattr(registry, "evidence_fingerprint", None))
        if isinstance(oracle_id, str) and oracle_id
        else None
    )
    cached = _COMPILED_BARRACKS_CACHE.get(cache_key) if cache_key is not None else None
    if cached is not None:
        return cached
    ir = compile_oracle_card(
        record,
        capability_registry=registry,
        capability_profile="commander_review",
    )
    matched = any(
        node.exact
        and any(
            isinstance(effect, Mapping)
            and effect.get("op") == "move_if_in_zone"
            and effect.get(MARKER_BARRACKS) == 1
            for effect in node.effects
        )
        for face in ir.faces
        for node in face.nodes
    )
    if cache_key is not None:
        _COMPILED_BARRACKS_CACHE[cache_key] = matched
    return matched


def is_barracks_of_the_thousand(source, *, host: Any = None) -> bool:
    """Return True if `source` is currently Barracks of the Thousand on the battlefield."""
    if source is None or getattr(source, "zone", None) != "battlefield":
        return False
    if getattr(source, "phased_out", False) or getattr(source, "face_down", False):
        return False
    annotations = getattr(source, "annotations", None) or {}
    declared = annotations.get("semantic_capabilities")
    if isinstance(declared, (tuple, list, set, frozenset)) and CAPABILITY_BACK in declared:
        return True
    if annotations.get(MARKER_BARRACKS) == 1:
        return True
    copy_overrides = annotations.get("copy_overrides")
    if isinstance(copy_overrides, Mapping):
        copy_caps = copy_overrides.get("semantic_capabilities")
        if isinstance(copy_caps, (tuple, list, set, frozenset)) and CAPABILITY_BACK in copy_caps:
            return True
        if copy_overrides.get(MARKER_BARRACKS) == 1:
            return True
        if copy_overrides.get("name"):
            if host is not None:
                copy_oid = copy_overrides.get("oracle_id")
                card_db = getattr(host, "card_db", None)
                if copy_oid and card_db is not None:
                    by_oid = getattr(card_db, "by_oracle_id", None)
                    if callable(by_oid):
                        return _record_is_barracks_back_face(by_oid(copy_oid), copy_overrides.get("name"))
                record_fn = getattr(host, "card_record", None)
                if callable(record_fn):
                    return _record_is_barracks_back_face(record_fn(source), copy_overrides.get("name"))
            return False
    if host is not None:
        record_fn = getattr(host, "card_record", None)
        if callable(record_fn):
            return _record_is_barracks_back_face(record_fn(source), getattr(source, "active_face", None))
    return False


def main_phase_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "main"},
            {"field": "phase", "op": "eq", "value": "precombat_main"},
        ]
    }


def _card_by_ref(host, ref: str | None):
    if type(ref) is not str or not ref:
        return None
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
    return None


def _is_artifact_or_creature(host, card) -> bool:
    effective = host._effective_card_data(card)
    types = host._type_parts(str(effective.get("type_line") or ""))[0]
    return "artifact" in types or "creature" in types


def count_artifacts_and_or_creatures(host, controller: str) -> int:
    """Count distinct battlefield permanents controlled by `controller` that are artifacts and/or creatures."""
    count = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.controller != controller:
            continue
        if getattr(card, "phased_out", False):
            continue
        if _is_artifact_or_creature(host, card):
            count += 1
    return count


def gnome_soldier_power_toughness(host, token) -> tuple[int, int]:
    """Compute the live CDA power and toughness for a Gnome Soldier token."""
    value = count_artifacts_and_or_creatures(host, token.controller)
    return (value, value)


def refresh_gnome_soldier_tokens(host, controller: str | None = None) -> int:
    """Synchronize stored base P/T on Gnome Soldier tokens to the current artifact/creature count."""
    updated = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield":
            continue
        if controller is not None and card.controller != controller:
            continue
        annotations = getattr(card, "annotations", None) or {}
        if annotations.get("gnome_soldier_cda_version") != 1:
            continue
        val = count_artifacts_and_or_creatures(host, card.controller)
        token_chars = dict(annotations.get("token_characteristics") or {})
        copy_overrides = annotations.get("copy_overrides")
        has_copy_overrides = isinstance(copy_overrides, Mapping)
        if (
            annotations.get("gnome_soldier_cda_value") == val
            and token_chars.get("power") == str(val)
            and token_chars.get("toughness") == str(val)
            and (
                not has_copy_overrides
                or (
                    copy_overrides.get("power") == str(val)
                    and copy_overrides.get("toughness") == str(val)
                )
            )
        ):
            continue
        annotations = dict(annotations)
        token_chars["power"] = str(val)
        token_chars["toughness"] = str(val)
        annotations["token_characteristics"] = token_chars
        if has_copy_overrides:
            updated_overrides = dict(copy_overrides)
            updated_overrides["power"] = str(val)
            updated_overrides["toughness"] = str(val)
            annotations["copy_overrides"] = updated_overrides
        annotations["gnome_soldier_cda_value"] = val
        card.annotations = annotations
        updated += 1
    if updated:
        from ..characteristic_read_frames import invalidate_characteristic_reads

        invalidate_characteristic_reads(host)
        if hasattr(host, "_invalidate_characteristics"):
            host._invalidate_characteristics()
        elif hasattr(host, "invalidate_derived_cache"):
            host.invalidate_derived_cache()
    return updated


def create_gnome_soldier_token(
    host,
    controller: str,
    *,
    reason: str = "Thousand Moons Smithy",
) -> list[str]:
    """Create the white Gnome Soldier artifact creature token with dynamic */* CDA."""
    # Pre-count includes the token itself once it enters (1 + existing count).
    existing = count_artifacts_and_or_creatures(host, controller)
    initial_pt = str(existing + 1)
    created_ids = create_tokens(
        host,
        controller,
        name=GNOME_TOKEN_NAME,
        quantity=1,
        characteristics={
            "name": GNOME_TOKEN_NAME,
            "type_line": GNOME_TOKEN_TYPE_LINE,
            "colors": ["W"],
            "oracle_text": GNOME_TOKEN_ORACLE_TEXT,
            "power": initial_pt,
            "toughness": initial_pt,
        },
        reason=reason,
    )
    for token_ref in created_ids:
        token = _card_by_ref(host, token_ref)
        if token is not None:
            annotations = dict(token.annotations or {})
            annotations["gnome_soldier_cda_version"] = 1
            annotations["gnome_soldier_cda_value"] = existing + 1
            token.annotations = annotations
    refresh_gnome_soldier_tokens(host, controller)
    return created_ids


def eligible_untapped_artifact_or_creature_refs(host, controller: str) -> tuple[str, ...]:
    """Return sorted refs of untapped artifacts and/or creatures controlled by `controller`."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.controller != controller:
            continue
        if getattr(card, "tapped", False):
            continue
        if _is_artifact_or_creature(host, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def _source_card(host, item):
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    for key in ("source_object_id", "source_id"):
        oid = ctx.get(key)
        if type(oid) is str and oid:
            card = host.state.cards.get(oid)
            if card is not None:
                return card
    item_oid = getattr(item, "card_object_id", None)
    if type(item_oid) is str and item_oid:
        card = host.state.cards.get(item_oid)
        if card is not None:
            return card
    source_ref = getattr(item, "source", None) or ctx.get("source_ref") or ctx.get("source")
    return _card_by_ref(host, source_ref)


def execute_smithy_etb(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Resolve Thousand Moons Smithy's ETB trigger to create a Gnome Soldier */* token."""
    del instruction_pointer
    controller = item.controller
    created_ids = create_gnome_soldier_token(host, controller, reason=FRONT_FACE)
    live_pt = count_artifacts_and_or_creatures(host, controller)
    return {
        **raw_effect,
        "receipt": {
            "created_ids": list(created_ids),
            "power": live_pt,
            "toughness": live_pt,
        },
    }


def execute_barracks_gnome_trigger(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Resolve Barracks of the Thousand's mana-provenance cast trigger."""
    del instruction_pointer
    controller = item.controller
    created_ids = create_gnome_soldier_token(host, controller, reason=BACK_FACE)
    live_pt = count_artifacts_and_or_creatures(host, controller)
    return {
        **raw_effect,
        "receipt": {
            "created_ids": list(created_ids),
            "power": live_pt,
            "toughness": live_pt,
        },
    }


def compile_barracks_back_face(
    face,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    """Compile hook for Barracks of the Thousand (invocable from p2_face_registry or card_face_finalization)."""
    from ..compiler import regex_working_set as re
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    nodes = list(face.nodes)
    if face.face_name != BACK_FACE or len(nodes) != 2:
        return face
    line2 = " ".join(material_line_for(nodes[1].text).split())
    expected = " ".join(BARRACKS_CAST_TRIGGER_TEXT.split())
    if not re.fullmatch(re.escape(expected), line2, re.I):
        return face

    residuals: list = []
    gate = explicit_capabilities_gate(
        DEPENDENCIES_BACK,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span2 = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
    text2 = face.oracle_text[span2.start:span2.end]
    blocked2 = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text2,
            span=span2,
            reason="Barracks of the Thousand requires mana-provenance spell-cast Gnome Soldier token authority.",
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    trigger_node = OracleNode(
        node_id=f"{face.face_id}:n2",
        kind="triggered_ability",
        text=text2,
        span=span2,
        active_zone="battlefield",
        event="spell.cast",
        event_condition={
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["artifact", "creature"]},
                {"field": "spent_mana_sources", "op": "contains_any", "value": ["$source.ref"]},
            ]
        },
        lowerable=True,
        exact=not blocked2,
        template_id="barracks-of-the-thousand-mana-cast-gnome-v1",
        effects=(barracks_trigger_effect_spec(),),
        mechanics=(
            MECHANIC_BARRACKS,
            "cr-106-mana",
            "cr-111-tokens",
            "cr-603-handling-triggered-abilities",
            "cr-604-3-cda",
        ),
        residual_ids=blocked2,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
    return OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=(nodes[0], trigger_node),
        residuals=tuple(residuals),
    )


def execute_smithy_tap_five_transform(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Resolve Thousand Moons Smithy's first-main-phase optional tap-5 transform trigger."""
    del instruction_pointer
    controller = item.controller
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    source_card = _source_card(host, item)

    tap_refs = raw_effect.get("tap_refs")
    if tap_refs is None:
        tap_refs = ctx.get("tap_refs")

    # If no explicit decision was supplied yet, emit choice payload (or auto-no-op if < 5 eligible).
    if tap_refs is None:
        candidates = eligible_untapped_artifact_or_creature_refs(host, controller)
        if len(candidates) < REQUIRED_TAP_COUNT:
            return {
                **raw_effect,
                "receipt": {
                    "tapped": [],
                    "transformed": False,
                    "reason": "insufficient_untapped_permanents",
                },
            }
        return {
            **raw_effect,
            "op": TRANSFORM_OPERATION,
            "player": controller,
            "source_ref": source_card.ref if source_card is not None else None,
            "candidates": candidates,
        }

    if not isinstance(tap_refs, Sequence) or isinstance(tap_refs, (str, bytes)):
        raise GameRuleError("Thousand Moons Smithy tap_refs must be a sequence of permanent refs")

    # Decline option.
    if len(tap_refs) == 0:
        return {
            **raw_effect,
            "receipt": {"tapped": [], "transformed": False, "reason": "declined"},
        }

    if len(tap_refs) != REQUIRED_TAP_COUNT:
        raise GameRuleError(
            f"Thousand Moons Smithy requires tapping exactly {REQUIRED_TAP_COUNT} artifacts and/or creatures"
        )

    seen: set[str] = set()
    to_tap = []
    for ref in tap_refs:
        if type(ref) is not str or not ref:
            raise GameRuleError("Thousand Moons Smithy tap target must be a valid permanent ref")
        if ref in seen:
            raise GameRuleError(f"Duplicate permanent in Thousand Moons Smithy tap choice: {ref!r}")
        seen.add(ref)
        card = _card_by_ref(host, ref)
        if card is None or card.zone != "battlefield":
            raise GameRuleError(f"Permanent is not on the battlefield: {ref!r}")
        if card.controller != controller:
            raise GameRuleError(f"Permanent is not controlled by {controller}: {ref!r}")
        if getattr(card, "tapped", False):
            raise GameRuleError(f"Permanent is already tapped: {ref!r}")
        if not _is_artifact_or_creature(host, card):
            raise GameRuleError(f"Permanent must be an artifact or creature: {ref!r}")
        to_tap.append(card)

    tapped_refs: list[str] = []
    for card in to_tap:
        if hasattr(host, "tap_permanent"):
            host.tap_permanent(card.object_id, reason=FRONT_FACE)
        else:
            card.tapped = True
        tapped_refs.append(card.ref)

    transformed = False
    if source_card is not None and source_card.zone == "battlefield":
        record_fn = getattr(host, "card_record", None)
        record = record_fn(source_card) if callable(record_fn) else None
        faces = getattr(record, "faces", None) or ()
        back_name = (
            faces[1].get("name")
            if len(faces) == 2 and isinstance(faces[1], Mapping)
            else None
        )
        if not back_name or source_card.active_face != back_name:
            expected_count = getattr(source_card, "transform_count", 0)
            result = transform_permanent(
                host,
                source_card,
                expected_transform_count=expected_count,
                day_night_instruction=False,
            )
            transformed = result is not None

    return {
        **raw_effect,
        "receipt": {
            "tapped": tapped_refs,
            "transformed": transformed,
            "active_face": source_card.active_face if source_card is not None else None,
        },
    }
