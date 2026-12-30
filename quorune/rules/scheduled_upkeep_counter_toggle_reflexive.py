"""Neutral owner for each-player upkeep counter-toggle with reflexive sacrifice damage.

CR 120.3, 122.1, 122.6, 503.1, 603.2, 603.3, 603.12, 701.17a:
"At the beginning of each player's upkeep, that player may put a <counter>
counter on this artifact or remove a <counter> counter from it. Then if it has
<threshold> or more <counter> counters on it, sacrifice this artifact. When you
do, it deals <damage> damage to each creature."

Key rules invariants:
- The active player whose upkeep it is chooses one of: ``add_counter``,
  ``remove_counter`` (only legal when at least 1 counter of that kind is on the
  source and removal is not prohibited), or ``none``.
- Counter addition routes through ``prepare_counter_placements`` /
  ``commit_prepared_counter_placements`` (respecting prohibitions and quantity
  replacements).
- Counter removal routes through ``plan_counter_removal_effect`` /
  ``commit_counter_removal_effect`` (respecting removal prohibitions).
- The counter-threshold sacrifice check happens ONLY during resolution of this
  triggered ability (putting the threshold counter on by another effect does
  not immediately sacrifice the source).
- When the source is sacrificed by this resolving triggered ability, a real
  CR 603.12 reflexive triggered ability is placed onto the stack via
  ``enqueue_trigger_batch`` so players receive priority to respond before
  damage is dealt to each creature.
- Reuses strictly existing trusted capabilities across traditional,
  commander_duel, and commander_review (0 new capability IDs).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    commit_prepared_counter_placements,
    prepare_counter_placements,
)
from ..counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..sacrifice_prohibition_model import sacrifice_is_prohibited
from ..semantic_runtime.counter_permissions import removal_prohibited
from .scheduled_player_shapes import (
    SCHEDULED_PLAYER_CAPABILITY,
    SCHEDULED_PLAYER_DEPARTURE_COVERAGE,
    SCHEDULED_PLAYER_MECHANIC,
)


TEMPLATE = "each-player-upkeep-counter-toggle-reflexive-damage-v1"
OPERATION = "scheduled_upkeep_counter_toggle_reflexive_damage"
REFLEXIVE_DAMAGE_OPERATION = "scheduled_upkeep_counter_toggle_reflexive_damage_trigger"
EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
VARIANT = "each_player_upkeep"
VERSION = 1
FIELD = "upkeep_counter_toggle_reflexive_version"
CHOICE_ADD = "add_counter"
CHOICE_REMOVE = "remove_counter"
CHOICE_NONE = "none"
VALID_CHOICES = frozenset({CHOICE_ADD, CHOICE_REMOVE, CHOICE_NONE})
CHOICE_FIELD = "counter_action"

EACH_PLAYER_UPKEEP_CONDITION_DICT = {
    "all": [{"field": "step", "op": "eq", "value": "upkeep"}]
}
EACH_PLAYER_UPKEEP_CONDITION: FrozenMap = FrozenMap(
    EACH_PLAYER_UPKEEP_CONDITION_DICT
)

CORE_MECHANICS = (
    SCHEDULED_PLAYER_MECHANIC,
    "cr-603-handling-triggered-abilities",
    "cr-122-counters",
    "sacrifice",
    "cr-120-damage",
)

DEPENDENCIES = (
    SCHEDULED_PLAYER_CAPABILITY,
    "trigger.placement.apnap",
    "counter.placement.quantity_replacement",
    "counter.placement.prohibition.static",
    "counter.removal.fixed_source_effect",
    "counter.removal.prohibition.static",
    "permanent.sacrifice.fixed_source",
    "damage.batch.fixed_set",
    "damage.amount.positive",
    "damage.source.stack_current_or_lki",
    "damage.result.creature_mark",
)

_CONTINUATION_KEYS = frozenset(
    {
        "op",
        "player",
        "source",
        "source_type",
        "counter_name",
        "threshold",
        "damage_amount",
        "schema_version",
        FIELD,
        "_choice_actor",
        "_controller",
        "_legal_choices",
        "_reason",
        "_stack_ref",
    }
)


@dataclass(frozen=True, slots=True)
class UpkeepCounterToggleResult:
    """Committed outcome of resolving one upkeep counter-toggle trigger."""

    controller: str
    event_player: str
    source_ref: str
    choice: str
    counter_name: str
    counter_delta: int
    counters_after: int
    sacrificed: bool
    reflexive_triggered: bool
    reflexive_stack_ref: str | None


def upkeep_counter_toggle_effect(
    *,
    counter_name: str,
    threshold: int,
    damage_amount: int,
    source_type: str = "artifact",
    player: str = "$context.player",
) -> dict[str, Any]:
    """Return the canonical closed effect dict for the upkeep counter-toggle trigger."""
    if type(counter_name) is not str or not counter_name.strip():
        raise ValueError("counter_name must be a non-empty string")
    if type(threshold) is not int or threshold < 1:
        raise ValueError("threshold must be a positive integer")
    if type(damage_amount) is not int or damage_amount < 1:
        raise ValueError("damage_amount must be a positive integer")
    if source_type not in {"artifact", "creature", "enchantment", "permanent"}:
        raise ValueError(f"Unsupported source_type: {source_type!r}")
    return {
        "op": OPERATION,
        "player": player,
        "source": "$source",
        "source_type": source_type,
        "counter_name": counter_name.strip().casefold(),
        "threshold": threshold,
        "damage_amount": damage_amount,
        "schema_version": VERSION,
        FIELD: 1,
    }


def uses_upkeep_counter_toggle(effect: Any) -> bool:
    """Return True if ``effect`` is marked as this operation."""
    return isinstance(effect, Mapping) and (
        FIELD in effect or effect.get("op") == OPERATION
    )


def _matches_symbolic_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping):
        return False
    expected_keys = {
        "op",
        "player",
        "source",
        "source_type",
        "counter_name",
        "threshold",
        "damage_amount",
        "schema_version",
        FIELD,
    }
    if set(raw) != expected_keys:
        return False
    return (
        raw.get("op") == OPERATION
        and raw.get("player") == "$context.player"
        and raw.get("source") == "$source"
        and raw.get("source_type") in {"artifact", "creature", "enchantment", "permanent"}
        and type(raw.get("counter_name")) is str
        and bool(raw["counter_name"].strip())
        and type(raw.get("threshold")) is int
        and raw["threshold"] >= 1
        and type(raw.get("damage_amount")) is int
        and raw["damage_amount"] >= 1
        and type(raw.get("schema_version")) is int
        and raw["schema_version"] == VERSION
        and type(raw.get(FIELD)) is int
        and raw[FIELD] == 1
    )


def upkeep_counter_toggle_node_capabilities(
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return required trusted capabilities iff the node matches the exact closed shape."""
    if len(effects) != 1 or target_schema is not None:
        return ()
    if not _matches_symbolic_effect(effects[0]):
        return ()
    if mechanic_ids and SCHEDULED_PLAYER_MECHANIC not in set(mechanic_ids):
        return ()
    return DEPENDENCIES


def upkeep_counter_toggle_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return dependencies for a full SemanticProgram."""
    from .effect_shape_walkers import nested_effects

    marked = tuple(
        effect
        for effect in nested_effects((program.effects, program.handlers))
        if uses_upkeep_counter_toggle(effect)
    )
    if not marked:
        return ()
    owned = upkeep_counter_toggle_node_capabilities(
        program.effects, program.target_schema, program.coverage
    )
    if (
        not owned
        or tuple(program.effects) != marked
        or program.event != EVENT
        or program.active_zone != ACTIVE_ZONE
        or thaw_value(program.event_condition) != EACH_PLAYER_UPKEEP_CONDITION_DICT
        or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage
        or "intervening_condition" in program.coverage
        or program.cost_schema is not None
        or program.trigger_limit is not None
        or program.handlers
    ):
        raise ValueError(
            "Upkeep counter-toggle reflexive trigger requires the exact untargeted "
            "each-player upkeep trigger"
        )
    return owned


def bind_upkeep_counter_toggle(
    host: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Seal the active upkeep player and source reference from the stack item."""
    if not uses_upkeep_counter_toggle(effect):
        return effect
    if not _matches_symbolic_effect(effect):
        raise ValueError("Upkeep counter-toggle effect has malformed symbolic fields")
    seat = item.context.get("player")
    if (
        item.kind != "triggered_ability"
        or item.targets
        or item.context.get("event") != EVENT
        or item.context.get("step") != "upkeep"
        or type(seat) is not str
        or seat not in host.state.players
    ):
        raise ValueError("Upkeep counter-toggle lost its original scheduled participant")
    if not host.state.players[seat].in_game:
        return None
    source_ref = item.context.get("source_ref") or getattr(item, "source_ref", None)
    if not source_ref and getattr(item, "source_object_id", None):
        src_card = host.state.cards.get(item.source_object_id)
        if src_card is not None:
            source_ref = src_card.ref
    if type(source_ref) is not str or not source_ref:
        raise ValueError("Upkeep counter-toggle lost its source reference")
    return {
        **dict(thaw_value(effect)),
        "player": seat,
        "source": source_ref,
    }


def _decode_resolved_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        raise GameRuleError("Resolved upkeep counter-toggle has wrong operation")
    raw = dict(thaw_value(effect))
    player = raw.get("player")
    source_ref = raw.get("source")
    counter_name = raw.get("counter_name")
    threshold = raw.get("threshold")
    damage_amount = raw.get("damage_amount")
    if (
        type(player) is not str
        or not player
        or player.startswith("$")
        or type(source_ref) is not str
        or not source_ref
        or source_ref.startswith("$")
        or type(counter_name) is not str
        or not counter_name
        or type(threshold) is not int
        or threshold < 1
        or type(damage_amount) is not int
        or damage_amount < 1
        or raw.get("schema_version") != VERSION
        or raw.get(FIELD) != 1
    ):
        raise GameRuleError("Resolved upkeep counter-toggle has malformed fields")
    return raw


def _coerce_choice(decision: str | Mapping[str, Any] | None) -> str:
    if decision is None:
        return CHOICE_NONE
    if type(decision) is str and decision in VALID_CHOICES:
        return decision
    if isinstance(decision, Mapping) and set(decision) == {CHOICE_FIELD}:
        val = decision[CHOICE_FIELD]
        if type(val) is str and val in VALID_CHOICES:
            return val
    from ..semantic_choices.model import SemanticChoiceError

    raise SemanticChoiceError(
        f"Counter toggle choice must be one of {sorted(VALID_CHOICES)}"
    )


def _find_card_by_ref(host: Any, source_ref: str) -> Any:
    for card in host.state.cards.values():
        if getattr(card, "ref", None) == source_ref:
            return card
    return None


def legal_counter_toggle_choices(
    host: Any,
    card: Any,
    counter_name: str,
) -> tuple[str, ...]:
    """Return legal choices for the scheduled player given current board state."""
    choices = [CHOICE_NONE]
    if card is None or card.zone != "battlefield" or card.phased_out:
        return tuple(choices)
    choices.append(CHOICE_ADD)
    current = int(getattr(card, "counters", {}).get(counter_name, 0))
    if current > 0 and not removal_prohibited(host.state, card, counter_name):
        choices.append(CHOICE_REMOVE)
    return tuple(choices)


def _apply_counter_choice(
    host: Any,
    card: Any,
    *,
    event_player: str,
    source_ref: str,
    counter_name: str,
    choice: str,
) -> int:
    if choice == CHOICE_NONE:
        return 0
    if choice == CHOICE_ADD:
        try:
            prepared = prepare_counter_placements(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=card.object_id,
                        counter_name=counter_name,
                        amount=1,
                        placing_player=event_player,
                        source_ref=source_ref,
                        effect_generated=True,
                    ),
                ),
            )
            results = commit_prepared_counter_placements(
                host, prepared, reason=OPERATION
            )
            return sum(getattr(r, "placed", 0) for r in results)
        except CounterPlacementError:
            return 0
    if choice == CHOICE_REMOVE:
        current = int(getattr(card, "counters", {}).get(counter_name, 0))
        if current <= 0 or removal_prohibited(host.state, card, counter_name):
            from ..semantic_choices.model import SemanticChoiceError

            raise SemanticChoiceError(
                f"Cannot remove a {counter_name} counter when none exist or removal is prohibited"
            )
        try:
            plan = plan_counter_removal_effect(
                host,
                CounterRemoval(
                    object_id=card.object_id,
                    counter_name=counter_name,
                    amount=1,
                    expected_zone="battlefield",
                    expected_logical_object_id=card.logical_object_id,
                ),
            )
            result = commit_counter_removal_effect(host, plan, actor=event_player)
            return -int(getattr(result, "removed", 0))
        except CounterRemovalError:
            return 0
    from ..semantic_choices.model import SemanticChoiceError

    raise SemanticChoiceError(f"Unsupported counter toggle choice: {choice!r}")


def enqueue_reflexive_damage_trigger(
    host: Any,
    *,
    controller: str,
    source_object_id: str,
    source_ref: str,
    source_logical_object_id: str,
    damage_amount: int,
    parent_stack_ref: str = "",
) -> str:
    """CR 603.12: place the reflexive 'deals N damage to each creature' trigger on the stack."""
    from ..entity_models import StackItem
    from ..trigger_processing import enqueue_trigger_batch

    ref = host._next_ref("S")
    reflexive_item = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=f"Reflexive trigger — deal {damage_amount} damage to each creature",
        source_object_id=source_object_id or None,
        card_object_id=None,
        targets=[],
        visibility=list(host.seats),
        context={
            "event": "trigger.reflexive",
            "reflexive_parent": parent_stack_ref,
            "source_ref": source_ref,
            "source_logical_object_id": source_logical_object_id,
            "dynamic_effects": [
                {
                    "op": REFLEXIVE_DAMAGE_OPERATION,
                    "source": source_ref,
                    "damage_amount": damage_amount,
                    "schema_version": VERSION,
                    FIELD: 1,
                }
            ],
        },
    )
    enqueue_trigger_batch(host, [reflexive_item])
    return ref


def resolve_reflexive_damage_trigger(
    host: Any,
    effect: Mapping[str, Any],
    *,
    controller: str,
) -> tuple[str, ...]:
    """Resolve the reflexive damage trigger by dealing damage to each unphased creature."""
    source_ref = effect["source"]
    damage_amount = effect["damage_amount"]
    damaged: list[str] = []
    for card in tuple(host.state.cards.values()):
        if card.zone != "battlefield" or card.phased_out:
            continue
        effective = host._effective_card_data(card)
        type_line = str(effective.get("type_line") or "")
        type_parts = host._type_parts(type_line)
        card_types = type_parts[0] if isinstance(type_parts, tuple) and type_parts else type_parts
        if "creature" not in {str(p).casefold() for p in card_types}:
            continue
        host.apply_effect(
            {
                "op": "damage",
                "source": source_ref,
                "target": card.ref,
                "amount": damage_amount,
            },
            actor=controller,
        )
        damaged.append(card.ref)
    return tuple(damaged)


def resolve_upkeep_counter_toggle(
    host: Any,
    effect: Mapping[str, Any],
    *,
    controller: str,
    decision: str | Mapping[str, Any] | None = None,
    parent_stack_ref: str = "",
) -> UpkeepCounterToggleResult:
    """Resolve the upkeep counter-toggle and enqueue a CR 603.12 reflexive trigger on sacrifice."""
    raw = _decode_resolved_effect(effect)
    event_player = raw["player"]
    source_ref = raw["source"]
    counter_name = raw["counter_name"]
    threshold = raw["threshold"]
    damage_amount = raw["damage_amount"]
    effective_decision = decision if decision is not None else raw.get(CHOICE_FIELD)
    choice = _coerce_choice(effective_decision)
    card = _find_card_by_ref(host, source_ref)
    if card is None or card.zone != "battlefield" or card.phased_out:
        return UpkeepCounterToggleResult(
            controller, event_player, source_ref, choice, counter_name, 0, 0, False, False, None
        )
    if choice not in legal_counter_toggle_choices(host, card, counter_name):
        from ..semantic_choices.model import SemanticChoiceError

        raise SemanticChoiceError(f"Choice {choice!r} is not legal for current state")
    original_logical_id = card.logical_object_id
    delta = _apply_counter_choice(
        host,
        card,
        event_player=event_player,
        source_ref=source_ref,
        counter_name=counter_name,
        choice=choice,
    )
    counters_after = int(getattr(card, "counters", {}).get(counter_name, 0))
    sacrificed = False
    reflexive_ref: str | None = None
    if (
        counters_after >= threshold
        and card.zone == "battlefield"
        and not card.phased_out
        and card.logical_object_id == original_logical_id
        and card.controller == controller
        and not sacrifice_is_prohibited(host.state, card)
    ):
        host.apply_effect(
            {"op": "sacrifice", "card": card.ref, "reason": OPERATION},
            actor=controller,
        )
        moved = host.state.cards.get(card.object_id)
        sacrificed = moved is not None and (
            moved.zone != "battlefield" or moved.logical_object_id != original_logical_id
        )
        if sacrificed:
            reflexive_ref = enqueue_reflexive_damage_trigger(
                host,
                controller=controller,
                source_object_id=card.object_id,
                source_ref=source_ref,
                source_logical_object_id=original_logical_id,
                damage_amount=damage_amount,
                parent_stack_ref=parent_stack_ref,
            )
    return UpkeepCounterToggleResult(
        controller,
        event_player,
        source_ref,
        choice,
        counter_name,
        delta,
        counters_after,
        sacrificed,
        sacrificed,
        reflexive_ref,
    )


def prepare_upkeep_counter_toggle(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the scheduled upkeep player's counter-toggle choice."""
    from ..semantic_choices.model import (
        ScalarChoice,
        automatic_preparation,
        requested_preparation,
    )

    raw = _decode_resolved_effect(effect)
    event_player = raw["player"]
    source_ref = raw["source"]
    counter_name = raw["counter_name"]
    controller = (
        getattr(context, "stack_controller", None)
        or getattr(context, "controller", None)
        or getattr(context, "actor", None)
    )
    reason = str(getattr(context, "reason", None) or OPERATION)
    stack_ref = str(getattr(context, "stack_ref", None) or "")
    player_state = host.state.players.get(event_player)
    if player_state is None or not player_state.in_game:
        return automatic_preparation(reason="scheduled_player_departed")
    card = _find_card_by_ref(host, source_ref)
    if card is None or card.zone != "battlefield" or card.phased_out:
        return automatic_preparation(reason="source_left_battlefield")
    legal_choices = legal_counter_toggle_choices(host, card, counter_name)
    continuation = FrozenMap(
        {
            "op": OPERATION,
            "player": event_player,
            "source": source_ref,
            "source_type": raw["source_type"],
            "counter_name": counter_name,
            "threshold": raw["threshold"],
            "damage_amount": raw["damage_amount"],
            "schema_version": VERSION,
            FIELD: 1,
            "_choice_actor": event_player,
            "_controller": controller,
            "_legal_choices": legal_choices,
            "_reason": reason,
            "_stack_ref": stack_ref,
        }
    )
    return requested_preparation(
        prompt=(
            f"You may put a {counter_name} counter on {source_ref}, "
            f"remove one from it, or choose 'none'."
        ),
        choice=ScalarChoice(
            field_name=CHOICE_FIELD,
            legal_values=legal_choices,
        ),
        public_context=FrozenMap(
            {
                "operation": OPERATION,
                "player": event_player,
                "source": source_ref,
                "counter_name": counter_name,
                "legal_choices": list(legal_choices),
            }
        ),
        continuation_effect=continuation,
    )


def complete_upkeep_counter_toggle(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the scheduled upkeep player's counter action and emit a DomainEffectIntent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Upkeep counter-toggle response must be a mapping")
    eff = continuation.effect if hasattr(continuation, "effect") else continuation
    if set(eff) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Upkeep counter-toggle continuation is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("Upkeep counter-toggle actor is no longer active")
    if set(response) - {"action_id", "action", "choice_schema"} != {CHOICE_FIELD}:
        raise SemanticChoiceError(f"Response must contain only {CHOICE_FIELD!r}")
    chosen = response[CHOICE_FIELD]
    legal_choices = tuple(eff["_legal_choices"])
    if type(chosen) is not str or chosen not in legal_choices:
        raise SemanticChoiceError(f"Counter action must be one of {legal_choices!r}")
    domain_effect = {
        "op": OPERATION,
        "player": eff["player"],
        "source": eff["source"],
        "source_type": eff["source_type"],
        "counter_name": eff["counter_name"],
        "threshold": eff["threshold"],
        "damage_amount": eff["damage_amount"],
        "schema_version": VERSION,
        FIELD: 1,
        CHOICE_FIELD: chosen,
        "_controller": eff["_controller"],
        "_stack_ref": eff["_stack_ref"],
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
class UpkeepCounterToggleChoiceHandler:
    """Semantic choice handler implementing the full protocol for upkeep counter toggle."""

    operation: str = OPERATION
    handler_id: str = "choice.trigger.scheduled-upkeep-counter-toggle-reflexive.v1"
    schema_version: int = VERSION
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 122.1",
        "CR 122.6",
        "CR 503.1",
        "CR 603.2",
        "CR 603.3",
        "CR 603.12",
        "CR 701.17a",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = tuple(sorted(_CONTINUATION_KEYS))
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "operation",
        "player",
        "source",
        "counter_name",
        "legal_choices",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "resolve_upkeep_counter_toggle",
        "enqueue_reflexive_damage_trigger",
        "resolve_reflexive_damage_trigger",
    )
    replay_fixture: str = "scheduled-upkeep-counter-toggle-reflexive-damage"
    test_modules: tuple[str, ...] = ("tests.test_scheduled_upkeep_and_end_step_triggers_e2e",)

    def prepare_with_host(
        self, host: Any, effect: Mapping[str, Any], context: Any
    ) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_upkeep_counter_toggle(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_upkeep_counter_toggle(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "Upkeep counter-toggle choice requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(
        self, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "Upkeep counter-toggle choice requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


OPS: frozenset[str] = frozenset({OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = (UpkeepCounterToggleChoiceHandler(),)


def bind_upkeep_counter_toggle_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Adapter matching ``semantic_runtime.dispatch_extensions._BINDERS``."""
    bound = bind_upkeep_counter_toggle(host, item, raw_effect)
    return dict(bound) if bound is not None else None


def execute_upkeep_counter_toggle_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: handler emits ``DomainEffectIntent`` routed to ``damage_life_and_turns``."""
    raise TypeError(
        f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}"
    )


__all__ = [
    "ACTIVE_ZONE",
    "CHOICE_ADD",
    "CHOICE_FIELD",
    "CHOICE_HANDLERS",
    "CHOICE_NONE",
    "CHOICE_REMOVE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EACH_PLAYER_UPKEEP_CONDITION",
    "EACH_PLAYER_UPKEEP_CONDITION_DICT",
    "EVENT",
    "FIELD",
    "INTENT_TYPES",
    "OPERATION",
    "OPS",
    "REFLEXIVE_DAMAGE_OPERATION",
    "TEMPLATE",
    "VALID_CHOICES",
    "VARIANT",
    "VERSION",
    "UpkeepCounterToggleChoiceHandler",
    "UpkeepCounterToggleResult",
    "bind_upkeep_counter_toggle",
    "bind_upkeep_counter_toggle_effect",
    "complete_upkeep_counter_toggle",
    "enqueue_reflexive_damage_trigger",
    "execute_upkeep_counter_toggle_intent",
    "legal_counter_toggle_choices",
    "prepare_upkeep_counter_toggle",
    "resolve_reflexive_damage_trigger",
    "resolve_upkeep_counter_toggle",
    "upkeep_counter_toggle_effect",
    "upkeep_counter_toggle_node_capabilities",
    "upkeep_counter_toggle_program_dependencies",
    "uses_upkeep_counter_toggle",
]
