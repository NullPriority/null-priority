"""Consolidated P2 Stage B runtime module: tokens_counters_14_runtime.

Bundles: p2_b1_w05_runtime, p2_b5_09_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..rules.p2_b1_w05 import (
    MOTHERLODE_ATTACK_RUNTIME_DEPS,
    MOTHERLODE_REFLEXIVE_RESOLVE_HANDLER_ID,
    MOTHERLODE_REFLEXIVE_RESOLVE_OP,
    SHAUN_LTB_HANDLER_ID,
    SHAUN_LTB_OP,
    SHAUN_LTB_RUNTIME_DEPS,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_e3629961 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_72afb50a as _is_creature
from .semantic_runtime_helpers_03 import shared_is_artifact_312bca10 as _is_artifact
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_4cc3399d as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_ensure_card_annotations_dict_904696f3 as _ensure_card_annotations_dict
from .semantic_runtime_helpers_02 import shared_ensure_counters_dict_a7ebb22b as _ensure_counters_dict


# === p2_b1_w05_runtime ===
def _parse_type_line(type_line: str) -> tuple[list[str], list[str], list[str]]:
    """Split a type line into (supertypes, card_types, subtypes) preserving case."""
    known_supertypes = {"basic", "legendary", "ongoing", "snow", "world"}
    if "—" in type_line:
        left, right = type_line.split("—", 1)
        subtypes = [tok for tok in right.split() if tok]
    else:
        left = type_line
        subtypes = []
    supertypes: list[str] = []
    card_types: list[str] = []
    for tok in left.split():
        if tok.casefold() in known_supertypes:
            supertypes.append(tok)
        else:
            card_types.append(tok)
    return supertypes, card_types, subtypes


def _append_unique_ci(items: list[str], value: str) -> None:
    if all(existing.casefold() != value.casefold() for existing in items):
        items.append(value)


def _apply_shaun_synth_exceptions(copyable: Mapping[str, Any]) -> dict[str, Any]:
    """Apply Shaun's CR 707.9 copy exceptions: nonlegendary, +Artifact, +Creature, +Synth."""
    updated = dict(copyable)
    tl_supers, tl_types, tl_subs = _parse_type_line(str(updated.get("type_line") or ""))

    supertypes: list[str] = []
    for raw in (*tl_supers, *(updated.get("supertypes") or ())):
        if str(raw).casefold() != "legendary":
            _append_unique_ci(supertypes, str(raw))

    card_types: list[str] = []
    for raw in (*tl_types, *(updated.get("card_types") or ())):
        _append_unique_ci(card_types, str(raw))
    _append_unique_ci(card_types, "Artifact")
    _append_unique_ci(card_types, "Creature")

    subtypes: list[str] = []
    for raw in (*tl_subs, *(updated.get("subtypes") or ())):
        _append_unique_ci(subtypes, str(raw))
    _append_unique_ci(subtypes, "Synth")

    left = " ".join((*supertypes, *card_types))
    updated["type_line"] = f"{left} — {' '.join(subtypes)}" if subtypes else left
    if "supertypes" in updated:
        updated["supertypes"] = list(supertypes)
    if "card_types" in updated:
        updated["card_types"] = list(card_types)
    if "subtypes" in updated:
        updated["subtypes"] = list(subtypes)
    return updated


def _is_nonbasic_land(sink: Any, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    card_types, _subtypes, supertypes = sink._effective_type_parts(card)
    return "land" in card_types and "basic" not in supertypes


def _is_targetable_by(sink: Any, card: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in sink._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def _is_valid_attack_recipient(sink: Any, actor: str, ref: str) -> bool:
    if ref in sink.active_seats and ref != actor:
        return True
    target = next((c for c in sink.state.cards.values() if c.ref == ref), None)
    if target is None or target.zone != "battlefield" or target.phased_out:
        return False
    if target.controller == actor or target.controller not in sink.active_seats:
        return False
    card_types, _subtypes, _supertypes = sink._effective_type_parts(target)
    if "planeswalker" in card_types:
        return True
    if "battle" in card_types:
        return target.battle_protector != actor
    return False


# ---------------------------------------------------------------------------
# 1. Shaun, Father of Synths
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShaunAttackCopySynthIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    source_object_id: str
    defending_recipient_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.defending_recipient_ref,
                self.reason,
            )
        ):
            raise SemanticNodeError("Shaun copy intent requires nonempty identities")


def execute_shaun_synth_token_copy_intent(sink: Any, intent: ShaunAttackCopySynthIntent) -> tuple[str, ...]:
    """Create a tapped, attacking nonlegendary Synth artifact creature token copy (CR 707.2 / 707.9)."""
    import copy
    from ..combat_relationship_state import current_attacker
    from ..token_creation import create_tokens, token_copy_snapshot

    target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        target is None
        or target.phased_out
        or target.controller != intent.actor
        or target.object_id == intent.source_object_id
        or target.logical_object_id != intent.expected_logical_object_id
        or not current_attacker(sink.state.combat, target)
    ):
        return ()
    card_types, _subtypes, supertypes = sink._effective_type_parts(target)
    if "creature" not in card_types or "legendary" not in supertypes:
        return ()
    if not _is_valid_attack_recipient(sink, intent.actor, intent.defending_recipient_ref):
        return ()

    snapshot = token_copy_snapshot(sink, target)
    chars = _apply_shaun_synth_exceptions(snapshot["characteristics"])
    modified_snapshot = {
        "oracle_id": snapshot["oracle_id"],
        "printed_name": snapshot["printed_name"],
        "annotations": {
            **copy.deepcopy(dict(snapshot["annotations"])),
            "copy_overrides": copy.deepcopy(chars),
        },
        "characteristics": chars,
    }
    created = create_tokens(
        sink,
        intent.actor,
        name="",
        quantity=1,
        tapped=True,
        attacking=intent.defending_recipient_ref,
        copy_of=target.ref,
        copy_snapshot=modified_snapshot,
        reason=intent.reason,
    )
    return tuple(created)


@dataclass(frozen=True, slots=True)
class ShaunLtbExileSynthsIntent:
    actor: str
    stack_ref: str
    subtype: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.subtype, self.reason)):
            raise SemanticNodeError("Shaun LTB exile intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class ShaunLtbExileSynthsHandler:
    operation: str = SHAUN_LTB_OP
    handler_id: str = SHAUN_LTB_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.exile"
    rule_references: tuple[str, ...] = ("603.10a", "701.13a")
    capability_dependencies: tuple[str, ...] = SHAUN_LTB_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Shaun LTB exile requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        subtype = str(effect.get("subtype") or "synth").strip().casefold()
        if not subtype:
            raise SemanticNodeError("Shaun LTB exile requires a subtype")
        intent = ShaunLtbExileSynthsIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            subtype=subtype,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_shaun_ltb_exile_synths_intent(sink: Any, intent: ShaunLtbExileSynthsIntent) -> tuple[str, ...]:
    """Exile ALL Synth tokens controlled by Shaun's controller (Scryfall 2024-03-08)."""
    from ..semantic_runtime.intents import ZoneMoveIntent

    targets = []
    for card in sorted(sink.state.cards.values(), key=lambda c: (c.zone_timestamp, c.object_id)):
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor or not card.is_token:
            continue
        _card_types, subtypes, _supertypes = sink._effective_type_parts(card)
        if intent.subtype in {str(s).casefold() for s in subtypes}:
            targets.append(card)
    exiled: list[str] = []
    for card in targets:
        if card.zone != "battlefield" or card.phased_out:
            continue
        move = ZoneMoveIntent(
            actor=intent.actor,
            object_ref=card.ref,
            expected_zones=("battlefield",),
            destination="exile",
            reason=intent.reason,
            optional_if_missing=True,
            expected_zone_change_counter=card.zone_change_counter,
        )
        sink.move_object_intent(move)
        exiled.append(card.ref)
    return tuple(exiled)


# ---------------------------------------------------------------------------
# 2. The Motherlode, Excavator
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MotherlodeEtbEnergyIntent:
    actor: str
    stack_ref: str
    target_opponent: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.target_opponent, self.reason)):
            raise SemanticNodeError("Motherlode ETB energy intent requires nonempty identities")
        if self.target_opponent == self.actor:
            raise SemanticNodeError("Motherlode ETB target must be an opponent")


def execute_motherlode_etb_energy_intent(sink: Any, intent: MotherlodeEtbEnergyIntent) -> int:
    """Grant {E} equal to target opponent's nonbasic lands AT RESOLUTION (Scryfall 2024-03-08)."""
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes

    if intent.target_opponent not in sink.active_seats or intent.target_opponent == intent.actor:
        return 0
    amount = sum(
        1
        for card in sink.state.cards.values()
        if card.controller == intent.target_opponent and _is_nonbasic_land(sink, card)
    )
    if amount <= 0:
        return 0
    plan = plan_counter_changes(sink, (CounterChange("player", intent.actor, "energy", amount),))
    commit_counter_changes(sink, plan)
    sink._log(
        intent.actor,
        "energy.gain",
        f"{intent.actor} got {amount} energy counter(s).",
        {"player": intent.actor, "amount": amount, "target_opponent": intent.target_opponent, "reason": intent.reason},
        importance=1,
        changed_players=[intent.actor],
    )
    return amount


@dataclass(frozen=True, slots=True)
class MotherlodePayAndQueueReflexiveIntent:
    actor: str
    stack_ref: str
    energy_cost: int
    defending_player: str
    target_land_ref: str | None
    expected_logical_object_id: str | None
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.defending_player, self.reason)):
            raise SemanticNodeError("Motherlode reflexive intent requires nonempty identities")
        if type(self.energy_cost) is not int or self.energy_cost < 1:
            raise SemanticNodeError("Motherlode energy cost must be positive")
        if (self.target_land_ref is None) != (self.expected_logical_object_id is None):
            raise SemanticNodeError("Motherlode target land ref and logical id must be paired")


def execute_motherlode_pay_and_queue_reflexive_intent(
    sink: Any,
    intent: MotherlodePayAndQueueReflexiveIntent,
) -> str | None:
    """Pay {E}{E}{E}{E} atomically and enqueue the CR 603.12 reflexive trigger onto the stack."""
    from ..energy_payment import execute_energy_payment
    from ..model import StackItem
    from ..semantic_runtime.energy_payment import PayEnergyIntent
    from ..trigger_processing import enqueue_trigger_batch

    player = sink.state.players.get(intent.actor)
    if player is None or player.energy < intent.energy_cost:
        return None
    execute_energy_payment(
        sink,
        PayEnergyIntent(intent.actor, intent.actor, intent.energy_cost, intent.reason),
    )
    if intent.target_land_ref is None:
        # Paid energy with no legal nonbasic land target: reflexive trigger has no target and cannot go on stack.
        return None
    ref = sink._next_ref("S")
    item = StackItem(
        stack_id=sink._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=intent.actor,
        label="The Motherlode, Excavator — reflexive",
        source_object_id=intent.source_object_id or None,
        targets=[intent.target_land_ref],
        visibility=list(sink.seats),
        context={
            "event": "trigger.reflexive",
            "reflexive_parent": intent.stack_ref,
            "source_logical_object_id": intent.source_logical_object_id,
            "defending_player": intent.defending_player,
            "dynamic_effects": [
                {
                    "op": MOTHERLODE_REFLEXIVE_RESOLVE_OP,
                    "p2_b1_w05_version": 1,
                    "player": intent.actor,
                    "defending_player": intent.defending_player,
                    "target_land_ref": intent.target_land_ref,
                    "expected_logical_object_id": intent.expected_logical_object_id,
                    "source_object_id": intent.source_object_id,
                    "source_logical_object_id": intent.source_logical_object_id,
                }
            ],
        },
    )
    enqueue_trigger_batch(sink, [item])
    return ref


@dataclass(frozen=True, slots=True)
class MotherlodeReflexiveResolveIntent:
    actor: str
    stack_ref: str
    defending_player: str
    target_land_ref: str
    expected_logical_object_id: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.defending_player,
                self.target_land_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Motherlode reflexive resolve intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class MotherlodeReflexiveResolveHandler:
    operation: str = MOTHERLODE_REFLEXIVE_RESOLVE_OP
    handler_id: str = MOTHERLODE_REFLEXIVE_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "combat.block_restriction"
    rule_references: tuple[str, ...] = ("603.12", "608.2b", "509.1b")
    capability_dependencies: tuple[str, ...] = MOTHERLODE_ATTACK_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Motherlode reflexive resolve requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = MotherlodeReflexiveResolveIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            defending_player=str(effect.get("defending_player") or ""),
            target_land_ref=str(effect.get("target_land_ref") or ""),
            expected_logical_object_id=str(effect.get("expected_logical_object_id") or ""),
            source_object_id=str(effect.get("source_object_id") or ""),
            source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_motherlode_reflexive_resolve_intent(
    sink: Any,
    intent: MotherlodeReflexiveResolveIntent,
) -> str | None:
    """Resolve The Motherlode's reflexive trigger (fizzles if target nonbasic land is illegal)."""
    from ..continuous_effect_model import ContinuousEffectDuration
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_declaration_rule_effect
    from ..destruction import destroy_permanent_refs
    from ..object_predicate import ObjectQuerySpec
    from ..rules.temporary_declaration_restrictions import temporary_declaration_restriction

    land = next((c for c in sink.state.cards.values() if c.ref == intent.target_land_ref), None)
    if (
        land is None
        or land.logical_object_id != intent.expected_logical_object_id
        or land.controller != intent.defending_player
        or not _is_nonbasic_land(sink, land)
        or not _is_targetable_by(sink, land, intent.actor)
    ):
        # Scryfall 2024-03-08: illegal target on resolution means none of the effects happen.
        return None

    destroy_permanent_refs(sink, (land.ref,), actor=intent.actor, reason=intent.reason)

    source = ResolutionEffectSource(
        object_id=intent.source_object_id or None,
        logical_object_id=intent.source_logical_object_id or None,
        stack_ref=intent.stack_ref,
    )
    # Scryfall 2024-03-08: live query dynamically prevents creatures without flying that
    # defending player controls (including later entrants, stolen creatures, and creatures
    # that lose flying) from blocking this turn.
    create_resolution_declaration_rule_effect(
        sink,
        source=source,
        targets=(),
        restriction=temporary_declaration_restriction("cant_block"),
        live_query=ObjectQuerySpec(
            zones=("battlefield",),
            controller=intent.defending_player,
            types_all=("creature",),
            keywords_none=("flying",),
        ),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    sink._log(
        intent.actor,
        "combat.declaration_rule",
        f"Creatures {intent.defending_player} controls without flying can't block this turn.",
        {"defending_player": intent.defending_player, "destroyed_land": land.ref, "reason": intent.reason},
        importance=1,
        changed_players=[intent.defending_player],
    )
    return land.ref


# ---------------------------------------------------------------------------
# 3. Admiral Brass, Unsinkable
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AdmiralBrassReanimateIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    counter: str
    base_power: int
    base_toughness: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.counter,
                self.reason,
            )
        ):
            raise SemanticNodeError("Admiral Brass reanimate intent requires nonempty identities")
        if type(self.base_power) is not int or type(self.base_toughness) is not int:
            raise SemanticNodeError("Admiral Brass base P/T must be integers")


def execute_admiral_brass_reanimate_intent(sink: Any, intent: AdmiralBrassReanimateIntent) -> str | None:
    """Reanimate target Pirate with finality counter, base P/T 4/4 (layer 7b), and haste until EOT."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )
    from ..entry_counter_model import EffectEntryCounter
    from ..semantic_runtime.intents import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if card is None or card.owner != intent.actor or card.logical_object_id != intent.expected_logical_object_id:
        return None
    card_types, subtypes, _supertypes = sink._effective_type_parts(card)
    if "creature" not in card_types or "pirate" not in {str(s).casefold() for s in subtypes}:
        return None

    object_id = card.object_id
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            EffectEntryCounter(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )
    sink.move_object_intent(zone_intent)

    entered = sink.state.cards.get(object_id)
    if entered is None or entered.zone != "battlefield" or entered.phased_out:
        return intent.card_ref

    source = ResolutionEffectSource(
        object_id=None,
        logical_object_id=None,
        stack_ref=intent.stack_ref,
    )
    # Layer 7b base P/T 4/4 lasts for this battlefield incarnation (CR 613.4b; Scryfall 2023-11-10).
    create_resolution_continuous_effect_components(
        sink,
        source=source,
        targets=(entered,),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        components=(
            ResolutionContinuousComponent(
                Layer.POWER_TOUGHNESS,
                "7b",
                (ContinuousOperation("set_power_toughness", (intent.base_power, intent.base_toughness)),),
            ),
        ),
    )
    # Layer 6 haste lasts until end of turn.
    create_resolution_continuous_effect_components(
        sink,
        source=source,
        targets=(entered,),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        components=(
            ResolutionContinuousComponent(
                Layer.ABILITY,
                "6",
                (ContinuousOperation("add_ability", "Haste"),),
            ),
        ),
    )
    return entered.ref


P2_B1_W05_INTENT_TYPES = (
    ShaunAttackCopySynthIntent,
    ShaunLtbExileSynthsIntent,
    MotherlodeEtbEnergyIntent,
    MotherlodePayAndQueueReflexiveIntent,
    MotherlodeReflexiveResolveIntent,
    AdmiralBrassReanimateIntent,
)


def execute_p2_b1_w05_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ShaunAttackCopySynthIntent):
        return intent.actor, execute_shaun_synth_token_copy_intent(sink, intent)
    if isinstance(intent, ShaunLtbExileSynthsIntent):
        return intent.actor, execute_shaun_ltb_exile_synths_intent(sink, intent)
    if isinstance(intent, MotherlodeEtbEnergyIntent):
        return intent.actor, execute_motherlode_etb_energy_intent(sink, intent)
    if isinstance(intent, MotherlodePayAndQueueReflexiveIntent):
        return intent.actor, execute_motherlode_pay_and_queue_reflexive_intent(sink, intent)
    if isinstance(intent, MotherlodeReflexiveResolveIntent):
        return intent.actor, execute_motherlode_reflexive_resolve_intent(sink, intent)
    if isinstance(intent, AdmiralBrassReanimateIntent):
        return intent.actor, execute_admiral_brass_reanimate_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_w05 intent {type(intent).__name__}")


# === p2_b5_09_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SHIELDS_UP_ORACLE_ID = "0e14940b-87e1-4139-8f30-3629b3ad3a59"
SHIELDS_UP_NAME = "Shields Up!"
SHIELDS_UP_CAPABILITY = "spell.shields_up.grant_hexproof_indestructible_creature_counter"
SHIELDS_UP_TEMPLATE_ID = "p2-b5-09-shields-up-v1"
SHIELDS_UP_OP = "p2_b5_09_shields_up"
SHIELDS_UP_HANDLER_ID = "choice.p2_b5_09.shields_up.v1"
SHIELDS_UP_EVENT = "p2.b5_09.shields_up.resolved"
SHIELDS_UP_EXPIRE_EVENT = "p2.b5_09.shields_up.expired"
SHIELDS_UP_STATS_KEY = "p2_b5_09_shields_up_riders"
SHIELDS_UP_ANNOTATION = "p2_b5_09_shields_up"

SUPPORT_MISSION_ORACLE_ID = "59a4c4cf-07b4-4009-bbea-7da7b31f09a1"
SUPPORT_MISSION_NAME = "Support Mission"
SUPPORT_MISSION_CAPABILITY = "trigger.etb.support_mission_quest_counter_and_plus_counters"
SUPPORT_MISSION_TEMPLATE_ID = "p2-b5-09-support-mission-v1"
SUPPORT_MISSION_OP = "p2_b5_09_support_mission"
SUPPORT_MISSION_HANDLER_ID = "choice.p2_b5_09.support_mission.v1"
SUPPORT_MISSION_EVENT = "p2.b5_09.support_mission.resolved"
SUPPORT_MISSION_ANNOTATION = "p2_b5_09_support_mission"
SUPPORT_MISSION_QUEST_THRESHOLD = 5

P2_B5_09_ORACLE_IDS: dict[str, str] = {
    SHIELDS_UP_NAME: SHIELDS_UP_ORACLE_ID,
    SUPPORT_MISSION_NAME: SUPPORT_MISSION_ORACLE_ID,
}

P2_B5_09_OPS: frozenset[str] = frozenset(
    {
        SHIELDS_UP_OP,
        SUPPORT_MISSION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    for field in ("keywords", "temporary_keywords"):
        raw_kws = getattr(card, field, None)
        if raw_kws:
            for k in raw_kws:
                kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def _is_targetable_by_shields_up(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud and protection from white/instants/everything.
    Note: hexproof does NOT prevent targeting a permanent you control."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    if "protection from white" in kws or "protection from instants" in kws:
        return False
    if "protection from everything" in kws:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"white", "w", "instant", "instants", "everything"}:
                return False
    return True










def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(sink),
                active_player=getattr(state, "active_player", None) or actor or None,
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor or None,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _grant_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    kw = keyword.strip().lower()
    # Update dataclass field if present.
    model_temp = getattr(card, "temporary_keywords", None)
    if isinstance(model_temp, list):
        if kw not in model_temp:
            model_temp.append(kw)
    # Mirror in annotations with source attribution for clean expiration.
    anns = _ensure_card_annotations_dict(card)
    temp_kws = anns.get("temporary_keywords")
    if not isinstance(temp_kws, list):
        temp_kws = list(temp_kws) if isinstance(temp_kws, (tuple, set, frozenset)) else []
    if kw not in temp_kws:
        temp_kws.append(kw)
    anns["temporary_keywords"] = temp_kws

    granted = anns.get("granted_keyword_sources")
    if not isinstance(granted, list):
        granted = []
    entry = {"keyword": kw, "source_tag": tag, "duration": "until_end_of_turn"}
    if entry not in granted:
        granted.append(entry)
    anns["granted_keyword_sources"] = granted


def _revoke_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    kw = keyword.strip().lower()
    anns = _ensure_card_annotations_dict(card)
    granted = anns.get("granted_keyword_sources")
    if isinstance(granted, list):
        remaining = [
            e
            for e in granted
            if not (
                isinstance(e, Mapping)
                and e.get("keyword") == kw
                and e.get("source_tag") == tag
            )
        ]
        anns["granted_keyword_sources"] = remaining
        still_granted = any(
            isinstance(e, Mapping) and e.get("keyword") == kw for e in remaining
        )
    else:
        still_granted = False
    if not still_granted:
        temp_kws = anns.get("temporary_keywords")
        if isinstance(temp_kws, list) and kw in temp_kws:
            anns["temporary_keywords"] = [k for k in temp_kws if k != kw]
        model_temp = getattr(card, "temporary_keywords", None)
        if isinstance(model_temp, list) and kw in model_temp:
            card.temporary_keywords = [k for k in model_temp if k != kw]


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_shields_up_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of artifacts or creatures controlled by ``actor`` on the
    battlefield that are legal targets for Shields Up!."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not (_is_artifact(host_or_query, card) or _is_creature(host_or_query, card)):
            continue
        if not _is_targetable_by_shields_up(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def support_mission_triggers_for_entry(
    host_or_query: Any,
    entering_card: Any,
) -> tuple[str, ...]:
    """Return refs of battlefield Support Mission enchantments controlled by the
    entering creature's controller (empty if the entering permanent isn't a
    creature)."""
    if entering_card is None or not _is_creature(host_or_query, entering_card):
        return ()
    controller = _card_controller(entering_card)
    if not controller:
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if (
            str(getattr(card, "oracle_id", "") or "") == SUPPORT_MISSION_ORACLE_ID
            or str(getattr(card, "printed_name", "") or "") == SUPPORT_MISSION_NAME
        ):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ShieldsUpIntent:
    actor: str
    source_ref: str = ""
    target_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True)
class SupportMissionIntent:
    actor: str
    source_ref: str = ""
    entering_ref: str = ""
    last_known_quest_counters: int | None = None
    turn_sequence: int = 0


P2_B5_09_INTENT_TYPES = (
    ShieldsUpIntent,
    SupportMissionIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_09_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_09_OPS:
        return None
    if raw_effect.get("p2_b5_09_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_09_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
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
        if op == SHIELDS_UP_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref") is not None:
                bound["target_ref"] = str(item_ctx["target_ref"] or "")
        if op == SUPPORT_MISSION_OP:
            if "entering_ref" not in bound and item_ctx.get("entering_ref") is not None:
                bound["entering_ref"] = str(item_ctx["entering_ref"] or "")
            if (
                "last_known_quest_counters" not in bound
                and item_ctx.get("last_known_quest_counters") is not None
            ):
                bound["last_known_quest_counters"] = int(
                    item_ctx["last_known_quest_counters"]
                )

    return bound


# ---------------------------------------------------------------------------
# Executors & lifecycle helpers
# ---------------------------------------------------------------------------

def _execute_shields_up(
    sink: Any,
    intent: ShieldsUpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "resolved": False,
            "reason": "no_target",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, SHIELDS_UP_EVENT, f"{SHIELDS_UP_NAME} had no target", details)
        return SHIELDS_UP_EVENT, details

    card = _card_by_ref(sink, target_ref)
    if card is None or not _on_battlefield(card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_on_battlefield",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (not on battlefield)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    if _card_controller(card) != actor:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_controlled_by_actor",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (illegal controller)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    is_creature = _is_creature(sink, card)
    is_artifact = _is_artifact(sink, card)
    if not (is_artifact or is_creature):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_artifact_or_creature",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (not an artifact or creature)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    if not _is_targetable_by_shields_up(sink, card, actor):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "no_longer_targetable",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (not targetable)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    target_oid = str(getattr(card, "object_id", "") or "")
    source_tag = (
        f"{SHIELDS_UP_ANNOTATION}:{source_oid or intent.source_ref}:{target_oid}:{turn_seq}"
    )
    _grant_temp_keyword(card, "hexproof", source_tag)
    _grant_temp_keyword(card, "indestructible", source_tag)

    counters_added = 0
    if is_creature:
        counters = _ensure_counters_dict(card)
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
        counters_added = 1

    rider = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": str(card.ref),
        "controller": actor,
        "granted_keywords": ["hexproof", "indestructible"],
        "source_tag": source_tag,
        "layer": 6,
        "duration": "until_end_of_turn",
        "counters_added": counters_added,
        "turn_sequence": turn_seq,
        "active": True,
        "ended_reason": None,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, SHIELDS_UP_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(
        {
            "kind": SHIELDS_UP_ANNOTATION,
            **rider,
        }
    )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_ref": str(card.ref),
        "target_object_id": target_oid,
        "is_artifact": is_artifact,
        "is_creature": is_creature,
        "granted_keywords": ["hexproof", "indestructible"],
        "plus_counters_added": counters_added,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        SHIELDS_UP_EVENT,
        f"{SHIELDS_UP_NAME} granted hexproof and indestructible to {card.ref}",
        details,
    )
    return SHIELDS_UP_EVENT, details


def expire_shields_up_at_cleanup(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Expire active Shields Up! temporary hexproof/indestructible grants at
    cleanup (CR 514.2). Any +1/+1 counter placed on a creature remains."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(SHIELDS_UP_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue

            target_oid = str(rider.get("target_object_id") or "")
            target_ref = str(rider.get("target_ref") or "")
            card = _card_by_object_id_or_ref(sink, target_oid) or _card_by_ref(sink, target_ref)
            source_tag = str(rider.get("source_tag") or "")
            controller = str(rider.get("controller") or seat)

            if (
                card is None
                or not _on_battlefield(card)
                or str(getattr(card, "object_id", "") or "") != target_oid
            ):
                rider["active"] = False
                rider["ended_reason"] = "left_battlefield"
                results.append(
                    {
                        "target_ref": target_ref,
                        "ended_reason": "left_battlefield",
                        "revoked": False,
                    }
                )
                continue

            _revoke_temp_keyword(card, "hexproof", source_tag)
            _revoke_temp_keyword(card, "indestructible", source_tag)
            rider["active"] = False
            rider["ended_reason"] = "cleanup"

            expire_details = {
                "target_ref": str(card.ref),
                "target_object_id": target_oid,
                "controller": controller,
                "revoked_keywords": ["hexproof", "indestructible"],
                "ended_reason": "cleanup",
                "revoked": True,
                "turn_sequence": rider.get("turn_sequence", 0),
            }
            _log_event(
                sink,
                controller,
                SHIELDS_UP_EXPIRE_EVENT,
                f"{SHIELDS_UP_NAME} ended at cleanup for {card.ref}",
                expire_details,
            )
            results.append(expire_details)

    return results


def _execute_support_mission(
    sink: Any,
    intent: SupportMissionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    entering = _card_by_ref(sink, intent.entering_ref) if intent.entering_ref else None
    entering_oid = str(getattr(entering, "object_id", "") or "") if entering is not None else ""

    quest_counter_added = False
    quest_count = (
        int(intent.last_known_quest_counters)
        if intent.last_known_quest_counters is not None
        else 0
    )

    # Step 1: put a quest counter on this enchantment (if still on battlefield).
    if source is not None and _on_battlefield(source):
        src_counters = _ensure_counters_dict(source)
        quest_count = int(src_counters.get("quest", 0)) + 1
        src_counters["quest"] = quest_count
        quest_counter_added = True

    # Step 2: check whether it has 5+ quest counters (including the one just added).
    counters_to_put = 2 if quest_count >= SUPPORT_MISSION_QUEST_THRESHOLD else 1

    # Step 3: put +1/+1 counter(s) on that creature (if still on battlefield).
    plus_counters_added = 0
    if entering is not None and _on_battlefield(entering) and _is_creature(sink, entering):
        ent_counters = _ensure_counters_dict(entering)
        ent_counters["+1/+1"] = int(ent_counters.get("+1/+1", 0)) + counters_to_put
        plus_counters_added = counters_to_put

    _ensure_annotations_list(state).append(
        {
            "kind": SUPPORT_MISSION_ANNOTATION,
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "entering_object_id": entering_oid,
            "entering_ref": intent.entering_ref,
            "controller": actor,
            "quest_counter_added": quest_counter_added,
            "quest_counters_after": quest_count,
            "plus_counters_added": plus_counters_added,
            "turn_sequence": turn_seq,
        }
    )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "entering_ref": intent.entering_ref,
        "entering_object_id": entering_oid,
        "controller": actor,
        "quest_counter_added": quest_counter_added,
        "quest_counters_after": quest_count,
        "threshold_met": quest_count >= SUPPORT_MISSION_QUEST_THRESHOLD,
        "plus_counters_added": plus_counters_added,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        SUPPORT_MISSION_EVENT,
        f"{SUPPORT_MISSION_NAME} placed {plus_counters_added} +1/+1 counter(s) (quest={quest_count})",
        details,
    )
    return SUPPORT_MISSION_EVENT, details


def execute_p2_b5_09_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ShieldsUpIntent):
        return _execute_shields_up(sink, intent)
    if isinstance(intent, SupportMissionIntent):
        return _execute_support_mission(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_09 intent: {type(intent).__name__}")


__all__ = [
    "AdmiralBrassReanimateIntent",
    "MotherlodeEtbEnergyIntent",
    "MotherlodePayAndQueueReflexiveIntent",
    "MotherlodeReflexiveResolveHandler",
    "MotherlodeReflexiveResolveIntent",
    "P2_B1_W05_INTENT_TYPES",
    "ShaunAttackCopySynthIntent",
    "ShaunLtbExileSynthsHandler",
    "ShaunLtbExileSynthsIntent",
    "execute_admiral_brass_reanimate_intent",
    "execute_motherlode_etb_energy_intent",
    "execute_motherlode_pay_and_queue_reflexive_intent",
    "execute_motherlode_reflexive_resolve_intent",
    "execute_p2_b1_w05_intent",
    "execute_shaun_ltb_exile_synths_intent",
    "execute_shaun_synth_token_copy_intent",
]
