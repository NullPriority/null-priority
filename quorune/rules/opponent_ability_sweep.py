"""Neutral runtime helper for countering all abilities opponents control.

Implements the shared rules behavior for effects reading
"counter all abilities your opponents control." (CR 603.2, 605.3b, 608.2,
701.5a, 701.5b):
- Counters activated and triggered abilities (and their stack copies)
  controlled by opponents of the resolving controller.
- Leaves spells, spell copies, the controller's own abilities, teammate
  abilities (via ``TeamLedger``), and mana abilities untouched.
- Leaves currently resolving stack items untouched.
- Respects ``stack_item_can_be_countered`` (uncounterable abilities log
  ``stack.counter.failed`` and stay on the stack).
- Supports an explicit replacement hook for counter-event redirection.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..stack_counter import counter_stack_item, stack_item_can_be_countered
from ..team import TeamLedger
from .effect_shape_walkers import nested_effects

OPPONENT_ABILITY_SWEEP_OPERATION = "counter_opponent_abilities"
OPPONENT_ABILITY_SWEEP_CAPABILITY = "stack.counter.opponent_abilities"
OPPONENT_ABILITY_SWEEP_TEMPLATE = "counter-all-opponent-abilities-v1"
OPPONENT_ABILITY_SWEEP_MECHANIC = "counter-all-opponent-abilities"
OPPONENT_ABILITY_SWEEP_SCHEMA_VERSION = 1
OPPONENT_ABILITY_SWEEP_DEPENDENCIES: tuple[str, ...] = (
    OPPONENT_ABILITY_SWEEP_CAPABILITY,
    "stack.counter.effect",
)
OPPONENT_ABILITY_SWEEP_OFFICIAL_RULES: tuple[str, ...] = (
    "603.2",
    "605.3b",
    "608.2",
    "701.5a",
    "701.5b",
)

_CORE_FIELDS = frozenset({"op", "schema_version", "player"})
_HANDLER_ALLOWED_FIELDS = _CORE_FIELDS | frozenset(
    {"reason", "_runtime_source", "_replacement_selections"}
)
_COUNTERABLE_ABILITY_KINDS = frozenset(
    {
        "activated_ability",
        "activated_ability_copy",
        "triggered_ability",
        "triggered_ability_copy",
    }
)


def opponent_ability_sweep_effect() -> dict[str, Any]:
    """Build the canonical closed effect descriptor."""
    return {
        "op": OPPONENT_ABILITY_SWEEP_OPERATION,
        "schema_version": OPPONENT_ABILITY_SWEEP_SCHEMA_VERSION,
        "player": "$controller",
    }


def validate_opponent_ability_sweep_effect(effect: Mapping[str, Any]) -> None:
    """Validate the closed AST descriptor for countering opponents' abilities."""
    if not isinstance(effect, Mapping) or set(effect) != _CORE_FIELDS:
        raise ValueError("Opponent ability sweep effect fields are closed")
    if effect.get("op") != OPPONENT_ABILITY_SWEEP_OPERATION:
        raise ValueError("Opponent ability sweep effect has wrong operation")
    version = effect.get("schema_version")
    if type(version) is not int or version != OPPONENT_ABILITY_SWEEP_SCHEMA_VERSION:
        raise ValueError("Opponent ability sweep effect requires schema_version=1")
    if effect.get("player") != "$controller":
        raise ValueError("Opponent ability sweep effect requires player='$controller'")


def opponent_ability_sweep_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Sequence[str] | set[str] | frozenset[str],
) -> tuple[str, ...]:
    """Return capability closure for a node using the opponent ability sweep."""
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if (
        not isinstance(effect, Mapping)
        or effect.get("op") != OPPONENT_ABILITY_SWEEP_OPERATION
    ):
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if OPPONENT_ABILITY_SWEEP_MECHANIC not in mechanics:
        return ()
    try:
        validate_opponent_ability_sweep_effect(effect)
    except (TypeError, ValueError):
        return ()
    return OPPONENT_ABILITY_SWEEP_DEPENDENCIES


def opponent_ability_sweep_program_dependencies(program: Any) -> tuple[str, ...]:
    """Recover runtime capability dependencies for a compiled program."""
    effects = tuple(getattr(program, "effects", ()))
    handlers = tuple(getattr(program, "handlers", ()))
    all_effects = tuple(nested_effects((effects, handlers)))
    marked = (
        OPPONENT_ABILITY_SWEEP_CAPABILITY
        in getattr(program, "capability_dependencies", ())
        or OPPONENT_ABILITY_SWEEP_MECHANIC in getattr(program, "coverage", ())
        or any(
            isinstance(effect, Mapping)
            and effect.get("op") == OPPONENT_ABILITY_SWEEP_OPERATION
            for effect in all_effects
        )
    )
    if not marked:
        return ()
    if (
        getattr(program, "target_schema", None) is not None
        or len(effects) != 1
        or handlers
        or getattr(program, "trigger_limit", None) is not None
    ):
        raise ValueError(
            "Opponent ability sweep requires one untargeted effect without handlers"
        )
    validate_opponent_ability_sweep_effect(thaw_value(effects[0]))
    return OPPONENT_ABILITY_SWEEP_DEPENDENCIES


def is_mana_ability_stack_item(item: Any) -> bool:
    """Return True if a stack item represents a mana ability (CR 605.3b)."""
    if getattr(item, "kind", None) == "mana_ability":
        return True
    context = getattr(item, "context", None)
    return isinstance(context, Mapping) and bool(context.get("mana_ability"))


def _require_actor(host: Any, actor: str) -> None:
    if type(actor) is not str or not actor:
        raise GameRuleError("Opponent ability sweep requires a non-empty actor seat")
    players = getattr(host.state, "players", None)
    if not isinstance(players, Mapping) or actor not in players:
        raise GameRuleError(f"Unknown actor seat for opponent ability sweep: {actor}")


def eligible_opponent_ability_items(host: Any, *, actor: str) -> tuple[Any, ...]:
    """Snapshot eligible opponent-controlled abilities from top of stack down."""
    _require_actor(host, actor)
    ledger = TeamLedger.read(host.state)
    players = host.state.players
    eligible: list[Any] = []
    for item in reversed(host.state.stack):
        if getattr(item, "kind", None) not in _COUNTERABLE_ABILITY_KINDS:
            continue
        if is_mana_ability_stack_item(item):
            continue
        context = getattr(item, "context", None)
        if isinstance(context, Mapping) and context.get("currently_resolving") is True:
            continue
        controller = getattr(item, "controller", None)
        if type(controller) is not str or controller not in players:
            continue
        if not ledger.are_opponents(actor, controller):
            continue
        eligible.append(item)
    return tuple(eligible)


def _find_live_stack_item(stack: Sequence[Any], stack_id: str) -> Any | None:
    for item in stack:
        if getattr(item, "stack_id", None) == stack_id:
            return item
    return None


def _counter_with_host(
    host: Any,
    ref: str,
    *,
    actor: str,
    reason: str,
) -> Any:
    counter_fn = getattr(host, "_counter_stack_item", None)
    if callable(counter_fn):
        return counter_fn(ref, reason=reason, countered_by=actor)
    return counter_stack_item(host, ref, reason=reason, countered_by=actor)


def counter_all_opponent_abilities(
    host: Any,
    *,
    actor: str,
    reason: str = "counter all abilities your opponents control",
    replacement_hook: Callable[[Any, Any], Any] | None = None,
) -> dict[str, tuple[str, ...]]:
    """Counter every counterable opponent-controlled ability on the stack.

    Returns a dictionary with three deterministic tuples of stack references:
    ``countered``, ``uncounterable``, and ``replaced``.
    """
    _require_actor(host, actor)
    if type(reason) is not str or not reason.strip():
        raise GameRuleError("Opponent ability sweep requires a non-empty reason")
    snapshot = eligible_opponent_ability_items(host, actor=actor)
    effective_hook = replacement_hook
    if effective_hook is None:
        host_hook = getattr(host, "_replace_counter_stack_item", None)
        if callable(host_hook):
            effective_hook = host_hook
    tx_factory = getattr(host, "transaction", None)
    tx_ctx = tx_factory() if callable(tx_factory) else nullcontext()

    countered: list[str] = []
    uncounterable: list[str] = []
    replaced: list[str] = []

    with tx_ctx:
        for candidate in snapshot:
            live = _find_live_stack_item(host.state.stack, candidate.stack_id)
            if live is None:
                continue
            if not stack_item_can_be_countered(host, live):
                _counter_with_host(host, live.ref, actor=actor, reason=reason)
                uncounterable.append(live.ref)
                continue
            if effective_hook is not None and effective_hook(host, live):
                replaced.append(live.ref)
                continue
            _counter_with_host(host, live.ref, actor=actor, reason=reason)
            if _find_live_stack_item(host.state.stack, live.stack_id) is None:
                countered.append(live.ref)
            else:
                uncounterable.append(live.ref)

    return {
        "countered": tuple(countered),
        "uncounterable": tuple(uncounterable),
        "replaced": tuple(replaced),
    }


def _validate_runtime_source_actor(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
) -> None:
    runtime_source = effect.get("_runtime_source")
    if runtime_source is None:
        return
    if not isinstance(runtime_source, Mapping):
        raise GameRuleError("Opponent ability sweep runtime source must be a mapping")
    stack_ref = runtime_source.get("stack_ref")
    if not isinstance(stack_ref, str) or not stack_ref:
        return
    source_item = next(
        (item for item in host.state.stack if getattr(item, "ref", None) == stack_ref),
        None,
    )
    if source_item is not None and (
        getattr(source_item, "controller", None) != actor
        or not isinstance(getattr(source_item, "context", None), Mapping)
        or source_item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError(
            "Opponent ability sweep must be executed by its resolving controller"
        )


def apply_counter_opponent_abilities(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, tuple[str, ...]]:
    """Domain-effect handler entrypoint for ``counter_opponent_abilities``."""
    if operation != OPPONENT_ABILITY_SWEEP_OPERATION:
        raise GameRuleError(
            f"Unsupported opponent ability sweep operation: {operation!r}"
        )
    if not isinstance(effect, Mapping) or set(effect) - _HANDLER_ALLOWED_FIELDS:
        raise GameRuleError("Opponent ability sweep effect fields are closed")
    if effect.get("op") != OPPONENT_ABILITY_SWEEP_OPERATION:
        raise GameRuleError("Opponent ability sweep effect has wrong operation")
    version = effect.get("schema_version")
    if type(version) is not int or version != OPPONENT_ABILITY_SWEEP_SCHEMA_VERSION:
        raise GameRuleError("Opponent ability sweep effect requires schema_version=1")
    _require_actor(host, actor)
    player = effect.get("player")
    if player != "$controller" and player != actor:
        raise GameRuleError(
            "Opponent ability sweep actor does not match effect controller"
        )
    _validate_runtime_source_actor(host, effect, actor=actor)
    return counter_all_opponent_abilities(host, actor=actor, reason=reason)


__all__ = [
    "OPPONENT_ABILITY_SWEEP_CAPABILITY",
    "OPPONENT_ABILITY_SWEEP_DEPENDENCIES",
    "OPPONENT_ABILITY_SWEEP_MECHANIC",
    "OPPONENT_ABILITY_SWEEP_OFFICIAL_RULES",
    "OPPONENT_ABILITY_SWEEP_OPERATION",
    "OPPONENT_ABILITY_SWEEP_SCHEMA_VERSION",
    "OPPONENT_ABILITY_SWEEP_TEMPLATE",
    "apply_counter_opponent_abilities",
    "counter_all_opponent_abilities",
    "eligible_opponent_ability_items",
    "is_mana_ability_stack_item",
    "opponent_ability_sweep_effect",
    "opponent_ability_sweep_node_capabilities",
    "opponent_ability_sweep_program_dependencies",
    "validate_opponent_ability_sweep_effect",
]
