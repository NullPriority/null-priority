"""Stage B real runtime handlers, intents, and batch trigger collector for ``p2-sb-05``.

Covers:
1. Havoc Eater — ``HavocEaterEtbIntent`` / ``execute_havoc_eater_etb_intent``
2. Fathom Fleet Captain — ``FathomFleetCaptainTokenHandler`` / ``FathomFleetCaptainTokenIntent``
3. Breeches, Brazen Plunderer — ``BreechesPirateImpulseHandler`` / ``BreechesPirateImpulseIntent``
   and ``collect_breeches_damage_batch_triggers``

Choice handlers for Havoc Eater and Fathom Fleet Captain live in
``quorune.semantic_choices.p2_b1_w02_choices`` to avoid circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_b1_w02 import (
    BREECHES_EXILE_PLAY_INCARNATION_FIELD,
    BREECHES_IMPULSE_HANDLER_ID,
    BREECHES_IMPULSE_OP,
    BREECHES_RUNTIME_DEPS,
    FATHOM_CAPTAIN_RUNTIME_DEPS,
    FATHOM_CAPTAIN_TOKEN_HANDLER_ID,
    FATHOM_CAPTAIN_TOKEN_OP,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

_PIRATE_TOKEN_CHARACTERISTICS = FrozenMap(
    {
        "type_line": "Token Creature — Pirate",
        "colors": ("B",),
        "power": "2",
        "toughness": "2",
        "keywords": ("Menace",),
    }
)


# ---------------------------------------------------------------------------
# 1. Havoc Eater — ETB goad + total-power +1/+1 counters (CR 701.38, 107.1b)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HavocEaterEtbIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    # Tuple of (opponent_seat, target_ref, expected_logical_object_id)
    targets: tuple[tuple[str, str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Havoc Eater intent requires nonempty actor, stack_ref, and reason")
        if self.source_object_id is not None and (type(self.source_object_id) is not str or not self.source_object_id):
            raise SemanticNodeError("Havoc Eater source_object_id must be a nonempty string or None")
        if self.source_logical_object_id is not None and (
            type(self.source_logical_object_id) is not str or not self.source_logical_object_id
        ):
            raise SemanticNodeError("Havoc Eater source_logical_object_id must be a nonempty string or None")
        seen_opponents: set[str] = set()
        seen_refs: set[str] = set()
        for entry in self.targets:
            if not isinstance(entry, tuple) or len(entry) != 3:
                raise SemanticNodeError("Havoc Eater target entry must be (opponent, ref, logical_id)")
            opp, ref, logical = entry
            if any(type(v) is not str or not v for v in (opp, ref, logical)):
                raise SemanticNodeError("Havoc Eater target entry values must be nonempty strings")
            if opp in seen_opponents:
                raise SemanticNodeError(f"Havoc Eater allows at most one target per opponent ({opp!r})")
            if ref in seen_refs:
                raise SemanticNodeError(f"Duplicate Havoc Eater target ref {ref!r}")
            seen_opponents.add(opp)
            seen_refs.add(ref)


def _is_still_targetable_by(host: Any, card: Any, actor: str) -> bool:
    data = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (data.get("keywords") or ())}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def execute_havoc_eater_etb_intent(sink: Any, intent: HavocEaterEtbIntent) -> dict[str, Any]:
    """Goad each valid opponent's chosen creature and add clamped total power counters to Havoc Eater."""
    from ..counter_placement import CounterPlacementRequest, place_counters
    from ..model import GoadDesignation
    from ..semantic_runtime.combat_metadata import active_goading_players
    from ..team import TeamLedger

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Havoc Eater ETB requires its current resolving stack trigger")

    ledger = TeamLedger.read(sink.state)
    goaded_refs: list[str] = []
    total_power = 0

    for opp, ref, expected_logical in intent.targets:
        if opp not in sink.active_seats or not ledger.are_opponents(intent.actor, opp):
            continue
        card = sink._resolve_object(intent.actor, ref, zones={"battlefield"})
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.controller != opp
            or card.logical_object_id != expected_logical
        ):
            continue
        card_types, _, _ = sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))
        if "creature" not in {str(t).casefold() for t in card_types}:
            continue
        if not _is_still_targetable_by(sink, card, intent.actor):
            continue
        prohibition = sink._goad_prohibition_source(card)
        if prohibition is not None:
            sink._log(
                intent.actor,
                "permanent.goad.prevented",
                f"{card.ref} can't be goaded.",
                {
                    "object": card.ref,
                    "player": intent.actor,
                    "source": prohibition.ref,
                    "reason": intent.reason,
                },
                importance=1,
            )
            continue

        # Capture effective power of the creature being goaded this way.
        # Even if the creature was already goaded by this player, CR 701.38 + Havoc Eater
        # still counts its power toward X; redundant goad simply adds no duplicate designation.
        raw_power = sink._numeric_stat(card.object_id, "power")
        creature_power = int(raw_power) if isinstance(raw_power, int) else 0

        if intent.actor in active_goading_players(sink, card):
            sink._log(
                intent.actor,
                "permanent.goad.redundant",
                f"{card.ref} was already goaded by {intent.actor}.",
                {"object": card.ref, "player": intent.actor, "reason": intent.reason},
                importance=1,
            )
        else:
            designation = GoadDesignation(
                player=intent.actor,
                expires_at_turns_begun=sink.state.players[intent.actor].turns_begun + 1,
                created_turn_sequence=sink.state.turn_sequence,
            )
            card.goaded_by.append(designation)
            sink._log(
                intent.actor,
                "permanent.goad",
                f"{card.ref} was goaded by {intent.actor}.",
                {
                    "object": card.ref,
                    "player": intent.actor,
                    "expires_at_turns_begun": designation.expires_at_turns_begun,
                    "reason": intent.reason,
                },
                importance=2,
                changed_objects=[card.object_id],
            )
        goaded_refs.append(card.ref)
        total_power += creature_power

    # CR 107.1b: clamp negative total power to 0 counters.
    counters_to_add = max(0, total_power)
    counters_added = 0
    if counters_to_add > 0 and intent.source_object_id:
        source = sink.state.cards.get(intent.source_object_id)
        if (
            source is not None
            and source.zone == "battlefield"
            and not source.phased_out
            and (intent.source_logical_object_id is None or source.logical_object_id == intent.source_logical_object_id)
        ):
            results = place_counters(
                sink,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=source.object_id,
                        counter_name="+1/+1",
                        amount=counters_to_add,
                        placing_player=intent.actor,
                        source_ref=source.ref,
                    ),
                ),
                reason=intent.reason,
            )
            if results:
                counters_added = max(0, results[0].after - results[0].before)

    return {
        "goaded_refs": tuple(goaded_refs),
        "total_power": total_power,
        "counters_added": counters_added,
    }


# ---------------------------------------------------------------------------
# 2. Fathom Fleet Captain — paid 2/2 black Pirate token with menace
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FathomFleetCaptainTokenIntent:
    actor: str
    stack_ref: str
    reason: str
    name: str = "Pirate"
    characteristics: FrozenMap = _PIRATE_TOKEN_CHARACTERISTICS

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Fathom Fleet Captain token intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class FathomFleetCaptainTokenHandler:
    operation: str = FATHOM_CAPTAIN_TOKEN_OP
    handler_id: str = FATHOM_CAPTAIN_TOKEN_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "603.4", "702.111")
    capability_dependencies: tuple[str, ...] = FATHOM_CAPTAIN_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Fathom Fleet Captain token requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = FathomFleetCaptainTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_fathom_fleet_captain_token_intent(sink: Any, intent: FathomFleetCaptainTokenIntent) -> tuple[str, ...]:
    """Create one 2/2 black Pirate creature token with menace."""
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Fathom Fleet Captain token requires its current resolving stack trigger")

    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=1,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        reason=intent.reason,
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# 3. Breeches, Brazen Plunderer — damage-batch impulse exile + play permission
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BreechesPirateImpulseIntent:
    actor: str
    stack_ref: str
    damaged_opponents: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Breeches impulse intent requires nonempty actor, stack_ref, and reason")
        if any(type(opp) is not str or not opp for opp in self.damaged_opponents):
            raise SemanticNodeError("Breeches damaged_opponents must be nonempty seat strings")


@dataclass(frozen=True, slots=True)
class BreechesPirateImpulseHandler:
    operation: str = BREECHES_IMPULSE_OP
    handler_id: str = BREECHES_IMPULSE_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.impulse_access"
    rule_references: tuple[str, ...] = ("406.3", "603.2")
    capability_dependencies: tuple[str, ...] = BREECHES_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Breeches impulse requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        raw_damaged = effect.get("damaged_opponents")
        if not isinstance(raw_damaged, (list, tuple)):
            raise SemanticNodeError("Breeches impulse requires damaged_opponents sequence")
        damaged = tuple(dict.fromkeys(str(opp) for opp in raw_damaged if isinstance(opp, str) and opp))
        intent = BreechesPirateImpulseIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            damaged_opponents=damaged,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_breeches_pirate_impulse_intent(sink: Any, intent: BreechesPirateImpulseIntent) -> tuple[str, ...]:
    """Exile the top card of each damaged opponent's library with end-of-turn any-color play access."""
    from ..impulse_access_model import ImpulseAccessDuration
    from ..team import TeamLedger
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Breeches impulse requires its current resolving stack trigger")

    ledger = TeamLedger.read(sink.state)
    changes: list[tuple[str, str]] = []
    affected_owners: list[str] = []
    for opp in dict.fromkeys(intent.damaged_opponents):
        if opp == intent.actor or opp not in sink.active_seats or not ledger.are_opponents(intent.actor, opp):
            continue
        library = sink.state.players[opp].zones["library"]
        if not library:
            continue
        changes.append((library[-1], "exile"))
        affected_owners.append(opp)

    if not changes:
        return ()

    moved = ZoneTransitionOwner(sink).move_cards_simultaneously(
        changes,
        reason=intent.reason,
        log=False,
    )
    exiled_cards = []
    for card in moved:
        if card.zone != "exile":
            continue
        if not card.face_down and card.is_card_object:
            card.annotations["temporary_play_permission"] = {
                BREECHES_EXILE_PLAY_INCARNATION_FIELD: card.logical_object_id,
                "player": intent.actor,
                "zone": "exile",
                "allow_land": True,
                "allow_spell": True,
                "without_mana_cost": False,
                "duration": ImpulseAccessDuration.END_OF_TURN.value,
                "turn_sequence": sink.state.turn_sequence,
            }
        exiled_cards.append(card)

    if exiled_cards:
        changed_players = list(dict.fromkeys([intent.actor, *affected_owners]))
        sink._log(
            intent.actor,
            "library.impulse_access",
            f"{intent.actor} exiled {len(exiled_cards)} card(s) from damaged opponents' libraries and may play them this turn.",
            {
                "player": intent.actor,
                "count": len(exiled_cards),
                "objects": [c.ref for c in exiled_cards if not c.face_down],
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[c.object_id for c in exiled_cards],
            changed_players=changed_players,
        )
    return tuple(c.ref for c in exiled_cards)


def collect_breeches_damage_batch_triggers(host: Any, events: Any) -> tuple[Any, ...]:
    """Emit one Breeches trigger per active battlefield Breeches whose Pirates hit opponents in this batch."""
    from ..model import StackItem
    from ..team import TeamLedger

    if not events:
        return ()

    ledger = TeamLedger.read(host.state)
    # Pre-group damaged opponents by Pirate controller in batch order.
    damaged_by_controller: dict[str, list[str]] = {}
    for ev in events:
        if not getattr(ev, "was_dealt", False) or getattr(ev, "dealt_amount", 0) <= 0:
            continue
        if getattr(ev, "target_kind", None) != "player":
            continue
        target = getattr(ev, "target", None)
        ctrl = getattr(ev, "source_controller", None)
        if not isinstance(target, str) or target not in host.active_seats:
            continue
        if not isinstance(ctrl, str) or ctrl not in host.active_seats:
            continue
        if not ledger.are_opponents(ctrl, target):
            continue
        subtypes = {str(s).casefold() for s in (getattr(ev, "source_subtypes", ()) or ())}
        if "pirate" not in subtypes:
            continue
        bucket = damaged_by_controller.setdefault(ctrl, [])
        if target not in bucket:
            bucket.append(target)

    if not damaged_by_controller:
        return ()

    items: list[StackItem] = []
    for source in host.state.cards.values():
        if source.zone != "battlefield" or source.phased_out:
            continue
        ctrl = source.controller
        damaged = damaged_by_controller.get(ctrl)
        if not damaged:
            continue
        for program in host.semantics.programs_for_oracle(source.oracle_id):
            if program.active_zone != "battlefield" or program.event != "damage.dealt":
                continue
            if not any(
                isinstance(eff, Mapping) and eff.get("op") == BREECHES_IMPULSE_OP for eff in program.effects
            ):
                continue
            if not host.semantic_program_is_current_trusted(program):
                continue
            ref = host._next_ref("S")
            source_name = str(host._effective_card_data(source).get("name") or source.printed_name or source.ref)
            items.append(
                StackItem(
                    stack_id=host._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=ctrl,
                    label=f"{source_name} — exile top card of damaged opponents' libraries",
                    visibility=list(host.seats),
                    source_object_id=source.object_id,
                    semantic_key=program.key,
                    context={
                        "event": "damage.dealt",
                        "breeches_batch": True,
                        "source": source.ref,
                        "source_object_id": source.object_id,
                        "source_logical_object_id": source.logical_object_id,
                        "damaged_opponents": list(damaged),
                    },
                )
            )
    return tuple(items)


P2_B1_W02_INTENT_TYPES = (
    HavocEaterEtbIntent,
    FathomFleetCaptainTokenIntent,
    BreechesPirateImpulseIntent,
)


def execute_p2_b1_w02_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, HavocEaterEtbIntent):
        return intent.actor, execute_havoc_eater_etb_intent(sink, intent)
    if isinstance(intent, FathomFleetCaptainTokenIntent):
        return intent.actor, execute_fathom_fleet_captain_token_intent(sink, intent)
    if isinstance(intent, BreechesPirateImpulseIntent):
        return intent.actor, execute_breeches_pirate_impulse_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_w02 intent {type(intent).__name__}")


__all__ = [
    "BreechesPirateImpulseHandler",
    "BreechesPirateImpulseIntent",
    "FathomFleetCaptainTokenHandler",
    "FathomFleetCaptainTokenIntent",
    "HavocEaterEtbIntent",
    "P2_B1_W02_INTENT_TYPES",
    "collect_breeches_damage_batch_triggers",
    "execute_breeches_pirate_impulse_intent",
    "execute_fathom_fleet_captain_token_intent",
    "execute_havoc_eater_etb_intent",
    "execute_p2_b1_w02_intent",
]
