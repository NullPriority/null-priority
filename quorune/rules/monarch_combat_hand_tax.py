from __future__ import annotations

"""Neutral runtime and capability contract for monarch combat hand-count tax triggers.

CR 107.3a, 118.12, 508.1c, 508.1d, 603.4, 725.1, 725.2:
- "At the beginning of combat on each opponent's turn, if you're the monarch,
   that opponent may pay {X}, where X is the number of cards in their hand.
   If they don't, they can't attack you this combat."

Semantic contract:
- Reuses strictly existing trusted capabilities across all three profiles
  (``traditional``, ``commander_duel``, ``commander_review``) with zero new
  capabilities.
- Intervening-if (CR 603.4): checks that the controller is the active monarch
  on an opposing active player's beginning-of-combat step both when triggering
  and when resolving.
- Dynamic X: equals the number of cards in the paying opponent's hand as the
  ability resolves; hand contents are never exposed to other players.
- Payment atomicity: paying ``{0}`` when X is 0 succeeds with no restriction;
  paying ``{X}`` spends exact generic mana without restriction; declining
  (``paid_mana == 0`` when X > 0) records a directional ``player_only`` attack
  restriction for this combat. Planeswalkers controlled by the defender and
  battles protected by the defender remain legally attackable.
- Any partial, overpaid, non-integer, or underfunded payment fails closed
  without mutating game state.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..declaration_fragments import DECLARATION_COMPONENT_CAPABILITY_ID
from ..errors import GameRuleError
from ..mana import shared_deduct_generic_mana_pool
from ..replacement.immutable import FrozenMap, thaw_value
from ..team import TeamLedger
from ..util import stable_json


SCHEMA_MARKER = "monarch_combat_hand_tax_version"
SCHEMA_VERSION = 1
MECHANIC = "monarch-combat-hand-tax"
OPERATION = "monarch_combat_hand_tax"
TEMPLATE_ID = "monarch-beginning-combat-hand-tax-v1"
CONDITION_FIELD = "controller_is_monarch_on_opponent_turn"
CONDITION_STEP = "beginning_combat"
RESTRICTION_STATE_KEY = "monarch_combat_hand_tax_restrictions"

CHOICE_FIELD = "pay_hand_tax"
DECISION_PAY = "pay"
DECISION_DECLINE = "decline"
VALID_DECISIONS: tuple[str, ...] = (DECISION_PAY, DECISION_DECLINE)
BOUND_DECISION_FIELD = "hand_tax_decision"

MONARCH_DESIGNATION_CAPABILITY = "variant.monarch.designate"
TRIGGER_CONDITION_CAPABILITY = "trigger.condition.fixed_public_state"
TRIGGER_EFFECT_CAPABILITY = "trigger.effect.fixed_event"
TRIGGER_PLACEMENT_CAPABILITY = "trigger.placement.apnap"
ATTACK_RESTRICTION_CAPABILITY = "combat.attack.restriction.directional_until_next_turn"
COMBAT_PUBLIC_STATE_CAPABILITY = "combat.declaration.public_state_conditions"

COVERAGE: tuple[str, ...] = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition")
CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "cr-725-the-monarch",
    MECHANIC,
)
DEPENDENCIES: tuple[str, ...] = (
    MONARCH_DESIGNATION_CAPABILITY,
    TRIGGER_CONDITION_CAPABILITY,
    TRIGGER_EFFECT_CAPABILITY,
    TRIGGER_PLACEMENT_CAPABILITY,
    DECLARATION_COMPONENT_CAPABILITY_ID,
    ATTACK_RESTRICTION_CAPABILITY,
    COMBAT_PUBLIC_STATE_CAPABILITY,
)

_EXPECTED_EFFECT_KEYS = frozenset(
    {
        "op",
        "schema_version",
        SCHEMA_MARKER,
        "payer",
        "cost_basis",
        "restriction_scope",
        "duration",
    }
)


def monarch_combat_hand_tax_condition() -> dict[str, Any]:
    """Return the exact intervening-if step condition."""
    return {
        "all": [
            {"field": "step", "op": "eq", "value": CONDITION_STEP},
            {"field": CONDITION_FIELD, "op": "eq", "value": True},
        ]
    }


def monarch_combat_hand_tax_effect() -> dict[str, Any]:
    """Return the closed effect payload for the monarch combat hand-count tax."""
    return {
        "op": OPERATION,
        "schema_version": SCHEMA_VERSION,
        SCHEMA_MARKER: SCHEMA_VERSION,
        "payer": "$event.player",
        "cost_basis": "payer_hand_count",
        "restriction_scope": "player_only",
        "duration": "this_combat",
    }


def validate_monarch_combat_hand_tax_effect(effect: Mapping[str, Any]) -> None:
    """Strictly validate the closed effect dictionary."""
    if not isinstance(effect, Mapping):
        raise ValueError("Monarch combat hand tax effect must be a mapping")
    if frozenset(effect.keys()) != _EXPECTED_EFFECT_KEYS:
        raise ValueError("Monarch combat hand tax effect has unexpected or missing keys")
    if (
        effect["op"] != OPERATION
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != SCHEMA_VERSION
        or type(effect[SCHEMA_MARKER]) is not int
        or effect[SCHEMA_MARKER] != SCHEMA_VERSION
        or effect["payer"] != "$event.player"
        or effect["cost_basis"] != "payer_hand_count"
        or effect["restriction_scope"] != "player_only"
        or effect["duration"] != "this_combat"
    ):
        raise ValueError("Monarch combat hand tax effect does not match its closed schema")


def _active_seats(host: Any) -> set[str]:
    seats = getattr(host, "active_seats", None)
    if seats is not None:
        return set(seats)
    state = getattr(host, "state", None)
    players = getattr(state, "players", {})
    if isinstance(players, Mapping):
        return set(players.keys())
    return set(players)


def _are_opponents(state: Any, first: str, second: str) -> bool:
    if first == second:
        return False
    try:
        return bool(TeamLedger.read(state).are_opponents(first, second))
    except Exception:
        return True


def is_active_monarch_on_opponent_combat(
    host: Any,
    controller: str,
    active_player: str,
) -> bool:
    """Return True iff ``controller`` is monarch on an opponent's turn."""
    if type(controller) is not str or not controller:
        raise ValueError("controller must be a non-empty string")
    if type(active_player) is not str or not active_player:
        raise ValueError("active_player must be a non-empty string")
    seats = _active_seats(host)
    if controller not in seats or active_player not in seats:
        return False
    state = host.state
    if not _are_opponents(state, controller, active_player):
        return False
    return getattr(state, "monarch", None) == controller


def condition_holds(
    host: Any,
    condition: Mapping[str, Any],
    context: Mapping[str, Any],
    controller: str,
) -> bool:
    """Evaluate the intervening-if condition at trigger or resolution time."""
    if stable_json(thaw_value(condition)) != stable_json(monarch_combat_hand_tax_condition()):
        raise ValueError("Malformed monarch combat hand tax condition")
    if context.get("step") != CONDITION_STEP:
        return False
    active_player = context.get("player")
    if type(active_player) is not str or not active_player:
        return False
    return is_active_monarch_on_opponent_combat(host, controller, active_player)


def recheck_monarch_combat_hand_tax(
    host: Any,
    program: Any,
    context: Mapping[str, Any],
    controller: str,
) -> bool | None:
    """Recheck intervening-if on resolution; return None for unrelated programs."""
    effects = getattr(program, "effects", ())
    if not effects or not isinstance(effects[0], Mapping):
        return None
    if effects[0].get("op") != OPERATION and SCHEMA_MARKER not in effects[0]:
        return None
    if not monarch_combat_hand_tax_runtime_dependencies(program):
        raise ValueError("Monarch combat hand tax lost its closed capability contract")
    if context.get("event") != "step.begin":
        raise ValueError("Monarch combat hand tax lost its step.begin event")
    return condition_holds(host, program.event_condition, context, controller)


def monarch_combat_hand_tax_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Verify exact closed program shape and return trusted capability dependencies."""
    effects = getattr(program, "effects", ())
    if not effects or not isinstance(effects[0], Mapping):
        return ()
    if effects[0].get("op") != OPERATION and SCHEMA_MARKER not in effects[0]:
        return ()
    provenance = getattr(program, "provenance", {}) or {}
    if (
        provenance.get("template_id") != TEMPLATE_ID
        or getattr(program, "event", None) != "step.begin"
        or getattr(program, "active_zone", None) != "battlefield"
        or not str(getattr(program, "ability_id", "")).startswith("trigger:")
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "target_schema", None) is not None
        or len(effects) != 1
        or not set(COVERAGE).issubset(getattr(program, "coverage", ()))
        or not set(CORE_MECHANICS).issubset(getattr(program, "coverage", ()))
        or stable_json(thaw_value(getattr(program, "event_condition", None)))
        != stable_json(monarch_combat_hand_tax_condition())
    ):
        raise ValueError("Monarch combat hand tax trigger lost its exact closed shape")
    validate_monarch_combat_hand_tax_effect(thaw_value(effects[0]))
    return DEPENDENCIES


def monarch_combat_hand_tax_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return trusted reused capabilities for the closed monarch hand-tax effect shape."""
    mechanics = frozenset(mechanic_ids)
    marked = MECHANIC in mechanics or any(
        isinstance(e, Mapping) and (e.get("op") == OPERATION or SCHEMA_MARKER in e)
        for e in effects
    )
    if not marked:
        return ()
    if target_schema is not None or len(effects) != 1:
        return ()
    if not set(CORE_MECHANICS).issubset(mechanics):
        return ()
    try:
        validate_monarch_combat_hand_tax_effect(thaw_value(effects[0]))
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def hand_count_tax_amount(state: Any, payer: str) -> int:
    """Return the exact generic mana tax X (card count in ``payer``'s hand).

    Reads ``PlayerState.zones["hand"]`` on live engine state first, falling
    back to ``player.hand`` or ``state.hands`` for lightweight contract hosts.
    Never exposes hand contents or card references.
    """
    players = getattr(state, "players", {})
    if payer in players:
        player_obj = players[payer]
        zones = getattr(player_obj, "zones", None)
        if zones is None and isinstance(player_obj, Mapping):
            zones = player_obj.get("zones")
        if isinstance(zones, Mapping) and "hand" in zones:
            return len(zones["hand"])
        hand = getattr(player_obj, "hand", None)
        if hand is None and isinstance(player_obj, Mapping):
            hand = player_obj.get("hand")
        if hand is not None:
            return len(hand)
    hands = getattr(state, "hands", None)
    if isinstance(hands, Mapping) and payer in hands:
        return len(hands[payer])
    raise GameRuleError(f"Unknown payer seat for hand count tax: {payer!r}")


def _player_mana_pool(state: Any, payer: str) -> dict[str, Any]:
    players = getattr(state, "players", {})
    if payer not in players:
        raise GameRuleError(f"Unknown payer seat for mana payment: {payer!r}")
    player_obj = players[payer]
    pool = getattr(player_obj, "mana_pool", None)
    if pool is None and isinstance(player_obj, Mapping):
        pool = player_obj.get("mana_pool")
    if not isinstance(pool, dict):
        raise GameRuleError("Mana pool is unavailable for generic mana payment")
    return pool


def _available_generic_mana(state: Any, payer: str) -> int:
    pool = _player_mana_pool(state, payer)
    return sum(v for v in pool.values() if type(v) is int and v > 0)


def _spend_generic_mana(state: Any, payer: str, amount: int) -> None:
    if amount == 0:
        return
    pool = _player_mana_pool(state, payer)
    shared_deduct_generic_mana_pool(
        pool,
        amount,
        payment_order=("C", "W", "U", "B", "R", "G"),
        strict_type_int=True,
        error_cls=GameRuleError,
        insufficient_message=(
            f"Insufficient mana to pay {{{amount}}}: only "
            f"{sum(v for v in pool.values() if type(v) is int and v > 0)} available"
        ),
    )


def _uses_state_annotations(state: Any) -> bool:
    return isinstance(getattr(state, "annotations", None), list)


def active_combat_hand_tax_restrictions(state: Any) -> list[dict[str, Any]]:
    """Return active hand-tax restriction dicts from ``state.annotations`` or stub host."""
    if _uses_state_annotations(state):
        return [
            entry
            for entry in state.annotations
            if isinstance(entry, Mapping) and entry.get("kind") == RESTRICTION_STATE_KEY
        ]
    existing = getattr(state, RESTRICTION_STATE_KEY, None)
    if existing is None:
        return []
    return list(existing)


def _append_restriction(state: Any, record: dict[str, Any]) -> None:
    if _uses_state_annotations(state):
        state.annotations.append({"kind": RESTRICTION_STATE_KEY, **record})
        return
    existing = getattr(state, RESTRICTION_STATE_KEY, None)
    if existing is None:
        existing = []
        setattr(state, RESTRICTION_STATE_KEY, existing)
    existing.append(record)


def execute_monarch_combat_hand_tax_effect(
    host: Any,
    *,
    controller: str,
    payer: str,
    paid_mana: int,
    source_id: str | None = None,
    combat_id: str | None = None,
) -> dict[str, Any]:
    """Execute the intervening-if tax choice atomically at trigger resolution."""
    if type(paid_mana) is not int or paid_mana < 0:
        raise GameRuleError("paid_mana must be a non-negative integer")
    if not is_active_monarch_on_opponent_combat(host, controller, payer):
        if paid_mana != 0:
            raise GameRuleError("Cannot pay tax when intervening-if condition no longer holds")
        return {
            "resolved": False,
            "reason": "controller_not_monarch",
            "tax_amount": 0,
            "paid_mana": 0,
            "restricted": False,
        }
    tax = hand_count_tax_amount(host.state, payer)
    if paid_mana not in (0, tax):
        raise GameRuleError(
            f"Tax payment must be either 0 (decline) or exactly {tax}, got {paid_mana}"
        )
    if paid_mana == tax:
        _spend_generic_mana(host.state, payer, tax)
        return {
            "resolved": True,
            "reason": "tax_paid",
            "tax_amount": tax,
            "paid_mana": paid_mana,
            "restricted": False,
        }
    record = {
        "schema_version": SCHEMA_VERSION,
        "attacker_player": payer,
        "defender_player": controller,
        "restriction_scope": "player_only",
        "duration": "this_combat",
        "source_id": source_id,
        "combat_id": combat_id,
    }
    _append_restriction(host.state, record)
    return {
        "resolved": True,
        "reason": "tax_declined",
        "tax_amount": tax,
        "paid_mana": 0,
        "restricted": True,
        "restriction": dict(record),
    }


def can_declare_attack_against_recipient(
    *,
    restrictions: Iterable[Mapping[str, Any]],
    attacking_player: str,
    recipient_kind: str,
    recipient_ref: str,
    defending_player: str,
    combat_id: str | None = None,
) -> bool:
    """Return False only if a ``player_only`` restriction blocks attacking this player.

    Planeswalkers controlled by the defender and battles protected by the
    defender remain legally attackable (CR 508.1b / ruling 2023-06-16).
    """
    if recipient_kind != "player":
        return True
    for rule in restrictions:
        if rule.get("restriction_scope") != "player_only":
            continue
        if rule.get("attacker_player") != attacking_player:
            continue
        if rule.get("defender_player") != defending_player:
            continue
        if recipient_ref != defending_player:
            continue
        rule_combat = rule.get("combat_id")
        if rule_combat is not None and combat_id is not None and rule_combat != combat_id:
            continue
        return False
    return True


def clear_combat_hand_tax_restrictions(state: Any, combat_id: str | None = None) -> int:
    """Clear expired ``this_combat`` hand-tax restrictions and return removed count."""
    if _uses_state_annotations(state):
        before = len(state.annotations)
        if combat_id is None:
            state.annotations[:] = [
                entry
                for entry in state.annotations
                if not (isinstance(entry, Mapping) and entry.get("kind") == RESTRICTION_STATE_KEY)
            ]
        else:
            state.annotations[:] = [
                entry
                for entry in state.annotations
                if not (
                    isinstance(entry, Mapping)
                    and entry.get("kind") == RESTRICTION_STATE_KEY
                    and entry.get("combat_id") == combat_id
                )
            ]
        return before - len(state.annotations)
    rules = getattr(state, RESTRICTION_STATE_KEY, None)
    if not rules:
        return 0
    if combat_id is None:
        removed = len(rules)
        rules.clear()
        return removed
    kept = [rule for rule in rules if rule.get("combat_id") != combat_id]
    removed = len(rules) - len(kept)
    rules[:] = kept
    return removed


_CONTINUATION_KEYS = frozenset(
    {
        "op",
        "schema_version",
        SCHEMA_MARKER,
        "payer",
        "cost_basis",
        "restriction_scope",
        "duration",
        "tax_amount",
        "combat_id",
        "_choice_actor",
        "_controller",
        "_reason",
        "_stack_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_source_ref",
    }
)


def _active_combat_id(state: Any, fallback: str | None = None) -> str | None:
    if isinstance(fallback, str) and fallback:
        return fallback
    turn_no = getattr(state, "turn_number", None)
    combat_no = getattr(state, "combat_index", None)
    active = getattr(state, "active_player", None)
    if turn_no is not None and active:
        return f"t{turn_no}:{active}:c{combat_no if combat_no is not None else 0}"
    return None


def bind_monarch_combat_hand_tax_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind ``$event.player``, controller, and combat/source identity from a resolving trigger."""
    bound = dict(raw_effect)
    ctx = getattr(item, "context", None) or {}
    payer = ctx.get("player")
    if isinstance(payer, str) and payer and not payer.startswith("$"):
        bound["payer"] = payer
    controller = getattr(item, "controller", None) or ctx.get("controller")
    if isinstance(controller, str) and controller and not controller.startswith("$"):
        bound["_controller"] = controller
    stack_ref = getattr(item, "ref", None) or ctx.get("stack_ref")
    if isinstance(stack_ref, str) and stack_ref:
        bound["_stack_ref"] = stack_ref
    src_oid = getattr(item, "source_object_id", None) or ctx.get("source_object_id")
    src_lid = ctx.get("source_logical_object_id")
    src_ref = ctx.get("source_ref")
    if isinstance(src_oid, str) and src_oid:
        bound["_source_object_id"] = src_oid
    if isinstance(src_lid, str) and src_lid:
        bound["_source_logical_object_id"] = src_lid
    if isinstance(src_ref, str) and src_ref:
        bound["_source_ref"] = src_ref
    combat_id = _active_combat_id(
        getattr(host, "state", None),
        ctx.get("combat_id") if isinstance(ctx.get("combat_id"), str) else None,
    )
    if combat_id is not None:
        bound["combat_id"] = combat_id
    return bound


def apply_monarch_combat_hand_tax_on_host(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = OPERATION,
) -> dict[str, Any]:
    """Apply the chosen or auto-declined hand-count tax outcome on ``host``."""
    controller = str(effect.get("_controller") or effect.get("controller") or actor)
    payer = effect.get("payer")
    if type(payer) is not str or not payer or payer.startswith("$"):
        raise GameRuleError("Monarch combat hand tax requires a concrete paying opponent")
    has_decision = BOUND_DECISION_FIELD in effect
    if has_decision and actor != payer:
        raise GameRuleError("Only the attacking opponent may choose whether to pay the hand-count tax")

    source_id = effect.get("_source_object_id") if isinstance(effect.get("_source_object_id"), str) else None
    combat_id = _active_combat_id(
        getattr(host, "state", None),
        effect.get("combat_id") if isinstance(effect.get("combat_id"), str) else None,
    )
    if not is_active_monarch_on_opponent_combat(host, controller, payer):
        return {
            "resolved": False,
            "reason": "controller_not_monarch",
            "tax_amount": 0,
            "paid_mana": 0,
            "restricted": False,
        }
    tax = hand_count_tax_amount(host.state, payer)
    if has_decision:
        decision = effect.get(BOUND_DECISION_FIELD)
        if decision not in VALID_DECISIONS:
            raise GameRuleError(
                f"Hand tax decision must be one of {VALID_DECISIONS!r}, got {decision!r}"
            )
        paid_mana = tax if decision == DECISION_PAY else 0
    else:
        # Automatic resolution path (e.g. insufficient mana or empty hand decline).
        paid_mana = 0

    result = execute_monarch_combat_hand_tax_effect(
        host,
        controller=controller,
        payer=payer,
        paid_mana=paid_mana,
        source_id=source_id,
        combat_id=combat_id,
    )
    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(
            payer,
            "combat.hand_tax",
            (
                f"{payer} paid {{{tax}}} for monarch combat hand tax."
                if result["reason"] == "tax_paid"
                else f"{payer} declined to pay {{{tax}}} and can't attack {controller} this combat."
            ),
            {
                "payer": payer,
                "defender": controller,
                "tax_amount": tax,
                "paid_mana": result["paid_mana"],
                "restricted": result["restricted"],
                "restriction_scope": "player_only",
                "reason": reason,
            },
            importance=1,
            changed_players=[payer, controller],
        )
    return result


def prepare_monarch_combat_hand_tax_choice(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the opponent's optional ``pay {X}`` choice without leaking hand contents."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    controller = (
        getattr(context, "stack_controller", None)
        or effect.get("_controller")
        or effect.get("controller")
    )
    if type(controller) is not str or not controller or controller.startswith("$"):
        raise SemanticChoiceError("monarch_combat_hand_tax requires a stack_controller")
    payer = effect.get("payer")
    if type(payer) is not str or not payer or payer.startswith("$"):
        payer = getattr(context, "actor", None)
    if type(payer) is not str or not payer or payer.startswith("$"):
        raise SemanticChoiceError("monarch_combat_hand_tax requires a concrete paying opponent")
    if not is_active_monarch_on_opponent_combat(host, controller, payer):
        return automatic_preparation(reason="controller_not_monarch")

    players = getattr(host.state, "players", None)
    payer_state = players.get(payer) if isinstance(players, Mapping) else None
    if payer_state is None or not getattr(payer_state, "in_game", True):
        return automatic_preparation(reason="payer_departed")

    tax = hand_count_tax_amount(host.state, payer)
    available = _available_generic_mana(host.state, payer)
    reason = str(getattr(context, "reason", None) or OPERATION)
    combat_id = _active_combat_id(
        getattr(host, "state", None),
        effect.get("combat_id") if isinstance(effect.get("combat_id"), str) else None,
    )
    if tax > 0 and available < tax:
        from ..semantic_runtime.domain_intent import DomainEffectIntent

        auto_decline_effect = FrozenMap(
            {
                "op": OPERATION,
                "schema_version": SCHEMA_VERSION,
                SCHEMA_MARKER: SCHEMA_VERSION,
                "payer": payer,
                "cost_basis": "payer_hand_count",
                "restriction_scope": "player_only",
                "duration": "this_combat",
                "tax_amount": tax,
                "combat_id": combat_id,
                BOUND_DECISION_FIELD: DECISION_DECLINE,
                "_controller": controller,
                "_source_object_id": str(effect.get("_source_object_id") or ""),
            }
        )
        return automatic_preparation(
            reason="insufficient_mana_for_hand_tax",
            intent=DomainEffectIntent(
                operation=OPERATION,
                actor=payer,
                effect=auto_decline_effect,
                reason=reason,
            ),
        )

    stack_ref = str(
        effect.get("_stack_ref")
        or getattr(context, "stack_ref", None)
        or f"{OPERATION}:{controller}:{payer}"
    )
    continuation = FrozenMap(
        {
            "op": OPERATION,
            "schema_version": SCHEMA_VERSION,
            SCHEMA_MARKER: SCHEMA_VERSION,
            "payer": payer,
            "cost_basis": "payer_hand_count",
            "restriction_scope": "player_only",
            "duration": "this_combat",
            "tax_amount": tax,
            "combat_id": combat_id,
            "_choice_actor": payer,
            "_controller": controller,
            "_reason": reason,
            "_stack_ref": stack_ref,
            "_source_object_id": str(effect.get("_source_object_id") or ""),
            "_source_logical_object_id": str(effect.get("_source_logical_object_id") or ""),
            "_source_ref": str(effect.get("_source_ref") or ""),
        }
    )
    return requested_preparation(
        prompt=(
            f"Pay {{{tax}}} (the number of cards in your hand)? "
            f"If you don't, you can't attack {controller} this combat."
        ),
        choice=ScalarChoice(
            field_name=CHOICE_FIELD,
            legal_values=VALID_DECISIONS,
        ),
        public_context=FrozenMap(
            {
                "operation": OPERATION,
                "payer": payer,
                "defender": controller,
                "tax_amount": tax,
                "restriction_scope": "player_only",
                "legal_decisions": list(VALID_DECISIONS),
            }
        ),
        continuation_effect=continuation,
    )


def complete_monarch_combat_hand_tax_choice(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the opponent's payment choice and emit a ``DomainEffectIntent``."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Monarch hand tax response must be a mapping")
    eff = continuation.effect if hasattr(continuation, "effect") else continuation
    if not isinstance(eff, Mapping) or set(eff) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Monarch hand tax continuation is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("Monarch hand tax payer is no longer active")
    if set(response) - {"action_id", "action", "choice_schema"} != {CHOICE_FIELD}:
        raise SemanticChoiceError(f"Response must contain only {CHOICE_FIELD!r}")
    chosen = response[CHOICE_FIELD]
    if type(chosen) is not str or chosen not in VALID_DECISIONS:
        raise SemanticChoiceError(
            f"Hand tax decision must be one of {VALID_DECISIONS!r}"
        )
    if chosen == DECISION_PAY:
        tax_now = hand_count_tax_amount(host.state, actor)
        if tax_now > 0 and _available_generic_mana(host.state, actor) < tax_now:
            raise SemanticChoiceError(
                f"Insufficient mana to pay {{{tax_now}}} for monarch hand tax"
            )
    domain_effect = {
        "op": OPERATION,
        "schema_version": SCHEMA_VERSION,
        SCHEMA_MARKER: SCHEMA_VERSION,
        "payer": eff["payer"],
        "cost_basis": "payer_hand_count",
        "restriction_scope": "player_only",
        "duration": "this_combat",
        "combat_id": eff["combat_id"],
        BOUND_DECISION_FIELD: chosen,
        "_controller": eff["_controller"],
        "_stack_ref": eff["_stack_ref"],
        "_source_object_id": eff["_source_object_id"],
        "_source_logical_object_id": eff["_source_logical_object_id"],
        "_source_ref": eff["_source_ref"],
    }
    return intent_completion(
        DomainEffectIntent(
            operation=OPERATION,
            actor=actor,
            effect=FrozenMap(domain_effect),
            reason=eff["_reason"],
        )
    )


@dataclass(frozen=True, slots=True)
class MonarchCombatHandTaxChoiceHandler:
    """Semantic choice handler for optional monarch combat hand-count mana tax."""

    operation: str = OPERATION
    handler_id: str = "choice.trigger.monarch-combat-hand-tax.v1"
    schema_version: int = SCHEMA_VERSION
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 118.12",
        "CR 508.1c",
        "CR 508.1d",
        "CR 603.4",
        "CR 725.1",
        "CR 725.2",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = tuple(sorted(_CONTINUATION_KEYS))
    private_data: tuple[str, ...] = ("payer_hand_contents",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "operation",
        "payer",
        "defender",
        "tax_amount",
        "restriction_scope",
        "legal_decisions",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "apply_monarch_combat_hand_tax_on_host",
    )
    replay_fixture: str = MECHANIC
    test_modules: tuple[str, ...] = ("tests.test_monarch_combat_hand_tax_e2e",)

    def prepare_with_host(
        self, host: Any, effect: Mapping[str, Any], context: Any
    ) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_monarch_combat_hand_tax_choice(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_monarch_combat_hand_tax_choice(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "Monarch combat hand tax choice requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(
        self, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "Monarch combat hand tax choice requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


def execute_monarch_combat_hand_tax_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: handler emits ``DomainEffectIntent`` routed to ``damage_life_and_turns``."""
    raise TypeError(
        f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}"
    )


OPS: frozenset[str] = frozenset({OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = (MonarchCombatHandTaxChoiceHandler(),)


__all__ = [
    "ATTACK_RESTRICTION_CAPABILITY",
    "BOUND_DECISION_FIELD",
    "CHOICE_FIELD",
    "CHOICE_HANDLERS",
    "COMBAT_PUBLIC_STATE_CAPABILITY",
    "CONDITION_FIELD",
    "CONDITION_STEP",
    "CORE_MECHANICS",
    "COVERAGE",
    "DECISION_DECLINE",
    "DECISION_PAY",
    "DEPENDENCIES",
    "INTENT_TYPES",
    "MECHANIC",
    "MONARCH_DESIGNATION_CAPABILITY",
    "OPERATION",
    "OPS",
    "RESTRICTION_STATE_KEY",
    "SCHEMA_MARKER",
    "SCHEMA_VERSION",
    "TEMPLATE_ID",
    "TRIGGER_CONDITION_CAPABILITY",
    "TRIGGER_EFFECT_CAPABILITY",
    "TRIGGER_PLACEMENT_CAPABILITY",
    "VALID_DECISIONS",
    "MonarchCombatHandTaxChoiceHandler",
    "active_combat_hand_tax_restrictions",
    "apply_monarch_combat_hand_tax_on_host",
    "bind_monarch_combat_hand_tax_effect",
    "can_declare_attack_against_recipient",
    "clear_combat_hand_tax_restrictions",
    "complete_monarch_combat_hand_tax_choice",
    "condition_holds",
    "execute_monarch_combat_hand_tax_effect",
    "execute_monarch_combat_hand_tax_intent",
    "hand_count_tax_amount",
    "is_active_monarch_on_opponent_combat",
    "monarch_combat_hand_tax_condition",
    "monarch_combat_hand_tax_effect",
    "monarch_combat_hand_tax_node_capabilities",
    "monarch_combat_hand_tax_runtime_dependencies",
    "prepare_monarch_combat_hand_tax_choice",
    "recheck_monarch_combat_hand_tax",
    "validate_monarch_combat_hand_tax_effect",
]
