"""Consolidated P2 Stage B runtime module: tokens_counters_13_runtime.

Bundles: p2_b2_30_runtime, p2_b4_19_runtime
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping
import random

from ..characteristic_evaluation import type_parts
from ..copiable_program_source import COPIABLE_ORACLE_FIELD
from ..entry_copy import copiable_oracle_id
from ..replacement.immutable import freeze_value, thaw_value
from .context import SemanticNodeError
from ..rules.die_roll_occurrence import plan_fixed_die_roll
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_log_event_4de3b2dd as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_9b07a60a as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_turn_seed_e8fc1f29 as _turn_seed
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_fc903167 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_ensure_counters_dict_f50d16b0 as _ensure_counters_dict


# === p2_b2_30_runtime ===
# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

GENESIS_NAME = "Genesis of the Daleks"
GENESIS_ORACLE_ID = "71ff4603-9f7a-459e-b5b3-9b39583f1dc7"
GENESIS_CH4_TEMPLATE_ID = "p2-b2-30-genesis-ch4-villainous-choice-v1"
GENESIS_CH4_CAPABILITY = "saga.chapter.genesis_of_the_daleks_villainous_choice"
GENESIS_CH4_OP = "p2_b2_30_genesis_ch4_villainous_choice"
GENESIS_CH4_HANDLER_ID = "choice.p2-b2-30.genesis-ch4-villainous.v1"
GENESIS_CHOICE_DESTROY_DALEKS = "destroy_daleks_and_lose_life"
GENESIS_CHOICE_DESTROY_NON_DALEKS = "destroy_non_daleks"
GENESIS_CHOICES: tuple[str, str] = (
    GENESIS_CHOICE_DESTROY_DALEKS,
    GENESIS_CHOICE_DESTROY_NON_DALEKS,
)
GENESIS_CH4_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "permanent.destroy.fixed_set",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)

FLOOD_OF_MARS_NAME = "The Flood of Mars"
FLOOD_OF_MARS_ORACLE_ID = "677bd655-b240-4862-912c-29209fb295e1"
FLOOD_OF_MARS_TEMPLATE_ID = "p2-b2-30-flood-of-mars-attack-v1"
FLOOD_OF_MARS_CAPABILITY = "trigger.attack.flood_counter_copy_or_island"
FLOOD_OF_MARS_OP = "p2_b2_30_flood_of_mars_attack"
FLOOD_OF_MARS_HANDLER_ID = "choice.p2-b2-30.flood-of-mars-attack.v1"
FLOOD_OF_MARS_ISLAND_EFFECT_PREFIX = "flood-of-mars-island:"
FLOOD_OF_MARS_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "continuous.resolution.fixed_target_basic_land_type",
    "continuous.characteristics.fixed_public_state",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)

P2_B2_30_CAPABILITIES: tuple[str, ...] = (
    GENESIS_CH4_CAPABILITY,
    FLOOD_OF_MARS_CAPABILITY,
)

P2_B2_30_ORACLE_IDS: dict[str, str] = {
    GENESIS_NAME: GENESIS_ORACLE_ID,
    FLOOD_OF_MARS_NAME: FLOOD_OF_MARS_ORACLE_ID,
}

P2_B2_30_OPS: frozenset[str] = frozenset({
    GENESIS_CH4_OP,
    FLOOD_OF_MARS_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _require_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def _effective_type_info(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    eff = host._effective_card_data(card)
    types, subtypes, supertypes = type_parts(str(eff.get("type_line") or ""))
    raw_types = eff.get("types")
    if raw_types:
        types = {str(t).casefold() for t in raw_types}
    raw_subtypes = eff.get("subtypes")
    if raw_subtypes:
        subtypes = {str(s).casefold() for s in raw_subtypes}
    return types, subtypes, supertypes


def _parse_signed_power(raw: Any) -> int:
    if raw is None:
        return 0
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw)
    text = str(raw).strip()
    if not text:
        return 0
    try:
        return int(text)
    except ValueError:
        try:
            return int(float(text))
        except ValueError:
            return 0


def _invalidate_host_cache(host: Any) -> None:
    if hasattr(host, "_invalidate_characteristics"):
        host._invalidate_characteristics()
    elif hasattr(host, "invalidate_derived_cache"):
        host.invalidate_derived_cache()
    elif hasattr(host, "_characteristic_cache") and isinstance(host._characteristic_cache, dict):
        host._characteristic_cache.clear()


def _snapshot_copiable_values(host: Any, card: Any) -> dict[str, Any]:
    if hasattr(host, "_copyable_characteristics"):
        base = copy.deepcopy(dict(host._copyable_characteristics(card)))
    else:
        eff = host._effective_card_data(card)
        base = {
            "name": eff.get("name", ""),
            "mana_cost": eff.get("mana_cost", ""),
            "mana_value": eff.get("mana_value", 0),
            "type_line": eff.get("type_line", ""),
            "oracle_text": eff.get("oracle_text", ""),
            "colors": list(eff.get("colors") or ()),
            "keywords": list(eff.get("keywords") or ()),
            "power": eff.get("power"),
            "toughness": eff.get("toughness"),
            "loyalty": eff.get("loyalty"),
            "defense": eff.get("defense"),
        }
    base[COPIABLE_ORACLE_FIELD] = copiable_oracle_id(card)
    return base


# ---------------------------------------------------------------------------
# Binder
# ---------------------------------------------------------------------------

def bind_p2_b2_30_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving stack item facts for ``p2_b2_30`` operations."""
    op = raw_effect.get("op")
    if op not in P2_B2_30_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")
    if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
        raise ValueError(f"{op} requires a resolving triggered ability")

    if op == GENESIS_CH4_OP:
        if "started" in raw_effect:
            return dict(raw_effect)
        bound: dict[str, Any] = {
            "op": GENESIS_CH4_OP,
            "p2_b2_30_version": 1,
            "player": item.controller,
            "controller": item.controller,
            "stack_ref": item.ref,
        }
        if len(item.targets) != 1 or item.targets[0] not in host.state.players:
            raise SemanticNodeError("The final chapter requires its announced opponent")
        return {**bound, "target_opponent": item.targets[0]}

    if op == FLOOD_OF_MARS_OP:
        if len(item.targets) != 1:
            raise SemanticNodeError("The flood trigger requires one announced creature or land")
        src_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
        src_ref = src_card.ref if src_card is not None else item.context.get("source_ref")
        src_lid = item.context.get("source_logical_object_id") or (
            src_card.logical_object_id if src_card is not None else None
        )
        src_snapshot = None
        if src_card is not None:
            src_snapshot = freeze_value(_snapshot_copiable_values(host, src_card))
        return {
            "op": FLOOD_OF_MARS_OP,
            "card": item.targets[0],
            "p2_b2_30_version": 1,
            "player": item.controller,
            "controller": item.controller,
            "stack_ref": item.ref,
            "counter": str(raw_effect.get("counter") or "flood"),
            "source_object_id": item.source_object_id,
            "source_ref": src_ref,
            "source_logical_object_id": src_lid,
            "source_snapshot": src_snapshot,
        }

    return None


# ---------------------------------------------------------------------------
# 1. Genesis of the Daleks — Chapter IV
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GenesisCh4VillainousIntent:
    actor: str
    chooser: str
    stack_ref: str
    choice: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.chooser, self.stack_ref, self.choice, self.reason)
        ):
            raise SemanticNodeError("Genesis of the Daleks chapter IV intent requires nonempty identities")
        if self.choice not in GENESIS_CHOICES:
            raise SemanticNodeError(f"Unsupported Genesis of the Daleks choice {self.choice!r}")


def _card_power_from_state(sink: Any, object_id: str) -> int:
    card = sink.state.cards.get(object_id)
    if card is None:
        return 0
    try:
        eff = sink._effective_card_data(card)
        if eff.get("power") is not None:
            return _parse_signed_power(eff.get("power"))
    except Exception:
        pass
    identity = getattr(card, "initial_identity", None)
    if identity is not None:
        data = getattr(identity, "data", None) or {}
        if isinstance(data, Mapping) and data.get("power") is not None:
            return _parse_signed_power(data.get("power"))
    return 0


def execute_genesis_ch4_villainous_intent(
    sink: Any,
    intent: GenesisCh4VillainousIntent,
) -> dict[str, Any]:
    """Resolve Genesis of the Daleks chapter IV villainous choice (CR 701.55)."""
    from ..destruction import destroy_permanent_refs
    from ..effect_runtime.life_effects import _apply_lose_life_each_opponent
    from ..turn_history import current_turn_history_events

    _require_resolving_item(sink, intent.stack_ref, intent.actor, GENESIS_NAME)

    if intent.choice == GENESIS_CHOICE_DESTROY_NON_DALEKS:
        non_dalek_refs: list[str] = []
        for seat in sink.seats:
            for oid in list(sink.state.players[seat].zones["battlefield"]):
                card = sink.state.cards.get(oid)
                if card is None or card.zone != "battlefield" or card.phased_out:
                    continue
                types, subtypes, _ = _effective_type_info(sink, card)
                if "creature" in types and "dalek" not in subtypes:
                    non_dalek_refs.append(card.ref)
        non_dalek_refs.sort()
        if non_dalek_refs:
            destroy_permanent_refs(
                sink,
                non_dalek_refs,
                actor=intent.actor,
                reason=intent.reason,
            )
        sink._log(
            intent.chooser,
            "genesis_of_the_daleks.villainous_choice",
            f"{intent.chooser} chose to destroy all non-Dalek creatures.",
            {
                "chooser": intent.chooser,
                "controller": intent.actor,
                "choice": intent.choice,
                "destroyed_refs": list(non_dalek_refs),
                "dalek_power_died": 0,
                "life_lost_each_opponent": 0,
            },
            importance=2,
        )
        return {
            "choice": intent.choice,
            "chooser": intent.chooser,
            "destroyed_refs": tuple(non_dalek_refs),
            "dalek_power_died": 0,
            "life_lost_each_opponent": 0,
        }

    # Option A: Destroy all Dalek creatures and each of controller's opponents
    # loses life equal to the total power of Daleks that died this turn.
    history = getattr(sink.state, "turn_history", None)
    prior_perm_died = list(
        current_turn_history_events(
            history,
            turn_sequence=sink.state.turn_sequence,
            kind="permanent_died",
        )
    )
    prior_perm_incarnations = {ev.object_incarnation for ev in prior_perm_died if ev.object_incarnation}

    dalek_refs: list[str] = []
    pre_power_by_lid: dict[str, int] = {}
    pre_oid_by_lid: dict[str, str] = {}
    for seat in sink.seats:
        for oid in list(sink.state.players[seat].zones["battlefield"]):
            card = sink.state.cards.get(oid)
            if card is None or card.zone != "battlefield" or card.phased_out:
                continue
            types, subtypes, _ = _effective_type_info(sink, card)
            if "creature" in types and "dalek" in subtypes:
                eff = sink._effective_card_data(card)
                dalek_refs.append(card.ref)
                pre_power_by_lid[card.logical_object_id] = _parse_signed_power(eff.get("power"))
                pre_oid_by_lid[card.logical_object_id] = card.object_id

    dalek_refs.sort()
    if dalek_refs:
        destroy_permanent_refs(
            sink,
            dalek_refs,
            actor=intent.actor,
            reason=intent.reason,
        )

    after_perm_died = list(
        current_turn_history_events(
            history,
            turn_sequence=sink.state.turn_sequence,
            kind="permanent_died",
        )
    )
    after_perm_incarnations = {ev.object_incarnation for ev in after_perm_died if ev.object_incarnation}
    after_creature_died = {
        ev.object_incarnation
        for ev in current_turn_history_events(
            history,
            turn_sequence=sink.state.turn_sequence,
            kind="creature_died",
        )
        if ev.object_incarnation
    }
    perm_death_enabled = getattr(history, "permanent_death_history_version", None) == 1

    total_signed_power = 0
    counted_incarnations: set[str] = set()

    # 1. Daleks destroyed right now (exact pre-destruction battlefield LKI power).
    for lid, power in pre_power_by_lid.items():
        actually_died = False
        if lid in after_perm_incarnations or lid in after_creature_died:
            actually_died = True
        elif not perm_death_enabled:
            card = sink.state.cards.get(pre_oid_by_lid[lid])
            if card is not None and card.zone == "graveyard" and card.logical_object_id != lid:
                actually_died = True
        if actually_died:
            total_signed_power += power
            counted_incarnations.add(lid)

    # 2. Daleks that died earlier this turn (from turn_history permanent_died).
    for ev in prior_perm_died:
        inc = ev.object_incarnation
        if not inc or inc in counted_incarnations:
            continue
        subtypes_lower = {str(s).casefold() for s in (getattr(ev, "creature_subtypes", ()) or ())}
        if "dalek" not in subtypes_lower:
            continue
        oid = inc.split("@", 1)[0]
        total_signed_power += _card_power_from_state(sink, oid)
        counted_incarnations.add(inc)

    # Guard against accidental double counting if an incarnation appeared only in after_perm_died
    # for a non-targeted Dalek (e.g. replacement/triggered simultaneous death).
    for ev in after_perm_died:
        inc = ev.object_incarnation
        if not inc or inc in counted_incarnations or inc in prior_perm_incarnations:
            continue
        subtypes_lower = {str(s).casefold() for s in (getattr(ev, "creature_subtypes", ()) or ())}
        if "dalek" not in subtypes_lower:
            continue
        oid = inc.split("@", 1)[0]
        total_signed_power += _card_power_from_state(sink, oid)
        counted_incarnations.add(inc)

    life_loss = max(0, total_signed_power)
    if life_loss > 0:
        _apply_lose_life_each_opponent(
            sink,
            {"op": "lose_life_each_opponent", "amount": life_loss},
            actor=intent.actor,
            operation="lose_life_each_opponent",
            reason=intent.reason,
        )

    sink._log(
        intent.chooser,
        "genesis_of_the_daleks.villainous_choice",
        f"{intent.chooser} chose to destroy all Dalek creatures; each opponent of {intent.actor} loses {life_loss} life.",
        {
            "chooser": intent.chooser,
            "controller": intent.actor,
            "choice": intent.choice,
            "destroyed_refs": list(dalek_refs),
            "dalek_power_died": life_loss,
            "life_lost_each_opponent": life_loss,
            "counted_incarnations": sorted(counted_incarnations),
        },
        importance=2,
    )
    return {
        "choice": intent.choice,
        "chooser": intent.chooser,
        "destroyed_refs": tuple(dalek_refs),
        "dalek_power_died": life_loss,
        "life_lost_each_opponent": life_loss,
    }


# ---------------------------------------------------------------------------
# 2. The Flood of Mars — Water Always Wins
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FloodOfMarsAttackIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    source_copy_snapshot: Any
    target_ref: str
    expected_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.counter,
                self.reason,
            )
        ):
            raise SemanticNodeError("The Flood of Mars intent requires nonempty identities")
        if self.counter != "flood":
            raise SemanticNodeError("The Flood of Mars intent requires counter 'flood'")


def execute_flood_of_mars_attack_intent(
    sink: Any,
    intent: FloodOfMarsAttackIntent,
) -> dict[str, Any]:
    """Put a flood counter on target creature or land; copy if creature, add Island if land."""
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..counter_placement import place_counters_on_refs
    from ..object_predicate import ObjectQuerySpec

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, FLOOD_OF_MARS_NAME)
    target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.logical_object_id != intent.expected_logical_object_id
        or (intent.source_object_id and target.object_id == intent.source_object_id)
    ):
        return {
            "target_ref": None,
            "flood_counters_after": 0,
            "became_copy": False,
            "became_island": False,
        }

    types_before, _, _ = _effective_type_info(sink, target)
    is_creature_before = "creature" in types_before
    is_land_before = "land" in types_before
    if not is_creature_before and not is_land_before:
        return {
            "target_ref": None,
            "flood_counters_after": 0,
            "became_copy": False,
            "became_island": False,
        }

    # 1. Put a flood counter on the target.
    results = place_counters_on_refs(
        sink,
        actor=intent.actor,
        object_refs=(target.ref,),
        counter_name=intent.counter,
        amount=1,
        reason=intent.reason,
        source_ref=item.source_object_id,
    )
    after_count = int(target.counters.get(intent.counter, 0) or 0)
    if results:
        after_count = int(results[0].after)

    # 2. If it's a creature, it becomes a copy of this creature (Layer 1, indefinite ZONE_OBJECT).
    became_copy = False
    if is_creature_before:
        src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
        if (
            src_card is not None
            and src_card.zone == "battlefield"
            and not src_card.phased_out
            and (
                not intent.source_logical_object_id
                or src_card.logical_object_id == intent.source_logical_object_id
            )
        ):
            overrides = _snapshot_copiable_values(sink, src_card)
        elif intent.source_copy_snapshot is not None:
            overrides = copy.deepcopy(thaw_value(intent.source_copy_snapshot))
        elif src_card is not None:
            overrides = _snapshot_copiable_values(sink, src_card)
        else:
            overrides = None

        if isinstance(overrides, dict) and overrides:
            annotations = dict(target.annotations or {})
            annotations["copy_overrides"] = overrides
            target.annotations = annotations
            _invalidate_host_cache(sink)
            became_copy = True

    # 3. If it's a land, it becomes an Island in addition to its other types.
    # Scryfall 2023-10-13: re-evaluated AFTER any copy transformation so a
    # creature-land that becomes a nonland copy of The Flood of Mars does NOT
    # also become an Island. Indefinite ZONE_OBJECT (no flood-counter gate).
    became_island = False
    types_after, _, _ = _effective_type_info(sink, target)
    if "land" in types_after:
        effect_id = f"{FLOOD_OF_MARS_ISLAND_EFFECT_PREFIX}{target.logical_object_id}"
        already_exists = any(
            getattr(eff, "effect_id", None) == effect_id
            for eff in sink.state.continuous_effects
        )
        if not already_exists:
            effect = ContinuousEffect(
                effect_id=effect_id,
                source_id=item.source_object_id or intent.stack_ref,
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=sink._next_zone_timestamp(),
                operations=(
                    ContinuousOperation("add_types", ("Island",), field="subtypes"),
                ),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(
                    ContinuousObjectIdentity(target.object_id, target.logical_object_id),
                ),
            )
            commit_continuous_effect(sink.state, effect)
            _invalidate_host_cache(sink)
            became_island = True

    sink._log(
        intent.actor,
        "the_flood_of_mars.water_always_wins",
        f"{FLOOD_OF_MARS_NAME} put a flood counter on {target.ref} (copy={became_copy}, island={became_island}).",
        {
            "actor": intent.actor,
            "target_ref": target.ref,
            "flood_counters_after": after_count,
            "became_copy": became_copy,
            "became_island": became_island,
        },
        importance=2,
    )
    return {
        "target_ref": target.ref,
        "flood_counters_after": after_count,
        "became_copy": became_copy,
        "became_island": became_island,
    }


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_30_INTENT_TYPES = (
    GenesisCh4VillainousIntent,
    FloodOfMarsAttackIntent,
)


def execute_p2_b2_30_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GenesisCh4VillainousIntent):
        return intent.actor, execute_genesis_ch4_villainous_intent(sink, intent)
    if isinstance(intent, FloodOfMarsAttackIntent):
        return intent.actor, execute_flood_of_mars_attack_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_30 intent {type(intent).__name__}")


# === p2_b4_19_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WILD_ENDEAVOR_ORACLE_ID = "2c4ee0df-e720-475b-aa04-e6394f3d708f"
WILD_ENDEAVOR_NAME = "Wild Endeavor"
WILD_ENDEAVOR_CAPABILITY = "spell.wild_endeavor.roll_two_d4_beasts_and_basic_lands"
WILD_ENDEAVOR_TEMPLATE_ID = "p2-b4-19-wild-endeavor-v1"
WILD_ENDEAVOR_OP = "p2_b4_19_wild_endeavor"
WILD_ENDEAVOR_HANDLER_ID = "choice.p2_b4_19.wild_endeavor.v1"
WILD_ENDEAVOR_EVENT = "p2.b4_19.wild_endeavor.resolved"
WILD_ENDEAVOR_DIE_ROLLED_EVENT = "p2.b4_19.wild_endeavor.die_rolled"
WILD_ENDEAVOR_DIE_ROLL_ANNOTATION = "p2_b4_19_die_roll"

BEAST_TOKEN_NAME = "Beast"
BEAST_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Beast",
    "colors": ["G"],
    "power": 3,
    "toughness": 3,
    "oracle_text": "",
    "keywords": [],
}

GEOMETRIC_NEXUS_ORACLE_ID = "935bcf49-ec8b-4ad6-b12d-77dc7cccf1d4"
GEOMETRIC_NEXUS_NAME = "Geometric Nexus"

GEOMETRIC_NEXUS_CHARGE_CAPABILITY = (
    "trigger.geometric_nexus.cast_instant_sorcery_charge_counters"
)
GEOMETRIC_NEXUS_CHARGE_TEMPLATE_ID = "p2-b4-19-geometric-nexus-charge-trigger-v1"
GEOMETRIC_NEXUS_CHARGE_OP = "p2_b4_19_geometric_nexus_charge_trigger"
GEOMETRIC_NEXUS_CHARGE_HANDLER_ID = "choice.p2_b4_19.geometric_nexus_charge.v1"
GEOMETRIC_NEXUS_CHARGE_EVENT = "p2.b4_19.geometric_nexus.charge_counters_added"

GEOMETRIC_NEXUS_FRACTAL_CAPABILITY = (
    "activation.geometric_nexus.remove_all_charge_create_fractal"
)
GEOMETRIC_NEXUS_FRACTAL_TEMPLATE_ID = "p2-b4-19-geometric-nexus-fractal-activation-v1"
GEOMETRIC_NEXUS_FRACTAL_OP = "p2_b4_19_geometric_nexus_fractal"
GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID = "choice.p2_b4_19.geometric_nexus_fractal.v1"
GEOMETRIC_NEXUS_FRACTAL_EVENT = "p2.b4_19.geometric_nexus.fractal_created"

FRACTAL_TOKEN_NAME = "Fractal"
FRACTAL_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Fractal",
    "colors": ["G", "U"],
    "power": 0,
    "toughness": 0,
    "oracle_text": "",
    "keywords": [],
}

P2_B4_19_ORACLE_IDS: dict[str, str] = {
    WILD_ENDEAVOR_NAME: WILD_ENDEAVOR_ORACLE_ID,
    GEOMETRIC_NEXUS_NAME: GEOMETRIC_NEXUS_ORACLE_ID,
}

P2_B4_19_OPS: frozenset[str] = frozenset(
    {
        WILD_ENDEAVOR_OP,
        GEOMETRIC_NEXUS_CHARGE_OP,
        GEOMETRIC_NEXUS_FRACTAL_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    db = getattr(host_or_query, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, supertypes = type_parts(tl)
    return "basic" in supertypes and "land" in types














def roll_wild_endeavor_two_d4(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> tuple[int, int]:
    """Return two deterministic d4 rolls using ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_19:wild_endeavor:{source_ref}:t{turn_seq}:r{ordinal}"
    occurrence = plan_fixed_die_roll(
        4,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
        rolls=2,
    )
    results = occurrence.results
    return (int(results[0]), int(results[1]))


def legal_basic_land_library_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of basic land cards in ``controller``'s library."""
    state = _resolve_state(host_or_query)
    player = state.players.get(controller)
    if player is None:
        return ()
    lib_ids = set(player.zones.get("library", ()))
    refs: list[str] = []
    for oid in lib_ids:
        card = state.cards.get(oid)
        if card is None or getattr(card, "zone", None) != "library":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if _is_basic_land(host_or_query, card):
            refs.append(card.ref)
    refs.sort()
    return tuple(refs)


def _shuffle_library(sink: Any, player_id: str, reason: str) -> bool:
    shuffle = getattr(sink, "shuffle_library", None)
    if callable(shuffle):
        shuffle(player_id, reason=reason)
        return True
    state = _resolve_state(sink)
    player = state.players.get(player_id)
    if player is None:
        return False
    lib = list(player.zones.get("library", ()))
    if len(lib) <= 1:
        return True
    rng = getattr(sink, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        seed = _turn_seed(state)
        random.Random(f"{seed}:{player_id}:{reason}:{len(lib)}").shuffle(lib)
    player.zones["library"] = lib
    return True


def _spell_mana_value(host_or_query: Any, spell_card: Any, raw_mv: Any = None) -> int:
    if isinstance(raw_mv, int) and not isinstance(raw_mv, bool) and raw_mv >= 0:
        return raw_mv
    if spell_card is None:
        return 0
    mv = getattr(spell_card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool) and mv >= 0:
        return int(mv)
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(spell_card)
            if isinstance(data, Mapping):
                dmv = data.get("mana_value")
                if isinstance(dmv, (int, float)) and not isinstance(dmv, bool) and dmv >= 0:
                    return int(dmv)
        except Exception:
            pass
    db = getattr(host_or_query, "db", None)
    if db is not None and getattr(spell_card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(spell_card.oracle_id)
            if rec is not None and getattr(rec, "mana_value", None) is not None:
                return max(0, int(rec.mana_value))
        except Exception:
            pass
    return 0


def remove_all_charge_counters_for_cost(sink: Any, source_ref: str) -> int:
    """Pay Geometric Nexus's 'Remove all charge counters from this artifact' cost.

    Removes all ``charge`` counters from the source permanent and returns the
    number removed (X).
    """
    source = _card_by_ref(sink, source_ref)
    if source is None:
        return 0
    counters = _ensure_counters_dict(source)
    removed = max(0, int(counters.get("charge", 0)))
    if "charge" in counters:
        counters["charge"] = 0
    return removed


def activate_geometric_nexus_cost(
    sink: Any,
    actor: str,
    source_ref: str,
) -> dict[str, Any]:
    """Tap Geometric Nexus and remove all charge counters from it as a cost.

    Returns a summary dict containing ``removed_charge_counters`` (X).
    Mana payment of ``{6}`` is performed by the caller/activation layer or
    checked before invoking this helper.
    """
    source = _card_by_ref(sink, source_ref)
    if source is None or source.zone != "battlefield":
        raise SemanticNodeError("Geometric Nexus must be on the battlefield to activate")
    if source.controller != actor:
        raise SemanticNodeError("Only Geometric Nexus's controller may activate it")
    if getattr(source, "tapped", False):
        raise SemanticNodeError("Geometric Nexus is already tapped")
    source.tapped = True
    removed = remove_all_charge_counters_for_cost(sink, source_ref)
    return {
        "source_ref": source_ref,
        "actor": actor,
        "tapped": True,
        "removed_charge_counters": removed,
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WildEndeavorIntent:
    """Roll two d4, create Beast tokens equal to the chosen result, then search
    for up to the other result basic lands tapped and shuffle."""

    actor: str
    source_ref: str
    die_results: tuple[int, int]
    chosen_index: int
    selected_land_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("WildEndeavorIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("WildEndeavorIntent requires a valid source_ref")
        if (
            not isinstance(self.die_results, tuple)
            or len(self.die_results) != 2
            or any(type(v) is not int or not (1 <= v <= 4) for v in self.die_results)
        ):
            raise SemanticNodeError("WildEndeavorIntent die_results must be two ints in 1..4")
        if type(self.chosen_index) is not int or self.chosen_index not in (0, 1):
            raise SemanticNodeError("WildEndeavorIntent chosen_index must be 0 or 1")
        if not isinstance(self.selected_land_refs, tuple) or not all(
            type(r) is str and r for r in self.selected_land_refs
        ):
            raise SemanticNodeError(
                "WildEndeavorIntent selected_land_refs must be tuple[str, ...]"
            )
        other_result = self.die_results[1 - self.chosen_index]
        if len(self.selected_land_refs) > other_result:
            raise SemanticNodeError(
                f"WildEndeavorIntent cannot select {len(self.selected_land_refs)} lands "
                f"when the other result is {other_result}"
            )
        if len(set(self.selected_land_refs)) != len(self.selected_land_refs):
            raise SemanticNodeError(
                "WildEndeavorIntent selected_land_refs must be unique"
            )

    @property
    def beast_count(self) -> int:
        return self.die_results[self.chosen_index]

    @property
    def land_count_limit(self) -> int:
        return self.die_results[1 - self.chosen_index]


@dataclass(frozen=True, slots=True)
class GeometricNexusChargeTriggerIntent:
    """Put charge counters on Geometric Nexus equal to the cast spell's mana value."""

    actor: str
    source_ref: str
    mana_value: int
    spell_ref: str = ""

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent requires a valid actor"
            )
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent requires a valid source_ref"
            )
        if type(self.mana_value) is not int or self.mana_value < 0:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent mana_value must be an int >= 0"
            )
        if type(self.spell_ref) is not str:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent spell_ref must be a str"
            )


@dataclass(frozen=True, slots=True)
class GeometricNexusFractalIntent:
    """Create a 0/0 green and blue Fractal creature token and put X +1/+1 counters on it."""

    actor: str
    source_ref: str
    removed_charge_counters: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError(
                "GeometricNexusFractalIntent requires a valid actor"
            )
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError(
                "GeometricNexusFractalIntent requires a valid source_ref"
            )
        if (
            type(self.removed_charge_counters) is not int
            or self.removed_charge_counters < 0
        ):
            raise SemanticNodeError(
                "GeometricNexusFractalIntent removed_charge_counters must be an int >= 0"
            )


P2_B4_19_INTENT_TYPES = (
    WildEndeavorIntent,
    GeometricNexusChargeTriggerIntent,
    GeometricNexusFractalIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_19_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack item context into a ``p2_b4_19`` effect dict."""
    op = raw_effect.get("op")
    if op not in P2_B4_19_OPS:
        return None
    actor = str(getattr(item, "controller", "") or raw_effect.get("_actor") or "")
    source_ref = str(
        raw_effect.get("_source_ref")
        or (item.context.get("source_ref") if isinstance(getattr(item, "context", None), Mapping) else "")
        or ""
    )
    if not source_ref:
        src_fn = getattr(host, "_stack_source_ref", None)
        if callable(src_fn):
            source_ref = str(src_fn(item) or "")
    if not source_ref:
        src_oid = getattr(item, "source_object_id", None)
        if src_oid:
            src_card = host.state.cards.get(src_oid)
            if src_card is not None:
                source_ref = str(src_card.ref)

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}

    if op == WILD_ENDEAVOR_OP:
        die_results = raw_effect.get("_die_results") or ctx.get("die_results")
        if isinstance(die_results, (list, tuple)) and len(die_results) == 2:
            bound["_die_results"] = [int(die_results[0]), int(die_results[1])]
        return bound

    if op == GEOMETRIC_NEXUS_CHARGE_OP:
        spell_ref = str(
            raw_effect.get("_spell_ref")
            or ctx.get("spell_ref")
            or ctx.get("event_card_ref")
            or ""
        )
        spell_card = _card_by_ref(host, spell_ref) if spell_ref else None
        raw_mv = raw_effect.get("_mana_value")
        if raw_mv is None:
            raw_mv = ctx.get("mana_value")
        if raw_mv is None:
            raw_mv = ctx.get("spell_mana_value")
        mv = _spell_mana_value(host, spell_card, raw_mv)
        bound["_spell_ref"] = spell_ref
        bound["_mana_value"] = mv
        return bound

    if op == GEOMETRIC_NEXUS_FRACTAL_OP:
        removed = raw_effect.get("_removed_charge_counters")
        if removed is None:
            removed = ctx.get("removed_charge_counters")
        if removed is None:
            removed = ctx.get("x_value", 0)
        bound["_removed_charge_counters"] = max(0, int(removed or 0))
        return bound

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_wild_endeavor(
    sink: Any,
    intent: WildEndeavorIntent,
) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens

    state = sink.state
    actor = intent.actor
    if actor not in state.players:
        raise SemanticNodeError(f"Unknown actor seat: {actor}")

    r0, r1 = intent.die_results
    beast_count = intent.beast_count
    land_limit = intent.land_count_limit
    turn_seq = _current_turn_sequence(state)

    # Record die roll annotations and emit die_rolled events for each d4.
    annotations = _ensure_annotations_list(state)
    for idx, val in enumerate((r0, r1), start=1):
        is_highest = val == 4
        annotations.append(
            {
                "kind": WILD_ENDEAVOR_DIE_ROLL_ANNOTATION,
                "source_ref": intent.source_ref,
                "player": actor,
                "sides": 4,
                "die_index": idx,
                "natural_result": val,
                "is_highest_natural": is_highest,
                "turn_sequence": turn_seq,
            }
        )
        _log_event(
            sink,
            actor,
            WILD_ENDEAVOR_DIE_ROLLED_EVENT,
            f"{actor} rolled a {val} on a d4 ({idx}/2) for {WILD_ENDEAVOR_NAME}.",
            {
                "source_ref": intent.source_ref,
                "player": actor,
                "sides": 4,
                "die_index": idx,
                "natural_result": val,
                "is_highest_natural": is_highest,
            },
        )

    # Step 1: Create Beast creature tokens equal to the chosen result.
    created_refs = tuple(
        create_tokens(
            sink,
            actor,
            name=BEAST_TOKEN_NAME,
            quantity=beast_count,
            tapped=False,
            characteristics=dict(BEAST_TOKEN_CHARACTERISTICS),
            reason=WILD_ENDEAVOR_NAME,
        )
    ) if beast_count > 0 else ()

    # Step 2: Search library for up to `land_limit` basic land cards, put them
    # onto the battlefield tapped, then shuffle.
    legal_set = set(legal_basic_land_library_refs(sink, actor))
    moved_refs: list[str] = []
    for land_ref in intent.selected_land_refs[:land_limit]:
        if land_ref not in legal_set:
            continue
        card = _card_by_ref(sink, land_ref)
        if card is None or card.zone != "library":
            continue
        sink.move_card(
            card.object_id,
            "battlefield",
            controller=actor,
            tapped=True,
            reason=WILD_ENDEAVOR_NAME,
        )
        moved_card = state.cards.get(card.object_id)
        if moved_card is not None and moved_card.zone == "battlefield":
            moved_card.tapped = True
            moved_refs.append(str(moved_card.ref))

    shuffled = _shuffle_library(sink, actor, reason=WILD_ENDEAVOR_NAME)

    details = {
        "source_ref": intent.source_ref,
        "player": actor,
        "die_results": list(intent.die_results),
        "chosen_index": intent.chosen_index,
        "beast_count": beast_count,
        "created_token_refs": list(created_refs),
        "land_limit": land_limit,
        "moved_land_refs": moved_refs,
        "shuffled": shuffled,
    }
    _log_event(
        sink,
        actor,
        WILD_ENDEAVOR_EVENT,
        f"{WILD_ENDEAVOR_NAME}: created {len(created_refs)} 3/3 Beast token(s) "
        f"and put {len(moved_refs)} basic land(s) onto the battlefield tapped.",
        details,
    )
    return actor, details


def _execute_geometric_nexus_charge(
    sink: Any,
    intent: GeometricNexusChargeTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    source = _card_by_ref(sink, intent.source_ref)
    if source is None or source.zone != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "spell_ref": intent.spell_ref,
            "counters_added": 0,
            "total_charge_counters": 0,
            "reason": "source_left_battlefield",
        }
        return intent.actor, details

    counters = _ensure_counters_dict(source)
    before = max(0, int(counters.get("charge", 0)))
    added = max(0, int(intent.mana_value))
    if added > 0:
        counters["charge"] = before + added
    after = max(0, int(counters.get("charge", 0)))

    details = {
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "mana_value": added,
        "counters_added": added,
        "charge_before": before,
        "total_charge_counters": after,
    }
    _log_event(
        sink,
        intent.actor,
        GEOMETRIC_NEXUS_CHARGE_EVENT,
        f"{GEOMETRIC_NEXUS_NAME}: put {added} charge counter(s) on "
        f"{intent.source_ref} (total {after}).",
        details,
    )
    return intent.actor, details


def _execute_geometric_nexus_fractal(
    sink: Any,
    intent: GeometricNexusFractalIntent,
) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens

    state = sink.state
    actor = intent.actor
    if actor not in state.players:
        raise SemanticNodeError(f"Unknown actor seat: {actor}")

    removed = max(0, int(intent.removed_charge_counters))
    created_refs = tuple(
        create_tokens(
            sink,
            actor,
            name=FRACTAL_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=dict(FRACTAL_TOKEN_CHARACTERISTICS),
            reason=GEOMETRIC_NEXUS_NAME,
        )
    )
    token_ref = created_refs[0] if created_refs else ""
    plus_counters = 0
    if token_ref and removed > 0:
        token_card = _card_by_ref(sink, token_ref)
        if token_card is not None:
            counters = _ensure_counters_dict(token_card)
            counters["+1/+1"] = max(0, int(counters.get("+1/+1", 0))) + removed
            plus_counters = int(counters["+1/+1"])

    details = {
        "source_ref": intent.source_ref,
        "player": actor,
        "removed_charge_counters": removed,
        "created_token_refs": list(created_refs),
        "token_ref": token_ref,
        "plus_one_counters": plus_counters,
    }
    _log_event(
        sink,
        actor,
        GEOMETRIC_NEXUS_FRACTAL_EVENT,
        f"{GEOMETRIC_NEXUS_NAME}: created a 0/0 Fractal token with "
        f"{removed} +1/+1 counter(s).",
        details,
    )
    return actor, details


def execute_p2_b4_19_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WildEndeavorIntent):
        return _execute_wild_endeavor(sink, intent)
    if isinstance(intent, GeometricNexusChargeTriggerIntent):
        return _execute_geometric_nexus_charge(sink, intent)
    if isinstance(intent, GeometricNexusFractalIntent):
        return _execute_geometric_nexus_fractal(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_19 intent: {type(intent).__name__}")


__all__ = [
    "FLOOD_OF_MARS_CAPABILITY",
    "FLOOD_OF_MARS_HANDLER_ID",
    "FLOOD_OF_MARS_ISLAND_EFFECT_PREFIX",
    "FLOOD_OF_MARS_NAME",
    "FLOOD_OF_MARS_OP",
    "FLOOD_OF_MARS_ORACLE_ID",
    "FLOOD_OF_MARS_RUNTIME_DEPS",
    "FLOOD_OF_MARS_TEMPLATE_ID",
    "FloodOfMarsAttackIntent",
    "GENESIS_CH4_CAPABILITY",
    "GENESIS_CH4_HANDLER_ID",
    "GENESIS_CH4_OP",
    "GENESIS_CH4_RUNTIME_DEPS",
    "GENESIS_CH4_TEMPLATE_ID",
    "GENESIS_CHOICES",
    "GENESIS_CHOICE_DESTROY_DALEKS",
    "GENESIS_CHOICE_DESTROY_NON_DALEKS",
    "GENESIS_NAME",
    "GENESIS_ORACLE_ID",
    "GenesisCh4VillainousIntent",
    "P2_B2_30_CAPABILITIES",
    "P2_B2_30_INTENT_TYPES",
    "P2_B2_30_OPS",
    "P2_B2_30_ORACLE_IDS",
    "bind_p2_b2_30_effect",
    "execute_flood_of_mars_attack_intent",
    "execute_genesis_ch4_villainous_intent",
    "execute_p2_b2_30_intent",
    "BEAST_TOKEN_CHARACTERISTICS",
    "BEAST_TOKEN_NAME",
    "FRACTAL_TOKEN_CHARACTERISTICS",
    "FRACTAL_TOKEN_NAME",
    "GEOMETRIC_NEXUS_CHARGE_CAPABILITY",
    "GEOMETRIC_NEXUS_CHARGE_EVENT",
    "GEOMETRIC_NEXUS_CHARGE_HANDLER_ID",
    "GEOMETRIC_NEXUS_CHARGE_OP",
    "GEOMETRIC_NEXUS_CHARGE_TEMPLATE_ID",
    "GEOMETRIC_NEXUS_FRACTAL_CAPABILITY",
    "GEOMETRIC_NEXUS_FRACTAL_EVENT",
    "GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID",
    "GEOMETRIC_NEXUS_FRACTAL_OP",
    "GEOMETRIC_NEXUS_FRACTAL_TEMPLATE_ID",
    "GEOMETRIC_NEXUS_NAME",
    "GEOMETRIC_NEXUS_ORACLE_ID",
    "P2_B4_19_INTENT_TYPES",
    "P2_B4_19_OPS",
    "P2_B4_19_ORACLE_IDS",
    "WILD_ENDEAVOR_CAPABILITY",
    "WILD_ENDEAVOR_DIE_ROLLED_EVENT",
    "WILD_ENDEAVOR_DIE_ROLL_ANNOTATION",
    "WILD_ENDEAVOR_EVENT",
    "WILD_ENDEAVOR_HANDLER_ID",
    "WILD_ENDEAVOR_NAME",
    "WILD_ENDEAVOR_OP",
    "WILD_ENDEAVOR_ORACLE_ID",
    "WILD_ENDEAVOR_TEMPLATE_ID",
    "GeometricNexusChargeTriggerIntent",
    "GeometricNexusFractalIntent",
    "WildEndeavorIntent",
    "activate_geometric_nexus_cost",
    "bind_p2_b4_19_effect",
    "execute_p2_b4_19_intent",
    "legal_basic_land_library_refs",
    "remove_all_charge_counters_for_cost",
    "roll_wild_endeavor_two_d4",
]
