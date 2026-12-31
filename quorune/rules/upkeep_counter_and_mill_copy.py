"""Neutral rules and runtime helpers for upkeep counter set-P/T keyword trigger and upkeep each-player mill exile-copy trigger.

CR 115.1d, 122.1, 400.7, 603.2, 603.5, 608.2b, 608.2h, 613.1f, 613.4b, 613.7a,
701.13a, 701.13c, 707.2, 707.9a:
- ``upkeep_counter_set_pt_keyword`` (upkeep counter set-P/T keyword trigger):
  At the beginning of your upkeep, you may put a feather counter on target
  creature. If you do, that creature has base power and toughness 3/1 and has
  flying for as long as it has a feather counter on it.
- ``upkeep_each_mill_exile_copy`` (upkeep each-player mill exile-copy trigger):
  At the beginning of your upkeep, each player mills three cards. You may exile
  a creature card from among the cards milled this way. If you do, this
  creature becomes a copy of that card, except it has this ability.

Reuses existing engine primitives (``place_counters_on_refs``,
``commit_continuous_effect`` with ``PermanentStatePredicateSpec``,
``mill_player_batch``, ``current_public_milled_cards``, ``ZoneTransitionOwner``,
``record_persistent_copy``, ``GrantedTriggeredAbilitySpec``) with zero new
capability entries and zero ``oracle_text`` reads.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import GrantedTriggeredAbilitySpec, StaticComponentSpec, ability_fragment_to_dict
from ..card_program_faces import selected_face_id
from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import commit_continuous_effect
from ..continuous_effect_values import ContinuousEffectDuration, ContinuousEffectOrigin
from ..continuous_effects import ContinuousEffect, ContinuousOperation, Layer
from ..counter_placement import place_counters_on_refs
from ..defined_token_faces import single_face_copy_values
from ..entry_copy import COPIABLE_FACE_FIELD, COPIABLE_ORACLE_FIELD, copiable_oracle_id
from ..entry_results import record_persistent_copy
from ..milling import MillRequest, current_public_milled_cards, mill_player_batch
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..token_copy_recipes import TokenCopyExceptionSpec, apply_copy_exception
from ..zone_transition_model import PUBLIC_ZONES
from ..zone_transitions import ZoneTransitionOwner
from .committed_quantity_followups import CommittedQuantityFollowup
from .condition_schema_common import controller_step_condition
from .copied_flip_faces import (
    CopiedFlipFaces,
    capture_copied_flip_faces,
    current_flipped_status,
)
from .effect_shape_walkers import contains_nested_key
from .p2_common import apnap_order


EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
CONTROLLER_TOKEN = "$source.controller"
CONTROLLER_UPKEEP: dict[str, Any] = controller_step_condition("upkeep")

# ---------------------------------------------------------------------------
# upkeep counter set-P/T keyword trigger (upkeep optional feather counter -> 3/1 + flying while held)
# ---------------------------------------------------------------------------

AVEN_OP = "upkeep_counter_set_pt_keyword"
AVEN_FIELD = "upkeep_counter_set_pt_keyword_version"
AVEN_SPEC_FIELD = "upkeep_counter_set_pt_keyword_spec"
AVEN_VERSION = 1
AVEN_TEMPLATE = "upkeep-counter-set-pt-keyword-v1"
AVEN_MECHANIC = "upkeep-counter-set-pt-keyword"
AVEN_EFFECT_PREFIX = "upkeep-counter-set-pt-kw:"

AVEN_DEPENDENCIES: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)

# ---------------------------------------------------------------------------
# upkeep each-player mill exile-copy trigger (upkeep each player mills 3 -> optional exile creature -> copy)
# ---------------------------------------------------------------------------

SHADOW_KIN_OP = "upkeep_each_mill_exile_copy"
SHADOW_KIN_FIELD = "upkeep_each_mill_exile_copy_version"
SHADOW_KIN_SPEC_FIELD = "upkeep_each_mill_exile_copy_spec"
SHADOW_KIN_VERSION = 1
SHADOW_KIN_TEMPLATE = "upkeep-each-mill-exile-copy-v1"
SHADOW_KIN_MECHANIC = "upkeep-each-mill-exile-copy"
SHADOW_KIN_TRIGGER_LABEL = (
    "At the beginning of your upkeep, each player mills three cards. "
    "You may exile a creature card from among the cards milled this way. "
    "If you do, this creature becomes a copy of that card, except it has this ability."
)

SHADOW_KIN_DEPENDENCIES: tuple[str, ...] = (
    "continuous.resolution.graveyard_exile_self_copy",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

ALL_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted({*AVEN_DEPENDENCIES, *SHADOW_KIN_DEPENDENCIES})
)

_AVEN_ALLOWED_EFFECT_KEYS = frozenset({"op", AVEN_FIELD, AVEN_SPEC_FIELD, "target"})
_AVEN_ALLOWED_SPEC_KEYS = frozenset(
    {"controller", "counter_name", "base_power", "base_toughness", "keyword", "optional"}
)
_SHADOW_ALLOWED_EFFECT_KEYS = frozenset({"op", SHADOW_KIN_FIELD, SHADOW_KIN_SPEC_FIELD})
_SHADOW_ALLOWED_SPEC_KEYS = frozenset(
    {"controller", "mill_count", "card_type", "optional", "keep_this_ability"}
)
_VALID_SNAPSHOT_KEYS = frozenset(
    {"ref", "object_id", "logical_object_id", "zone", "zone_change_counter"}
)


def _snapshot_card(card: Any) -> dict[str, Any]:
    return {
        "ref": str(card.ref),
        "object_id": str(card.object_id),
        "logical_object_id": str(card.logical_object_id),
        "zone": str(card.zone),
        "zone_change_counter": int(card.zone_change_counter),
    }


def _live_eligible_from_snapshots(
    host: Any,
    raw_rows: Any,
    card_type: str,
) -> list[tuple[Any, dict[str, Any]]]:
    if not isinstance(raw_rows, (list, tuple)):
        raise ValueError("Eligible milled card snapshots must be a sequence")
    live: list[tuple[Any, dict[str, Any]]] = []
    seen_refs: set[str] = set()
    want_type = card_type.casefold()
    for entry in raw_rows:
        row = thaw_value(entry) if isinstance(entry, Mapping) else None
        if not isinstance(row, Mapping) or set(row) != _VALID_SNAPSHOT_KEYS:
            raise ValueError("Eligible milled card snapshot has invalid keys")
        ref, oid, lid, zone, zcc = (
            row["ref"],
            row["object_id"],
            row["logical_object_id"],
            row["zone"],
            row["zone_change_counter"],
        )
        if (
            type(ref) is not str
            or not ref
            or ref in seen_refs
            or type(oid) is not str
            or not oid
            or type(lid) is not str
            or not lid
            or type(zone) is not str
            or zone not in PUBLIC_ZONES
            or type(zcc) is not int
            or zcc < 1
        ):
            raise ValueError("Eligible milled card snapshot has invalid field values")
        seen_refs.add(ref)
        card = host.state.cards.get(oid)
        if (
            card is None
            or card.ref != ref
            or card.logical_object_id != lid
            or card.zone != zone
            or card.zone_change_counter != zcc
            or getattr(card, "face_down", False)
            or card.zone not in PUBLIC_ZONES
            or want_type not in _active_card_types(host, card)
        ):
            continue
        live.append((card, _snapshot_card(card)))
    return live


def _require_nonempty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _require_bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"{label} must be a bool")
    return value


def _require_int(value: Any, label: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}")
    return value


def _active_card_types(host: Any, card: Any) -> frozenset[str]:
    """Read live card types from characteristics (never ``oracle_text``)."""
    reader = getattr(host, "_copyable_characteristics", None)
    if callable(reader):
        try:
            chars = reader(card)
            raw_types = chars.get("card_types") or chars.get("types") or ()
            if raw_types:
                return frozenset(str(t).casefold() for t in raw_types)
        except Exception:
            pass
    effective = getattr(host, "effective_characteristics", None)
    if callable(effective):
        try:
            chars = effective(card)
            raw_types = chars.get("card_types") or chars.get("types") or ()
            if raw_types:
                return frozenset(str(t).casefold() for t in raw_types)
        except Exception:
            pass
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        type_line = getattr(record, "type_line", "") if record is not None else ""
        if isinstance(type_line, str) and type_line:
            from ..characteristic_evaluation import type_parts

            types, _, _ = type_parts(type_line)
            return frozenset(str(t).casefold() for t in types)
    return frozenset()


def _is_live_creature(host: Any, card: Any) -> bool:
    return "creature" in _active_card_types(host, card)


# ---------------------------------------------------------------------------
# upkeep counter set-P/T keyword trigger specs & builders
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UpkeepCounterSetPtKeywordSpec:
    """Closed spec for upkeep counter set-P/T keyword trigger's upkeep feather-counter trigger."""

    controller: str = CONTROLLER_TOKEN
    counter_name: str = "feather"
    base_power: int = 3
    base_toughness: int = 1
    keyword: str = "Flying"
    optional: bool = True

    def __post_init__(self) -> None:
        _require_nonempty_str(self.controller, "controller")
        _require_nonempty_str(self.counter_name, "counter_name")
        _require_int(self.base_power, "base_power", minimum=0)
        _require_int(self.base_toughness, "base_toughness", minimum=0)
        _require_nonempty_str(self.keyword, "keyword")
        _require_bool(self.optional, "optional")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "counter_name": self.counter_name,
            "base_power": self.base_power,
            "base_toughness": self.base_toughness,
            "keyword": self.keyword,
            "optional": self.optional,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> UpkeepCounterSetPtKeywordSpec:
        if not isinstance(value, Mapping) or set(value) != _AVEN_ALLOWED_SPEC_KEYS:
            raise ValueError(
                f"upkeep_counter_set_pt_keyword spec requires keys {sorted(_AVEN_ALLOWED_SPEC_KEYS)}"
            )
        return cls(
            controller=value["controller"],
            counter_name=value["counter_name"],
            base_power=value["base_power"],
            base_toughness=value["base_toughness"],
            keyword=value["keyword"],
            optional=value["optional"],
        )


def upkeep_counter_set_pt_keyword_target_schema() -> dict[str, Any]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
    }


def upkeep_counter_set_pt_keyword_effect(
    spec: UpkeepCounterSetPtKeywordSpec = UpkeepCounterSetPtKeywordSpec(),
) -> dict[str, Any]:
    return {
        "op": AVEN_OP,
        AVEN_FIELD: AVEN_VERSION,
        AVEN_SPEC_FIELD: spec.to_dict(),
        "target": "$target.0",
    }


def parse_upkeep_counter_set_pt_keyword_effect(
    effect: Any,
    *,
    expected_controller: str | None = CONTROLLER_TOKEN,
) -> UpkeepCounterSetPtKeywordSpec:
    if not isinstance(effect, Mapping) or contains_nested_key(effect, "oracle_text"):
        raise ValueError("upkeep_counter_set_pt_keyword effect must be a closed mapping without oracle_text")
    if set(effect) != _AVEN_ALLOWED_EFFECT_KEYS:
        raise ValueError(f"upkeep_counter_set_pt_keyword effect keys mismatch: {sorted(effect)}")
    if effect.get("op") != AVEN_OP:
        raise ValueError(f"Expected op {AVEN_OP!r}, got {effect.get('op')!r}")
    if type(effect.get(AVEN_FIELD)) is not int or effect[AVEN_FIELD] != AVEN_VERSION:
        raise ValueError(f"Expected {AVEN_FIELD}={AVEN_VERSION}")
    if effect.get("target") != "$target.0":
        raise ValueError("upkeep_counter_set_pt_keyword requires target='$target.0'")
    spec = UpkeepCounterSetPtKeywordSpec.from_dict(effect[AVEN_SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(f"Expected controller {expected_controller!r}, got {spec.controller!r}")
    return spec


def upkeep_counter_set_pt_keyword_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any,
    mechanic_ids: Sequence[str] = (),
) -> tuple[str, ...]:
    if len(effects) != 1 or thaw_value(target_schema) != upkeep_counter_set_pt_keyword_target_schema():
        return ()
    if mechanic_ids and AVEN_MECHANIC not in mechanic_ids:
        return ()
    try:
        parse_upkeep_counter_set_pt_keyword_effect(effects[0])
    except ValueError:
        return ()
    return AVEN_DEPENDENCIES


def upkeep_counter_set_pt_keyword_program_dependencies(program: Any) -> tuple[str, ...]:
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == AVEN_OP for e in effects):
        return ()
    required = upkeep_counter_set_pt_keyword_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()) or (),
    )
    if (
        not required
        or getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or thaw_value(getattr(program, "event_condition", None)) != CONTROLLER_UPKEEP
    ):
        raise ValueError("upkeep_counter_set_pt_keyword program requires controller upkeep on battlefield")
    return required


def resolve_upkeep_counter_set_pt_keyword(
    host: Any,
    *,
    source_id: str,
    target_ref: str,
    actor: str,
    accept: bool = True,
    reason: str = "upkeep-counter-set-pt-keyword",
    spec: UpkeepCounterSetPtKeywordSpec = UpkeepCounterSetPtKeywordSpec(),
    counter_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Execute upkeep counter set-P/T keyword trigger's upkeep trigger via real engine owners.

    Scryfall 2009-05-01 & 2009-10-01 rulings:
    - Does not remove existing abilities; adds ``spec.keyword``.
    - Continues after source leaves the battlefield (``origin=RESOLUTION``,
      ``duration=ZONE_OBJECT``).
    - Applies only while the locked target incarnation has >= 1
      ``spec.counter_name`` counter (moving counters does not transfer the
      effect; removing the last counter ends it).
    - Putting another counter commits a fresh timestamped pair of effects so
      intervening P/T-setting or keyword-removing effects are overwritten by
      the new timestamp.
    """
    _require_nonempty_str(source_id, "source_id")
    _require_nonempty_str(target_ref, "target_ref")
    _require_nonempty_str(actor, "actor")
    _require_bool(accept, "accept")
    _require_nonempty_str(reason, "reason")

    # CR 608.2b: revalidate target creature is still on battlefield and phased in.
    target = None
    for card in host.state.cards.values():
        if card.ref == target_ref:
            target = card
            break
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or not _is_live_creature(host, target)
    ):
        return {
            "placed": False,
            "effect_committed": False,
            "target_ref": None,
            "counters_after": 0,
            "timestamp": None,
            "reason": "illegal_target",
        }

    before_count = int(target.counters.get(spec.counter_name, 0) or 0)
    if not accept:
        return {
            "placed": False,
            "effect_committed": False,
            "target_ref": target.ref,
            "counters_after": before_count,
            "timestamp": None,
            "reason": "declined",
        }

    with host.transaction():
        results = place_counters_on_refs(
            host,
            actor=actor,
            object_refs=(target.ref,),
            counter_name=spec.counter_name,
            amount=1,
            selections=counter_selections,
            reason=reason,
            source_ref=source_id,
        )
        after_count = int(results[0].after) if results else int(target.counters.get(spec.counter_name, 0) or 0)
        placed = after_count > before_count
        if not placed:
            return {
                "placed": False,
                "effect_committed": False,
                "target_ref": target.ref,
                "counters_after": after_count,
                "timestamp": None,
                "reason": "counter_not_placed",
            }

        if host.state.continuous_effects is None:
            raise ValueError("Continuous effect store is required for upkeep_counter_set_pt_keyword")

        # One shared timestamp per resolution; unique effect_ids preserve newer
        # timestamps when another feather counter is placed later.
        timestamp = host._next_zone_timestamp()
        locked = (ContinuousObjectIdentity(target.object_id, target.logical_object_id),)
        applies = ObjectQuerySpec(
            zones=("battlefield",),
            state_predicate=PermanentStatePredicateSpec(
                counter_name=spec.counter_name,
                minimum_counter_count=1,
            ),
        )
        ability_effect = ContinuousEffect(
            effect_id=f"{AVEN_EFFECT_PREFIX}{target.logical_object_id}:{timestamp}:6",
            source_id=source_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=timestamp,
            operations=(ContinuousOperation("add_ability", spec.keyword),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=applies,
            locked_objects=locked,
        )
        pt_effect = ContinuousEffect(
            effect_id=f"{AVEN_EFFECT_PREFIX}{target.logical_object_id}:{timestamp}:7b",
            source_id=source_id,
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7b",
            timestamp=timestamp,
            operations=(
                ContinuousOperation(
                    "set_power_toughness",
                    (spec.base_power, spec.base_toughness),
                ),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=applies,
            locked_objects=locked,
        )
        commit_continuous_effect(host.state, ability_effect)
        commit_continuous_effect(host.state, pt_effect)

    return {
        "placed": True,
        "effect_committed": True,
        "target_ref": target.ref,
        "counters_after": after_count,
        "timestamp": timestamp,
        "effect_ids": (ability_effect.effect_id, pt_effect.effect_id),
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# upkeep each-player mill exile-copy trigger specs & builders
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UpkeepEachMillExileCopySpec:
    """Closed spec for upkeep each-player mill exile-copy trigger's upkeep each-player mill + optional exile copy."""

    controller: str = CONTROLLER_TOKEN
    mill_count: int = 3
    card_type: str = "creature"
    optional: bool = True
    keep_this_ability: bool = True

    def __post_init__(self) -> None:
        _require_nonempty_str(self.controller, "controller")
        _require_int(self.mill_count, "mill_count", minimum=1)
        _require_nonempty_str(self.card_type, "card_type")
        _require_bool(self.optional, "optional")
        _require_bool(self.keep_this_ability, "keep_this_ability")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "mill_count": self.mill_count,
            "card_type": self.card_type,
            "optional": self.optional,
            "keep_this_ability": self.keep_this_ability,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> UpkeepEachMillExileCopySpec:
        if not isinstance(value, Mapping) or set(value) != _SHADOW_ALLOWED_SPEC_KEYS:
            raise ValueError(
                f"upkeep_each_mill_exile_copy spec requires keys {sorted(_SHADOW_ALLOWED_SPEC_KEYS)}"
            )
        return cls(
            controller=value["controller"],
            mill_count=value["mill_count"],
            card_type=value["card_type"],
            optional=value["optional"],
            keep_this_ability=value["keep_this_ability"],
        )


def upkeep_each_mill_exile_copy_effect(
    spec: UpkeepEachMillExileCopySpec = UpkeepEachMillExileCopySpec(),
) -> dict[str, Any]:
    return {
        "op": SHADOW_KIN_OP,
        SHADOW_KIN_FIELD: SHADOW_KIN_VERSION,
        SHADOW_KIN_SPEC_FIELD: spec.to_dict(),
    }


def parse_upkeep_each_mill_exile_copy_effect(
    effect: Any,
    *,
    expected_controller: str | None = CONTROLLER_TOKEN,
) -> UpkeepEachMillExileCopySpec:
    if not isinstance(effect, Mapping) or contains_nested_key(effect, "oracle_text"):
        raise ValueError("upkeep_each_mill_exile_copy effect must be a closed mapping without oracle_text")
    if set(effect) != _SHADOW_ALLOWED_EFFECT_KEYS:
        raise ValueError(f"upkeep_each_mill_exile_copy effect keys mismatch: {sorted(effect)}")
    if effect.get("op") != SHADOW_KIN_OP:
        raise ValueError(f"Expected op {SHADOW_KIN_OP!r}, got {effect.get('op')!r}")
    if type(effect.get(SHADOW_KIN_FIELD)) is not int or effect[SHADOW_KIN_FIELD] != SHADOW_KIN_VERSION:
        raise ValueError(f"Expected {SHADOW_KIN_FIELD}={SHADOW_KIN_VERSION}")
    spec = UpkeepEachMillExileCopySpec.from_dict(effect[SHADOW_KIN_SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(f"Expected controller {expected_controller!r}, got {spec.controller!r}")
    return spec


def upkeep_each_mill_exile_copy_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any,
    mechanic_ids: Sequence[str] = (),
) -> tuple[str, ...]:
    if len(effects) != 1 or target_schema is not None:
        return ()
    if mechanic_ids and SHADOW_KIN_MECHANIC not in mechanic_ids:
        return ()
    try:
        parse_upkeep_each_mill_exile_copy_effect(effects[0])
    except ValueError:
        return ()
    return SHADOW_KIN_DEPENDENCIES


def upkeep_each_mill_exile_copy_program_dependencies(program: Any) -> tuple[str, ...]:
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == SHADOW_KIN_OP for e in effects):
        return ()
    required = upkeep_each_mill_exile_copy_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()) or (),
    )
    if (
        not required
        or getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or thaw_value(getattr(program, "event_condition", None)) != CONTROLLER_UPKEEP
    ):
        raise ValueError("upkeep_each_mill_exile_copy program requires controller upkeep on battlefield")
    return required


def is_closed_upkeep_each_mill_exile_copy_program(program: Any) -> bool:
    try:
        required = upkeep_each_mill_exile_copy_program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(
        getattr(program, "capability_dependencies", ()) or ()
    )


def shadow_kin_retained_ability(
    semantic_key: str,
    *,
    ability_id: str | None = None,
    label: str = SHADOW_KIN_TRIGGER_LABEL,
) -> GrantedTriggeredAbilitySpec:
    _require_nonempty_str(semantic_key, "semantic_key")
    _require_nonempty_str(label, "label")
    resolved_id = ability_id or f"{semantic_key}:upkeep-each-mill-exile-copy-copy"
    return GrantedTriggeredAbilitySpec(
        ability_id=resolved_id,
        semantic_key=semantic_key,
        event=EVENT,
        label=label,
    )


def _copy_values_with_retained_trigger(
    host: Any,
    target: Any,
    *,
    receiver: Any,
    retained: GrantedTriggeredAbilitySpec,
) -> FrozenMap:
    exception = TokenCopyExceptionSpec(
        add_ability_fragments=(
            ability_fragment_to_dict(retained),
            ability_fragment_to_dict(StaticComponentSpec(retained.semantic_key)),
        )
    )
    faces = capture_copied_flip_faces(host, target)
    if faces is not None:
        copied = CopiedFlipFaces(
            apply_copy_exception(thaw_value(faces.normal), exception),
            apply_copy_exception(thaw_value(faces.alternative), exception),
        )
        return FrozenMap(
            copied.current_values(flipped=current_flipped_status(host, receiver))
        )
    values = single_face_copy_values(host._copyable_characteristics(target))
    values[COPIABLE_ORACLE_FIELD] = copiable_oracle_id(target)
    values[COPIABLE_FACE_FIELD] = selected_face_id(host.card_record(target), target)
    return FrozenMap(apply_copy_exception(values, exception))


def resolve_upkeep_each_mill_exile_copy(
    host: Any,
    *,
    source_id: str,
    source_logical_object_id: str,
    actor: str,
    semantic_key: str,
    chosen_ref: str | None = None,
    reason: str = "upkeep-each-mill-exile-copy",
    spec: UpkeepEachMillExileCopySpec = UpkeepEachMillExileCopySpec(),
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    graveyard_orders: Any = None,
    stage: str | None = None,
    eligible_cards: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | CommittedQuantityFollowup:
    """Execute upkeep each-player mill exile-copy trigger's upkeep trigger via real engine owners.

    Supports both single-step execution (``stage=None``) and the 2-step
    non-mutating semantic choice split (``stage="mill"`` ->
    ``CommittedQuantityFollowup`` -> ``stage="commit"``):
    1. Simultaneously mills ``spec.mill_count`` cards from each active player
       in APNAP seating order starting with ``actor``.
    2. Computes eligible choices strictly from ``current_public_milled_cards``
       filtered to ``spec.card_type`` (private destinations excluded).
    3. If ``chosen_ref`` is provided, validates membership (raising
       ``ValueError`` and rolling back the whole transaction otherwise), exiles
       the chosen card via ``ZoneTransitionOwner.move_card``, and—only if the
       original source incarnation is still on the battlefield—commits a
       persistent copy via ``record_persistent_copy`` retaining this upkeep
       triggered ability as a Layer 6 ``GrantedTriggeredAbilitySpec``.
    """
    _require_nonempty_str(source_id, "source_id")
    _require_nonempty_str(source_logical_object_id, "source_logical_object_id")
    _require_nonempty_str(actor, "actor")
    _require_nonempty_str(semantic_key, "semantic_key")
    _require_nonempty_str(reason, "reason")
    if stage not in (None, "mill", "commit"):
        raise ValueError(f"Unsupported upkeep_each_mill_exile_copy stage: {stage!r}")
    if stage == "mill" and chosen_ref is not None:
        raise ValueError("Cannot supply chosen_ref during mill stage")
    if chosen_ref is not None:
        _require_nonempty_str(chosen_ref, "chosen_ref")

    want_type = spec.card_type.casefold()
    program = host.semantics.get(semantic_key) if hasattr(host, "semantics") else None
    retained = (
        shadow_kin_retained_ability(
            semantic_key,
            ability_id=getattr(program, "ability_id", None) if program is not None else None,
            label=getattr(program, "label", None) or SHADOW_KIN_TRIGGER_LABEL,
        )
        if spec.keep_this_ability
        else None
    )

    with host.transaction():
        milled_by_seat: dict[str, tuple[str, ...]] = {}
        if stage == "commit":
            live_pairs = _live_eligible_from_snapshots(
                host,
                eligible_cards if eligible_cards is not None else (),
                spec.card_type,
            )
            eligible: dict[str, Any] = {card.ref: card for card, _ in live_pairs}
        else:
            milled_by_seat, eligible, public_milled = _mill_eligible_copy_cards(host, actor, spec, reason, replacement_selections, graveyard_orders, want_type)
            if stage == "mill":
                host._log(
                    actor,
                    "mill.each_mill_exile_copy.milled",
                    f"Each player milled {spec.mill_count} card(s); {len(eligible)} eligible {want_type} card(s).",
                    {
                        "player": actor,
                        "mill_count": spec.mill_count,
                        "eligible_count": len(eligible),
                        "card_type": want_type,
                        "reason": reason,
                    },
                    importance=1,
                    changed_objects=[card.object_id for card in public_milled],
                )
                if not eligible:
                    return CommittedQuantityFollowup(())
                return CommittedQuantityFollowup((FrozenMap({
                    "op": SHADOW_KIN_OP,
                    SHADOW_KIN_FIELD: SHADOW_KIN_VERSION,
                    SHADOW_KIN_SPEC_FIELD: spec.to_dict(),
                    "_stage": "choose",
                    "_choice_actor": actor,
                    "_source_id": source_id,
                    "_source_logical_object_id": source_logical_object_id,
                    "_semantic_key": semantic_key,
                    "_eligible_cards": tuple(_snapshot_card(card) for card in eligible.values()),
                }),))

        if chosen_ref is None:
            return {
                "milled_by_seat": milled_by_seat,
                "eligible_refs": tuple(eligible),
                "exiled_ref": None,
                "copied": False,
                "reason": "declined_or_no_choice",
            }

        target = eligible.get(chosen_ref)
        if target is None:
            raise ValueError(
                f"upkeep each-player mill exile-copy trigger choice {chosen_ref!r} is not an eligible public milled {want_type} card"
            )

        moved = ZoneTransitionOwner(host).move_card(
            target.object_id,
            "exile",
            reason=reason,
            semantic_events=True,
        )

        # Re-check original source incarnation (CR 608.2b / 400.7): if the
        # source left or blinked before/during the move, the exile still stands
        # and no copy is applied to any departed or replacement permanent.
        source = host.state.cards.get(source_id)
        if (
            source is None
            or source.zone != "battlefield"
            or source.phased_out
            or source.logical_object_id != source_logical_object_id
        ):
            return {
                "milled_by_seat": milled_by_seat,
                "eligible_refs": tuple(eligible),
                "exiled_ref": moved.ref,
                "copied": False,
                "reason": "source_departed",
            }

        if moved.zone == "exile" and not moved.face_down:
            if retained is not None:
                values = _copy_values_with_retained_trigger(
                    host, moved, receiver=source, retained=retained
                )
            else:
                values = FrozenMap(single_face_copy_values(host._copyable_characteristics(moved)))
            record_persistent_copy(source, values, host=host)
            host._log(
                actor,
                "permanent.copy",
                f"{source.ref} became a copy of {moved.ref}.",
                {"source": source.ref, "target": moved.ref, "reason": reason},
                importance=2,
                changed_objects=[source.object_id],
            )
            return {
                "milled_by_seat": milled_by_seat,
                "eligible_refs": tuple(eligible),
                "exiled_ref": moved.ref,
                "copied": True,
                "reason": reason,
            }

        return {
            "milled_by_seat": milled_by_seat,
            "eligible_refs": tuple(eligible),
            "exiled_ref": moved.ref,
            "copied": False,
            "reason": "exile_replaced_or_hidden",
        }


__all__ = [
    "ACTIVE_ZONE",
    "ALL_DEPENDENCIES",
    "AVEN_DEPENDENCIES",
    "AVEN_EFFECT_PREFIX",
    "AVEN_FIELD",
    "AVEN_MECHANIC",
    "AVEN_OP",
    "AVEN_SPEC_FIELD",
    "AVEN_TEMPLATE",
    "AVEN_VERSION",
    "CONTROLLER_TOKEN",
    "CONTROLLER_UPKEEP",
    "EVENT",
    "SHADOW_KIN_DEPENDENCIES",
    "SHADOW_KIN_FIELD",
    "SHADOW_KIN_MECHANIC",
    "SHADOW_KIN_OP",
    "SHADOW_KIN_SPEC_FIELD",
    "SHADOW_KIN_TEMPLATE",
    "SHADOW_KIN_TRIGGER_LABEL",
    "SHADOW_KIN_VERSION",
    "UpkeepCounterSetPtKeywordSpec",
    "UpkeepEachMillExileCopySpec",
    "is_closed_upkeep_each_mill_exile_copy_program",
    "parse_upkeep_counter_set_pt_keyword_effect",
    "parse_upkeep_each_mill_exile_copy_effect",
    "resolve_upkeep_counter_set_pt_keyword",
    "resolve_upkeep_each_mill_exile_copy",
    "shadow_kin_retained_ability",
    "upkeep_counter_set_pt_keyword_effect",
    "upkeep_counter_set_pt_keyword_node_capabilities",
    "upkeep_counter_set_pt_keyword_program_dependencies",
    "upkeep_counter_set_pt_keyword_target_schema",
    "upkeep_each_mill_exile_copy_effect",
    "upkeep_each_mill_exile_copy_node_capabilities",
    "upkeep_each_mill_exile_copy_program_dependencies",
]


def _mill_eligible_copy_cards(host, actor, spec, reason, replacement_selections, graveyard_orders, want_type):
    milled_by_seat: dict[str, tuple[str, ...]] = {}
    order = apnap_order(host.state.active_seats(), actor)
    requests = tuple(
        MillRequest(
            actor=actor,
            player=seat,
            count=spec.mill_count,
            reason=reason,
        )
        for seat in order
    )
    mill_results = mill_player_batch(
        host,
        requests,
        replacement_selections=replacement_selections,
        graveyard_orders=graveyard_orders,
    )
    public_milled: list[Any] = []
    for result in mill_results:
        cards = current_public_milled_cards(host, result)
        milled_by_seat[result.player] = tuple(card.ref for card in cards)
        public_milled.extend(cards)
    eligible = {
        card.ref: card
        for card in public_milled
        if want_type in _active_card_types(host, card)
    }
    return milled_by_seat, eligible, public_milled
