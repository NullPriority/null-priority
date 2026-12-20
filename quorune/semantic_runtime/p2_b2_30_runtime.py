"""Stage B real runtime intents, binders, and executors for P2 Bundle ``p2-b2-30`` (``p2-sb-45``).

Covers 2 Doctor Who (WHO) cards in the ``combat.block`` family:
1. Genesis of the Daleks (``71ff4603-9f7a-459e-b5b3-9b39583f1dc7``, ``{4}{B}{B}``)
   - Chapters I, II, III: handled natively by the ordinary Saga chapter compiler
     (creates 1/2/3 3/3 black Dalek artifact creature tokens with Menace; Menace is
     enforced natively by ``combat_evasion``).
   - Chapter IV: Target opponent faces a villainous choice (CR 701.55) —
       A) Destroy all Dalek creatures and each of your opponents loses life equal
          to the total power of Daleks that died this turn.
       B) Destroy all non-Dalek creatures.
     (Scryfall 2023-10-13: either option may always be chosen even if impossible;
      all actions of the chosen option are performed after choosing.)
2. The Flood of Mars (``677bd655-b240-4862-912c-29209fb295e1``, ``{2}{U}{U}``)
   - Islandwalk: handled natively by ``combat_evasion``.
   - Water Always Wins — Whenever this creature attacks, put a flood counter on
     another target creature or land. If it's a creature, it becomes a copy of
     this creature (Layer 1 ``copy_overrides`` with ``COPIABLE_ORACLE_FIELD``).
     If it's a land, it becomes an Island in addition to its other types (indefinite
     Layer 4 ``ZONE_OBJECT`` — persists even if the flood counter is removed or
     The Flood of Mars leaves the battlefield).
     (Scryfall 2023-10-13: if the target is both a creature and a land as the
      ability resolves, it becomes a copy of The Flood of Mars first; only if it is
      still a land after becoming a copy does it also become an Island.)

Choice handlers live in ``quorune.semantic_choices.p2_b2_30_choices``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..copiable_program_source import COPIABLE_ORACLE_FIELD
from ..entry_copy import copiable_oracle_id
from ..replacement.immutable import freeze_value, thaw_value
from .context import SemanticNodeError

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
        target_opp = item.context.get("target")
        if isinstance(target_opp, str) and target_opp in host.state.players and target_opp != item.controller:
            bound["target_opponent"] = target_opp
        return bound

    if op == FLOOD_OF_MARS_OP:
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
]
