"""Neutral owner for ETB each-kind counter increment-or-remove adjustments.

CR 115.3, 115.6, 122.1, 122.6, 603.2, 608.2b, 614.16, 616.1:
"When this creature enters, for each kind of counter on target permanent,
put another counter of that kind on it or remove one from it."

Reuses existing trusted capabilities (0 new capabilities):
- counter.placement.quantity_replacement
- counter.producer.fixed_effect
- counter.producer.target_each_kind_increment
- counter.removal.fixed_effect
- target.revalidate_resolution
- trigger.effect.fixed_event
- trigger.placement.apnap
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..counter_names import normalized_counter_name
from ..counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    place_counters,
)
from ..counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..counter_snapshot import permanent_counter_snapshot
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError
from ..semantic_runtime.counter_permissions import removal_prohibited
from ..semantic_runtime.intents import IntentPlan


OPERATION = "adjust_each_counter_kind_on_target"
MECHANIC = "etb-each-kind-counter-adjust"
TEMPLATE_ID = "etb-each-kind-counter-adjust-v1"
FIELD = "etb_each_kind_counter_adjust_version"
VERSION = 1
CHOICE_FIELD = "counter_kind_choices"
REASON_FIELD = "reason"
REPLACEMENT_SELECTIONS_FIELD = "_replacement_selections"
EVENT_CODE = "counter.etb_each_kind_adjust"

ACTION_ADD = "add"
ACTION_REMOVE = "remove"
VALID_ADJUSTMENTS = frozenset({ACTION_ADD, ACTION_REMOVE})

EVENT = "permanent.enter"
ACTIVE_ZONE = "battlefield"
VARIANT = "source_enters_or_dies"

TARGET_ZONES = ("battlefield",)
TARGET_CATEGORIES = ("permanent",)
TARGET_COUNT = 1

BASE_DEPENDENCIES: tuple[str, ...] = (
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "counter.producer.target_each_kind_increment",
    "counter.removal.fixed_effect",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
)

DEPENDENCIES: tuple[str, ...] = tuple(
    sorted((*BASE_DEPENDENCIES, "trigger.placement.apnap"))
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-122-counters",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

_UNBOUND_FIELDS = frozenset({"op", "schema_version", "target", "source"})
_BOUND_OPTIONAL_FIELDS = frozenset({REASON_FIELD, REPLACEMENT_SELECTIONS_FIELD, CHOICE_FIELD})


def etb_each_kind_counter_adjust_target_schema() -> dict[str, Any]:
    return {
        "zones": list(TARGET_ZONES),
        "categories": list(TARGET_CATEGORIES),
        "count": TARGET_COUNT,
    }


def etb_each_kind_counter_adjust_effect() -> dict[str, Any]:
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "target": "$target.0",
        "source": "$source",
    }


def normalize_counter_kind_choices(raw_choices: Any) -> dict[str, str]:
    """Validate and normalize a mapping of counter kind -> 'add' | 'remove'."""
    if not isinstance(raw_choices, Mapping):
        raise ValueError("Each-kind counter adjustment choices must be a mapping")
    normalized: dict[str, str] = {}
    for raw_kind, raw_action in raw_choices.items():
        if type(raw_kind) is not str or not raw_kind.strip():
            raise ValueError("Counter kind choice keys must be nonempty strings")
        kind = normalized_counter_name(raw_kind)
        if kind in normalized:
            raise ValueError(
                f"Counter kind choice keys must remain unique after normalization: {kind!r}"
            )
        if type(raw_action) is not str or raw_action not in VALID_ADJUSTMENTS:
            raise ValueError(
                f"Counter kind adjustment for {kind!r} must be 'add' or 'remove'"
            )
        normalized[kind] = raw_action
    return dict(sorted(normalized.items()))


def decode_etb_each_kind_counter_adjust(
    effect: Mapping[str, Any],
    *,
    bound: bool = False,
) -> tuple[str | None, str, dict[str, str]]:
    """Strictly decode an unbound or bound each-kind counter adjustment effect."""
    if not isinstance(effect, Mapping):
        raise ValueError("Each-kind counter adjustment effect must be a mapping")
    allowed = _UNBOUND_FIELDS | _BOUND_OPTIONAL_FIELDS if bound else _UNBOUND_FIELDS
    unknown = sorted(set(effect) - allowed)
    missing = sorted(_UNBOUND_FIELDS - set(effect))
    if unknown or missing:
        raise ValueError("Each-kind counter adjustment fields are malformed")
    if (
        effect["op"] != OPERATION
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != VERSION
    ):
        raise ValueError("Each-kind counter adjustment requires its closed instruction")
    target = effect["target"]
    source = effect["source"]
    if bound:
        if target is not None and (type(target) is not str or not target or target.startswith("$")):
            raise ValueError("Each-kind counter adjustment requires a resolved target reference")
        if type(source) is not str or not source or source.startswith("$"):
            raise ValueError("Each-kind counter adjustment requires a resolved source reference")
        raw_choices = effect.get(CHOICE_FIELD)
        choices = {} if raw_choices is None else normalize_counter_kind_choices(raw_choices)
        return target, source, choices
    if dict(effect) != etb_each_kind_counter_adjust_effect():
        raise ValueError("Each-kind counter adjustment requires the original target and source")
    return target, source, {}


def etb_each_kind_counter_adjust_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return existing trusted capabilities for a valid ETB each-kind adjust node."""
    if (
        cost_schema is not None
        or MECHANIC not in mechanic_ids
        or not isinstance(effects, Sequence)
        or isinstance(effects, (str, bytes))
        or len(effects) != 1
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    expected_schema = etb_each_kind_counter_adjust_target_schema()
    if (
        type(target_schema.get("count")) is not int
        or thaw_value(target_schema) != expected_schema
        or not {"cr-115-targets", "cr-122-counters"}.issubset(mechanic_ids)
    ):
        return ()
    try:
        decode_etb_each_kind_counter_adjust(effects[0])
    except (TypeError, ValueError):
        return ()
    caps = list(BASE_DEPENDENCIES)
    if "cr-603-handling-triggered-abilities" in mechanic_ids:
        caps.append("trigger.placement.apnap")
    return tuple(sorted(set(caps)))


def etb_each_kind_counter_adjust_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    has_op = any(
        isinstance(effect, Mapping) and effect.get("op") == OPERATION
        for effect in effects
    )
    if not has_op and MECHANIC not in coverage:
        return ()
    if (
        getattr(program, "event", None) not in {EVENT, "permanent.enter.self"}
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
    ):
        raise ValueError(
            "ETB each-kind counter adjustment requires an unconditional battlefield entry trigger program"
        )
    mechanic_ids = tuple(dict.fromkeys((*CORE_MECHANICS, *coverage)))
    required = etb_each_kind_counter_adjust_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=mechanic_ids,
        cost_schema=None,
    )
    if not required:
        raise ValueError(
            "ETB each-kind counter adjustment program has an invalid effect or target schema"
        )
    return required


def plan_each_kind_adjustments(
    counters: Mapping[str, Any],
    choices: Mapping[str, str] | None,
) -> tuple[tuple[str, str], ...]:
    """Snapshot positive counter kinds and validate one 'add'/'remove' choice per kind."""
    snapshot = permanent_counter_snapshot(counters)
    if not snapshot:
        if choices:
            raise ValueError("Cannot specify counter choices when target has no counters")
        return ()
    normalized_choices = normalize_counter_kind_choices({} if choices is None else choices)
    present_kinds = set(snapshot.keys())
    chosen_kinds = set(normalized_choices.keys())
    missing = sorted(present_kinds - chosen_kinds)
    extra = sorted(chosen_kinds - present_kinds)
    if missing:
        raise ValueError(
            "Missing counter adjustment choice for kind(s): " + ", ".join(missing)
        )
    if extra:
        raise ValueError(
            "Unexpected counter adjustment choice for absent kind(s): " + ", ".join(extra)
        )
    return tuple((kind, normalized_choices[kind]) for kind in sorted(present_kinds))


@dataclass(frozen=True, slots=True)
class EtbEachKindCounterAdjustHandler:
    handler_id: str = "generic.etb-each-kind-counter-adjust.v1"
    schema_version: int = VERSION
    family: str = "effect.counter-etb-each-kind-adjust"
    operation: str = OPERATION
    rule_references: tuple[str, ...] = (
        "115.3",
        "115.6",
        "122.1",
        "122.6",
        "603.2",
        "608.2b",
        "614.16",
        "616.1",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        try:
            target, _source_ref, choices = decode_etb_each_kind_counter_adjust(
                effect, bound=True
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        reason = effect.get(REASON_FIELD, context.default_reason)
        if type(reason) is not str or not reason:
            raise SemanticNodeError("Each-kind counter adjustment reason must be nonempty")
        raw_selections = effect.get(REPLACEMENT_SELECTIONS_FIELD, ())
        if raw_selections is None:
            raw_selections = ()
        if not isinstance(raw_selections, (list, tuple)):
            raise SemanticNodeError(
                "Each-kind counter adjustment replacement selections must be an array"
            )
        if target is None:
            if raw_selections:
                raise SemanticNodeError(
                    "A fizzled each-kind counter adjustment cannot select a replacement"
                )
            if choices:
                raise SemanticNodeError(
                    "A fizzled each-kind counter adjustment cannot accept counter choices"
                )
            return IntentPlan(
                operation=self.operation,
                handler_id=self.handler_id,
                intents=(),
                result_shape="by_player",
            )
        # Execution uses resolve_etb_each_kind_counter_adjust because each
        # existing counter kind may independently choose placement or removal.
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(),
            result_shape="by_player",
        )


def _log_adjustment(
    host: Any,
    actor: str,
    message: str,
    *,
    target: str | None,
    source_ref: str | None,
    added: tuple[str, ...],
    removed: tuple[str, ...],
    skipped_removal: tuple[str, ...],
    fizzled: bool,
    importance: int = 1,
    changed_objects: Sequence[str] = (),
) -> None:
    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            EVENT_CODE,
            message,
            {
                "target": target,
                "source": source_ref,
                "added_kinds": list(added),
                "removed_kinds": list(removed),
                "skipped_removal_kinds": list(skipped_removal),
                "fizzled": fizzled,
            },
            importance=importance,
            changed_objects=list(changed_objects),
        )


def _validate_adjust_inputs(
    actor: str,
    reason: str,
    replacement_selections: Sequence[Any],
) -> None:
    if type(actor) is not str or not actor:
        raise GameRuleError("Each-kind counter adjustment requires an actor")
    if type(reason) is not str or not reason:
        raise GameRuleError("Each-kind counter adjustment requires a nonempty reason")
    if not isinstance(replacement_selections, Sequence) or isinstance(
        replacement_selections, (str, bytes)
    ):
        raise GameRuleError(
            "Each-kind counter adjustment replacement selections must be a sequence"
        )


def _finish_noop_or_fizzle(
    host: Any,
    *,
    actor: str,
    target: str | None,
    source_ref: str | None,
    message: str,
    fizzled: bool,
) -> dict[str, Any]:
    _log_adjustment(
        host,
        actor,
        message,
        target=target,
        source_ref=source_ref,
        added=(),
        removed=(),
        skipped_removal=(),
        fizzled=fizzled,
    )
    return {
        "fizzled": fizzled,
        "target": target,
        "added": (),
        "removed": (),
        "skipped_removal": (),
    }


def _plan_each_kind_removals(
    host: Any,
    card: Any,
    remove_kinds: Sequence[str],
) -> tuple[list[tuple[str, Any]], list[str]]:
    planned_removals: list[tuple[str, Any]] = []
    skipped_removal: list[str] = []
    for kind in remove_kinds:
        if removal_prohibited(host, card, kind):
            skipped_removal.append(kind)
            continue
        try:
            removal_plan = plan_counter_removal_effect(
                host,
                CounterRemoval(
                    object_id=card.object_id,
                    counter_name=kind,
                    amount=1,
                    expected_zone="battlefield",
                    expected_logical_object_id=card.logical_object_id,
                ),
            )
        except CounterRemovalError as exc:
            raise GameRuleError(str(exc)) from exc
        planned_removals.append((kind, removal_plan))
    return planned_removals, skipped_removal


def _commit_each_kind_additions(
    host: Any,
    card: Any,
    add_kinds: Sequence[str],
    *,
    actor: str,
    source_ref: str | None,
    reason: str,
    replacement_selections: Sequence[Any],
) -> tuple[list[str], bool]:
    if not add_kinds:
        return [], False
    requests = tuple(
        CounterPlacementRequest(
            subject_kind="permanent",
            subject_id=card.object_id,
            counter_name=kind,
            amount=1,
            placing_player=actor,
            source_ref=source_ref,
        )
        for kind in add_kinds
    )
    try:
        results = place_counters(
            host,
            requests,
            selections=tuple(thaw_value(value) for value in replacement_selections),
            reason=reason,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    added = [result.counter_name for result in results]
    changed = any(result.after != result.before for result in results)
    return added, changed


def _commit_each_kind_removals(
    host: Any,
    planned_removals: Sequence[tuple[str, Any]],
    *,
    actor: str,
) -> tuple[list[str], bool]:
    removed: list[str] = []
    changed = False
    for kind, removal_plan in planned_removals:
        try:
            removal_result = commit_counter_removal_effect(host, removal_plan, actor=actor)
        except CounterRemovalError as exc:
            raise GameRuleError(str(exc)) from exc
        removed.append(kind)
        if removal_result.after != removal_result.before:
            changed = True
    return removed, changed


def _resolve_target_counter_plan(
    host: Any,
    *,
    actor: str,
    target: str,
    choices: Mapping[str, str] | None,
    replacement_selections: Sequence[Any],
) -> tuple[Any, tuple[tuple[str, str], ...]] | None:
    rows = host.counter_target_object_rows(actor, (target,))
    if not rows:
        return None
    row = rows[0]
    if not row.known_to_actor:
        raise GameRuleError("Target counter state is unavailable")
    try:
        plan = plan_each_kind_adjustments(row.counters, choices)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if not plan and replacement_selections:
        raise GameRuleError(
            "Cannot select placement replacements when target has no counters"
        )
    return row, plan


def resolve_etb_each_kind_counter_adjust(
    host: Any,
    *,
    actor: str,
    target: str | None,
    source_ref: str | None,
    reason: str,
    choices: Mapping[str, str] | None = None,
    replacement_selections: Sequence[Any] = (),
) -> dict[str, Any]:
    """Resolve one ETB each-kind counter increment-or-remove effect on a target permanent.

    Validates all per-kind choices BEFORE mutating state so invalid input preserves
    the authoritative state hash. Routes additions through canonical ``place_counters``
    (preserving replacement effects) and removals through canonical
    ``plan_counter_removal_effect`` / ``commit_counter_removal_effect``.
    """
    _validate_adjust_inputs(actor, reason, replacement_selections)
    if target is None:
        if replacement_selections:
            raise GameRuleError(
                "A fizzled each-kind counter adjustment cannot select a replacement"
            )
        if choices:
            raise GameRuleError(
                "A fizzled each-kind counter adjustment cannot accept counter choices"
            )
        return _finish_noop_or_fizzle(
            host,
            actor=actor,
            target=None,
            source_ref=source_ref,
            message=f"{actor}'s each-kind counter adjustment fizzled (no legal target).",
            fizzled=True,
        )

    resolved = _resolve_target_counter_plan(
        host,
        actor=actor,
        target=target,
        choices=choices,
        replacement_selections=replacement_selections,
    )
    if resolved is None:
        return _finish_noop_or_fizzle(
            host,
            actor=actor,
            target=target,
            source_ref=source_ref,
            message=f"{actor}'s each-kind counter adjustment fizzled (permanent {target} no longer on battlefield).",
            fizzled=True,
        )
    row, plan = resolved
    if not plan:
        return _finish_noop_or_fizzle(
            host,
            actor=actor,
            target=row.ref,
            source_ref=source_ref,
            message=f"{actor} resolved each-kind counter adjustment on {row.ref} (no counters present).",
            fizzled=False,
        )

    add_kinds = tuple(kind for kind, action in plan if action == ACTION_ADD)
    remove_kinds = tuple(kind for kind, action in plan if action == ACTION_REMOVE)
    if not add_kinds and replacement_selections:
        raise GameRuleError(
            "Cannot select placement replacements without any added counters"
        )

    card = host.state.cards[row.object_id]
    planned_removals, skipped_removal = _plan_each_kind_removals(host, card, remove_kinds)
    added_committed, add_changed = _commit_each_kind_additions(
        host,
        card,
        add_kinds,
        actor=actor,
        source_ref=source_ref,
        reason=reason,
        replacement_selections=replacement_selections,
    )
    removed_committed, remove_changed = _commit_each_kind_removals(
        host, planned_removals, actor=actor
    )

    changed_objects = (card.object_id,) if (add_changed or remove_changed) else ()
    _log_adjustment(
        host,
        actor,
        f"{actor} adjusted counters on {row.ref}.",
        target=row.ref,
        source_ref=source_ref,
        added=tuple(added_committed),
        removed=tuple(removed_committed),
        skipped_removal=tuple(skipped_removal),
        fizzled=False,
        importance=2,
        changed_objects=changed_objects,
    )
    return {
        "fizzled": False,
        "target": row.ref,
        "added": tuple(added_committed),
        "removed": tuple(removed_committed),
        "skipped_removal": tuple(skipped_removal),
    }


def _auto_adjust_intent(
    *,
    actor: str,
    target: str | None,
    source_ref: str,
    reason: str,
    auto_reason: str,
) -> Any:
    from ..semantic_choices.model import automatic_preparation
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    return automatic_preparation(
        reason=auto_reason,
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect={
                "op": OPERATION,
                "schema_version": VERSION,
                "target": target,
                "source": source_ref,
                CHOICE_FIELD: {},
            },
            reason=reason,
        ),
    )


def prepare_etb_each_kind_counter_adjust(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Offer per-kind 'add' or 'remove' choice on resolution, or auto-resolve if empty/fizzled."""
    from ..replacement.immutable import FrozenMap
    from ..semantic_choices.model import (
        DecisionMapChoice,
        SemanticChoiceError,
        requested_preparation,
    )

    try:
        target, source_ref, choices = decode_etb_each_kind_counter_adjust(
            effect, bound=True
        )
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    reason = effect.get(REASON_FIELD) or getattr(context, "stack_label", None) or OPERATION
    if type(reason) is not str or not reason:
        raise SemanticChoiceError("Each-kind counter adjustment reason must be nonempty")
    raw_selections = effect.get(REPLACEMENT_SELECTIONS_FIELD, ())
    if raw_selections is None:
        raw_selections = ()
    if not isinstance(raw_selections, (list, tuple)):
        raise SemanticChoiceError(
            "Each-kind counter adjustment replacement selections must be an array"
        )
    if target is None:
        if choices or raw_selections:
            raise SemanticChoiceError(
                "A fizzled each-kind counter adjustment cannot carry choices or replacements"
            )
        return _auto_adjust_intent(
            actor=context.actor,
            target=None,
            source_ref=source_ref,
            reason=reason,
            auto_reason="no legal target for each-kind counter adjustment",
        )
    rows = host.counter_target_object_rows(context.actor, (target,))
    if not rows:
        return _auto_adjust_intent(
            actor=context.actor,
            target=target,
            source_ref=source_ref,
            reason=reason,
            auto_reason="target permanent left the battlefield before resolution",
        )
    row = rows[0]
    if not row.known_to_actor:
        raise SemanticChoiceError("Target counter state is unavailable")
    kinds = tuple(sorted(permanent_counter_snapshot(row.counters).keys()))
    if not kinds:
        return _auto_adjust_intent(
            actor=context.actor,
            target=row.ref,
            source_ref=source_ref,
            reason=reason,
            auto_reason="target permanent has no counters to adjust",
        )
    continuation = FrozenMap({
        "op": OPERATION,
        "schema_version": VERSION,
        "target": row.ref,
        "source": source_ref,
        "_choice_actor": context.actor,
        "_reason": reason,
        "_counter_kinds": kinds,
        REPLACEMENT_SELECTIONS_FIELD: tuple(thaw_value(v) for v in raw_selections),
    })
    return requested_preparation(
        prompt=(
            f"For each kind of counter on {row.ref}, choose 'add' to put another "
            "counter of that kind on it or 'remove' to remove one from it."
        ),
        choice=DecisionMapChoice(
            field_name=CHOICE_FIELD,
            legal_refs=kinds,
            required=len(kinds),
            legal_values=(ACTION_ADD, ACTION_REMOVE),
        ),
        public_context=FrozenMap({
            "target": row.ref,
            "counter_kinds": list(kinds),
            "operation": OPERATION,
        }),
        continuation_effect=continuation,
    )


def complete_etb_each_kind_counter_adjust(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate per-kind add/remove choices and emit the atomic domain intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Each-kind counter adjustment response must be a mapping")
    eff = continuation.effect
    expected_keys = {
        "op",
        "schema_version",
        "target",
        "source",
        "_choice_actor",
        "_reason",
        "_counter_kinds",
        REPLACEMENT_SELECTIONS_FIELD,
    }
    if set(eff) != expected_keys:
        raise SemanticChoiceError("Each-kind counter adjustment continuation is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("Each-kind counter adjustment actor is no longer active")
    if CHOICE_FIELD not in response:
        raise SemanticChoiceError(f"Response must include {CHOICE_FIELD!r}")
    try:
        choices = normalize_counter_kind_choices(response[CHOICE_FIELD])
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    expected_kinds = tuple(eff["_counter_kinds"])
    if set(choices) != set(expected_kinds):
        raise SemanticChoiceError(
            "Counter kind choices must cover exactly the snapshotted counter kinds"
        )
    domain_effect: dict[str, Any] = {
        "op": OPERATION,
        "schema_version": VERSION,
        "target": eff["target"],
        "source": eff["source"],
        CHOICE_FIELD: choices,
    }
    selections = tuple(thaw_value(v) for v in eff[REPLACEMENT_SELECTIONS_FIELD])
    if selections:
        domain_effect[REPLACEMENT_SELECTIONS_FIELD] = selections
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=eff["_reason"],
        )
    )


__all__ = [
    "ACTION_ADD",
    "ACTION_REMOVE",
    "ACTIVE_ZONE",
    "BASE_DEPENDENCIES",
    "CHOICE_FIELD",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "EVENT_CODE",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "REPLACEMENT_SELECTIONS_FIELD",
    "REASON_FIELD",
    "TARGET_CATEGORIES",
    "TARGET_COUNT",
    "TARGET_ZONES",
    "TEMPLATE_ID",
    "VALID_ADJUSTMENTS",
    "VARIANT",
    "VERSION",
    "EtbEachKindCounterAdjustHandler",
    "complete_etb_each_kind_counter_adjust",
    "decode_etb_each_kind_counter_adjust",
    "etb_each_kind_counter_adjust_effect",
    "etb_each_kind_counter_adjust_node_capabilities",
    "etb_each_kind_counter_adjust_runtime_dependencies",
    "etb_each_kind_counter_adjust_target_schema",
    "normalize_counter_kind_choices",
    "plan_each_kind_adjustments",
    "prepare_etb_each_kind_counter_adjust",
    "resolve_etb_each_kind_counter_adjust",
]
