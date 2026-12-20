"""Consolidated P2 Stage B runtime module: tokens_counters_08_runtime.

Bundles: p2_b1_15_runtime, p2_b5_52_runtime
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Any, Mapping
from dataclasses import dataclass

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, PlacePlayerCountersIntent, ZoneMoveIntent
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_a9791df8 as _is_creature
from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event
from .semantic_runtime_helpers_02 import shared_get_player_stats_5cb5fe5f as _get_player_stats


# === p2_b1_15_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

PLASMA_CASTER_ORACLE_ID = "1c50c637-750c-4e31-a69c-915430fc3194"
PLASMA_CASTER_NAME = "Plasma Caster"
PLASMA_CASTER_ATTACK_CAPABILITY = "trigger.attack.equipped_gain_two_energy"
PLASMA_CASTER_COIN_CAPABILITY = "activation.energy.plasma_caster_coin_exile_or_damage"
PLASMA_CASTER_COIN_OP = "p2_b1_15_plasma_caster_coin_exile_or_damage"
PLASMA_CASTER_COIN_HANDLER_ID = "p2.b1.15.plasma-caster-coin-exile-or-damage.v1"
PLASMA_CASTER_COIN_TEMPLATE_ID = "p2-b1-15-plasma-caster-coin-exile-or-damage-v1"
PLASMA_CASTER_COIN_DEPS: tuple[str, ...] = (
    "activation.energy.fixed_payment",
    "permanent.exile.effect",
    "target.revalidate_resolution",
)
PLASMA_CASTER_EQUIPPED_CONTEXT = "p2_b1_15_equipped_snapshot"

REX_ORACLE_ID = "7ad52f9c-48d8-486f-90b7-73ce5cb3b9db"
REX_NAME = "Rex, Cyber-Hound"
REX_COMBAT_CAPABILITY = "trigger.combat_damage.player_mill_two_and_energy_two"
REX_COMBAT_OP = "p2_b1_15_rex_combat_damage_mill_energy"
REX_COMBAT_HANDLER_ID = "p2.b1.15.rex-combat-damage-mill-energy.v1"
REX_COMBAT_TEMPLATE_ID = "p2-b1-15-rex-combat-damage-mill-energy-v1"
REX_COMBAT_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "counter.producer.fixed_player_effect",
)

REX_EXILE_CAPABILITY = "activation.energy.rex_exile_graveyard_creature_brain_counter"
REX_EXILE_OP = "p2_b1_15_rex_exile_with_brain_counter"
REX_EXILE_HANDLER_ID = "p2.b1.15.rex-exile-brain-counter.v1"
REX_EXILE_TEMPLATE_ID = "p2-b1-15-rex-exile-brain-counter-v1"
REX_EXILE_DEPS: tuple[str, ...] = (
    "activation.energy.fixed_payment",
    "card.exile.public_graveyard",
    "target.revalidate_resolution",
)

REX_STATIC_CAPABILITY = "static.grant.exiled_brain_counter_activated_abilities"
REX_STATIC_HANDLER_ID = "p2.b1.15.rex-brain-exile-activations.v1"
REX_STATIC_TEMPLATE_ID = "p2-b1-15-rex-brain-exile-activations-v1"
REX_BRAIN_COUNTER = "brain"

SYNTH_ORACLE_ID = "c68f09d8-a1eb-449b-8bf5-4251d7a14337"
SYNTH_NAME = "Synth Eradicator"
SYNTH_ATTACK_CAPABILITY = "trigger.attack.synth_exile_top_energy_or_play"
SYNTH_ATTACK_OP = "p2_b1_15_synth_attack_exile_energy_or_play"
SYNTH_ATTACK_HANDLER_ID = "p2.b1.15.synth-attack-exile-energy-or-play.v1"
SYNTH_ATTACK_TEMPLATE_ID = "p2-b1-15-synth-attack-exile-energy-or-play-v1"
SYNTH_ATTACK_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_player_effect",
    "trigger.placement.apnap",
    "zone.exile.linked_landfall_play",
)

P2_B1_15_OPS = frozenset(
    {
        PLASMA_CASTER_COIN_OP,
        REX_COMBAT_OP,
        REX_EXILE_OP,
        SYNTH_ATTACK_OP,
    }
)


# ---------------------------------------------------------------------------
# Stack-item binding helpers (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_plasma_caster_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if raw_effect.get("p2_b1_15_version") != 1:
        raise ValueError("Plasma Caster effect requires p2_b1_15_version == 1")
    target_ref = item.targets[0] if len(item.targets) == 1 and isinstance(item.targets[0], str) else None
    equipped = item.context.get(PLASMA_CASTER_EQUIPPED_CONTEXT)
    if not isinstance(equipped, Mapping):
        snap = item.context.get("source_attachment_snapshot")
        if isinstance(snap, Mapping):
            equipped = {
                "ref": snap.get("attached_to_ref") or snap.get("ref"),
                "object_id": snap.get("attached_to_object_id") or snap.get("object_id"),
                "logical_object_id": snap.get("attached_to_logical_object_id") or snap.get("logical_object_id"),
            }
    if not isinstance(equipped, Mapping) or not equipped.get("object_id") or not equipped.get("logical_object_id"):
        # Fallback to live attachment if snapshot wasn't yet attached during synthetic setup.
        src = host.state.cards.get(item.source_object_id) if item.source_object_id else None
        if src is not None and getattr(src, "attached_to", None):
            eq_card = host.state.cards.get(src.attached_to)
            if eq_card is not None:
                equipped = {
                    "ref": eq_card.ref,
                    "object_id": eq_card.object_id,
                    "logical_object_id": eq_card.logical_object_id,
                }
    target_logical = None
    target_snaps = item.context.get("target_snapshots") or ()
    if target_snaps and isinstance(target_snaps[0], Mapping):
        target_logical = target_snaps[0].get("logical_object_id")
    if target_logical is None and target_ref:
        cand = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
        if cand is not None:
            target_logical = cand.logical_object_id
    bound = dict(raw_effect)
    bound["_target_ref"] = target_ref or ""
    bound["_target_logical_object_id"] = str(target_logical or "")
    bound["_equipped_object_id"] = str(equipped.get("object_id") or "") if isinstance(equipped, Mapping) else ""
    bound["_equipped_logical_object_id"] = (
        str(equipped.get("logical_object_id") or "") if isinstance(equipped, Mapping) else ""
    )
    return bound


def bind_rex_combat_damage_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if raw_effect.get("p2_b1_15_version") != 1:
        raise ValueError("Rex combat damage effect requires p2_b1_15_version == 1")
    damaged = item.context.get("player")
    if not isinstance(damaged, str) or not damaged:
        if item.context.get("target_kind") == "player" and isinstance(item.context.get("target"), str):
            damaged = item.context["target"]
    if not isinstance(damaged, str) or not damaged:
        raise ValueError("Rex combat damage trigger requires a damaged player seat")
    bound = dict(raw_effect)
    bound["_damaged_player"] = damaged
    return bound


def bind_rex_exile_brain_counter_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if raw_effect.get("p2_b1_15_version") != 1:
        raise ValueError("Rex exile effect requires p2_b1_15_version == 1")
    target_ref = item.targets[0] if len(item.targets) == 1 and isinstance(item.targets[0], str) else ""
    target_logical = None
    target_snaps = item.context.get("target_snapshots") or ()
    if target_snaps and isinstance(target_snaps[0], Mapping):
        target_logical = target_snaps[0].get("logical_object_id")
    if target_logical is None and target_ref:
        cand = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
        if cand is not None:
            target_logical = cand.logical_object_id
    bound = dict(raw_effect)
    bound["_target_ref"] = target_ref
    bound["_target_logical_object_id"] = str(target_logical or "")
    return bound


def bind_p2_b1_15_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == PLASMA_CASTER_COIN_OP:
        return bind_plasma_caster_effect(host, item, raw_effect)
    if op == REX_COMBAT_OP:
        return bind_rex_combat_damage_effect(host, item, raw_effect)
    if op == REX_EXILE_OP:
        return bind_rex_exile_brain_counter_effect(host, item, raw_effect)
    return None


# ---------------------------------------------------------------------------
# 1. Plasma Caster node 3 — coin flip exile or 1 damage
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PlasmaCasterCoinFlipIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str | None
    target_ref: str
    target_logical_object_id: str
    equipped_object_id: str
    equipped_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        for val in (self.actor, self.stack_ref, self.source_ref, self.reason):
            if type(val) is not str or not val:
                raise SemanticNodeError("Plasma Caster coin flip intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class PlasmaCasterCoinFlipHandler:
    operation: str = PLASMA_CASTER_COIN_OP
    handler_id: str = PLASMA_CASTER_COIN_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.energy"
    rule_references: tuple[str, ...] = ("107.14", "602.2", "608.2b", "608.2h", "705.1")
    capability_dependencies: tuple[str, ...] = PLASMA_CASTER_COIN_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Plasma Caster ability requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = context.source.card_ref or PLASMA_CASTER_NAME
        intent = PlasmaCasterCoinFlipIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            source_object_id=context.source.object_id,
            target_ref=str(effect.get("_target_ref") or ""),
            target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
            equipped_object_id=str(effect.get("_equipped_object_id") or ""),
            equipped_logical_object_id=str(effect.get("_equipped_logical_object_id") or ""),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _plasma_caster_source_snapshot(sink: Any, intent: PlasmaCasterCoinFlipIntent, item: Any) -> Any:
    """Return an LKI DamageSourceSnapshot only if the Equipment left the battlefield."""
    from ..damage_source import DamageSourceSnapshot

    if intent.source_object_id:
        live = sink.state.cards.get(intent.source_object_id)
        if live is not None:
            return None
    lki = item.context.get("source_snapshot") if isinstance(item.context, Mapping) else None
    if isinstance(lki, Mapping):
        try:
            return DamageSourceSnapshot.from_dict(lki)
        except Exception:
            pass
    return None


def execute_plasma_caster_coin_flip_intent(sink: Any, intent: PlasmaCasterCoinFlipIntent) -> dict[str, Any]:
    """Resolve Plasma Caster's activated ability faithfully to CR 608.2b / 608.2h / 705.1.

    - Scryfall 2024-03-08: If Plasma Caster is no longer on the battlefield or no longer
      attached to the same creature when resolving, it STILL resolves as normal using
      the equipped creature captured at activation time.
    - Scryfall 2024-03-08: If the target creature is no longer on the battlefield or no
      longer blocking the equipped creature when trying to resolve, the ability fizzles
      and NO coin is flipped.
    """
    from ..combat_relationship_state import current_attacker, current_blocker
    from ..damage import damage_proposal, resolve_damage_batch
    from ..rules.random_selection import flip_fixed_coin

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Plasma Caster coin flip requires its resolving stack item")

    target = next(
        (c for c in sink.state.cards.values() if c.ref == intent.target_ref),
        None,
    )
    equipped = sink.state.cards.get(intent.equipped_object_id) if intent.equipped_object_id else None
    combat = sink.state.combat

    target_legal = (
        target is not None
        and target.zone == "battlefield"
        and not target.phased_out
        and (not intent.target_logical_object_id or target.logical_object_id == intent.target_logical_object_id)
        and equipped is not None
        and equipped.zone == "battlefield"
        and not equipped.phased_out
        and (not intent.equipped_logical_object_id or equipped.logical_object_id == intent.equipped_logical_object_id)
        and current_attacker(combat, equipped)
        and current_blocker(combat, target)
        and target.object_id in combat.blockers.get(equipped.object_id, ())
    )
    if not target_legal:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{PLASMA_CASTER_NAME}'s ability does not resolve; target is no longer blocking equipped creature.",
            {"player": intent.actor, "target": intent.target_ref, "stack": intent.stack_ref, "flipped": False},
            importance=2,
        )
        return {"fizzled": True, "flipped": False, "outcome": "fizzled"}

    seed = getattr(sink.state, "rng_seed", None)
    if seed is None:
        seed = getattr(sink.state, "seed", None)
    if seed is None:
        config = getattr(sink, "config", None) or getattr(sink.state, "config", None)
        seed = getattr(config, "seed", 0)
    won = flip_fixed_coin(
        seed=seed,
        instruction_key=f"p2_b1_15:plasma_caster:{intent.stack_ref}:{target.logical_object_id}",
        seat=intent.actor,
    )
    sink._log(
        intent.actor,
        "coin.flip",
        f"{intent.actor} flipped a coin for {PLASMA_CASTER_NAME} and {'won' if won else 'lost'}.",
        {"player": intent.actor, "won": won, "target": target.ref, "stack": intent.stack_ref},
        importance=2,
    )
    if won:
        sink.move_object_intent(
            ZoneMoveIntent(
                actor=intent.actor,
                object_ref=target.ref,
                expected_zones=("battlefield",),
                destination="exile",
                reason=intent.reason,
                optional_if_missing=True,
                expected_zone_change_counter=target.zone_change_counter,
            )
        )
        return {"fizzled": False, "flipped": True, "won": True, "outcome": "exiled", "target": target.ref}

    source_override = _plasma_caster_source_snapshot(sink, intent, item)
    proposal = damage_proposal(
        sink,
        proposal_id=f"damage.plasma_caster:{sink.state.revision}:{sink.state.event_sequence + 1}:0",
        actor=intent.actor,
        source_ref=intent.source_ref,
        target=target.ref,
        amount=1,
        combat=False,
        reason=intent.reason,
        source_override=source_override,
    )
    resolve_damage_batch(sink, (proposal,))
    return {"fizzled": False, "flipped": True, "won": False, "outcome": "damaged", "target": target.ref, "damage": 1}


# ---------------------------------------------------------------------------
# 2. Rex, Cyber-Hound node 1 — combat damage to player mills 2 + gets {E}{E}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RexCombatDamageIntent:
    actor: str
    stack_ref: str
    source_ref: str | None
    damaged_player: str
    mill_count: int
    energy_amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.damaged_player, self.reason)):
            raise SemanticNodeError("Rex combat damage intent requires nonempty identities")
        if type(self.mill_count) is not int or self.mill_count < 0:
            raise SemanticNodeError("Rex mill count must be a nonnegative integer")
        if type(self.energy_amount) is not int or self.energy_amount < 0:
            raise SemanticNodeError("Rex energy amount must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class RexCombatDamageHandler:
    operation: str = REX_COMBAT_OP
    handler_id: str = REX_COMBAT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.combat_damage"
    rule_references: tuple[str, ...] = ("107.14", "510.1", "603.2", "701.13")
    capability_dependencies: tuple[str, ...] = REX_COMBAT_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Rex combat damage trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        damaged = effect.get("_damaged_player")
        if type(damaged) is not str or not damaged:
            raise SemanticNodeError("Rex combat damage trigger lost its damaged player seat")
        mill_count = effect.get("mill", 2)
        energy_amount = effect.get("energy", 2)
        if type(mill_count) is not int or mill_count < 0 or type(energy_amount) is not int or energy_amount < 0:
            raise SemanticNodeError("Rex combat damage amounts must be nonnegative integers")
        intent = RexCombatDamageIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=context.source.card_ref,
            damaged_player=damaged,
            mill_count=mill_count,
            energy_amount=energy_amount,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_rex_combat_damage_intent(sink: Any, intent: RexCombatDamageIntent) -> dict[str, Any]:
    from ..milling import MillRequest, mill_cards

    milled = 0
    if intent.damaged_player in sink.state.players and sink.state.players[intent.damaged_player].in_game:
        result = mill_cards(
            sink,
            MillRequest(
                actor=intent.actor,
                player=intent.damaged_player,
                count=intent.mill_count,
                reason=intent.reason,
            ),
        )
        milled = len(result.cards)
    if intent.energy_amount > 0:
        sink.place_player_counters_intent(
            PlacePlayerCountersIntent(
                actor=intent.actor,
                player_ids=(intent.actor,),
                counter_name="energy",
                amount=intent.energy_amount,
                reason=intent.reason,
                source_ref=intent.source_ref,
            )
        )
    return {"damaged_player": intent.damaged_player, "milled": milled, "energy_gained": intent.energy_amount}


# ---------------------------------------------------------------------------
# 3. Rex, Cyber-Hound node 2 — exile target creature card from graveyard w/ brain counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RexExileBrainCounterIntent:
    actor: str
    stack_ref: str
    target_ref: str
    target_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.counter, self.reason)):
            raise SemanticNodeError("Rex exile intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class RexExileBrainCounterHandler:
    operation: str = REX_EXILE_OP
    handler_id: str = REX_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.energy"
    rule_references: tuple[str, ...] = ("107.14", "122.1", "602.2", "602.5d", "608.2b")
    capability_dependencies: tuple[str, ...] = REX_EXILE_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Rex exile ability requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        counter = str(effect.get("counter") or REX_BRAIN_COUNTER)
        intent = RexExileBrainCounterIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            target_ref=str(effect.get("_target_ref") or ""),
            target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
            counter=counter,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_rex_exile_brain_counter_intent(sink: Any, intent: RexExileBrainCounterIntent) -> dict[str, Any]:
    card = next((c for c in sink.state.cards.values() if c.ref == intent.target_ref), None)
    if (
        card is None
        or card.zone != "graveyard"
        or (intent.target_logical_object_id and card.logical_object_id != intent.target_logical_object_id)
    ):
        return {"fizzled": True, "exiled": None}
    types = {str(t).casefold() for t in sink._effective_card_data(card).get("types", ())}
    if "creature" not in types:
        type_line = str(sink._effective_card_data(card).get("type_line") or "").casefold()
        if "creature" not in type_line:
            return {"fizzled": True, "exiled": None}
    sink.move_object_intent(
        ZoneMoveIntent(
            actor=intent.actor,
            object_ref=card.ref,
            expected_zones=("graveyard",),
            destination="exile",
            reason=intent.reason,
            optional_if_missing=True,
            expected_zone_change_counter=card.zone_change_counter,
        )
    )
    if card.zone == "exile":
        card.counters[intent.counter] = int(card.counters.get(intent.counter, 0)) + 1
        sink._log(
            intent.actor,
            "counter.add",
            f"Put a {intent.counter} counter on exiled {card.printed_name}.",
            {"player": intent.actor, "object": card.ref, "counter": intent.counter, "amount": 1},
            importance=2,
            changed_objects=[card.object_id],
        )
    return {"fizzled": False, "exiled": card.ref, "counter": intent.counter}


# ---------------------------------------------------------------------------
# 4. Rex, Cyber-Hound node 3 — static grant of all activated abilities on cards in exile w/ brain counters
# ---------------------------------------------------------------------------

def _card_has_rex_brain_grant(host: Any, card: Any) -> bool:
    """Return True if ``card`` currently has Rex's brain-counter exile grant static ability."""
    if card.zone != "battlefield" or card.phased_out:
        return False
    oracle_id = getattr(card, "oracle_id", None)
    if not oracle_id:
        return False
    for program in host.semantics.programs_for_oracle(oracle_id):
        if (
            REX_STATIC_CAPABILITY in getattr(program, "capability_dependencies", ())
            or any(
                isinstance(e, Mapping)
                and e.get("op") in ("p2_b1_15_rex_brain_exile_activations", REX_EXILE_OP)
                for e in getattr(program, "effects", ())
            )
        ):
            if host.semantic_program_is_current_trusted(program):
                return True
    return False


def _substitute_self_reference(text: str, donor_name: str, recipient_name: str) -> str:
    """Apply CR 201.5b self-reference substitution (Scryfall 2024-03-08 ruling for Rex)."""
    if not text or not donor_name or donor_name == recipient_name:
        return text
    updated = text.replace(donor_name, recipient_name)
    # Also handle shortened legend name before comma (e.g., "Arcade Gannon" already has no comma;
    # "Rex, Cyber-Hound" -> "Rex").
    short_donor = donor_name.split(",", 1)[0].strip()
    if short_donor and short_donor != donor_name and len(short_donor) >= 3:
        updated = updated.replace(short_donor, recipient_name)
    return updated


def rex_brain_exile_activated_abilities(host: Any, recipient: Any, fragments: Any = ()) -> tuple[Any, ...]:
    """Return all activated abilities granted to Rex by cards in exile with brain counters.

    Per Rex's oracle text and Scryfall 2024-03-08 rulings:
    - Scans ALL players' exile zones for public card objects with >= 1 ``brain`` counter.
    - Grants ONLY activated abilities (never triggered or static abilities).
    - Applies CR 201.5b self-reference substitution on ability text/cost text.
    """
    from ..rules.activation.query import bind_donor_activation_catalog, represented_donor_activation_catalog

    if not _card_has_rex_brain_grant(host, recipient):
        return ()

    recipient_name = str(getattr(recipient, "printed_name", None) or REX_NAME)
    abilities: list[Any] = []
    for seat in host.active_seats:
        for object_id in host.state.players[seat].zones["exile"]:
            donor = host.state.cards.get(object_id)
            if (
                donor is None
                or donor.zone != "exile"
                or donor.object_kind != "card"
                or donor.face_down
            ):
                continue
            if int(donor.counters.get(REX_BRAIN_COUNTER, 0)) < 1:
                continue
            donor_data = host._effective_card_data(donor)
            types, subtypes, _ = host._type_parts(str(donor_data.get("type_line") or ""))
            from ..abilities import ActivatedAbility

            raw_abilities = donor_data.get("activated_abilities", ())
            donor_abilities = tuple(
                ab if isinstance(ab, ActivatedAbility) else ActivatedAbility.from_dict(ab)
                for ab in raw_abilities
            )
            if not donor_abilities:
                from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

                collected = []
                for prog in host.semantics.programs_for_oracle(donor.oracle_id):
                    if prog.event == "activate" and host.semantic_program_is_current_trusted(prog):
                        for ab in activated_abilities_from_descriptors(prog.handlers):
                            collected.append(replace(ab, builtin_semantic_key=prog.key))
                donor_abilities = tuple(collected)
            if not donor_abilities:
                # Fallback to compiled activated ability catalog matched to trusted activate programs.
                from ..compiler.activated_ability_catalog import compile_activated_ability_catalog

                record = host.card_record(donor)
                if record is not None:
                    compiled = compile_activated_ability_catalog(record)
                    activate_progs = [
                        p for p in host.semantics.programs_for_oracle(donor.oracle_id)
                        if p.event == "activate" and host.semantic_program_is_current_trusted(p)
                    ]
                    matched: list[Any] = []
                    for ab in compiled.get("front", ()):
                        prog = next(
                            (p for p in activate_progs if f":n{ab.line_index + 1}" in str(p.ability_id)),
                            None,
                        )
                        if prog is not None:
                            matched.append(replace(ab, builtin_semantic_key=prog.key))
                        elif not activate_progs:
                            matched.append(ab)
                    donor_abilities = tuple(matched)

            catalog = tuple(
                represented_donor_activation_catalog(
                    host, donor, donor_abilities, types=types, subtypes=subtypes
                )
            )
            if not catalog:
                continue
            binding_id = f"rex-brain:{recipient.logical_object_id}:{donor.logical_object_id}"
            bound = bind_donor_activation_catalog(
                donor,
                catalog,
                binding_identity=binding_id,
                ability_prefix="rex-brain",
                first_line_index=41_000 + len(abilities),
            )
            donor_name = str(donor_data.get("name") or getattr(donor, "printed_name", "") or "")
            for ab in bound:
                abilities.append(
                    replace(
                        ab,
                        oracle_line=_substitute_self_reference(ab.oracle_line, donor_name, recipient_name),
                        effect_text=_substitute_self_reference(ab.effect_text, donor_name, recipient_name),
                        cost_text=_substitute_self_reference(ab.cost_text, donor_name, recipient_name),
                    )
                )
    return tuple(abilities)


# ---------------------------------------------------------------------------
# 5. Synth Eradicator node 2 — exile top + choose {E}{E} OR play this turn
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SynthAttackExileChoiceIntent:
    actor: str
    stack_ref: str
    choice: str  # "get_energy" | "play_card"
    exiled_card_ref: str | None
    exiled_logical_object_id: str | None
    energy_amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Synth Eradicator intent requires nonempty identities")
        if self.choice not in {"get_energy", "play_card"}:
            raise SemanticNodeError(f"Unsupported Synth Eradicator choice {self.choice!r}")
        if type(self.energy_amount) is not int or self.energy_amount < 1:
            raise SemanticNodeError("Synth Eradicator energy amount must be positive")


def execute_synth_attack_exile_choice_intent(
    sink: Any,
    intent: SynthAttackExileChoiceIntent,
) -> dict[str, Any]:
    """Commit Synth Eradicator's choice after exiling the top card of controller's library.

    - ``get_energy``: controller gets ``{E}{E}``; the exiled card gets NO play permission.
    - ``play_card``: controller gets NO energy; if the exiled card is still in exile with
      its expected logical_object_id, it receives a real ``temporary_play_permission``
      expiring at end of turn (following all normal costs & timing rules per Scryfall
      2024-03-08 ruling!).
    """
    from ..impulse_access import ImpulseAccessDuration, ImpulseAccessRequest, _play_permission

    if intent.choice == "get_energy":
        sink.place_player_counters_intent(
            PlacePlayerCountersIntent(
                actor=intent.actor,
                player_ids=(intent.actor,),
                counter_name="energy",
                amount=intent.energy_amount,
                reason=intent.reason,
            )
        )
        return {"choice": "get_energy", "energy_gained": intent.energy_amount, "play_granted": False}

    if not intent.exiled_card_ref or not intent.exiled_logical_object_id:
        return {"choice": "play_card", "energy_gained": 0, "play_granted": False}

    card = next((c for c in sink.state.cards.values() if c.ref == intent.exiled_card_ref), None)
    if (
        card is None
        or card.zone != "exile"
        or card.face_down
        or card.owner != intent.actor
    ):
        return {"choice": "play_card", "energy_gained": 0, "play_granted": False}

    permission = _play_permission(
        sink,
        ImpulseAccessRequest(
            intent.actor,
            card.owner,
            1,
            ImpulseAccessDuration.END_OF_TURN,
            intent.reason,
        ),
    )
    card.annotations["temporary_play_permission"] = permission
    sink._log(
        intent.actor,
        "permission.play",
        f"{intent.actor} may play {card.printed_name} from exile this turn.",
        {
            "player": intent.actor,
            "object": card.ref,
            "duration": ImpulseAccessDuration.END_OF_TURN.value,
            "reason": intent.reason,
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[intent.actor],
    )
    return {"choice": "play_card", "energy_gained": 0, "play_granted": True, "exiled_card": card.ref}


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B1_15_HANDLERS = (
    PlasmaCasterCoinFlipHandler(),
    RexCombatDamageHandler(),
    RexExileBrainCounterHandler(),
)

P2_B1_15_INTENT_TYPES = (
    PlasmaCasterCoinFlipIntent,
    RexCombatDamageIntent,
    RexExileBrainCounterIntent,
    SynthAttackExileChoiceIntent,
)


def execute_p2_b1_15_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, PlasmaCasterCoinFlipIntent):
        return intent.actor, execute_plasma_caster_coin_flip_intent(sink, intent)
    if isinstance(intent, RexCombatDamageIntent):
        return intent.actor, execute_rex_combat_damage_intent(sink, intent)
    if isinstance(intent, RexExileBrainCounterIntent):
        return intent.actor, execute_rex_exile_brain_counter_intent(sink, intent)
    if isinstance(intent, SynthAttackExileChoiceIntent):
        return intent.actor, execute_synth_attack_exile_choice_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_15 intent {type(intent).__name__}")


# === p2_b5_52_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_BLUE_SPIRIT_ORACLE_ID = "497e9c7c-a16d-43e5-a7ec-04153aa2566a"
THE_BLUE_SPIRIT_NAME = "The Blue Spirit"
THE_BLUE_SPIRIT_FLASH_CAPABILITY = "static.cast_first_creature_spell_as_though_flash"
THE_BLUE_SPIRIT_DRAW_CAPABILITY = "trigger.etb.nontoken_creature_during_combat_draw"
THE_BLUE_SPIRIT_FLASH_TEMPLATE_ID = "p2-b5-52-the-blue-spirit-flash-v1"
THE_BLUE_SPIRIT_DRAW_TEMPLATE_ID = "p2-b5-52-the-blue-spirit-draw-v1"
THE_BLUE_SPIRIT_FLASH_OP = "p2_b5_52_the_blue_spirit_flash"
THE_BLUE_SPIRIT_DRAW_OP = "p2_b5_52_the_blue_spirit_draw"
THE_BLUE_SPIRIT_FLASH_HANDLER_ID = "choice.p2_b5_52.the_blue_spirit_flash.v1"
THE_BLUE_SPIRIT_DRAW_HANDLER_ID = "choice.p2_b5_52.the_blue_spirit_draw.v1"
THE_BLUE_SPIRIT_FLASH_EVENT = "p2.b5_52.the_blue_spirit.flash"
THE_BLUE_SPIRIT_DRAW_EVENT = "p2.b5_52.the_blue_spirit.draw"
THE_BLUE_SPIRIT_CREATURE_CASTS_KEY = "p2_b5_52_creature_spells_cast_by_turn"
THE_BLUE_SPIRIT_FLASH_PERMISSION_KEY = "p2_b5_52_first_creature_flash_active"

ANIMAL_ATTENDANT_ORACLE_ID = "787e6cc6-d97a-4229-97d1-ec2377d138d3"
ANIMAL_ATTENDANT_NAME = "Animal Attendant"
ANIMAL_ATTENDANT_CAPABILITY = "activated.mana.any_color_non_human_creature_plus_one_counter"
ANIMAL_ATTENDANT_TEMPLATE_ID = "p2-b5-52-animal-attendant-v1"
ANIMAL_ATTENDANT_OP = "p2_b5_52_animal_attendant"
ANIMAL_ATTENDANT_SPEND_OP = "p2_b5_52_animal_attendant_spend"
ANIMAL_ATTENDANT_HANDLER_ID = "choice.p2_b5_52.animal_attendant.v1"
ANIMAL_ATTENDANT_SPEND_HANDLER_ID = "choice.p2_b5_52.animal_attendant_spend.v1"
ANIMAL_ATTENDANT_MANA_EVENT = "p2.b5_52.animal_attendant.mana_added"
ANIMAL_ATTENDANT_SPEND_EVENT = "p2.b5_52.animal_attendant.counter_applied"
ANIMAL_ATTENDANT_RIDERS_KEY = "p2_b5_52_animal_attendant_riders"

MANA_COLOR_OPTIONS: tuple[str, ...] = ("W", "U", "B", "R", "G")

_COMBAT_STEPS: frozenset[str] = frozenset(
    {
        "beginning_of_combat",
        "declare_attackers",
        "declare_blockers",
        "first_strike_damage",
        "combat_damage",
        "end_of_combat",
    }
)

P2_B5_52_ORACLE_IDS: dict[str, str] = {
    THE_BLUE_SPIRIT_NAME: THE_BLUE_SPIRIT_ORACLE_ID,
    ANIMAL_ATTENDANT_NAME: ANIMAL_ATTENDANT_ORACLE_ID,
}

P2_B5_52_OPS: frozenset[str] = frozenset(
    {
        THE_BLUE_SPIRIT_FLASH_OP,
        THE_BLUE_SPIRIT_DRAW_OP,
        ANIMAL_ATTENDANT_OP,
        ANIMAL_ATTENDANT_SPEND_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _is_human(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "human" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "human" for s in subtypes):
                return True
    return False


def _is_token(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_token") is True or annotations.get("token") is True:
            return True
    return False






def _draw_one_card(sink: Any, actor: str) -> tuple[bool, str]:
    """Draw the top card of ``actor``'s library into their hand (CR 121.1)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False, ""
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return False, ""
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return False, ""

    top_id = str(library[-1])
    card = _card_by_object_id_or_ref(state, top_id)
    if card is None:
        return False, ""

    object_id = str(getattr(card, "object_id", top_id))
    card_ref = str(getattr(card, "ref", object_id))

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "hand", controller=actor)
        return True, card_ref
    except Exception:
        pass

    library.pop()
    hand = zones.setdefault("hand", [])
    if isinstance(hand, list) and object_id not in hand:
        hand.append(object_id)
    card.zone = "hand"
    card.controller = actor
    return True, card_ref


def _add_mana_to_pool(state: Any, actor: str, color: str) -> None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        pool[color] = int(pool.get(color, 0)) + 1
        return
    if pool is not None and hasattr(pool, "add"):
        try:
            pool.add(color, 1)
            return
        except Exception:
            pass
    stats = _get_player_stats(state, actor)
    if stats is not None:
        mana_map = stats.setdefault("mana_pool_fallback", {})
        if isinstance(mana_map, dict):
            mana_map[color] = int(mana_map.get(color, 0)) + 1


def _add_plus_one_counter(card: Any, amount: int = 1) -> None:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + amount
    else:
        card.counters = {"+1/+1": amount}


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def is_combat_phase(host_or_query: Any) -> bool:
    """Return True if the game is currently in the combat phase (CR 506.1)."""
    state = _resolve_state(host_or_query)
    phase = str(getattr(state, "phase", "") or "").strip().lower()
    if phase == "combat":
        return True
    step = str(getattr(state, "step", "") or "").strip().lower()
    return step in _COMBAT_STEPS


def is_nontoken_creature(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a nontoken creature."""
    return _is_creature(host_or_query, card) and not _is_token(card)


def is_non_human_creature(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a creature without the Human subtype."""
    return _is_creature(host_or_query, card) and not _is_human(host_or_query, card)


def controls_the_blue_spirit(host_or_query: Any, actor: str) -> bool:
    """Return True if ``actor`` controls The Blue Spirit on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if str(getattr(card, "oracle_id", "") or "") == THE_BLUE_SPIRIT_ORACLE_ID:
            return True
        if str(getattr(card, "printed_name", "") or "") == THE_BLUE_SPIRIT_NAME:
            return True
    return False


def creature_spells_cast_this_turn(
    host_or_query: Any,
    actor: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return how many creature spells ``actor`` has cast on ``turn_sequence``."""
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        by_turn = stats.get(THE_BLUE_SPIRIT_CREATURE_CASTS_KEY)
        if isinstance(by_turn, Mapping):
            val = by_turn.get(str(seq), by_turn.get(seq, 0))
            if isinstance(val, int) and not isinstance(val, bool):
                return val
    return 0


def record_creature_spell_cast(
    sink: Any,
    actor: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Increment and return the count of creature spells ``actor`` cast this turn."""
    state = _resolve_state(sink)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    stats = _get_player_stats(state, actor)
    if stats is None:
        return 0
    by_turn = stats.setdefault(THE_BLUE_SPIRIT_CREATURE_CASTS_KEY, {})
    if not isinstance(by_turn, dict):
        by_turn = {}
        stats[THE_BLUE_SPIRIT_CREATURE_CASTS_KEY] = by_turn
    key = str(seq)
    count = int(by_turn.get(key, 0)) + 1
    by_turn[key] = count
    return count


def can_cast_creature_as_though_flash(
    host_or_query: Any,
    actor: str,
    *,
    creature_spells_cast: int | None = None,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if The Blue Spirit grants flash for ``actor``'s next creature spell."""
    if not controls_the_blue_spirit(host_or_query, actor):
        return False
    count = (
        creature_spells_cast_this_turn(host_or_query, actor, turn_sequence=turn_sequence)
        if creature_spells_cast is None
        else creature_spells_cast
    )
    return count == 0


def pending_animal_attendant_riders(
    host_or_query: Any,
    actor: str,
) -> tuple[dict[str, Any], ...]:
    """Return pending Animal Attendant mana riders stored on ``actor``'s stats."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return ()
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        riders = stats.get(ANIMAL_ATTENDANT_RIDERS_KEY)
        if isinstance(riders, list):
            return tuple(dict(r) for r in riders if isinstance(r, Mapping))
    return ()


def apply_animal_attendant_rider(
    sink: Any,
    actor: str,
    card: Any,
) -> bool:
    """Consume one Animal Attendant rider and put a +1/+1 counter on ``card`` if non-Human creature."""
    if not is_non_human_creature(sink, card):
        return False
    state = _resolve_state(sink)
    stats = _get_player_stats(state, actor)
    if stats is None:
        return False
    riders = stats.get(ANIMAL_ATTENDANT_RIDERS_KEY)
    if not isinstance(riders, list) or not riders:
        return False
    rider = riders.pop(0)
    amount = int(rider.get("counters", 1) or 1) if isinstance(rider, Mapping) else 1
    _add_plus_one_counter(card, amount)
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheBlueSpiritFlashIntent:
    actor: str
    source_ref: str
    granted: bool
    creature_spells_cast: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TheBlueSpiritDrawIntent:
    actor: str
    source_ref: str
    entering_ref: str
    is_combat: bool
    is_nontoken: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AnimalAttendantManaIntent:
    actor: str
    source_ref: str
    color: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AnimalAttendantSpendIntent:
    actor: str
    source_ref: str
    target_ref: str
    turn_sequence: int


P2_B5_52_INTENT_TYPES = (
    TheBlueSpiritFlashIntent,
    TheBlueSpiritDrawIntent,
    AnimalAttendantManaIntent,
    AnimalAttendantSpendIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_52_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_52_OPS:
        return None
    if raw_effect.get("p2_b5_52_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_52_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == THE_BLUE_SPIRIT_FLASH_OP:
            if "creature_spells_cast" not in bound and "creature_spells_cast" in item_ctx:
                bound["creature_spells_cast"] = int(item_ctx["creature_spells_cast"])
        elif op == THE_BLUE_SPIRIT_DRAW_OP:
            for key in ("entering_ref", "is_combat", "is_nontoken"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == ANIMAL_ATTENDANT_OP:
            if "color" not in bound and "color" in item_ctx:
                bound["color"] = str(item_ctx["color"])
        elif op == ANIMAL_ATTENDANT_SPEND_OP:
            if "target_ref" not in bound and "target_ref" in item_ctx:
                bound["target_ref"] = str(item_ctx["target_ref"])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_the_blue_spirit_flash(
    sink: Any,
    intent: TheBlueSpiritFlashIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    stats = _get_player_stats(state, actor)
    if stats is not None:
        stats[THE_BLUE_SPIRIT_FLASH_PERMISSION_KEY] = intent.granted

    details = {
        "source_ref": intent.source_ref,
        "granted": intent.granted,
        "creature_spells_cast": intent.creature_spells_cast,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{THE_BLUE_SPIRIT_NAME}: first creature spell flash permission "
        f"{'active' if intent.granted else 'inactive'} (cast={intent.creature_spells_cast})"
    )
    _log_event(sink, actor, THE_BLUE_SPIRIT_FLASH_EVENT, summary, details)
    return actor, details


def _execute_the_blue_spirit_draw(
    sink: Any,
    intent: TheBlueSpiritDrawIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    should_draw = bool(intent.is_combat and intent.is_nontoken)
    drew = False
    drawn_ref = ""

    if intent.entering_ref:
        card = _card_by_object_id_or_ref(sink, intent.entering_ref)
        if card is not None:
            should_draw = (
                intent.is_combat
                and _card_controller(card) == actor
                and is_nontoken_creature(sink, card)
            )

    if should_draw:
        drew, drawn_ref = _draw_one_card(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "entering_ref": intent.entering_ref,
        "is_combat": intent.is_combat,
        "is_nontoken": intent.is_nontoken,
        "drew": drew,
        "drawn_ref": drawn_ref,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{THE_BLUE_SPIRIT_NAME}: drew {drawn_ref}"
        if drew
        else f"{THE_BLUE_SPIRIT_NAME}: no card drawn (combat={intent.is_combat}, nontoken={intent.is_nontoken})"
    )
    _log_event(sink, actor, THE_BLUE_SPIRIT_DRAW_EVENT, summary, details)
    return actor, details


def _execute_animal_attendant_mana(
    sink: Any,
    intent: AnimalAttendantManaIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    color = intent.color.strip().upper()
    tapped = False

    if intent.source_ref:
        source_card = _card_by_object_id_or_ref(state, intent.source_ref)
        if source_card is not None and _on_battlefield(source_card) and _card_controller(source_card) == actor:
            if not getattr(source_card, "tapped", False):
                source_card.tapped = True
                tapped = True

    _add_mana_to_pool(state, actor, color)

    stats = _get_player_stats(state, actor)
    if stats is not None:
        riders = stats.setdefault(ANIMAL_ATTENDANT_RIDERS_KEY, [])
        if isinstance(riders, list):
            riders.append(
                {
                    "source_ref": intent.source_ref,
                    "color": color,
                    "counters": 1,
                    "restriction": "non_human_creature",
                    "turn_sequence": intent.turn_sequence,
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "color": color,
        "tapped": tapped,
        "rider_recorded": True,
        "turn_sequence": intent.turn_sequence,
    }
    summary = f"{ANIMAL_ATTENDANT_NAME}: added {{{color}}} with non-Human +1/+1 counter rider"
    _log_event(sink, actor, ANIMAL_ATTENDANT_MANA_EVENT, summary, details)
    return actor, details


def _execute_animal_attendant_spend(
    sink: Any,
    intent: AnimalAttendantSpendIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    counter_added = False
    target_ref = intent.target_ref

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None:
            target_ref = str(getattr(card, "ref", target_ref))
            counter_added = apply_animal_attendant_rider(sink, actor, card)

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{ANIMAL_ATTENDANT_NAME}: put a +1/+1 counter on {target_ref}"
        if counter_added
        else f"{ANIMAL_ATTENDANT_NAME}: no counter applied to {target_ref}"
    )
    _log_event(sink, actor, ANIMAL_ATTENDANT_SPEND_EVENT, summary, details)
    return actor, details


def execute_p2_b5_52_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TheBlueSpiritFlashIntent):
        return _execute_the_blue_spirit_flash(sink, intent)
    if isinstance(intent, TheBlueSpiritDrawIntent):
        return _execute_the_blue_spirit_draw(sink, intent)
    if isinstance(intent, AnimalAttendantManaIntent):
        return _execute_animal_attendant_mana(sink, intent)
    if isinstance(intent, AnimalAttendantSpendIntent):
        return _execute_animal_attendant_spend(sink, intent)
    raise TypeError(f"Unsupported p2_b5_52 intent type: {type(intent).__name__}")


__all__ = [
    "P2_B1_15_HANDLERS",
    "P2_B1_15_INTENT_TYPES",
    "P2_B1_15_OPS",
    "PLASMA_CASTER_ATTACK_CAPABILITY",
    "PLASMA_CASTER_COIN_CAPABILITY",
    "PLASMA_CASTER_COIN_DEPS",
    "PLASMA_CASTER_COIN_HANDLER_ID",
    "PLASMA_CASTER_COIN_OP",
    "PLASMA_CASTER_COIN_TEMPLATE_ID",
    "PLASMA_CASTER_EQUIPPED_CONTEXT",
    "PLASMA_CASTER_NAME",
    "PLASMA_CASTER_ORACLE_ID",
    "PlasmaCasterCoinFlipHandler",
    "PlasmaCasterCoinFlipIntent",
    "REX_BRAIN_COUNTER",
    "REX_COMBAT_CAPABILITY",
    "REX_COMBAT_DEPS",
    "REX_COMBAT_HANDLER_ID",
    "REX_COMBAT_OP",
    "REX_COMBAT_TEMPLATE_ID",
    "REX_EXILE_CAPABILITY",
    "REX_EXILE_DEPS",
    "REX_EXILE_HANDLER_ID",
    "REX_EXILE_OP",
    "REX_EXILE_TEMPLATE_ID",
    "REX_NAME",
    "REX_ORACLE_ID",
    "REX_STATIC_CAPABILITY",
    "REX_STATIC_HANDLER_ID",
    "REX_STATIC_TEMPLATE_ID",
    "RexCombatDamageHandler",
    "RexCombatDamageIntent",
    "RexExileBrainCounterHandler",
    "RexExileBrainCounterIntent",
    "SYNTH_ATTACK_CAPABILITY",
    "SYNTH_ATTACK_DEPS",
    "SYNTH_ATTACK_HANDLER_ID",
    "SYNTH_ATTACK_OP",
    "SYNTH_ATTACK_TEMPLATE_ID",
    "SYNTH_NAME",
    "SYNTH_ORACLE_ID",
    "SynthAttackExileChoiceIntent",
    "bind_p2_b1_15_effect",
    "bind_plasma_caster_effect",
    "bind_rex_combat_damage_effect",
    "bind_rex_exile_brain_counter_effect",
    "execute_p2_b1_15_intent",
    "execute_plasma_caster_coin_flip_intent",
    "execute_rex_combat_damage_intent",
    "execute_rex_exile_brain_counter_intent",
    "execute_synth_attack_exile_choice_intent",
    "rex_brain_exile_activated_abilities",
]
