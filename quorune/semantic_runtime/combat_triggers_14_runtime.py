"""Consolidated P2 Stage B runtime module: combat_triggers_14_runtime.

Bundles: p2_b1_w02_runtime, p2_b4_25_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any, Iterable, Mapping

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
from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_f35c3c72 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_type_line_7f5749e7 as _card_type_line
from .semantic_runtime_helpers_02 import shared_is_creature_b91ed467 as _is_creature
from .semantic_runtime_helpers_02 import shared_on_battlefield_19a2d8a1 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_card_controller_62e1619e as _card_controller
from .semantic_runtime_helpers_03 import shared_log_event_b0ad1a91 as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_9b07a60a as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_8efb1da7 as _ensure_stats_list


# === p2_b1_w02_runtime ===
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
    from ..entity_models import GoadDesignation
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
    from ..entity_models import StackItem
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


# === p2_b4_25_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TROMOKRATIS_ORACLE_ID = "9aa2f27b-4c00-44c1-8bc4-014350f05b6d"
TROMOKRATIS_NAME = "Tromokratis"
TROMOKRATIS_HEXPROOF_CAPABILITY = (
    "static.tromokratis.hexproof_unless_attacking_or_blocking"
)
TROMOKRATIS_HEXPROOF_TEMPLATE_ID = "p2-b4-25-tromokratis-conditional-hexproof-v1"
TROMOKRATIS_HEXPROOF_OP = "p2_b4_25_tromokratis_conditional_hexproof"
TROMOKRATIS_HEXPROOF_HANDLER_ID = "choice.p2_b4_25.tromokratis_conditional_hexproof.v1"
TROMOKRATIS_HEXPROOF_EVENT = "p2.b4_25.tromokratis.conditional_hexproof"

TROMOKRATIS_ALL_BLOCK_CAPABILITY = (
    "static.tromokratis.cant_be_blocked_unless_all_block"
)
TROMOKRATIS_ALL_BLOCK_TEMPLATE_ID = "p2-b4-25-tromokratis-all-block-restriction-v1"
TROMOKRATIS_ALL_BLOCK_OP = "p2_b4_25_tromokratis_all_block_restriction"
TROMOKRATIS_ALL_BLOCK_HANDLER_ID = "choice.p2_b4_25.tromokratis_all_block_restriction.v1"
TROMOKRATIS_ALL_BLOCK_EVENT = "p2.b4_25.tromokratis.all_block_restriction"
TROMOKRATIS_STATE_STATS_KEY = "p2_b4_25_tromokratis_static_states"

OPEN_INTO_WONDER_ORACLE_ID = "d9688f6e-7163-408b-b32b-b9645aed1f8c"
OPEN_INTO_WONDER_NAME = "Open into Wonder"
OPEN_INTO_WONDER_CAPABILITY = (
    "spell.open_into_wonder.x_targets_unblockable_combat_draw"
)
OPEN_INTO_WONDER_TEMPLATE_ID = "p2-b4-25-open-into-wonder-v1"
OPEN_INTO_WONDER_OP = "p2_b4_25_open_into_wonder"
OPEN_INTO_WONDER_HANDLER_ID = "choice.p2_b4_25.open_into_wonder.v1"
OPEN_INTO_WONDER_EVENT = "p2.b4_25.open_into_wonder.resolved"
OPEN_INTO_WONDER_DRAW_EVENT = "p2.b4_25.open_into_wonder.combat_damage_draw"
OPEN_INTO_WONDER_STATS_KEY = "p2_b4_25_open_into_wonder_riders"
OPEN_INTO_WONDER_ANNOTATION = "p2_b4_25_open_into_wonder"
OPEN_INTO_WONDER_GRANTED_ABILITY = (
    'Whenever this creature deals combat damage to a player, draw a card.'
)

P2_B4_25_ORACLE_IDS: dict[str, str] = {
    TROMOKRATIS_NAME: TROMOKRATIS_ORACLE_ID,
    OPEN_INTO_WONDER_NAME: OPEN_INTO_WONDER_ORACLE_ID,
}

P2_B4_25_OPS: frozenset[str] = frozenset(
    {
        TROMOKRATIS_HEXPROOF_OP,
        TROMOKRATIS_ALL_BLOCK_OP,
        OPEN_INTO_WONDER_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _combat_member_identifiers(container: Any) -> set[str]:
    ids: set[str] = set()
    if container is None:
        return ids
    if isinstance(container, Mapping):
        for k, v in container.items():
            if k:
                ids.add(str(k))
            if isinstance(v, (list, tuple, set, frozenset)):
                for item in v:
                    if item:
                        ids.add(str(item))
            elif isinstance(v, str) and v:
                ids.add(v)
        return ids
    if isinstance(container, (list, tuple, set, frozenset)):
        for item in container:
            if item:
                ids.add(str(item))
    return ids


# ---------------------------------------------------------------------------
# Battlefield & Combat Queries
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[Any, ...]:
    """Return all creature permanents currently on the battlefield."""
    state = _resolve_state(host_or_query)
    creatures = [
        card
        for card in state.cards.values()
        if _on_battlefield(card) and _is_creature(host_or_query, card)
    ]
    creatures.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(creatures)


def defending_player_creatures(
    host_or_query: Any,
    defending_player: str,
) -> tuple[Any, ...]:
    """Return all creature permanents on the battlefield controlled by
    ``defending_player``.
    """
    return tuple(
        card
        for card in legal_battlefield_creatures(host_or_query)
        if _card_controller(card) == defending_player
    )


def is_card_attacking_or_blocking(host_or_query: Any, card_ref: str) -> bool:
    """Return True if the card identified by ``card_ref`` is currently
    declared as an attacker or blocker in combat.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return False
    keys = {str(card.ref), str(getattr(card, "object_id", "") or "")}
    keys.discard("")

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        if keys & _combat_member_identifiers(getattr(combat, "attackers", None)):
            return True
        if keys & _combat_member_identifiers(getattr(combat, "blockers", None)):
            return True
        if isinstance(combat, Mapping):
            if keys & _combat_member_identifiers(combat.get("attackers")):
                return True
            if keys & _combat_member_identifiers(combat.get("blockers")):
                return True

    if keys & _combat_member_identifiers(getattr(state, "attackers", None)):
        return True
    if keys & _combat_member_identifiers(getattr(state, "blockers", None)):
        return True

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("attacking")) or bool(ann.get("blocking")):
            return True
    return False


def tromokratis_has_hexproof(host_or_query: Any, card_ref: str) -> bool:
    """Tromokratis has hexproof unless it's attacking or blocking."""
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return False
    return not is_card_attacking_or_blocking(host_or_query, card_ref)


def tromokratis_block_assignment_is_legal(
    host_or_query: Any,
    attacker_ref: str,
    defending_player: str,
    blocker_refs: Iterable[str],
) -> bool:
    """CR 509.1b: Tromokratis can't be blocked unless all creatures defending
    player controls block it.

    Declaring zero blockers is always legal; declaring one or more blockers is
    legal only when every creature controlled by ``defending_player`` on the
    battlefield is assigned to block ``attacker_ref``.
    """
    attacker = _card_by_ref(host_or_query, attacker_ref)
    if attacker is None or not _on_battlefield(attacker):
        return True

    declared: set[str] = set()
    for b in blocker_refs:
        if not b:
            continue
        bcard = _card_by_object_id_or_ref(host_or_query, str(b))
        if bcard is not None:
            declared.add(str(bcard.ref))
        else:
            declared.add(str(b))

    if not declared:
        return True

    required = {
        str(card.ref)
        for card in defending_player_creatures(host_or_query, defending_player)
    }
    return required.issubset(declared)


# ---------------------------------------------------------------------------
# Open into Wonder CR 400.7-aware rider queries
# ---------------------------------------------------------------------------

def open_into_wonder_riders_for_creature(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Return active Open into Wonder riders for the exact object instance
    matching ``card_ref`` (CR 400.7: matches both ``ref`` and ``object_id``)
    for the given (or current) turn sequence.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return ()
    obj_id = str(getattr(card, "object_id", "") or "")
    state = _resolve_state(host_or_query)
    t_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence

    active: list[dict[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(OPEN_INTO_WONDER_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("card_ref") != card.ref:
                continue
            if entry.get("object_id") != obj_id:
                continue
            if entry.get("turn_sequence") != t_seq:
                continue
            active.append(dict(entry))
    return tuple(active)


def card_cant_be_blocked_this_turn(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if an active Open into Wonder rider makes ``card_ref``
    unblockable this turn.
    """
    riders = open_into_wonder_riders_for_creature(
        host_or_query,
        card_ref,
        turn_sequence=turn_sequence,
    )
    return any(bool(r.get("cant_be_blocked")) for r in riders)


def plan_open_into_wonder_combat_damage_triggers(
    host_or_query: Any,
    *,
    source_ref: str,
    damaged_player: str,
    combat_damage_amount: int,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Plan triggered abilities granted by Open into Wonder when a creature
    deals combat damage to a player (CR 603.2).
    """
    if combat_damage_amount <= 0 or not damaged_player:
        return ()
    card = _card_by_ref(host_or_query, source_ref)
    if card is None or not _on_battlefield(card):
        return ()
    riders = open_into_wonder_riders_for_creature(
        host_or_query,
        source_ref,
        turn_sequence=turn_sequence,
    )
    controller = _card_controller(card)
    triggers: list[dict[str, Any]] = []
    for idx, rider in enumerate(riders):
        if not rider.get("draw_on_combat_damage_to_player"):
            continue
        triggers.append(
            {
                "kind": "open_into_wonder_combat_damage_draw",
                "trigger_index": idx,
                "source_ref": card.ref,
                "object_id": str(getattr(card, "object_id", "") or ""),
                "controller": controller,
                "damaged_player": damaged_player,
                "combat_damage_amount": int(combat_damage_amount),
                "granted_by": rider.get("source_ref", ""),
                "turn_sequence": rider.get("turn_sequence"),
            }
        )
    return tuple(triggers)


def _draw_one_card(sink: Any, controller: str) -> str | None:
    draw_fn = getattr(sink, "draw_card", None)
    if callable(draw_fn):
        drawn = draw_fn(controller)
        return str(getattr(drawn, "ref", drawn)) if drawn is not None else None
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    library = zones.get("library")
    if not library:
        return None
    card_id = library[0]
    card = state.cards.get(card_id) or _card_by_ref(state, card_id)
    if card is None:
        return None
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "hand", controller=controller)
    else:
        library.pop(0)
        hand = zones.setdefault("hand", [])
        hand.append(card.object_id)
        card.zone = "hand"
    return str(card.ref)


def resolve_open_into_wonder_combat_damage_draw(
    sink: Any,
    *,
    source_ref: str,
    damaged_player: str,
    combat_damage_amount: int = 1,
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Resolve all active Open into Wonder combat-damage-to-player draw
    triggers on ``source_ref``.
    """
    triggers = plan_open_into_wonder_combat_damage_triggers(
        sink,
        source_ref=source_ref,
        damaged_player=damaged_player,
        combat_damage_amount=combat_damage_amount,
        turn_sequence=turn_sequence,
    )
    drawn_refs: list[str] = []
    controller = triggers[0]["controller"] if triggers else ""
    for trig in triggers:
        drawn_ref = _draw_one_card(sink, trig["controller"])
        if drawn_ref is not None:
            drawn_refs.append(drawn_ref)
    details = {
        "source_ref": source_ref,
        "damaged_player": damaged_player,
        "controller": controller,
        "combat_damage_amount": int(combat_damage_amount),
        "trigger_count": len(triggers),
        "drawn_refs": tuple(drawn_refs),
    }
    if triggers:
        _log_event(
            sink,
            controller,
            OPEN_INTO_WONDER_DRAW_EVENT,
            f"{OPEN_INTO_WONDER_NAME}: drew {len(drawn_refs)} card(s) from combat damage trigger on {source_ref}",
            details,
        )
    return details


def clear_expired_open_into_wonder_riders(
    state: Any,
    *,
    current_turn_sequence: int,
) -> int:
    """Remove Open into Wonder riders from earlier turns across all players."""
    removed = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(OPEN_INTO_WONDER_STATS_KEY)
        if not isinstance(entries, list):
            continue
        kept = [
            e
            for e in entries
            if isinstance(e, Mapping)
            and e.get("turn_sequence") == current_turn_sequence
        ]
        removed += len(entries) - len(kept)
        stats[OPEN_INTO_WONDER_STATS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TromokratisConditionalHexproofIntent:
    actor: str
    source_ref: str


@dataclass(frozen=True, slots=True)
class TromokratisAllBlockRestrictionIntent:
    actor: str
    source_ref: str
    defending_player: str = ""
    assigned_blocker_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OpenIntoWonderIntent:
    actor: str
    source_ref: str
    x_value: int
    target_refs: tuple[str, ...]
    turn_sequence: int


P2_B4_25_INTENT_TYPES: tuple[type, ...] = (
    TromokratisConditionalHexproofIntent,
    TromokratisAllBlockRestrictionIntent,
    OpenIntoWonderIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_25_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_25_OPS:
        return None
    if raw_effect.get("p2_b4_25_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_25_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref

    if op == OPEN_INTO_WONDER_OP:
        ctx = getattr(item, "context", None) or {}
        if "x_value" not in bound and "x_value" in ctx:
            bound["x_value"] = int(ctx["x_value"])
        if "target_refs" not in bound and "target_refs" in ctx:
            bound["target_refs"] = tuple(str(r) for r in ctx["target_refs"])
    elif op == TROMOKRATIS_ALL_BLOCK_OP:
        ctx = getattr(item, "context", None) or {}
        if "defending_player" not in bound and "defending_player" in ctx:
            bound["defending_player"] = str(ctx["defending_player"])
        if "assigned_blocker_refs" not in bound and "assigned_blocker_refs" in ctx:
            bound["assigned_blocker_refs"] = tuple(
                str(r) for r in ctx["assigned_blocker_refs"]
            )
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_tromokratis_hexproof(
    sink: Any,
    intent: TromokratisConditionalHexproofIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    attacking_or_blocking = is_card_attacking_or_blocking(sink, intent.source_ref)
    has_hexproof = tromokratis_has_hexproof(sink, intent.source_ref)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, TROMOKRATIS_STATE_STATS_KEY)
        entries.append(
            {
                "ability": "conditional_hexproof",
                "source_ref": intent.source_ref,
                "is_attacking_or_blocking": attacking_or_blocking,
                "has_hexproof": has_hexproof,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "is_attacking_or_blocking": attacking_or_blocking,
        "has_hexproof": has_hexproof,
    }
    _log_event(
        sink,
        intent.actor,
        TROMOKRATIS_HEXPROOF_EVENT,
        f"{TROMOKRATIS_NAME}: hexproof={has_hexproof} (attacking_or_blocking={attacking_or_blocking})",
        details,
    )
    return intent.actor, details


def _execute_tromokratis_all_block(
    sink: Any,
    intent: TromokratisAllBlockRestrictionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    required_refs = (
        tuple(
            str(c.ref)
            for c in defending_player_creatures(sink, intent.defending_player)
        )
        if intent.defending_player
        else ()
    )
    is_legal = (
        tromokratis_block_assignment_is_legal(
            sink,
            intent.source_ref,
            intent.defending_player,
            intent.assigned_blocker_refs,
        )
        if intent.defending_player
        else True
    )

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, TROMOKRATIS_STATE_STATS_KEY)
        entries.append(
            {
                "ability": "all_block_restriction",
                "source_ref": intent.source_ref,
                "defending_player": intent.defending_player,
                "required_blocker_refs": list(required_refs),
                "assigned_blocker_refs": list(intent.assigned_blocker_refs),
                "is_legal_block": is_legal,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "defending_player": intent.defending_player,
        "required_blocker_refs": required_refs,
        "assigned_blocker_refs": intent.assigned_blocker_refs,
        "is_legal_block": is_legal,
    }
    _log_event(
        sink,
        intent.actor,
        TROMOKRATIS_ALL_BLOCK_EVENT,
        f"{TROMOKRATIS_NAME}: block assignment legal={is_legal}",
        details,
    )
    return intent.actor, details


def _execute_open_into_wonder(
    sink: Any,
    intent: OpenIntoWonderIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    affected_cards: list[Any] = []
    seen_refs: set[str] = set()
    for ref in intent.target_refs:
        if not ref or ref in seen_refs:
            continue
        card = _card_by_ref(sink, ref)
        if card is None or not _on_battlefield(card) or not _is_creature(sink, card):
            continue
        seen_refs.add(ref)
        affected_cards.append(card)

    affected_refs = tuple(str(c.ref) for c in affected_cards)

    # Apply Layer 6 ability grant until end of turn if continuous-effect host is available.
    source_card = _card_by_ref(sink, intent.source_ref)
    if affected_cards and source_card is not None:
        try:
            from ..continuous_effect_state import create_resolution_continuous_effect

            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=affected_cards,
                layer=Layer.ABILITY,
                sublayer="6",
                operations=(
                    ContinuousOperation(
                        op="add_ability",
                        value=OPEN_INTO_WONDER_GRANTED_ABILITY,
                    ),
                ),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
        except Exception:
            # Rider storage below remains the authoritative CR 400.7-aware record
            # even when invoked against minimal hosts without full continuous-effect tables.
            pass

    annotations = _ensure_annotations_list(state)
    players = getattr(state, "players", None) or {}
    for card in affected_cards:
        controller = _card_controller(card) or intent.actor
        rider = {
            "source_ref": intent.source_ref,
            "card_ref": str(card.ref),
            "object_id": str(getattr(card, "object_id", "") or ""),
            "controller": controller,
            "granted_by": intent.actor,
            "turn_sequence": intent.turn_sequence,
            "cant_be_blocked": True,
            "draw_on_combat_damage_to_player": True,
        }
        pstate = players.get(controller) or players.get(intent.actor)
        if pstate is not None:
            entries = _ensure_stats_list(pstate, OPEN_INTO_WONDER_STATS_KEY)
            entries.append(rider)
        annotations.append(
            {
                "kind": OPEN_INTO_WONDER_ANNOTATION,
                **rider,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "x_value": int(intent.x_value),
        "target_refs": intent.target_refs,
        "affected_refs": affected_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        OPEN_INTO_WONDER_EVENT,
        f"{OPEN_INTO_WONDER_NAME}: affected {len(affected_refs)} creature(s) until end of turn",
        details,
    )
    return intent.actor, details


def execute_p2_b4_25_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TromokratisConditionalHexproofIntent):
        return _execute_tromokratis_hexproof(sink, intent)
    if isinstance(intent, TromokratisAllBlockRestrictionIntent):
        return _execute_tromokratis_all_block(sink, intent)
    if isinstance(intent, OpenIntoWonderIntent):
        return _execute_open_into_wonder(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_25 intent: {type(intent).__name__}")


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
