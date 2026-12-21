"""Stage B runtime for defending-hand creature sneak attack with delayed end-step return.

Implements Zara, Renegade Recruiter (CR 508.4, CR 603.7, CR 400.7, CR 800.4a,
Scryfall rulings 65045-65049):
1. Captures the defending player from the declared attack target (player or
   controller of an attacked planeswalker) when the attack trigger is bound.
2. Moves a chosen creature card from the defending player's hand onto the
   battlefield under the trigger controller's control, tapped and attacking the
   defending player or a planeswalker they control.
   - Because it enters attacking (CR 508.4), defender / "can't attack"
     restrictions do not stop it (Ruling 65047) and attack triggers do not fire
     (Ruling 65046).
3. Schedules a one-shot delayed trigger for the beginning of the next end step
   bound to the new permanent's incarnation (CR 400.7). If it is still that same
   battlefield incarnation when the delayed trigger resolves, returns it to its
   owner's hand (Ruling 65048). Leaving the game (owner or controller) is handled
   gracefully without reviving departed objects (Ruling 65049 / CR 800.4a).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..rules.p2_b1_w02 import CAP_ZARA_RENEGADE_RECRUITER
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

ZARA_ATTACK_OP = "p2_b1_w02_zara_attack"
ZARA_ATTACK_HANDLER_ID = "choice.defending-hand-sneak-attack.attack.v1"
ZARA_RECIPIENT_OP = "p2_b1_w02_zara_choose_recipient"
ZARA_RECIPIENT_HANDLER_ID = "choice.defending-hand-sneak-attack.recipient.v1"
ZARA_RETURN_OP = "p2_b1_w02_zara_return"
ZARA_RETURN_HANDLER_ID = "trigger.defending-hand-sneak-attack.delayed-return.v1"
ZARA_RUNTIME_DEPS: tuple[str, ...] = (
    "choice.defending_hand.private_observation",
    "combat.entry.selected_card_attacking",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)


def _resolve_defending_player(host: Any, item: Any, source_card: Any) -> str | None:
    """Resolve defending player for Zara's attack trigger (Ruling 65045)."""
    ctx = item.context if isinstance(item.context, Mapping) else {}
    raw_defending = ctx.get("defending_player")
    if isinstance(raw_defending, str) and raw_defending in host.active_seats:
        return raw_defending

    # Check attack event recipient snapshot on context.
    defender_ref = ctx.get("defender") or ctx.get("attacking_player_target") or ctx.get("attack_target")
    if isinstance(defender_ref, str) and defender_ref:
        if defender_ref in host.active_seats:
            return defender_ref
        target_card = host._resolve_object(item.controller, defender_ref, zones={"battlefield"})
        if target_card is not None and target_card.controller in host.active_seats:
            return target_card.controller

    # Fall back to live combat state on the attacking source if available.
    combat_attackers = getattr(getattr(host.state, "combat", None), "attackers", None)
    if isinstance(combat_attackers, Mapping) and source_card is not None:
        info = combat_attackers.get(source_card.object_id) or combat_attackers.get(source_card.ref)
        target = None
        if isinstance(info, Mapping):
            target = info.get("defender") or info.get("target") or info.get("defending_player")
        elif info is not None:
            target = getattr(info, "defending_player", None) or getattr(info, "defender", None) or getattr(info, "target", None)
        if isinstance(target, str) and target:
            if target in host.active_seats:
                return target
            target_card = host._resolve_object(item.controller, target, zones={"battlefield"})
            if target_card is not None and target_card.controller in host.active_seats:
                return target_card.controller

    # Check annotations/attack_target on source card as final fallback.
    if source_card is not None:
        ann = getattr(source_card, "annotations", None)
        if isinstance(ann, Mapping):
            ann_def = ann.get("defending_player") or ann.get("attacking_player")
            if isinstance(ann_def, str) and ann_def in host.active_seats:
                return ann_def
    return None


def bind_zara_attack_trigger(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Zara's attack trigger to its controller, source incarnation, and defending player."""
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Zara attack trigger requires a resolving triggered ability")
    source_card = host.state.cards.get(item.source_object_id or "")
    source_ref = source_card.ref if source_card is not None else item.context.get("source")
    source_logical = (
        item.context.get("source_logical_object_id")
        or (source_card.logical_object_id if source_card is not None else None)
    )
    defending_player = _resolve_defending_player(host, item, source_card)
    bound = dict(raw_effect)
    bound.update(
        {
            "op": ZARA_ATTACK_OP,
            "p2_b1_w02_version": 1,
            "player": item.controller,
            "defending_player": defending_player,
            "source_ref": source_ref,
            "source_object_id": item.source_object_id,
            "source_logical_object_id": source_logical,
        }
    )
    return bound


@dataclass(frozen=True, slots=True)
class ZaraSneakAttackEntryIntent:
    """Move a chosen creature card from defending player's hand tapped and attacking."""

    actor: str
    stack_ref: str
    defending_player: str
    card_ref: str
    card_object_id: str
    expected_logical_object_id: str
    defender_ref: str
    defender_logical_object_id: str | None
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        required = (
            self.actor,
            self.stack_ref,
            self.defending_player,
            self.card_ref,
            self.card_object_id,
            self.expected_logical_object_id,
            self.defender_ref,
            self.reason,
        )
        if any(type(v) is not str or not v for v in required):
            raise SemanticNodeError("Zara sneak-attack entry intent requires nonempty identities")
        if self.defender_logical_object_id is not None and (
            type(self.defender_logical_object_id) is not str or not self.defender_logical_object_id
        ):
            raise SemanticNodeError("Zara defender_logical_object_id must be a nonempty string or None")
        if self.source_object_id is not None and (
            type(self.source_object_id) is not str or not self.source_object_id
        ):
            raise SemanticNodeError("Zara source_object_id must be a nonempty string or None")
        if self.source_logical_object_id is not None and (
            type(self.source_logical_object_id) is not str or not self.source_logical_object_id
        ):
            raise SemanticNodeError("Zara source_logical_object_id must be a nonempty string or None")


@dataclass(frozen=True, slots=True)
class ZaraDelayedReturnIntent:
    """Return the creature put onto the battlefield by Zara to its owner's hand."""

    actor: str
    stack_ref: str
    card_object_id: str
    expected_logical_object_id: str
    owner: str
    reason: str

    def __post_init__(self) -> None:
        required = (
            self.actor,
            self.stack_ref,
            self.card_object_id,
            self.expected_logical_object_id,
            self.owner,
            self.reason,
        )
        if any(type(v) is not str or not v for v in required):
            raise SemanticNodeError("Zara delayed return intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class ZaraDelayedReturnHandler:
    """Lower Zara's delayed next-end-step return trigger effect."""

    operation: str = ZARA_RETURN_OP
    handler_id: str = ZARA_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.delayed_return"
    rule_references: tuple[str, ...] = ("400.7", "603.7", "800.4a")
    capability_dependencies: tuple[str, ...] = ZARA_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Zara delayed return requires a resolving stack trigger")
        actor = effect.get("player") or context.actor
        card_object_id = effect.get("card_object_id")
        expected_logical = effect.get("expected_logical_object_id")
        owner = effect.get("owner")
        if any(type(v) is not str or not v for v in (actor, card_object_id, expected_logical, owner)):
            raise SemanticNodeError("Zara delayed return effect is missing required identity fields")
        intent = ZaraDelayedReturnIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            card_object_id=card_object_id,
            expected_logical_object_id=expected_logical,
            owner=owner,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _is_creature_card(sink: Any, card: Any) -> bool:
    data = sink._effective_card_data(card)
    card_types, _, _ = sink._type_parts(str(data.get("type_line") or ""))
    return "creature" in {str(t).casefold() for t in card_types}


def _is_planeswalker_permanent(sink: Any, card: Any) -> bool:
    data = sink._effective_card_data(card)
    card_types, _, _ = sink._type_parts(str(data.get("type_line") or ""))
    return "planeswalker" in {str(t).casefold() for t in card_types}


def _schedule_zara_delayed_return(
    sink: Any,
    *,
    actor: str,
    moved_card: Any,
    source_object_id: str | None,
    source_logical_object_id: str | None,
) -> str:
    """Schedule Zara's one-shot delayed return trigger for the beginning of the next end step."""
    from ..delayed_object_model import OBJECT_TIMINGS
    from ..trigger_processing import schedule_delayed_trigger

    delayed = schedule_delayed_trigger(
        sink,
        controller=actor,
        label="Zara, Renegade Recruiter — return creature to owner's hand",
        event_kind="step.begin",
        condition=OBJECT_TIMINGS["next_end_step"],
        stack_template={
            "label": "Zara, Renegade Recruiter — return creature to owner's hand",
            "context": {
                "dynamic_effects": [
                    {
                        "op": ZARA_RETURN_OP,
                        "p2_b1_w02_version": 1,
                        "player": actor,
                        "card_object_id": moved_card.object_id,
                        "expected_logical_object_id": moved_card.logical_object_id,
                        "owner": moved_card.owner,
                    }
                ]
            },
        },
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        referred_object_ids=(moved_card.object_id,),
        once=True,
    )
    return delayed.ref


def execute_zara_sneak_attack_entry_intent(
    sink: Any,
    intent: ZaraSneakAttackEntryIntent,
) -> dict[str, Any]:
    """Execute Zara's creature entry from defending player's hand tapped and attacking."""
    from ..rules.attacking_card_entry import AttackingEntryRecipient, is_attacking_player
    from ..team import TeamLedger
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Zara sneak-attack entry requires its current resolving stack trigger")

    if intent.defending_player not in sink.active_seats:
        return {"entered_ref": None, "delayed_trigger_ref": None, "attacking_target": None}
    ledger = TeamLedger.read(sink.state)
    if not ledger.are_opponents(intent.actor, intent.defending_player):
        return {"entered_ref": None, "delayed_trigger_ref": None, "attacking_target": None}

    card = sink.state.cards.get(intent.card_object_id)
    if (
        card is None
        or card.zone != "hand"
        or card.owner != intent.defending_player
        or card.logical_object_id != intent.expected_logical_object_id
        or not _is_creature_card(sink, card)
    ):
        return {"entered_ref": None, "delayed_trigger_ref": None, "attacking_target": None}

    # Resolve the attacking recipient (defending player or a planeswalker they control).
    recipient_ref = intent.defending_player
    recipient_logical: str | None = None
    if intent.defender_logical_object_id is not None:
        pw = sink._resolve_object(intent.actor, intent.defender_ref, zones={"battlefield"})
        if (
            pw is not None
            and pw.zone == "battlefield"
            and not pw.phased_out
            and pw.controller == intent.defending_player
            and pw.logical_object_id == intent.defender_logical_object_id
            and _is_planeswalker_permanent(sink, pw)
        ):
            recipient_ref = pw.ref
            recipient_logical = pw.logical_object_id

    attacking_entries = None
    if is_attacking_player(sink, intent.actor):
        attacking_entries = {
            card.object_id: AttackingEntryRecipient(recipient_ref, recipient_logical)
        }

    moved = ZoneTransitionOwner(sink).move_cards_simultaneously(
        ((card.object_id, "battlefield"),),
        reason=intent.reason,
        log=True,
        tapped=True,
        destination_controllers={card.object_id: intent.actor},
        putting_players={card.object_id: intent.actor},
        attacking_entries=attacking_entries,
    )
    moved_card = moved[0] if moved else sink.state.cards.get(card.object_id)
    if moved_card is None or moved_card.zone != "battlefield":
        return {"entered_ref": None, "delayed_trigger_ref": None, "attacking_target": None}

    delayed_ref = _schedule_zara_delayed_return(
        sink,
        actor=intent.actor,
        moved_card=moved_card,
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
    )

    return {
        "entered_ref": moved_card.ref,
        "entered_object_id": moved_card.object_id,
        "entered_logical_object_id": moved_card.logical_object_id,
        "delayed_trigger_ref": delayed_ref,
        "attacking_target": recipient_ref if attacking_entries is not None else None,
    }


def execute_zara_delayed_return_intent(
    sink: Any,
    intent: ZaraDelayedReturnIntent,
) -> dict[str, Any]:
    """Execute Zara's delayed next-end-step return to owner's hand (Rulings 65048-65049)."""
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Zara delayed return requires its current resolving stack trigger")

    # Ruling 65049: If owner or controller left the game, the card already left / was exiled.
    if intent.owner not in sink.active_seats:
        return {"returned_ref": None, "action": "leave_game_with_owner"}
    if intent.actor not in sink.active_seats:
        return {"returned_ref": None, "action": "controller_left_game"}

    card = sink.state.cards.get(intent.card_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        # Ruling 65048: If it left the battlefield (or changed incarnation via blink), do nothing.
        return {"returned_ref": None, "action": "no_op_left_battlefield"}

    moved = ZoneTransitionOwner(sink).move_cards_simultaneously(
        ((card.object_id, "hand"),),
        reason=intent.reason,
        log=True,
    )
    moved_card = moved[0] if moved else sink.state.cards.get(card.object_id)
    if moved_card is not None and moved_card.zone == "hand":
        return {"returned_ref": moved_card.ref, "action": "return_to_owner_hand"}
    return {"returned_ref": None, "action": "no_op_move_blocked"}


DEFENDING_HAND_SNEAK_ATTACK_INTENT_TYPES = (
    ZaraSneakAttackEntryIntent,
    ZaraDelayedReturnIntent,
)

DEFENDING_HAND_SNEAK_ATTACK_HANDLERS = (
    ZaraDelayedReturnHandler(),
)


def execute_defending_hand_sneak_attack_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ZaraSneakAttackEntryIntent):
        return intent.actor, execute_zara_sneak_attack_entry_intent(sink, intent)
    if isinstance(intent, ZaraDelayedReturnIntent):
        return intent.actor, execute_zara_delayed_return_intent(sink, intent)
    raise TypeError(f"Unsupported defending-hand sneak-attack intent {type(intent).__name__}")


__all__ = [
    "CAP_ZARA_RENEGADE_RECRUITER",
    "DEFENDING_HAND_SNEAK_ATTACK_HANDLERS",
    "DEFENDING_HAND_SNEAK_ATTACK_INTENT_TYPES",
    "ZARA_ATTACK_HANDLER_ID",
    "ZARA_ATTACK_OP",
    "ZARA_RECIPIENT_HANDLER_ID",
    "ZARA_RECIPIENT_OP",
    "ZARA_RETURN_HANDLER_ID",
    "ZARA_RETURN_OP",
    "ZARA_RUNTIME_DEPS",
    "ZaraDelayedReturnHandler",
    "ZaraDelayedReturnIntent",
    "ZaraSneakAttackEntryIntent",
    "bind_zara_attack_trigger",
    "execute_defending_hand_sneak_attack_intent",
    "execute_zara_delayed_return_intent",
    "execute_zara_sneak_attack_entry_intent",
]
