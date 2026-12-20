"""Stage B real runtime handlers/intents for P2 Batch 1 ``p2-sb-06``.

1. Shaun, Father of Synths
   - ``ShaunAttackCopySynthIntent`` / ``execute_shaun_synth_token_copy_intent``
   - ``ShaunLtbExileSynthsHandler`` / ``ShaunLtbExileSynthsIntent`` / ``execute_shaun_ltb_exile_synths_intent``
2. The Motherlode, Excavator
   - ``MotherlodeEtbEnergyIntent`` / ``execute_motherlode_etb_energy_intent``
   - ``MotherlodePayAndQueueReflexiveIntent`` / ``execute_motherlode_pay_and_queue_reflexive_intent``
   - ``MotherlodeReflexiveResolveHandler`` / ``MotherlodeReflexiveResolveIntent`` / ``execute_motherlode_reflexive_resolve_intent``
3. Admiral Brass, Unsinkable
   - ``AdmiralBrassReanimateIntent`` / ``execute_admiral_brass_reanimate_intent``

Choice handlers live in ``quorune.semantic_choices.p2_b1_w05_choices`` to avoid circular imports.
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
