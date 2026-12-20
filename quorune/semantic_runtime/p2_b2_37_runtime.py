"""Stage B runtime handlers, binders, and intents for P2 Bundles ``p2-b2-37`` + ``p2-b2-38`` (``p2-sb-52``).

Covers 2 single-card bundles:
1. Midnight Crusader Shuttle (``22fa2860-d746-4429-b7e3-3403bef27f7b``, ``{4}``, Artifact — Vehicle, 3/4)
   - Crew 2 (already exact via ``activation.crew.fixed_power``).
   - Midnight Entity — Whenever this Vehicle attacks, defending player faces a villainous choice —
     That player sacrifices a creature of their choice, or you gain control of a creature of your
     choice that player controls until end of turn. If you gain control of a creature this way,
     tap it, and it's attacking that player.
     (CR 508.4, 508.4c, 603.2, 608.2b, 701.17a, 701.55a, 701.55b, 702.122a;
     Scryfall 2023-10-13: defending player may always choose either option even if impossible;
     creature becoming attacking this way was not declared as an attacker, so attack triggers
     do not fire and attack restrictions/costs such as defender are ignored.)
2. Don't Blink (``5733c3fb-c533-456c-b30e-5d2b9e206b6b``, ``{1}{U}``, Instant)
   - Cycling {2} (already exact via ``activation.cycling.hand`` + ``zone.draw.library_to_hand``).
   - Until end of turn, if one or more creatures would enter from exile or after being cast from
     exile, their owners shuffle them into their libraries instead.
     (CR 614.1, 614.12, 701.20a, 702.29a.)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
        primaries, _ = sink._effective_type_parts(card)
        types_set.update(str(t).casefold() for t in primaries)
    else:
        parsed = type_parts(getattr(card, "type_line", "") or "")
        if parsed and len(parsed) >= 2:
            types_set.update(str(t).casefold() for t in parsed[1])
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
    if parsed and len(parsed) >= 2:
        return any(str(t).casefold() == "creature" for t in parsed[1])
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
]
