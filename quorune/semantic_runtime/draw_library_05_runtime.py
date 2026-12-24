"""Consolidated P2 Stage B runtime module: draw_library_05_runtime.

Bundles: p2_b2_37_runtime, p2_b3_14_runtime
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..entity_models import StackItem
from ..ring_state import commit_ring_bearer_choice, prepare_ring_temptation
from ..ring_model import RING_TEMPTED_EVENT, RingBearerChoicePlan
from ..rules.p2_common import non_empty_str
from ..trigger_batches import create_pending_trigger_batch
from .semantic_runtime_helpers_01 import shared_card_record_3a375d06 as _card_record
from .semantic_runtime_helpers_02 import shared_find_card_by_ref_0d9f2447 as _find_card_by_ref


# === p2_b2_37_runtime ===
# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

SHUTTLE_NAME = "Midnight Crusader Shuttle"
SHUTTLE_ORACLE_ID = "22fa2860-d746-4429-b7e3-3403bef27f7b"
SHUTTLE_CHOICE_OP = "p2_b2_37_midnight_crusader_shuttle_villainous"
SHUTTLE_APPLY_OP = "p2_b2_37_midnight_crusader_shuttle_apply"
SHUTTLE_HANDLER_ID = "choice.p2-b2-37.midnight-crusader-shuttle.v1"
SHUTTLE_APPLY_HANDLER_ID = "trigger.p2-b2-37.midnight-crusader-shuttle-apply.v1"
SHUTTLE_CAPABILITY = "trigger.attack.villainous_choice_sac_or_steal_attacking"
SHUTTLE_TEMPLATE_ID = "p2-b2-37-midnight-crusader-shuttle-v1"
SHUTTLE_DEPS: tuple[str, ...] = (
    "activation.crew.fixed_power",
    "trigger.placement.apnap",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
)

DONT_BLINK_NAME = "Don't Blink"
DONT_BLINK_ORACLE_ID = "5733c3fb-c533-456c-b30e-5d2b9e206b6b"
DONT_BLINK_OP = "p2_b2_38_dont_blink_replacement"
DONT_BLINK_HANDLER_ID = "spell.p2-b2-38.dont-blink-replacement.v1"
DONT_BLINK_CAPABILITY = "spell.replacement.exile_entry_shuffle_until_eot"
DONT_BLINK_TEMPLATE_ID = "p2-b2-38-dont-blink-v1"
DONT_BLINK_DEPS: tuple[str, ...] = (
    "activation.cycling.hand",
    "zone.draw.library_to_hand",
    "zone.change.destination_replacement",
    "library.shuffle.fixed_controller",
)

DONT_BLINK_SHIELD_KEY = "p2_b2_38_dont_blink_turn_shields"

P2_B2_37_OPS = frozenset({
    SHUTTLE_CHOICE_OP,
    SHUTTLE_APPLY_OP,
    DONT_BLINK_OP,
})

P2_B2_37_CAPABILITIES: tuple[str, ...] = (
    SHUTTLE_CAPABILITY,
    DONT_BLINK_CAPABILITY,
)

P2_B2_37_ORACLE_IDS: dict[str, str] = {
    SHUTTLE_NAME: SHUTTLE_ORACLE_ID,
    DONT_BLINK_NAME: DONT_BLINK_ORACLE_ID,
}

OPTION_SACRIFICE = "sacrifice_creature"
OPTION_GAIN_CONTROL = "gain_control_attacking"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _card_by_ref(sink: Any, ref: str) -> Any | None:
    for card in sink.state.cards.values():
        if card.ref == ref:
            return card
    return sink.state.cards.get(ref)


def _is_creature_on_battlefield(sink: Any, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    types_set: set[str] = set()
    if hasattr(sink, "_effective_type_parts"):
        primaries, *_ = sink._effective_type_parts(card)
        types_set.update(str(t).casefold() for t in primaries)
    else:
        parsed = type_parts(getattr(card, "type_line", "") or "")
        if parsed:
            types_set.update(str(t).casefold() for t in parsed[0])
    return "creature" in types_set


def _is_creature_card_type(card: Any, sink: Any = None) -> bool:
    raw_type_line = getattr(card, "type_line", "") or ""
    if not raw_type_line and sink is not None and hasattr(sink, "card_db"):
        rec = sink.card_db.get_by_oracle_id(getattr(card, "oracle_id", ""))
        if rec is not None:
            raw_type_line = getattr(rec, "type_line", "") or ""
    if not raw_type_line:
        raw_types = getattr(card, "types", ()) or ()
        return any(str(t).casefold() == "creature" for t in raw_types)
    parsed = type_parts(raw_type_line)
    if parsed:
        return any(str(t).casefold() == "creature" for t in parsed[0])
    return "creature" in raw_type_line.casefold()


def _current_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    allowed_kinds: frozenset[str],
) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.kind not in allowed_kinds
    ):
        raise SemanticNodeError(f"Expected resolving stack item {stack_ref!r} for actor {actor!r}")
    return item


def _resolve_defending_player(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> str:
    explicit = raw_effect.get("defending_player") or raw_effect.get("_defending_player")
    if isinstance(explicit, str) and explicit:
        return explicit
    source_oid = getattr(item, "source_object_id", None)
    if source_oid and hasattr(host, "state"):
        combat = getattr(host.state, "combat", None)
        if combat is not None:
            ctx = getattr(combat, "attack_target_context", {}).get(source_oid)
            if isinstance(ctx, Mapping) and ctx.get("defending_player"):
                return str(ctx["defending_player"])
            target = getattr(combat, "attackers", {}).get(source_oid)
            if isinstance(target, str) and target in host.state.players:
                return target
    # Fallback to trigger payload if present
    event_data = getattr(item, "event_data", None) or {}
    if isinstance(event_data, Mapping) and event_data.get("defending_player"):
        return str(event_data["defending_player"])
    return ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MidnightCrusaderShuttleIntent:
    """Atomic execution intent for Midnight Crusader Shuttle's villainous choice."""

    actor: str
    stack_ref: str
    defending_player: str
    choice: str
    selected_ref: str = ""
    selected_logical_id: str = ""
    source_object_id: str = ""
    source_logical_object_id: str = ""
    reason: str = SHUTTLE_NAME


@dataclass(frozen=True, slots=True)
class DontBlinkReplacementIntent:
    """Atomic execution intent for Don't Blink's turn-scoped entry replacement."""

    actor: str
    stack_ref: str
    source_object_id: str = ""
    source_logical_object_id: str = ""
    reason: str = DONT_BLINK_NAME


P2_B2_37_INTENT_TYPES = (
    MidnightCrusaderShuttleIntent,
    DontBlinkReplacementIntent,
)


# ---------------------------------------------------------------------------
# Effect binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_37_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_37_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("controller") or "")
    source_oid = str(getattr(item, "source_object_id", None) or raw_effect.get("source_object_id") or "")
    source_logical = ""
    if source_oid and hasattr(host, "state"):
        src_card = host.state.cards.get(source_oid)
        if src_card is not None:
            source_logical = str(getattr(src_card, "logical_object_id", "") or "")
    if not source_logical:
        source_logical = str(raw_effect.get("source_logical_object_id") or "")
    stack_ref = str(getattr(item, "ref", "") or raw_effect.get("stack_ref") or "")

    if op == SHUTTLE_CHOICE_OP:
        defending = _resolve_defending_player(host, item, raw_effect)
        return {
            **dict(raw_effect),
            "controller": controller,
            "stack_ref": stack_ref,
            "defending_player": defending,
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
        }
    if op == DONT_BLINK_OP:
        return {
            **dict(raw_effect),
            "_controller": controller,
            "_stack_ref": stack_ref,
            "_source_object_id": source_oid,
            "_source_logical_object_id": source_logical,
        }
    return dict(raw_effect)


# ---------------------------------------------------------------------------
# Runtime handlers (registered in semantic_runtime/__init__.py)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MidnightCrusaderShuttleApplyHandler:
    operation: str = SHUTTLE_APPLY_OP
    handler_id: str = SHUTTLE_APPLY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.villainous_choice"
    rule_references: tuple[str, ...] = ("508.4", "508.4c", "603.2", "608.2b", "701.17a", "701.55a", "701.55b")
    capability_dependencies: tuple[str, ...] = SHUTTLE_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        stack_ref = str(effect.get("stack_ref") or (context.source.stack_ref if context.source else "") or "")
        controller = str(effect.get("controller") or context.actor)
        defending = str(effect.get("defending_player") or "")
        choice = str(effect.get("choice") or "")
        if choice not in (OPTION_SACRIFICE, OPTION_GAIN_CONTROL):
            raise SemanticNodeError(f"Invalid Midnight Crusader Shuttle villainous choice: {choice!r}")
        intent = MidnightCrusaderShuttleIntent(
            actor=controller,
            stack_ref=stack_ref,
            defending_player=defending,
            choice=choice,
            selected_ref=str(effect.get("selected_ref") or ""),
            selected_logical_id=str(effect.get("selected_logical_id") or ""),
            source_object_id=str(effect.get("source_object_id") or ""),
            source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
            reason=context.default_reason or SHUTTLE_NAME,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class DontBlinkReplacementHandler:
    operation: str = DONT_BLINK_OP
    handler_id: str = DONT_BLINK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.replacement.exile_entry_shuffle"
    rule_references: tuple[str, ...] = ("614.1", "614.12", "701.20a", "702.29a")
    capability_dependencies: tuple[str, ...] = DONT_BLINK_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        stack_ref = str(effect.get("_stack_ref") or (context.source.stack_ref if context.source else "") or "")
        controller = str(effect.get("_controller") or context.actor)
        if not stack_ref:
            raise SemanticNodeError("Don't Blink requires a resolving stack item")
        intent = DontBlinkReplacementIntent(
            actor=controller,
            stack_ref=stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            reason=context.default_reason or DONT_BLINK_NAME,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


P2_B2_37_HANDLERS = (
    MidnightCrusaderShuttleApplyHandler(),
    DontBlinkReplacementHandler(),
)


# ---------------------------------------------------------------------------
# Intent executors (invoked from creation_execution.py)
# ---------------------------------------------------------------------------


def execute_p2_b2_37_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MidnightCrusaderShuttleIntent):
        return intent.actor, _execute_midnight_crusader_shuttle(sink, intent)
    if isinstance(intent, DontBlinkReplacementIntent):
        return intent.actor, _execute_dont_blink_replacement(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-37 intent: {type(intent).__name__}")


def _execute_midnight_crusader_shuttle(sink: Any, intent: MidnightCrusaderShuttleIntent) -> dict[str, Any]:
    """Execute the resolved Midnight Crusader Shuttle villainous choice.

    CR 701.55a/701.55b (Ruling 2023-10-13):
    - Option ``sacrifice_creature``: defending player sacrifices the chosen creature they control.
    - Option ``gain_control_attacking``: trigger controller gains control of the chosen creature
      defending player controls until end of turn, taps it, and it's attacking defending player
      (CR 508.4 — NOT declared as an attacker, so attack triggers do not fire and restrictions
      such as defender are ignored).
    - If defending player controls no creatures, the choice resolves as a legal no-op.
    """
    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"triggered_ability", "triggered_ability_copy"}),
    )

    if not intent.selected_ref:
        sink._log(
            intent.actor,
            "midnight_crusader_shuttle.noop",
            f"Defending player {intent.defending_player} chose {intent.choice} with no creature available.",
            {"defending_player": intent.defending_player, "choice": intent.choice},
            importance=1,
            changed_objects=[],
        )
        return {
            "choice": intent.choice,
            "defending_player": intent.defending_player,
            "affected": None,
            "noop": True,
        }

    card = _card_by_ref(sink, intent.selected_ref)
    if (
        card is None
        or not _is_creature_on_battlefield(sink, card)
        or (intent.selected_logical_id and card.logical_object_id != intent.selected_logical_id)
        or card.controller != intent.defending_player
    ):
        return {
            "choice": intent.choice,
            "defending_player": intent.defending_player,
            "affected": None,
            "noop": True,
            "reason": "chosen_creature_unavailable",
        }

    if intent.choice == OPTION_SACRIFICE:
        from ..zone_transitions import ZoneTransitionOwner
        from ..zone_trigger_events import ZoneTransitionKind

        owner = card.owner
        ZoneTransitionOwner(sink).move_card(
            card.object_id,
            "graveyard",
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sink._log(
            intent.defending_player,
            "midnight_crusader_shuttle.sacrifice",
            f"{intent.defending_player} sacrificed {card.ref}.",
            {
                "defending_player": intent.defending_player,
                "sacrificed": card.ref,
                "owner": owner,
            },
            importance=1,
            changed_objects=[card.ref],
        )
        return {
            "choice": intent.choice,
            "defending_player": intent.defending_player,
            "sacrificed": card.ref,
            "affected": card.ref,
            "noop": False,
        }

    # OPTION_GAIN_CONTROL: gain control until EOT, tap it, and it's attacking defending player.
    from ..combat_relationship_state import AttackDeclarationAssignment, _write_attack
    from ..continuous_effect_model import ContinuousEffectDuration
    from ..continuous_effect_state import ResolutionEffectSource
    from ..control_effects import gain_control_of_refs

    source_oid = intent.source_object_id or None
    source_logical = intent.source_logical_object_id or None
    if source_oid and not source_logical:
        src_card = sink.state.cards.get(source_oid)
        if src_card is not None:
            source_logical = str(getattr(src_card, "logical_object_id", "") or "") or None
    source = ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_logical,
        stack_ref=intent.stack_ref,
    )
    gain_control_of_refs(
        sink,
        actor=intent.actor,
        object_refs=(card.ref,),
        controller=intent.actor,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        source=source,
        reason=intent.reason,
    )
    card.tapped = True
    assignment = AttackDeclarationAssignment(
        attacker_object_id=card.object_id,
        target=intent.defending_player,
        target_kind="player",
        defending_player=intent.defending_player,
        target_logical_object_id=None,
    )
    _write_attack(sink.state.combat, sink.state.cards, assignment)

    sink._log(
        intent.actor,
        "midnight_crusader_shuttle.steal_attacking",
        f"{intent.actor} gained control of {card.ref} until end of turn, tapped it, attacking {intent.defending_player}.",
        {
            "defending_player": intent.defending_player,
            "stolen": card.ref,
            "new_controller": intent.actor,
            "tapped": True,
            "attacking": intent.defending_player,
            "declared_attacker": False,
        },
        importance=1,
        changed_objects=[card.ref],
    )
    return {
        "choice": intent.choice,
        "defending_player": intent.defending_player,
        "stolen": card.ref,
        "affected": card.ref,
        "tapped": True,
        "attacking": intent.defending_player,
        "declared_attacker": False,
        "noop": False,
    }


def _execute_dont_blink_replacement(sink: Any, intent: DontBlinkReplacementIntent) -> dict[str, Any]:
    """Register Don't Blink's until-end-of-turn entry replacement shield."""
    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"spell", "spell_copy"}),
    )
    current_turn = int(getattr(sink.state, "turn_sequence", 0))
    entry = {
        "kind": DONT_BLINK_SHIELD_KEY,
        "turn": current_turn,
        "controller": intent.actor,
        "stack_ref": intent.stack_ref,
        "source_object_id": intent.source_object_id,
        "source_logical_object_id": intent.source_logical_object_id,
    }
    sink.state.annotations.append(entry)
    sink._log(
        intent.actor,
        "dont_blink.shield_active",
        "Until end of turn, creatures entering from exile or cast from exile are shuffled into their owners' libraries instead.",
        {"turn": current_turn, "controller": intent.actor, "stack_ref": intent.stack_ref},
        importance=1,
        changed_objects=[],
    )
    return {"active": True, "turn": current_turn, "controller": intent.actor}


# ---------------------------------------------------------------------------
# Don't Blink live entry replacement helpers (CR 614.1, 614.12, 701.20a)
# ---------------------------------------------------------------------------


def dont_blink_active_for_turn(state: Any) -> bool:
    """Return True if at least one Don't Blink replacement shield is active this turn."""
    annotations = getattr(state, "annotations", None)
    if not annotations:
        return False
    current_turn = int(getattr(state, "turn_sequence", 0))
    return any(
        isinstance(entry, Mapping)
        and entry.get("kind") == DONT_BLINK_SHIELD_KEY
        and int(entry.get("turn", -1)) == current_turn
        for entry in annotations
    )


def apply_dont_blink_entry_replacement(
    sink: Any,
    cards: Sequence[Any],
    *,
    from_exile: bool = False,
    cast_from_exile: bool = False,
    reason: str = DONT_BLINK_NAME,
) -> dict[str, Any]:
    """Apply Don't Blink replacement to one or more creatures attempting to enter the battlefield.

    Returns a summary mapping:
    - ``replaced``: tuple of card refs shuffled into owners' libraries instead of entering.
    - ``passed``: tuple of card refs unaffected (not creatures, not from exile/cast from exile,
      or shield not active this turn).
    - ``shuffled_owners``: tuple of owners whose libraries were shuffled.
    """
    if not cards:
        return {"replaced": (), "passed": (), "shuffled_owners": ()}
    if not (from_exile or cast_from_exile) or not dont_blink_active_for_turn(sink.state):
        return {
            "replaced": (),
            "passed": tuple(getattr(c, "ref", str(c)) for c in cards),
            "shuffled_owners": (),
        }

    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    owner_tx = ZoneTransitionOwner(sink)
    replaced_refs: list[str] = []
    passed_refs: list[str] = []
    owners_to_shuffle: set[str] = set()

    for item in cards:
        card = _card_by_ref(sink, item.ref if hasattr(item, "ref") else str(item))
        if card is None:
            continue
        if not _is_creature_card_type(card, sink):
            passed_refs.append(card.ref)
            continue
        owner_tx.move_card(
            card.object_id,
            "library",
            reason=reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        replaced_refs.append(card.ref)
        owners_to_shuffle.add(str(card.owner))

    shuffled_owners = tuple(sorted(owners_to_shuffle))
    for owner in shuffled_owners:
        sink.shuffle_library(owner, reason=reason)

    if replaced_refs:
        sink._log(
            shuffled_owners[0] if shuffled_owners else "",
            "dont_blink.replaced_entry",
            f"Don't Blink replaced {len(replaced_refs)} creature entry/entries; shuffled into owners' libraries.",
            {
                "replaced": replaced_refs,
                "shuffled_owners": list(shuffled_owners),
                "from_exile": bool(from_exile),
                "cast_from_exile": bool(cast_from_exile),
            },
            importance=1,
            changed_objects=replaced_refs,
        )

    return {
        "replaced": tuple(replaced_refs),
        "passed": tuple(passed_refs),
        "shuffled_owners": shuffled_owners,
    }


# === p2_b3_14_runtime ===
# ---------------------------------------------------------------------------
# Card, oracle, template, op, handler, and capability constants
# ---------------------------------------------------------------------------

GALADRIEL_NAME = "Galadriel, Elven-Queen"
GALADRIEL_ORACLE_ID = "b97a11c2-7119-4399-9565-bf69520d3988"
GALADRIEL_TEMPLATE_ID = "p2-b3-14-galadriel-will-of-the-council-v1"
GALADRIEL_OP = "p2_b3_14_galadriel_vote"
GALADRIEL_HANDLER_ID = "choice.p2-b3-14.galadriel-will-of-the-council.v1"
GALADRIEL_CAPABILITY = "trigger.beginning_of_combat.galadriel_will_of_the_council"
GALADRIEL_DEPS: tuple[str, ...] = (
    "designation.ring.temptation",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)
GALADRIEL_VOTE_OPTIONS: tuple[str, str] = ("dominion", "guidance")

GANDALF_NAME = "Gandalf, Westward Voyager"
GANDALF_ORACLE_ID = "4563ae4b-6226-4cc9-abde-582d0ab83433"
GANDALF_TEMPLATE_ID = "p2-b3-14-gandalf-westward-voyager-v1"
GANDALF_OP = "p2_b3_14_gandalf_reveal_copy"
GANDALF_HANDLER_ID = "trigger.p2-b3-14.gandalf-westward-voyager.v1"
GANDALF_CAPABILITY = "trigger.cast.gandalf_reveal_shared_type_copy"
GANDALF_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)

P2_B3_14_OPS: frozenset[str] = frozenset({
    GALADRIEL_OP,
    GANDALF_OP,
})

P2_B3_14_CAPABILITIES: tuple[str, ...] = (
    GALADRIEL_CAPABILITY,
    GANDALF_CAPABILITY,
)

P2_B3_14_ORACLE_IDS: dict[str, str] = {
    GALADRIEL_NAME: GALADRIEL_ORACLE_ID,
    GANDALF_NAME: GANDALF_ORACLE_ID,
}

_PERMANENT_CARD_TYPES: frozenset[str] = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})


# ---------------------------------------------------------------------------
# Pure rules helpers (shared between runtime, choices, and tests)
# ---------------------------------------------------------------------------




def card_type_line(card: Any, card_db: Any = None) -> str:
    """Resolve a card's type line from catalog or annotations (no ``CardInstance.type_line``)."""
    rec = _card_record(card_db, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("type_line"):
        return str(ann["type_line"])
    return ""


def card_types_from_type_line(type_line: str) -> frozenset[str]:
    """Return lowercase CR 300.1 card types using ``type_parts(tl) -> (types, subtypes, supertypes)``."""
    if not type_line:
        return frozenset()
    try:
        types, _subtypes, _supertypes = type_parts(type_line)
        return frozenset(str(t).casefold() for t in types)
    except Exception:
        return frozenset()


def card_subtypes_from_type_line(type_line: str) -> frozenset[str]:
    """Return lowercase subtypes using ``type_parts(tl) -> (types, subtypes, supertypes)``."""
    if not type_line:
        return frozenset()
    try:
        _types, subtypes, _supertypes = type_parts(type_line)
        return frozenset(str(s).casefold() for s in subtypes)
    except Exception:
        return frozenset()


def is_elf_type_line(type_line: str) -> bool:
    """Return True if the type line includes the Elf subtype."""
    return "elf" in card_subtypes_from_type_line(type_line)


def is_permanent_card_types(types: frozenset[str]) -> bool:
    """Return True if the card type set includes a permanent card type."""
    return bool(types & _PERMANENT_CARD_TYPES)


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return active seats rotated so ``active_seat`` is first."""
    seat_tuple = tuple(seats)
    if not seat_tuple:
        return ()
    if active_seat not in seat_tuple:
        return seat_tuple
    idx = seat_tuple.index(active_seat)
    return seat_tuple[idx:] + seat_tuple[:idx]


def tally_galadriel_votes(ballots: Sequence[tuple[str, str]]) -> dict[str, int]:
    """Count ``dominion`` and ``guidance`` votes from ordered ``(seat, choice)`` pairs."""
    counts = {"dominion": 0, "guidance": 0}
    for _seat, choice in ballots:
        key = str(choice).casefold()
        if key not in counts:
            raise ValueError(f"Invalid Galadriel vote choice: {choice!r}")
        counts[key] += 1
    return counts


def galadriel_outcome(ballots: Sequence[tuple[str, str]]) -> str:
    """Return ``'dominion'`` iff dominion strictly leads; otherwise ``'guidance'`` (ties draw)."""
    counts = tally_galadriel_votes(ballots)
    return "dominion" if counts["dominion"] > counts["guidance"] else "guidance"


def _active_seats(state: Any) -> tuple[str, ...]:
    seats = tuple(getattr(state, "turn_order", ())) or tuple(state.players.keys())
    return tuple(s for s in seats if s in state.players and not getattr(state.players[s], "lost", False))


def _elf_entered_this_turn_for(
    state: Any,
    card_db: Any,
    *,
    controller: str,
    exclude_object_id: str | None = None,
) -> bool:
    """Check whether another Elf entered the battlefield under ``controller``'s control this turn.

    Inspects ``state.events`` for ETB records matching the current turn number,
    and also checks permanent annotations stamped with ``entered_turn`` as a
    secondary source of truth for direct state setups.
    """
    current_turn = int(getattr(state, "turn_sequence", 0) or getattr(state, "turn", 0) or 0)
    for ev in reversed(getattr(state, "events", ()) or ()):
        ev_turn = getattr(ev, "turn", None)
        if ev_turn is not None and int(ev_turn) != current_turn:
            continue
        kind = str(getattr(ev, "kind", "") or getattr(ev, "event_type", "") or "").casefold()
        if kind not in {
            "etb",
            "entered_battlefield",
            "permanent.entered",
            "card.entered_battlefield",
            "zone.move",
            "zone_change",
        }:
            continue
        details = getattr(ev, "details", None) or getattr(ev, "payload", None) or {}
        if not isinstance(details, Mapping):
            continue
        if kind in {"zone.move", "zone_change"}:
            to_zone = str(details.get("to_zone") or details.get("destination") or "").casefold()
            if to_zone != "battlefield":
                continue
        ev_controller = str(
            details.get("controller")
            or details.get("player")
            or getattr(ev, "actor", "")
            or ""
        )
        if ev_controller != controller:
            continue
        obj_id = str(details.get("object_id") or details.get("card_object_id") or "")
        if exclude_object_id and obj_id and obj_id == exclude_object_id:
            continue
        tl = str(details.get("type_line") or "")
        if not tl and obj_id and obj_id in state.cards:
            tl = card_type_line(state.cards[obj_id], card_db)
        if is_elf_type_line(tl):
            return True

    # Secondary check: battlefield permanents currently marked with entered_turn == current_turn
    player_state = state.players.get(controller)
    if player_state is not None:
        for oid in player_state.zones.get("battlefield", ()):
            if exclude_object_id and oid == exclude_object_id:
                continue
            card = state.cards.get(oid)
            if card is None:
                continue
            ann = getattr(card, "annotations", None) or {}
            if not isinstance(ann, Mapping):
                continue
            entered_turn = ann.get("entered_turn")
            if entered_turn is not None and int(entered_turn) == current_turn:
                tl = card_type_line(card, card_db)
                if is_elf_type_line(tl):
                    return True
    return False




def _share_card_type(types_a: frozenset[str], types_b: frozenset[str]) -> bool:
    return bool(types_a & types_b)




def _draw_one_card(sink: Any, player: str, *, reason: str) -> str | None:
    """Draw a single card for ``player`` using engine draw if available, else zone move."""
    if hasattr(sink, "draw_cards"):
        try:
            sink.draw_cards(player, 1, reason=reason)
            return None
        except TypeError:
            sink.draw_cards(player, 1)
            return None
    pstate = sink.state.players[player]
    lib = pstate.zones["library"]
    if not lib:
        return None
    oid = lib.pop(0)
    card = sink.state.cards[oid]
    card.zone = "hand"
    pstate.zones["hand"].append(oid)
    known = list(getattr(card, "known_to", ()))
    if player not in known:
        known.append(player)
    card.known_to = known
    return card.ref


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GaladrielVoteNoopIntent:
    """Intervening-if failed at resolution; record skipped vote cleanly."""
    actor: str
    stack_ref: str
    reason: str = GALADRIEL_NAME


@dataclass(frozen=True, slots=True)
class GaladrielDrawIntent:
    """Guidance won or tied: controller draws a card."""
    actor: str
    stack_ref: str
    dominion_votes: int
    guidance_votes: int
    reason: str = GALADRIEL_NAME


@dataclass(frozen=True, slots=True)
class GaladrielDominionCompleteIntent:
    """Dominion won: commit Ring-bearer choice and put a +1/+1 counter on it."""
    actor: str
    stack_ref: str
    plan: RingBearerChoicePlan
    selected_ref: str | None
    dominion_votes: int
    guidance_votes: int
    reason: str = GALADRIEL_NAME


@dataclass(frozen=True, slots=True)
class GandalfRevealCopyIntent:
    """Resolve Gandalf, Westward Voyager's cast trigger."""
    actor: str
    stack_ref: str
    spell_ref: str
    spell_object_id: str
    spell_label: str
    spell_type_line: str
    spell_mana_value: int
    spell_targets: tuple[str, ...]
    spell_card_oracle_id: str | None
    reason: str = GANDALF_NAME


P2_B3_14_INTENT_TYPES = (
    GaladrielVoteNoopIntent,
    GaladrielDrawIntent,
    GaladrielDominionCompleteIntent,
    GandalfRevealCopyIntent,
)


# ---------------------------------------------------------------------------
# Trigger queueing helpers (used by engine / E2E tests)
# ---------------------------------------------------------------------------


def queue_galadriel_beginning_of_combat_trigger(
    sink: Any,
    source_card: Any,
    *,
    active_seat: str | None = None,
) -> StackItem | None:
    """Queue Galadriel, Elven-Queen's beginning-of-combat trigger if intervening-if holds."""
    state = sink.state
    controller = str(source_card.controller)
    turn_player = active_seat or (state.turn_order[state.active_player_idx] if hasattr(state, "active_player_idx") else controller)
    if turn_player != controller:
        return None
    if not _elf_entered_this_turn_for(
        state,
        sink.card_db,
        controller=controller,
        exclude_object_id=source_card.object_id,
    ):
        return None
    seq = len(state.stack) + len(state.events) + 1
    stack_id = f"stk:{seq}"
    item = StackItem(
        stack_id=stack_id,
        ref=f"s:{seq}",
        kind="trigger",
        controller=controller,
        card_object_id=None,
        label=f"{GALADRIEL_NAME} — Will of the council",
        source_object_id=source_card.object_id,
        context={
            "op": GALADRIEL_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "source_object_id": source_card.object_id,
            "source_logical_object_id": getattr(source_card, "logical_object_id", source_card.object_id),
            "source_ref": source_card.ref,
            "template_id": GALADRIEL_TEMPLATE_ID,
        },
    )
    state.stack.append(item)
    return item


def queue_gandalf_cast_trigger(
    sink: Any,
    source_card: Any,
    cast_spell_item: StackItem,
) -> StackItem | None:
    """Queue Gandalf, Westward Voyager's trigger when controller casts MV >= 5 spell."""
    state = sink.state
    controller = str(source_card.controller)
    if str(cast_spell_item.controller) != controller:
        return None
    spell_card = state.cards.get(cast_spell_item.card_object_id) if cast_spell_item.card_object_id else None
    rec = _card_record(sink.card_db, spell_card) if spell_card is not None else None
    mv = int(
        getattr(rec, "mana_value", None)
        or (cast_spell_item.context or {}).get("mana_value", 0)
        or 0
    )
    if mv < 5:
        return None
    tl = card_type_line(spell_card, sink.card_db) if spell_card is not None else str((cast_spell_item.context or {}).get("type_line") or "")
    targets = tuple(str(t) for t in (getattr(cast_spell_item, "targets", ()) or ()))
    seq = len(state.stack) + len(state.events) + 1
    stack_id = f"stk:{seq}"
    item = StackItem(
        stack_id=stack_id,
        ref=f"s:{seq}",
        kind="trigger",
        controller=controller,
        card_object_id=None,
        label=f"{GANDALF_NAME} — reveal top & copy",
        source_object_id=source_card.object_id,
        context={
            "op": GANDALF_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "source_object_id": source_card.object_id,
            "source_logical_object_id": getattr(source_card, "logical_object_id", source_card.object_id),
            "spell_ref": cast_spell_item.ref,
            "spell_object_id": cast_spell_item.card_object_id or "",
            "spell_label": cast_spell_item.label,
            "spell_type_line": tl,
            "spell_mana_value": mv,
            "spell_targets": targets,
            "spell_card_oracle_id": getattr(spell_card, "oracle_id", None) if spell_card is not None else None,
            "template_id": GANDALF_TEMPLATE_ID,
        },
    )
    state.stack.append(item)
    return item


# ---------------------------------------------------------------------------
# Effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_14_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind raw wire-spec effects for ``p2-b3-14`` to concrete runtime payloads."""
    op = str(raw_effect.get("op") or "")
    if op not in P2_B3_14_OPS:
        return None
    controller = non_empty_str(
        raw_effect.get("controller") if raw_effect.get("controller") not in (None, "$controller") else item.controller,
        field="controller",
    )
    ctx = getattr(item, "context", None) or {}
    if op == GALADRIEL_OP:
        return {
            "op": GALADRIEL_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "stack_ref": str(item.ref),
            "source_object_id": str(ctx.get("source_object_id") or getattr(item, "source_object_id", "") or ""),
            "source_logical_object_id": str(
                ctx.get("source_logical_object_id") or getattr(item, "source_logical_object_id", "") or ""
            ),
        }
    if op == GANDALF_OP:
        return {
            "op": GANDALF_OP,
            "p2_b3_14_version": 1,
            "controller": controller,
            "stack_ref": str(item.ref),
            "source_object_id": str(ctx.get("source_object_id") or getattr(item, "source_object_id", "") or ""),
            "source_logical_object_id": str(
                ctx.get("source_logical_object_id") or getattr(item, "source_logical_object_id", "") or ""
            ),
            "spell_ref": str(ctx.get("spell_ref") or ""),
            "spell_object_id": str(ctx.get("spell_object_id") or ""),
            "spell_label": str(ctx.get("spell_label") or ""),
            "spell_type_line": str(ctx.get("spell_type_line") or ""),
            "spell_mana_value": int(ctx.get("spell_mana_value") or 0),
            "spell_targets": tuple(str(t) for t in (ctx.get("spell_targets") or ())),
            "spell_card_oracle_id": ctx.get("spell_card_oracle_id"),
        }
    return None


# ---------------------------------------------------------------------------
# Semantic runtime handler for Gandalf (non-choice trigger)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GandalfWestwardVoyagerHandler:
    family: str = "trigger.cast"
    event: str = "spell.cast"
    operation: str = GANDALF_OP
    handler_id: str = GANDALF_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("601.2", "603.2", "608.2c", "707.10", "707.10f")
    capability_dependencies: tuple[str, ...] = GANDALF_DEPS

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "family": self.family,
            "event": self.event,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def compile(self, effect: Mapping[str, Any], ctx: ReadOnlyHandlerContext) -> IntentPlan:
        controller = non_empty_str(effect.get("controller") or ctx.controller, field="controller")
        stack_ref = non_empty_str(effect.get("stack_ref") or ctx.stack_ref, field="stack_ref")
        return IntentPlan(
            intents=(
                GandalfRevealCopyIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    spell_ref=str(effect.get("spell_ref") or ""),
                    spell_object_id=str(effect.get("spell_object_id") or ""),
                    spell_label=str(effect.get("spell_label") or ""),
                    spell_type_line=str(effect.get("spell_type_line") or ""),
                    spell_mana_value=int(effect.get("spell_mana_value") or 0),
                    spell_targets=tuple(str(t) for t in (effect.get("spell_targets") or ())),
                    spell_card_oracle_id=effect.get("spell_card_oracle_id"),
                    reason=GANDALF_NAME,
                ),
            ),
            summary=f"{GANDALF_NAME}: reveal each opponent's top card and copy if type matches",
        )


P2_B3_14_HANDLERS = (
    GandalfWestwardVoyagerHandler(),
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def execute_p2_b3_14_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    """Execute typed intents for ``Galadriel, Elven-Queen`` and ``Gandalf, Westward Voyager``."""
    if isinstance(intent, GaladrielVoteNoopIntent):
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "galadriel.vote.skipped",
                f"{GALADRIEL_NAME}: intervening-if false on resolution; no vote occurs.",
                {"stack": intent.stack_ref, "reason": intent.reason},
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, {"outcome": "skipped"}

    if isinstance(intent, GaladrielDrawIntent):
        drawn_ref = _draw_one_card(sink, intent.actor, reason=intent.reason)
        details = {
            "stack": intent.stack_ref,
            "outcome": "guidance",
            "dominion_votes": intent.dominion_votes,
            "guidance_votes": intent.guidance_votes,
            "drawn_ref": drawn_ref,
        }
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "galadriel.vote.guidance",
                f"{GALADRIEL_NAME}: guidance wins or ties ({intent.guidance_votes}-{intent.dominion_votes}); drew a card.",
                details,
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, details

    if isinstance(intent, GaladrielDominionCompleteIntent):
        result = commit_ring_bearer_choice(sink, intent.plan, intent.selected_ref)
        chosen = result.chosen_bearer.identity if result.creature_chosen else None
        bearer = result.state.bearer.identity if result.state.bearer is not None else None
        counter_placed = False
        bearer_ref: str | None = None
        if chosen is not None and chosen.object_id in sink.state.cards:
            bearer_card = sink.state.cards[chosen.object_id]
            bearer_card.counters["+1/+1"] = int(bearer_card.counters.get("+1/+1", 0)) + 1
            counter_placed = True
            bearer_ref = bearer_card.ref
        ring_details = {
            "player": intent.actor,
            "emblem": result.state.emblem.object_ref,
            "emblem_object_id": result.state.emblem.object_id,
            "emblem_logical_object_id": result.state.emblem.logical_object_id,
            "temptation_count": result.state.temptation_count,
            "creature_chosen": result.creature_chosen,
            "ring_bearer": bearer.object_ref if bearer is not None else None,
            "ring_bearer_object_id": bearer.object_id if bearer is not None else None,
            "ring_bearer_logical_object_id": bearer.logical_object_id if bearer is not None else None,
            "chosen_bearer": chosen.object_ref if chosen is not None else None,
            "chosen_bearer_object_id": chosen.object_id if chosen is not None else None,
            "chosen_bearer_logical_object_id": chosen.logical_object_id if chosen is not None else None,
            "reason": intent.reason,
        }
        if hasattr(sink, "_dispatch_semantic_event"):
            sink._dispatch_semantic_event(RING_TEMPTED_EVENT, ring_details)
        summary = {
            "stack": intent.stack_ref,
            "outcome": "dominion",
            "dominion_votes": intent.dominion_votes,
            "guidance_votes": intent.guidance_votes,
            "temptation_count": result.state.temptation_count,
            "ring_bearer_ref": bearer_ref,
            "counter_placed": counter_placed,
        }
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "galadriel.vote.dominion",
                f"{GALADRIEL_NAME}: dominion wins ({intent.dominion_votes}-{intent.guidance_votes}); Ring tempts you.",
                summary,
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, summary

    if isinstance(intent, GandalfRevealCopyIntent):
        state = sink.state
        card_db = sink.card_db
        seats = _active_seats(state)
        ordered = apnap_order(seats, intent.actor)
        opponents = tuple(s for s in ordered if s != intent.actor)

        spell_types = card_types_from_type_line(intent.spell_type_line)
        if not spell_types and intent.spell_object_id in state.cards:
            spell_types = card_types_from_type_line(card_type_line(state.cards[intent.spell_object_id], card_db))

        revealed: list[dict[str, Any]] = []
        matched = False
        for opp in opponents:
            pstate = state.players.get(opp)
            if pstate is None:
                continue
            lib = pstate.zones.get("library", [])
            if not lib:
                revealed.append({"seat": opp, "card_ref": None, "types": [], "matched": False})
                continue
            top_oid = lib[0]
            top_card = state.cards[top_oid]
            # Public reveal: update revealed_to and known_to as list[str]
            rev_to = list(getattr(top_card, "revealed_to", ()))
            known_to = list(getattr(top_card, "known_to", ()))
            for s in seats:
                if s not in rev_to:
                    rev_to.append(s)
                if s not in known_to:
                    known_to.append(s)
            top_card.revealed_to = rev_to
            top_card.known_to = known_to

            top_tl = card_type_line(top_card, card_db)
            top_types = card_types_from_type_line(top_tl)
            shares = _share_card_type(spell_types, top_types)
            if shares:
                matched = True
            revealed.append({
                "seat": opp,
                "card_ref": top_card.ref,
                "types": sorted(top_types),
                "matched": shares,
            })

        copied_ref: str | None = None
        if matched:
            # Copy the spell ONCE regardless of how many opponents matched (Scryfall #22028)
            is_permanent = is_permanent_card_types(spell_types)
            seq = len(state.stack) + len(state.events) + 1
            stack_id = f"stk:{seq}"
            copied_ref = f"s:{seq}"
            copy_item = StackItem(
                stack_id=stack_id,
                ref=copied_ref,
                kind="spell_copy",
                controller=intent.actor,
                card_object_id=None,
                label=f"{intent.spell_label or 'Spell'} (copy)",
                targets=list(intent.spell_targets),
                context={
                    "is_copy": True,
                    "becomes_token_on_resolve": is_permanent,
                    "copied_from_spell_ref": intent.spell_ref,
                    "copied_from_object_id": intent.spell_object_id,
                    "copied_oracle_id": intent.spell_card_oracle_id,
                    "spell_type_line": intent.spell_type_line,
                    "mana_value": intent.spell_mana_value,
                    "may_choose_new_targets": True,
                    "created_by": GANDALF_NAME,
                },
            )
            state.stack.append(copy_item)
            for opp in opponents:
                _draw_one_card(sink, opp, reason=intent.reason)
            details = {
                "stack": intent.stack_ref,
                "matched": True,
                "copied_ref": copied_ref,
                "becomes_token_on_resolve": is_permanent,
                "opponents_drew": list(opponents),
                "revealed": revealed,
            }
            if hasattr(sink, "_log"):
                sink._log(
                    intent.actor,
                    "gandalf.reveal.matched_copy",
                    f"{GANDALF_NAME}: shared card type revealed; copied spell and each opponent drew a card.",
                    details,
                    importance=1,
                    changed_players=list(seats),
                )
            return intent.actor, details

        # Otherwise: controller draws a card
        drawn_ref = _draw_one_card(sink, intent.actor, reason=intent.reason)
        details = {
            "stack": intent.stack_ref,
            "matched": False,
            "copied_ref": None,
            "drawn_ref": drawn_ref,
            "revealed": revealed,
        }
        if hasattr(sink, "_log"):
            sink._log(
                intent.actor,
                "gandalf.reveal.no_match_draw",
                f"{GANDALF_NAME}: no shared card type revealed; controller drew a card.",
                details,
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, details

    raise SemanticNodeError(f"Unsupported p2-b3-14 intent: {type(intent).__name__}")


__all__ = [
    "DONT_BLINK_CAPABILITY",
    "DONT_BLINK_DEPS",
    "DONT_BLINK_HANDLER_ID",
    "DONT_BLINK_NAME",
    "DONT_BLINK_OP",
    "DONT_BLINK_ORACLE_ID",
    "DONT_BLINK_SHIELD_KEY",
    "DONT_BLINK_TEMPLATE_ID",
    "DontBlinkReplacementHandler",
    "DontBlinkReplacementIntent",
    "MidnightCrusaderShuttleApplyHandler",
    "MidnightCrusaderShuttleIntent",
    "OPTION_GAIN_CONTROL",
    "OPTION_SACRIFICE",
    "P2_B2_37_CAPABILITIES",
    "P2_B2_37_HANDLERS",
    "P2_B2_37_INTENT_TYPES",
    "P2_B2_37_OPS",
    "P2_B2_37_ORACLE_IDS",
    "SHUTTLE_APPLY_HANDLER_ID",
    "SHUTTLE_APPLY_OP",
    "SHUTTLE_CAPABILITY",
    "SHUTTLE_CHOICE_OP",
    "SHUTTLE_DEPS",
    "SHUTTLE_HANDLER_ID",
    "SHUTTLE_NAME",
    "SHUTTLE_ORACLE_ID",
    "SHUTTLE_TEMPLATE_ID",
    "apply_dont_blink_entry_replacement",
    "bind_p2_b2_37_effect",
    "dont_blink_active_for_turn",
    "execute_p2_b2_37_intent",
    "GALADRIEL_CAPABILITY",
    "GALADRIEL_DEPS",
    "GALADRIEL_HANDLER_ID",
    "GALADRIEL_NAME",
    "GALADRIEL_OP",
    "GALADRIEL_ORACLE_ID",
    "GALADRIEL_TEMPLATE_ID",
    "GALADRIEL_VOTE_OPTIONS",
    "GANDALF_CAPABILITY",
    "GANDALF_DEPS",
    "GANDALF_HANDLER_ID",
    "GANDALF_NAME",
    "GANDALF_OP",
    "GANDALF_ORACLE_ID",
    "GANDALF_TEMPLATE_ID",
    "GandalfRevealCopyIntent",
    "GandalfWestwardVoyagerHandler",
    "GaladrielDominionCompleteIntent",
    "GaladrielDrawIntent",
    "GaladrielVoteNoopIntent",
    "P2_B3_14_CAPABILITIES",
    "P2_B3_14_HANDLERS",
    "P2_B3_14_INTENT_TYPES",
    "P2_B3_14_OPS",
    "P2_B3_14_ORACLE_IDS",
    "apnap_order",
    "bind_p2_b3_14_effect",
    "card_subtypes_from_type_line",
    "card_type_line",
    "card_types_from_type_line",
    "execute_p2_b3_14_intent",
    "galadriel_outcome",
    "is_elf_type_line",
    "is_permanent_card_types",
    "queue_galadriel_beginning_of_combat_trigger",
    "queue_gandalf_cast_trigger",
    "tally_galadriel_votes",
]
