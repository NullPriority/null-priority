"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-59``.

Covers 2 single-card bundles (``p2-b2-51`` + ``p2-b2-52``):
1. Ghost of Ramirez DePietro (``07fe0fb5-cf34-4ba4-a3f3-ac0cc919bf91``, LCC)
   - Node 0: Can't be blocked by creatures with toughness 3 or greater (native trusted).
   - Node 1: Whenever Ghost of Ramirez DePietro deals combat damage to a player,
     choose up to one target card in a graveyard that was discarded or put there
     from a library this turn. Put that card into its owner's hand.
     (CR 400.7 / 510.2 / 603.2 / 608.2c; Scryfall 2020-11-10 #2474-#2475).
   - Node 2: Partner (native trusted; Scryfall 2025-06-06 #2476-#2482).
2. The Cyber-Controller (``06c25d71-f3f4-4089-b9bc-de96fbad73a5``, WHO)
   - Node 0: When The Cyber-Controller enters, each opponent mills X cards. Put
     all creature cards milled this way onto the battlefield face down under your
     control. They're 2/2 Cyberman artifact creatures.
     (CR 107.3a / 107.3m / 603.2 / 701.17a / 708.2a / 708.9;
     Scryfall 2023-10-13 #2041-#2045).
   - Node 1: Other artifact creatures you control get +1/+1 (native trusted).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..entry_x_amount_model import ENTRY_X_AMOUNT_KIND
from ..ravenous_model import ENTRY_X_FIELD, EntryXInformation
from ..rules.p2_common import apnap_order, non_empty_str
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

RAMIREZ_NAME = "Ghost of Ramirez DePietro"
RAMIREZ_ORACLE_ID = "07fe0fb5-cf34-4ba4-a3f3-ac0cc919bf91"
RAMIREZ_TEMPLATE_ID = "p2-b2-51-ghost-of-ramirez-depietro-trigger-v1"
RAMIREZ_CAPABILITY = "trigger.combat_damage_player.ramirez_return_discarded_or_milled_to_hand"
RAMIREZ_OP = "p2_b2_51_ramirez_return"
RAMIREZ_HANDLER_ID = "choice.p2_b2_51.ramirez_return.v1"
RAMIREZ_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
    "zone.single_owner_move.fixed_destination",
    "zone.change.destination_replacement",
    "damage.result.player_life",
)

CYBER_CONTROLLER_NAME = "The Cyber-Controller"
CYBER_CONTROLLER_ORACLE_ID = "06c25d71-f3f4-4089-b9bc-de96fbad73a5"
CYBER_CONTROLLER_TEMPLATE_ID = "p2-b2-51-the-cyber-controller-etb-v1"
CYBER_CONTROLLER_CAPABILITY = "trigger.etb.cyber_controller_mill_x_cybermen"
CYBER_CONTROLLER_OP = "p2_b2_51_cyber_controller_etb"
CYBER_CONTROLLER_HANDLER_ID = "p2.b2_51.cyber_controller_etb.v1"
CYBER_CONTROLLER_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "quantity_expression.source_entry_x",
    "zone.change.destination_replacement",
)

P2_B2_51_CAPABILITIES: tuple[str, ...] = (
    RAMIREZ_CAPABILITY,
    CYBER_CONTROLLER_CAPABILITY,
)

P2_B2_51_ORACLE_IDS: dict[str, str] = {
    RAMIREZ_NAME: RAMIREZ_ORACLE_ID,
    CYBER_CONTROLLER_NAME: CYBER_CONTROLLER_ORACLE_ID,
}

P2_B2_51_OPS: frozenset[str] = frozenset({
    RAMIREZ_OP,
    CYBER_CONTROLLER_OP,
})


def _require_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> Any:
    """Confirm the named resolving triggered ability is on top of the stack."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack trigger")
    return item


# ---------------------------------------------------------------------------
# 1. Ghost of Ramirez DePietro — graveyard return (discarded or library-to-GY)
# ---------------------------------------------------------------------------

def eligible_ramirez_graveyard_incarnations(state: Any) -> frozenset[str]:
    """Return ``logical_object_id`` values discarded or put into a GY from a library this turn.

    Strictly checks ``history.turn_sequence == state.turn_sequence`` (and an
    event's own ``turn_sequence`` if present) so cards from prior turns are
    excluded (Scryfall 2020-11-10 ruling #2474).
    """
    history = getattr(state, "turn_history", None)
    if history is None:
        return frozenset()
    current_turn = state.turn_sequence
    history_turn = getattr(history, "turn_sequence", None)
    if history_turn is not None and history_turn != current_turn:
        return frozenset()
    eligible: set[str] = set()
    for event in getattr(history, "events", ()):
        event_turn = getattr(event, "turn_sequence", None)
        if event_turn is not None and event_turn != current_turn:
            continue
        incarnation = getattr(event, "object_incarnation", None)
        if not isinstance(incarnation, str) or not incarnation:
            continue
        kind = getattr(event, "kind", None)
        if kind == "card_discarded":
            eligible.add(incarnation)
        elif kind == "card_milled_graveyard":
            eligible.add(incarnation)
        elif kind == "card_arrived_graveyard" and getattr(event, "origin", None) == "library":
            eligible.add(incarnation)
    return frozenset(eligible)


def eligible_ramirez_graveyard_cards(state: Any) -> tuple[Any, ...]:
    """Return all current graveyard card objects eligible for Ramirez's trigger."""
    eligible_ids = eligible_ramirez_graveyard_incarnations(state)
    if not eligible_ids:
        return ()
    cards = [
        card
        for card in state.cards.values()
        if card.zone == "graveyard"
        and getattr(card, "is_card_object", True)
        and not getattr(card, "is_token", False)
        and card.logical_object_id in eligible_ids
    ]
    cards.sort(key=lambda c: (c.owner, c.ref))
    return tuple(cards)


@dataclass(frozen=True, slots=True)
class GhostOfRamirezReturnIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    expected_owner: str
    reason: str = "ghost_of_ramirez_depietro_return"

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.card_ref, field="card_ref")
        non_empty_str(self.expected_logical_object_id, field="expected_logical_object_id")
        non_empty_str(self.expected_owner, field="expected_owner")
        non_empty_str(self.reason, field="reason")


def execute_ghost_of_ramirez_return_intent(
    sink: Any,
    intent: GhostOfRamirezReturnIntent,
) -> str | None:
    """Return the chosen eligible graveyard card to its owner's hand (CR 400.7 / 608.2c)."""
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    _require_resolving_item(sink, intent.stack_ref, intent.actor, label=RAMIREZ_NAME)

    card = next(
        (
            c
            for c in sink.state.cards.values()
            if c.ref == intent.card_ref
            and c.zone == "graveyard"
            and c.owner == intent.expected_owner
            and c.logical_object_id == intent.expected_logical_object_id
            and not getattr(c, "is_token", False)
        ),
        None,
    )
    if card is None:
        return None
    if card.logical_object_id not in eligible_ramirez_graveyard_incarnations(sink.state):
        return None

    moved = ZoneTransitionOwner(sink).move_card(
        card.object_id,
        "hand",
        controller=card.owner,
        reason=intent.reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.ORDINARY,
    )
    if moved is None or moved.zone != "hand":
        return None
    sink._log(
        intent.actor,
        "p2_b2_51.ramirez.return_to_hand",
        f"{moved.ref} returned from graveyard to {moved.owner}'s hand.",
        {
            "card": moved.ref,
            "owner": moved.owner,
            "stack": intent.stack_ref,
        },
        importance=1,
    )
    return moved.ref


# ---------------------------------------------------------------------------
# 2. The Cyber-Controller — ETB each opponent mills X, creatures enter face down
# ---------------------------------------------------------------------------

def _card_is_creature(sink: Any, card: Any) -> bool:
    """Determine whether a milled card's front face is a creature (CR 712.8a / Scryfall #2041)."""
    db = getattr(sink, "card_db", None) or getattr(sink, "db", None)
    record = None
    if db is not None and getattr(card, "oracle_id", None):
        try:
            record = db.by_oracle_id(card.oracle_id)
        except Exception:
            record = None
    if record is not None:
        faces = getattr(record, "faces", None)
        type_line = (
            getattr(faces[0], "type_line", "")
            if faces
            else getattr(record, "type_line", "")
        )
        if type_line:
            card_types, _, _ = type_parts(type_line)
            return "creature" in {t.casefold() for t in card_types}
    raw_types = getattr(card, "card_types", ()) or ()
    return "creature" in {str(t).casefold() for t in raw_types}


@dataclass(frozen=True, slots=True)
class CyberControllerEtbIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    mill_count: int
    reason: str = "the_cyber_controller_etb"

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.source_object_id, field="source_object_id")
        if type(self.mill_count) is not int or self.mill_count < 0:
            raise ValueError("Cyber-Controller mill_count must be a nonnegative integer")
        non_empty_str(self.reason, field="reason")


@dataclass(frozen=True, slots=True)
class CyberControllerEtbHandler:
    operation: str = CYBER_CONTROLLER_OP
    handler_id: str = CYBER_CONTROLLER_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.face_down_entry"
    rule_references: tuple[str, ...] = ("107.3a", "107.3m", "603.2", "701.17a", "708.2a", "708.9")
    capability_dependencies: tuple[str, ...] = CYBER_CONTROLLER_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Cyber-Controller ETB requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_object_id = str(effect.get("_source_object_id") or context.source.object_id or "")
        mill_count = effect.get("mill_count")
        if (
            not source_object_id
            or type(mill_count) is not int
            or mill_count < 0
        ):
            raise SemanticNodeError("The Cyber-Controller ETB effect is malformed")
        intent = CyberControllerEtbIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=source_object_id,
            mill_count=mill_count,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_cyber_controller_etb_intent(
    sink: Any,
    intent: CyberControllerEtbIntent,
) -> tuple[str, ...]:
    """Each opponent mills X cards; milled creature cards enter face down as 2/2 Cybermen."""
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..manifest import MANIFEST_MARKER
    from ..milling import MillRequest, mill_cards
    from ..object_predicate import ObjectQuerySpec
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind
    from .p2_b1_14_runtime import CYBERSHIP_EFFECT_PREFIX

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, label=CYBER_CONTROLLER_NAME)
    if intent.mill_count == 0:
        return ()

    active_seats = tuple(
        seat
        for seat in sink.state.players
        if not getattr(sink.state.players[seat], "lost", False)
        and not getattr(sink.state.players[seat], "conceded", False)
    )
    opponents = tuple(
        seat
        for seat in apnap_order(active_seats, intent.actor)
        if seat != intent.actor
    )
    if not opponents:
        return ()

    milled_creatures: list[tuple[str, str]] = []
    for opp in opponents:
        mill_result = mill_cards(
            sink,
            MillRequest(
                actor=intent.actor,
                player=opp,
                count=intent.mill_count,
                reason=intent.reason,
            ),
        )
        for result in mill_result.cards:
            if result.destination != "graveyard":
                continue
            card = sink.state.cards.get(result.identity.object_id)
            if (
                card is None
                or card.zone != "graveyard"
                or card.logical_object_id != result.destination_logical_object_id
                or not getattr(card, "is_card_object", True)
                or getattr(card, "is_token", False)
            ):
                continue
            if _card_is_creature(sink, card):
                milled_creatures.append((card.object_id, card.logical_object_id))

    if not milled_creatures:
        return ()

    owner = ZoneTransitionOwner(sink)
    entered_refs: list[str] = []
    for oid, expected_logical in milled_creatures:
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "graveyard" or card.logical_object_id != expected_logical:
            continue
        moved = owner.move_card(
            card.object_id,
            "battlefield",
            controller=intent.actor,
            tapped=False,
            effect_face_down=True,
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if moved is None or moved.zone != "battlefield":
            continue
        # Not manifested (Scryfall 2023-10-13 #2043-#2045): only controller may look,
        # and turning face up uses morph/disguise or another effect (ending Cyberman).
        moved.annotations.pop(MANIFEST_MARKER, None)
        effect = ContinuousEffect(
            effect_id=f"{CYBERSHIP_EFFECT_PREFIX}{moved.logical_object_id}",
            source_id=item.source_object_id or intent.source_object_id,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Artifact",), field="card_types"),
                ContinuousOperation("add_types", ("Cyberman",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(moved.object_id, moved.logical_object_id),),
        )
        commit_continuous_effect(sink.state, effect)
        entered_refs.append(moved.ref)

    if entered_refs:
        sink._log(
            intent.actor,
            "p2_b2_51.cyber_controller.entered_cybermen",
            f"Put {len(entered_refs)} milled creature card(s) onto the battlefield face down as 2/2 Cyberman artifact creatures.",
            {
                "stack": intent.stack_ref,
                "mill_count": intent.mill_count,
                "entered_count": len(entered_refs),
            },
            importance=1,
        )
    return tuple(entered_refs)


# ---------------------------------------------------------------------------
# Binding & dispatching
# ---------------------------------------------------------------------------

def bind_p2_b2_51_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind ``p2-b2-51`` triggered ability effects to their live resolving trigger context."""
    op = raw_effect.get("op")
    if op not in P2_B2_51_OPS:
        return None
    if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
        raise ValueError(f"{op} requires a triggered ability")
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving triggered ability")

    if op == RAMIREZ_OP:
        # Combat damage to a player check (defensive against malformed synthetic events).
        if "combat" in item.context and not item.context.get("combat"):
            return None
        if "target_kind" in item.context and item.context.get("target_kind") != "player":
            return None
        eligible = eligible_ramirez_graveyard_cards(host.state)
        return {
            "op": RAMIREZ_OP,
            "p2_b2_51_version": 1,
            "player": item.controller,
            "_stack_ref": item.ref,
            "_eligible_cards": tuple(
                {
                    "ref": card.ref,
                    "owner": card.owner,
                    "logical_object_id": card.logical_object_id,
                }
                for card in eligible
            ),
        }

    if op == CYBER_CONTROLLER_OP:
        raw_entry_x = item.context.get(ENTRY_X_FIELD)
        if raw_entry_x is not None:
            info = EntryXInformation.from_dict(raw_entry_x)
            if item.source_object_id is not None and info.object_id != item.source_object_id:
                raise ValueError("The Cyber-Controller entry X identity mismatch")
            mill_count = info.amount
        elif type(item.x_value) is int and item.x_value >= 0:
            mill_count = item.x_value
        else:
            raw_mill = raw_effect.get("mill_count")
            if isinstance(raw_mill, int) and not isinstance(raw_mill, bool) and raw_mill >= 0:
                mill_count = raw_mill
            elif isinstance(raw_mill, Mapping) and raw_mill.get("kind") == ENTRY_X_AMOUNT_KIND:
                # Non-cast ETB (CR 107.3m): X is 0.
                mill_count = 0
            else:
                mill_count = 0
        return {
            "op": CYBER_CONTROLLER_OP,
            "p2_b2_51_version": 1,
            "player": item.controller,
            "_stack_ref": item.ref,
            "_source_object_id": item.source_object_id or item.ref,
            "mill_count": mill_count,
        }

    return None


P2_B2_51_HANDLERS: tuple[Any, ...] = (
    CyberControllerEtbHandler(),
)

P2_B2_51_INTENT_TYPES: tuple[type, ...] = (
    GhostOfRamirezReturnIntent,
    CyberControllerEtbIntent,
)


def execute_p2_b2_51_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GhostOfRamirezReturnIntent):
        return intent.actor, execute_ghost_of_ramirez_return_intent(sink, intent)
    if isinstance(intent, CyberControllerEtbIntent):
        return intent.actor, execute_cyber_controller_etb_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-51 intent: {type(intent).__name__}")


__all__ = [
    "CYBER_CONTROLLER_CAPABILITY",
    "CYBER_CONTROLLER_DEPS",
    "CYBER_CONTROLLER_HANDLER_ID",
    "CYBER_CONTROLLER_NAME",
    "CYBER_CONTROLLER_OP",
    "CYBER_CONTROLLER_ORACLE_ID",
    "CYBER_CONTROLLER_TEMPLATE_ID",
    "CyberControllerEtbHandler",
    "CyberControllerEtbIntent",
    "GhostOfRamirezReturnIntent",
    "P2_B2_51_CAPABILITIES",
    "P2_B2_51_HANDLERS",
    "P2_B2_51_INTENT_TYPES",
    "P2_B2_51_OPS",
    "P2_B2_51_ORACLE_IDS",
    "RAMIREZ_CAPABILITY",
    "RAMIREZ_DEPS",
    "RAMIREZ_HANDLER_ID",
    "RAMIREZ_NAME",
    "RAMIREZ_OP",
    "RAMIREZ_ORACLE_ID",
    "RAMIREZ_TEMPLATE_ID",
    "bind_p2_b2_51_effect",
    "eligible_ramirez_graveyard_cards",
    "eligible_ramirez_graveyard_incarnations",
    "execute_cyber_controller_etb_intent",
    "execute_ghost_of_ramirez_return_intent",
    "execute_p2_b2_51_intent",
]
