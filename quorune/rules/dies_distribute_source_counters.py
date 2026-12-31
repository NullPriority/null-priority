"""Neutral owner for optional non-targeted death distribution of a source's counters.

CR 122.1, 122.6, 400.7, 603.2, 603.3a, 603.10a, 608.2c, 608.2d, 704.5q:
"When this creature dies, you may distribute a number of +1/+1 counters equal to
the number of +1/+1 counters on this creature among any number of creatures you
control."

Key rules invariants:
- Non-targeted: recipients are chosen on resolution, so hexproof, shroud, and
  protection do not exclude creatures the controller controls.
- Last-known information: the counter snapshot is captured from the dying
  permanent immediately before it leaves the battlefield (and before CR 704.5q
  +1/+1 / -1/-1 annihilation commits), so lethal -1/-1 counters do not reduce
  the number of +1/+1 counters distributed.
- Optional: submitting an empty allocation declines distribution with no state
  mutation; any non-empty allocation must distribute the exact LKI count with
  at least one counter per chosen creature (CR 608.2d).
- Atomic counter placement: routes through ``PlaceCountersOnTargetsIntent``
  (``resolution_allocation_version=3``) so counter quantity replacements and
  prohibitions apply natively across the batch.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_snapshot import permanent_counter_snapshot
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_choices.model import (
    DistributionChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    automatic_preparation,
    intent_completion,
    requested_preparation,
)
from ..semantic_choices.untargeted_distribution import validate_untargeted_distribution
from ..semantic_runtime.counter_and_stack_intents import PlaceCountersOnTargetsIntent
from .effect_shape_walkers import nested_effects


FIELD = "dies_distribute_source_counters_version"
VERSION = 1
SPEC_FIELD = "dies_distribute_source_counters"
OPERATION = "offer_dies_distribute_source_counters"
TEMPLATE = "dies-distribute-source-counters-v1"
MECHANIC = "dies-distribute-source-counters"
HANDLER_ID = "choice.counter.dies-distribute-source-counters.v1"

SNAPSHOT_FIELD = "dies_distribute_source_counter_snapshot"
COUNT_FIELD = "dies_distribute_source_counter_count"
ALLOCATION_FIELD = "counter_allocation"

EVENT = "creature.dies.self"
ACTIVE_ZONE = "battlefield"

SUPPORTED_COUNTER_NAMES: frozenset[str] = frozenset({"+1/+1"})

# Reuses existing trusted capabilities only (0 new capabilities).
DEPENDENCIES: tuple[str, ...] = (
    "counter.producer.source_death_placement",
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-122-counters",
    "cr-400-7-last-known-information",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

_ALLOWED_EFFECT_KEYS: frozenset[str] = frozenset(
    {"op", FIELD, SPEC_FIELD, "player", "amount", "counter_snapshot", "source"}
)
_ALLOWED_SPEC_KEYS: frozenset[str] = frozenset(
    {"counter_name", "optional", "controller_relation"}
)
_OFFER_EXTRA_KEYS: frozenset[str] = frozenset({"recipients"})
_RESPONSE_FIELDS: frozenset[str] = frozenset(
    {
        ALLOCATION_FIELD,
        "action",
        "action_id",
        "a",
        "cap",
        "reason",
        "plan",
        "next",
        "choice_schema",
        "label",
    }
)


def _validate_spec(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ValueError("dies_distribute_source_counters spec must be a mapping")
    data = thaw_value(raw)
    if not isinstance(data, Mapping) or frozenset(data.keys()) != _ALLOWED_SPEC_KEYS:
        raise ValueError(
            f"dies_distribute_source_counters spec keys must be {sorted(_ALLOWED_SPEC_KEYS)}"
        )
    counter_name = data["counter_name"]
    optional = data["optional"]
    controller_relation = data["controller_relation"]
    if type(counter_name) is not str or counter_name not in SUPPORTED_COUNTER_NAMES:
        raise ValueError(f"Unsupported counter_name: {counter_name!r}")
    if optional is not True:
        raise ValueError("dies_distribute_source_counters currently requires optional=True")
    if controller_relation != "you":
        raise ValueError(
            f"Unsupported controller_relation: {controller_relation!r}"
        )
    return {
        "counter_name": counter_name,
        "optional": True,
        "controller_relation": "you",
    }


def dies_distribute_source_counters_effect(
    *,
    counter_name: str = "+1/+1",
    optional: bool = True,
    controller_relation: str = "you",
) -> dict[str, Any]:
    """Return the closed descriptor for optional non-targeted death counter distribution."""
    spec = _validate_spec(
        {
            "counter_name": counter_name,
            "optional": optional,
            "controller_relation": controller_relation,
        }
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec,
        "player": "$controller",
        "amount": f"$context.{COUNT_FIELD}",
        "counter_snapshot": f"$context.{SNAPSHOT_FIELD}",
        "source": "$stack",
    }


def validate_dies_distribute_source_counters_effect(effect: Any) -> dict[str, Any]:
    """Validate one closed descriptor mapping and return its validated spec."""
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping):
        raise ValueError("Effect descriptor must be a mapping")
    if frozenset(raw.keys()) != _ALLOWED_EFFECT_KEYS:
        raise ValueError(
            f"Unexpected descriptor keys for {OPERATION!r}: {sorted(raw.keys())}"
        )
    if raw.get("op") != OPERATION:
        raise ValueError(f"Expected op {OPERATION!r}, got {raw.get('op')!r}")
    version = raw.get(FIELD)
    if type(version) is not int or version != VERSION:
        raise ValueError(f"Unsupported {FIELD}: {version!r}")
    spec = _validate_spec(raw[SPEC_FIELD])
    expected = dies_distribute_source_counters_effect(**spec)
    if dict(raw) != expected:
        raise ValueError(f"Descriptor payload mismatch for {OPERATION!r}")
    return spec


def dies_distribute_source_counters_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanics: Any,
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return trusted capability dependencies for a matching node, or () if invalid."""
    if cost_schema is not None or target_schema is not None:
        return ()
    effect_tuple = tuple(effects)
    if len(effect_tuple) != 1 or MECHANIC not in set(mechanics):
        return ()
    try:
        validate_dies_distribute_source_counters_effect(effect_tuple[0])
    except (KeyError, TypeError, ValueError):
        return ()
    return DEPENDENCIES


def dies_distribute_source_counters_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled semantic program and return its dependency tuple."""
    effects = tuple(getattr(program, "effects", ()))
    handlers = tuple(getattr(program, "handlers", ()))
    marked = tuple(
        eff
        for eff in nested_effects((*effects, *handlers))
        if isinstance(eff, Mapping) and eff.get("op") == OPERATION
    )
    coverage = set(getattr(program, "coverage", ()))
    if not marked and MECHANIC not in coverage:
        return ()
    if (
        effects != marked
        or len(effects) != 1
        or handlers
        or (getattr(program, "event", None), getattr(program, "active_zone", None))
        != (EVENT, ACTIVE_ZONE)
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "target_schema", None) is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in coverage
    ):
        raise ValueError(
            "Dies counter distribution requires its original non-targeted self-death trigger"
        )
    required = dies_distribute_source_counters_node_capabilities(
        effects=effects,
        target_schema=program.target_schema,
        mechanics=coverage,
        cost_schema=program.cost_schema,
    )
    if not required:
        raise ValueError(
            "Dies counter distribution requires its exact closed descriptor"
        )
    return required


def register_dies_distribute_source_counters_capabilities(
    program: Any,
) -> tuple[str, ...]:
    """Runtime requirement registration entry point."""
    return dies_distribute_source_counters_dependencies(program)


def capture_dies_distribute_source_counters_context(
    source: Any,
    program: Any,
    event: str,
    occurrence: Mapping[str, Any],
) -> dict[str, Any]:
    """Capture pre-departure LKI counter snapshot when the source creature dies.

    Because ``commit_state_based_zone_and_attachment_changes`` snapshots and
    dispatches ``creature.dies`` before ``commit_state_based_counter_removals``
    executes CR 704.5q annihilation, ``source.counters`` preserves the exact
    +1/+1 counters present immediately before the creature died (even when
    lethal -1/-1 counters were placed on it).
    """
    if not dies_distribute_source_counters_dependencies(program):
        return {}
    change = occurrence.get("card_zone_change_counter")
    if (
        event != "creature.dies"
        or occurrence.get("card") != source.ref
        or occurrence.get("from") != ACTIVE_ZONE
        or occurrence.get("to") != "graveyard"
        or occurrence.get("card_object_identity") != source.logical_object_id
        or type(change) is not int
        or change != source.zone_change_counter + 1
    ):
        raise ValueError(
            "Dies counter distribution requires the original battlefield death"
        )
    snapshot = permanent_counter_snapshot(source.counters)
    spec = validate_dies_distribute_source_counters_effect(program.effects[0])
    count = int(snapshot.get(spec["counter_name"], 0))
    return {
        SNAPSHOT_FIELD: dict(snapshot),
        COUNT_FIELD: count,
    }


def _validated_bound_effect(
    effect: Mapping[str, Any],
    *,
    actor: str,
    active_seats: tuple[str, ...],
) -> tuple[str, dict[str, Any], int, FrozenMap, str]:
    if not isinstance(effect, Mapping) or frozenset(effect.keys()) != _ALLOWED_EFFECT_KEYS:
        raise SemanticChoiceError("Dies counter distribution fields are malformed")
    if effect.get("op") != OPERATION:
        raise SemanticChoiceError("Dies counter distribution operation changed")
    version = effect.get(FIELD)
    if type(version) is not int or version != VERSION:
        raise SemanticChoiceError(f"Unsupported {FIELD}: {version!r}")
    try:
        spec = _validate_spec(effect[SPEC_FIELD])
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    player = effect.get("player")
    amount = effect.get("amount")
    snapshot = effect.get("counter_snapshot")
    source_ref = effect.get("source")
    if (
        type(player) is not str
        or player != actor
        or player not in active_seats
        or type(amount) is not int
        or amount < 0
        or not isinstance(snapshot, Mapping)
        or type(source_ref) is not str
        or not source_ref
        or source_ref.startswith("$")
    ):
        raise SemanticChoiceError(
            "Dies counter distribution chooser, count, snapshot, or source is malformed"
        )
    try:
        canonical_snapshot = permanent_counter_snapshot(snapshot)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    expected_amount = int(canonical_snapshot.get(spec["counter_name"], 0))
    if amount != expected_amount:
        raise SemanticChoiceError(
            "Dies counter distribution count does not match last-known information"
        )
    return player, spec, amount, canonical_snapshot, source_ref


def _eligible_controlled_creatures(
    query: Any,
    *,
    controller: str,
    counter_name: str,
    require_allowed: bool = True,
) -> dict[str, str]:
    recipients: dict[str, str] = {}
    for row in query.objects(zones=(ACTIVE_ZONE,), controller=controller):
        if row.phased_out or "creature" not in row.types:
            continue
        if require_allowed and not query.counter_placement_allowed(
            row.ref, counter_name, 1
        ):
            continue
        recipients[row.ref] = row.logical_object_id
    return recipients


@dataclass(frozen=True, slots=True)
class DiesDistributeSourceCountersChoiceHandler:
    """Resolve optional non-targeted LKI counter distribution among controlled creatures."""

    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = (
        "CR 122.1",
        "CR 122.6",
        "CR 400.7",
        "CR 603.2",
        "CR 603.3a",
        "CR 603.10a",
        "CR 608.2c",
        "CR 608.2d",
        "CR 704.5q",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.source_death_placement",
    )
    continuation_fields: tuple[str, ...] = (
        FIELD,
        SPEC_FIELD,
        "player",
        "amount",
        "counter_snapshot",
        "source",
        "recipients",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "source",
    )
    mutation_path: tuple[str, ...] = (
        "PlaceCountersOnTargetsIntent",
        "resolve_counter_placement_targets",
    )
    replay_fixture: str = "dies-distribute-source-counters"
    test_modules: tuple[str, ...] = (
        "tests.test_dies_distribute_source_counters_e2e",
    )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        player, spec, amount, snapshot, source_ref = _validated_bound_effect(
            effect,
            actor=context.actor,
            active_seats=context.query.active_seats,
        )
        counter_name = spec["counter_name"]
        continuation = FrozenMap(
            {
                "op": self.operation,
                FIELD: VERSION,
                SPEC_FIELD: spec,
                "player": player,
                "amount": amount,
                "counter_snapshot": snapshot,
                "source": source_ref,
            }
        )
        if amount == 0:
            return automatic_preparation(
                continuation_effect=continuation,
                reason=f"The dying permanent had no {counter_name} counters to distribute",
            )
        recipients = _eligible_controlled_creatures(
            context.query,
            controller=player,
            counter_name=counter_name,
        )
        if not recipients:
            return automatic_preparation(
                continuation_effect=continuation,
                reason=f"No eligible creature controlled by {player} can receive {counter_name} counters",
            )
        return requested_preparation(
            prompt=(
                f"You may distribute {amount} {counter_name} counter"
                f"{'s' if amount != 1 else ''} among any number of creatures you control "
                "(submit an empty map to decline)."
            ),
            choice=DistributionChoice(
                ALLOCATION_FIELD,
                tuple(sorted(recipients)),
                exact_total=amount,
                minimum_each=1,
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "source": source_ref,
                    "counter_name": counter_name,
                    "total": amount,
                    "optional": True,
                }
            ),
            continuation_effect=FrozenMap({**continuation, "recipients": recipients}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        sealed = continuation.effect
        if not isinstance(sealed, Mapping):
            raise SemanticChoiceError("Dies counter distribution continuation is malformed")
        actor = continuation.semantic_frame.controller
        instruction = {
            key: value for key, value in sealed.items() if key not in _OFFER_EXTRA_KEYS
        }
        player, spec, amount, _snapshot, _source_ref = _validated_bound_effect(
            instruction,
            actor=actor,
            active_seats=query.active_seats,
        )
        stack = query.stack_object(continuation.stack_ref)
        if stack is None or stack.controller != player:
            raise SemanticChoiceError(
                "Dies counter distribution lost its resolving stack ability"
            )
        recipients = sealed.get("recipients")
        if (
            amount == 0
            or not isinstance(recipients, Mapping)
            or not recipients
            or any(
                type(ref) is not str or not ref or type(identity) is not str or not identity
                for ref, identity in recipients.items()
            )
        ):
            raise SemanticChoiceError(
                "Dies counter distribution recipients are malformed"
            )
        if not isinstance(response, Mapping) or set(response) - _RESPONSE_FIELDS:
            raise SemanticChoiceError(
                "Dies counter distribution response contains unexpected fields"
            )
        allocation = response.get(ALLOCATION_FIELD)
        if not isinstance(allocation, Mapping):
            raise SemanticChoiceError(
                f"Expected a mapping for {ALLOCATION_FIELD!r}"
            )
        counter_name = spec["counter_name"]
        normalized = validate_untargeted_distribution(
            allocation,
            total=amount,
            legal_recipients=tuple(sorted(recipients)),
            exact_total=True,
            minimum_each=1,
            allow_empty=True,
        )
        if not normalized:
            return SemanticChoiceCompletion()
        current = _eligible_controlled_creatures(
            query,
            controller=player,
            counter_name=counter_name,
            require_allowed=False,
        )
        for ref, share in normalized.items():
            if current.get(ref) != recipients[ref]:
                raise SemanticChoiceError(
                    f"Chosen creature {ref!r} changed before counter placement"
                )
            if not query.counter_placement_allowed(ref, counter_name, share):
                raise SemanticChoiceError(
                    f"Placing {share} {counter_name} counter(s) on {ref!r} is not allowed"
                )
        refs = tuple(sorted(normalized))
        return intent_completion(
            intent=PlaceCountersOnTargetsIntent(
                actor=player,
                object_refs=refs,
                maximum_targets=amount,
                counter_name=counter_name,
                amount=1,
                reason="Distribute counters from dying creature",
                source_ref=continuation.stack_ref,
                target_shares=FrozenMap(normalized),
                resolution_allocation_version=3,
            ),
        )


__all__ = [
    "ACTIVE_ZONE",
    "ALLOCATION_FIELD",
    "CORE_MECHANICS",
    "COUNT_FIELD",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "HANDLER_ID",
    "MECHANIC",
    "OPERATION",
    "SNAPSHOT_FIELD",
    "SPEC_FIELD",
    "SUPPORTED_COUNTER_NAMES",
    "TEMPLATE",
    "VERSION",
    "DiesDistributeSourceCountersChoiceHandler",
    "capture_dies_distribute_source_counters_context",
    "dies_distribute_source_counters_dependencies",
    "dies_distribute_source_counters_effect",
    "dies_distribute_source_counters_node_capabilities",
    "register_dies_distribute_source_counters_capabilities",
    "validate_dies_distribute_source_counters_effect",
]
