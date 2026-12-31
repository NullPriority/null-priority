"""Neutral runtime and capability owner for copying a single-target stack item for all other legal targets.

CR 115.5, 115.9c, 603.4, 608.2, 707.10:
"When this creature enters, if you cast it from your hand, choose target spell
or ability that targets only a single permanent or player. Copy that spell or
ability for each other permanent or player the spell or ability could target.
Each copy targets a different one of those permanents and players."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from ..errors import GameRuleError
from ..model import CardInstance, StackItem
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "copy_single_target_all_others_version"
VERSION = 1
SPEC_FIELD = "copy_single_target_all_others"
OPERATION = "copy_single_target_all_others"
PREDICATE = "stack_item_targets_only_one_permanent_or_player"
CAPABILITY = "stack.copy.single_target_all_others"
MECHANIC = "copy-single-target-all-others"
TEMPLATE = "copy-single-target-all-others-v1"

STACK_ITEM_KINDS = frozenset({
    "spell",
    "spell_copy",
    "activated_ability",
    "triggered_ability",
})

DEPENDENCIES = (
    CAPABILITY,
    "target.revalidate_resolution",
    "trigger.event.normalized_target_announcement",
)

TRIGGER_DEPENDENCIES = (
    *DEPENDENCIES,
    "trigger.condition.source_entry_cast",
    "trigger.condition.source_entry_cast_hand",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", "stack", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller"})
_CONTINUATION_KEYS = frozenset({
    "op",
    "stack",
    FIELD,
    SPEC_FIELD,
    "_choice_actor",
    "_stack_label",
    "_target_stack_ref",
    "_copy_receiver_ids",
})


@dataclass(frozen=True, slots=True)
class CopySingleTargetAllOthersResult:
    """Committed outcome of resolving one single-target copy-all-others instruction."""

    target_stack_ref: str | None
    original_target_ref: str | None
    other_target_refs: tuple[str, ...]
    order: tuple[str, ...]
    copied_refs: tuple[str, ...]
    controller: str
    no_eligible: bool = False
    copy_prohibited: bool = False
    hand_cast_failed: bool = False


def target_schema() -> dict[str, Any]:
    """Closed stack target schema: one live spell or ability targeting a single permanent or player."""
    return {
        "zones": ["stack"],
        "categories": ["spell", "ability"],
        "predicate": PREDICATE,
        "source_exclusion": True,
        "count": 1,
    }


def effect_spec(
    *,
    stack_ref: str = "$target.0",
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the closed effect dict for a copy-single-target-all-others instruction."""
    if type(stack_ref) is not str or not stack_ref.strip():
        raise ValueError("Stack reference must be a nonempty string")
    if type(controller) is not str or not controller.strip():
        raise ValueError("Controller reference must be a nonempty string")
    return {
        "op": "copy_stack_item",
        "stack": stack_ref,
        FIELD: VERSION,
        SPEC_FIELD: {
            "controller": controller,
        },
    }


def parse_effect(
    effect: Any,
    *,
    expected_stack: str | None = None,
    expected_controller: str | None = None,
) -> dict[str, Any]:
    """Validate and decode one closed copy-single-target-all-others effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Copy-single-target-all-others effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != "copy_stack_item"
        or type(raw.get("stack")) is not str
        or not raw["stack"].strip()
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Copy-single-target-all-others effect has an invalid shape or version")
    spec = raw.get(SPEC_FIELD)
    if (
        not isinstance(spec, Mapping)
        or set(spec) != _ALLOWED_SPEC_KEYS
        or type(spec.get("controller")) is not str
        or not spec["controller"].strip()
    ):
        raise ValueError("Copy-single-target-all-others spec has invalid fields")
    if expected_stack is not None and raw["stack"] != expected_stack:
        raise ValueError("Copy-single-target-all-others effect stack reference does not match")
    if expected_controller is not None and spec["controller"] != expected_controller:
        raise ValueError("Copy-single-target-all-others effect controller does not match")
    return dict(spec)


def node_capabilities(effects: Any, target_schema_value: Any) -> tuple[str, ...]:
    """Return required node capabilities when effects and target_schema match exactly."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    schema = thaw_value(target_schema_value)
    if schema != target_schema() or type(schema.get("count")) is not int:
        return ()
    try:
        parse_effect(effects[0], expected_stack="$target.0", expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    from ..source_entry_cast_information import (
        SOURCE_ENTRY_CAST_CONDITION,
        source_entry_cast_program_dependencies,
    )

    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    schema = getattr(program, "target_schema", None)
    has_predicate = isinstance(schema, Mapping) and schema.get("predicate") == PREDICATE
    if (
        CAPABILITY not in deps
        and not contains_nested_key((effects, handlers), FIELD)
        and not has_predicate
    ):
        return ()
    required = node_capabilities(effects, schema)
    if (
        not required
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or handlers
    ):
        raise ValueError(
            "Copy-single-target-all-others requires its exact stack target schema and closed effect"
        )
    condition = getattr(program, "event_condition", None)
    if isinstance(condition, Mapping) and condition.get("field") == SOURCE_ENTRY_CAST_CONDITION:
        cast_deps = source_entry_cast_program_dependencies(program)
        return tuple(dict.fromkeys((*required, *cast_deps)))
    if condition is not None:
        raise ValueError(
            "Copy-single-target-all-others only accepts an intervening source-entry cast condition"
        )
    return required


def is_closed_program(program: Any) -> bool:
    """Return whether ``program`` is completely admitted and closed for this mechanic."""
    from ..card_programs.admission import program_has_declared_complete_source_admission

    if not program_has_declared_complete_source_admission(program):
        return False
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(getattr(program, "capability_dependencies", ()))


def is_live_stack_item(host: Any, item: Any) -> bool:
    """Return whether ``item`` is a live spell or ability currently on the stack."""
    if not isinstance(item, StackItem) or item.kind not in STACK_ITEM_KINDS:
        return False
    return any(
        live.ref == item.ref and live.stack_id == item.stack_id
        for live in host.state.stack
    )


def is_permanent_or_player(subject: Any) -> bool:
    """Return whether ``subject`` is an active player seat or live battlefield permanent."""
    if isinstance(subject, str):
        return True
    return (
        isinstance(subject, CardInstance)
        and subject.zone == "battlefield"
        and not subject.phased_out
        and subject.object_kind != "emblem"
    )


def eligible_stack_item(host: Any, item: Any) -> bool:
    """CR 115.9c. True iff live spell or ability currently targets only a single permanent or player.

    Repeated selections of the exact same permanent or player count as a single
    subject; multiple distinct targets, untargeted items, non-permanent/non-player
    targets, and departed/phased-out sole targets are rejected.
    """
    from ..selection.target_query import TargetSlotQuery

    if not is_live_stack_item(host, item):
        return False
    return TargetSlotQuery.for_item(item).matches_only(host, is_permanent_or_player)


def sole_target_ref(host: Any, item: Any) -> str | None:
    """Return the sole announced permanent/player ref when ``item`` is eligible, else None."""
    from ..selection.target_query import TargetSlotQuery

    if not eligible_stack_item(host, item):
        return None
    return TargetSlotQuery.for_item(item).sole_announced_ref(TargetSlotQuery.for_item(item).refs)


def entry_cast_was_from_hand(host: Any, source_item: StackItem, *, controller: str) -> bool:
    """Evaluate the intervening-if 'if you cast it from your hand' receipt on a trigger item."""
    from ..continuous_effect_values import ContinuousObjectIdentity
    from ..source_entry_cast_information import (
        EntryCastInformation,
        SOURCE_ENTRY_CAST_INFORMATION_FIELD,
    )

    context = getattr(source_item, "context", None)
    if not isinstance(context, Mapping) or SOURCE_ENTRY_CAST_INFORMATION_FIELD not in context:
        return False
    raw = context.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD)
    if raw is None:
        return False
    info = EntryCastInformation.from_dict(raw)
    source_oid = source_item.source_object_id or info.source.object_id
    source_lid = context.get("source_logical_object_id") or info.source.logical_object_id
    if type(source_oid) is not str or type(source_lid) is not str:
        return False
    expected_source = ContinuousObjectIdentity(source_oid, source_lid)
    if info.source != expected_source:
        return False
    return info.was_cast_by(controller, source=expected_source, origin="hand")


def copy_acting_source(host: Any, target_item: StackItem, actor: str):
    """Build the TargetingSource used when validating copy targets controlled by ``actor``.

    CR 707.10: ``actor`` controls the copies, so controller-relative targeting
    checks (hexproof, opponent restrictions, etc.) evaluate as if ``actor``
    controlled the copied spell or ability, while preserving the original
    spell/ability characteristics for protection checks.
    """
    from ..target_source import stack_targeting_source

    base = stack_targeting_source(host, target_item, phased_out_lki=True)
    if base.kind == "spell":
        return replace(base, source_controller=actor, spell_owner=actor)
    return replace(base, source_controller=actor)


def _receiver_identity(host: Any, ref: str) -> str | None:
    if ref in host.active_seats:
        return f"player:{ref}"
    card = next((c for c in host.state.cards.values() if c.ref == ref), None)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.object_kind == "emblem"
    ):
        return None
    return card.logical_object_id


def _is_other_permanent_or_player_ref(host: Any, ref: str, *, excluded_ref: str) -> bool:
    if ref == excluded_ref:
        return False
    if ref in host.active_seats:
        return True
    return any(
        card.ref == ref
        and card.zone == "battlefield"
        and not card.phased_out
        and card.object_kind != "emblem"
        for card in host.state.cards.values()
    )


def enumerate_other_legal_targets(
    host: Any,
    target_item: StackItem,
    *,
    actor: str,
) -> dict[str, dict[str, Any]]:
    """Enumerate every other permanent or player the copied spell or ability could legally target.

    Respects hexproof, shroud, protection, target prohibitions, source exclusions,
    and mixed multi-slot group constraints (for repeated-same-target spells/abilities).
    Returns a deterministically sorted mapping from receiver ref to its prepared
    copy-target plan dict (``logical_object_id``, ``targets``, ``groups``, ``snapshots``).
    """
    from ..rules.announced_ability_copies import copy_prohibited
    from ..selection.copy_targets import (
        original_copy_groups,
        prepare_copy_targets,
        stack_target_slots,
    )

    if actor not in host.active_seats or not eligible_stack_item(host, target_item):
        return {}
    if copy_prohibited(host, target_item):
        return {}
    sole_ref = sole_target_ref(host, target_item)
    if sole_ref is None:
        return {}
    program = host.semantics.get(target_item.semantic_key) if target_item.semantic_key else None
    schema = host._stack_target_schema(target_item, program)
    if not isinstance(schema, Mapping):
        return {}
    schema, plan, refs = stack_target_slots(target_item, schema)
    groups = original_copy_groups(
        host,
        schema,
        target_item.modes,
        refs,
        target_item.context.get("target_groups", {}),
    )
    slots = [(group.group_id, ref) for group in plan.groups for ref in groups[group.group_id]]
    if not slots:
        return {}
    acting_source = copy_acting_source(host, target_item, actor)
    source_ref = host._stack_source_ref(target_item)
    candidates = host._target_candidate_map(
        actor,
        plan,
        source_ref=source_ref,
        acting_source=acting_source,
        record_optimization=False,
    )
    occupied_group_ids = tuple(dict.fromkeys(group_id for group_id, _ in slots))
    shared_candidates: set[str] | None = None
    for group_id in occupied_group_ids:
        group_set = set(candidates.get(group_id, ()))
        shared_candidates = group_set if shared_candidates is None else (shared_candidates & group_set)
    if not shared_candidates:
        return {}

    original_snapshots = target_item.context.get("target_snapshots") or {}
    plans: dict[str, dict[str, Any]] = {}
    for ref in sorted(shared_candidates):
        if not _is_other_permanent_or_player_ref(host, ref, excluded_ref=sole_ref):
            continue
        identity = _receiver_identity(host, ref)
        if identity is None:
            continue
        submitted = [{"group": group_id, "ref": ref} for group_id, _ in slots]
        try:
            prepared = prepare_copy_targets(
                host,
                actor=actor,
                schema=schema,
                modes=target_item.modes,
                source_ref=source_ref,
                original_targets=refs,
                original_groups=groups,
                original_snapshots=original_snapshots,
                submitted=submitted,
                acting_source=acting_source,
                record_optimization=False,
            )
        except GameRuleError:
            continue
        plans[ref] = {
            "logical_object_id": identity,
            "targets": prepared.targets,
            "groups": thaw_value(prepared.groups),
            "snapshots": thaw_value(prepared.snapshots),
        }
    return plans


def validate_copy_order(order: Any, legal_refs: Sequence[str]) -> tuple[str, ...]:
    """Validate that ``order`` is an exact complete permutation of ``legal_refs``."""
    if not isinstance(order, (list, tuple)):
        raise GameRuleError("Copy order must be an array of target references")
    if any(type(ref) is not str or not ref for ref in order):
        raise GameRuleError("Copy order entries must be nonempty strings")
    expected = tuple(legal_refs)
    if len(order) != len(expected) or set(order) != set(expected):
        raise GameRuleError("Order every other legal permanent or player exactly once")
    return tuple(order)


def resolve_copy_single_target_all_others(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_item: StackItem | None = None,
    source_item: StackItem | None = None,
    order: Sequence[str] | None = None,
    require_hand_cast: bool | None = None,
    reason: str = OPERATION,
) -> CopySingleTargetAllOthersResult:
    """Resolve one single-target copy-all-others effect atomically.

    Guarantees:
    - Wrong actor, malformed effect, or invalid copy ordering fail closed with
      ``GameRuleError`` BEFORE any stack mutation.
    - When ``require_hand_cast`` is True (or ``source_item`` carries an entry-cast
      receipt), verifies the intervening-if condition 'if you cast it from your hand'.
    - Rejects untargeted, multi-distinct-target, non-permanent/non-player, and
      departed/phased-out target stack items as clean no-ops.
    - Creates copies in ``order`` (bottom to top) controlled by ``actor``; the
      original stack item stays below all copies and resolves last.
    """
    from ..rules.announced_ability_copies import copy_prohibited
    from ..semantic_runtime.intents import CopyStackItemIntent
    from ..source_entry_cast_information import SOURCE_ENTRY_CAST_INFORMATION_FIELD

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Copy-single-target-all-others requires an active acting player")

    try:
        spec = parse_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec["controller"] == "$controller" else spec["controller"]
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve copy-single-target-all-others")
    if source_item is not None and getattr(source_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    check_hand = (
        require_hand_cast
        if require_hand_cast is not None
        else (
            source_item is not None
            and isinstance(getattr(source_item, "context", None), Mapping)
            and SOURCE_ENTRY_CAST_INFORMATION_FIELD in source_item.context
        )
    )
    if check_hand:
        if source_item is None or not entry_cast_was_from_hand(host, source_item, controller=actor):
            return CopySingleTargetAllOthersResult(
                target_stack_ref=None,
                original_target_ref=None,
                other_target_refs=(),
                order=(),
                copied_refs=(),
                controller=actor,
                no_eligible=True,
                hand_cast_failed=True,
            )

    if target_item is None:
        raw_stack = effect.get("stack")
        if raw_stack == "$target.0":
            if source_item is None or len(source_item.targets) != 1:
                return CopySingleTargetAllOthersResult(
                    target_stack_ref=None,
                    original_target_ref=None,
                    other_target_refs=(),
                    order=(),
                    copied_refs=(),
                    controller=actor,
                    no_eligible=True,
                )
            raw_stack = source_item.targets[0]
        target_item = next((row for row in host.state.stack if row.ref == raw_stack), None)

    if target_item is None or not eligible_stack_item(host, target_item):
        return CopySingleTargetAllOthersResult(
            target_stack_ref=getattr(target_item, "ref", None),
            original_target_ref=None,
            other_target_refs=(),
            order=(),
            copied_refs=(),
            controller=actor,
            no_eligible=True,
        )

    sole_ref = sole_target_ref(host, target_item)
    if copy_prohibited(host, target_item):
        return CopySingleTargetAllOthersResult(
            target_stack_ref=target_item.ref,
            original_target_ref=sole_ref,
            other_target_refs=(),
            order=(),
            copied_refs=(),
            controller=actor,
            copy_prohibited=True,
        )

    plans = enumerate_other_legal_targets(host, target_item, actor=actor)
    refs = tuple(plans)
    if not refs:
        return CopySingleTargetAllOthersResult(
            target_stack_ref=target_item.ref,
            original_target_ref=sole_ref,
            other_target_refs=(),
            order=(),
            copied_refs=(),
            controller=actor,
            no_eligible=True,
        )

    if len(refs) == 1:
        chosen_order = refs if order is None else validate_copy_order(order, refs)
    else:
        if order is None:
            raise GameRuleError("Order every other legal permanent or player before creating copies")
        chosen_order = validate_copy_order(order, refs)

    copied_refs: list[str] = []
    for receiver_ref in chosen_order:
        plan = plans[receiver_ref]
        copied_ref = host.copy_stack_item_intent(
            CopyStackItemIntent(
                actor=actor,
                controller=actor,
                target_stack_ref=target_item.ref,
                targets=plan["targets"],
                target_groups=FrozenMap(plan["groups"]),
                target_snapshots=FrozenMap(plan["snapshots"]),
                reason=reason,
            )
        )
        if copied_ref is not None:
            copied_refs.append(copied_ref)

    return CopySingleTargetAllOthersResult(
        target_stack_ref=target_item.ref,
        original_target_ref=sole_ref,
        other_target_refs=refs,
        order=chosen_order,
        copied_refs=tuple(copied_refs),
        controller=actor,
    )


def _receiver_ids(plans: Mapping[str, Mapping[str, Any]]) -> FrozenMap:
    return FrozenMap({ref: plan["logical_object_id"] for ref, plan in plans.items()})


def _copy_intents(
    *,
    actor: str,
    target_stack_ref: str,
    order: Sequence[str],
    plans: Mapping[str, Mapping[str, Any]],
    reason: str,
) -> tuple[Any, ...]:
    from ..semantic_runtime.intents import CopyStackItemIntent

    return tuple(
        CopyStackItemIntent(
            actor=actor,
            controller=actor,
            target_stack_ref=target_stack_ref,
            targets=plans[ref]["targets"],
            target_groups=FrozenMap(plans[ref]["groups"]),
            target_snapshots=FrozenMap(plans[ref]["snapshots"]),
            reason=reason,
        )
        for ref in order
    )


def _resolve_trigger_target_ref(effect: Mapping[str, Any], context: Any) -> str | None:
    raw = effect.get("stack")
    if raw == "$target.0":
        trigger = context.query.stack_object(context.stack_ref)
        if trigger is None or len(getattr(trigger, "targets", ())) != 1:
            return None
        ref = trigger.targets[0]
        return ref if type(ref) is str and ref else None
    return raw if type(raw) is str and raw else None


def materialize_copy_single_target_all_others(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    trigger: StackItem | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Materialize sealed copy plans for semantic-choice preparation and completion."""
    from ..source_entry_cast_information import SOURCE_ENTRY_CAST_INFORMATION_FIELD

    if actor not in host.active_seats:
        return {}, {}
    try:
        parse_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if trigger is not None and trigger.controller != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if (
        trigger is not None
        and isinstance(trigger.context, Mapping)
        and SOURCE_ENTRY_CAST_INFORMATION_FIELD in trigger.context
        and not entry_cast_was_from_hand(host, trigger, controller=actor)
    ):
        return {}, {}
    target_ref = effect.get("stack")
    if target_ref == "$target.0":
        if trigger is None or len(trigger.targets) != 1:
            return {}, {}
        target_ref = trigger.targets[0]
    if type(target_ref) is not str or not target_ref:
        return {}, {}
    target_item = next((row for row in host.state.stack if row.ref == target_ref), None)
    if target_item is None:
        return {}, {}
    plans = enumerate_other_legal_targets(host, target_item, actor=actor)
    return {f"{actor}:{target_item.ref}": {"copy_plans": plans}}, {}


def _receiver_plans(target_stack_ref: str | None, actor: str, query: Any) -> Mapping[str, Mapping[str, Any]]:
    if not target_stack_ref:
        return {}
    bundle = query.stack_target_schema(target_stack_ref, actor=actor)
    return bundle["copy_plans"] if isinstance(bundle, Mapping) and "copy_plans" in bundle else {}


def prepare_copy_single_target_all_others(effect: Mapping[str, Any], context: Any) -> Any:
    """Prepare the bottom-to-top copy placement choice (or automatic path for <=1 copy)."""
    from ..semantic_choices.model import (
        OrderingChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        parse_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    target_ref = _resolve_trigger_target_ref(effect, context)
    plans = _receiver_plans(target_ref, context.actor, context.query)
    refs = tuple(plans)
    durable = FrozenMap({
        "op": effect["op"],
        "stack": effect["stack"],
        FIELD: effect[FIELD],
        SPEC_FIELD: FrozenMap(dict(effect[SPEC_FIELD])),
        "_choice_actor": context.actor,
        "_stack_label": context.stack_label,
        "_target_stack_ref": target_ref or "",
        "_copy_receiver_ids": _receiver_ids(plans),
    })
    if len(refs) <= 1:
        intents = (
            _copy_intents(
                actor=context.actor,
                target_stack_ref=target_ref,
                order=refs,
                plans=plans,
                reason=context.stack_label,
            )
            if refs and target_ref
            else ()
        )
        return automatic_preparation(
            continuation_effect=durable,
            intents=intents,
            reason="The copies need no placement choice",
        )
    return requested_preparation(
        prompt="Order the copies from bottom to top of the stack.",
        choice=OrderingChoice(
            field_name="order",
            legal_refs=refs,
            complete_permutation=True,
            visibility="public",
            schema_extras=FrozenMap({"order": "bottom_to_top"}),
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": OPERATION,
            "target_stack": target_ref,
        }),
        continuation_effect=durable,
    )


def complete_copy_single_target_all_others(
    continuation_effect: Mapping[str, Any],
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the controller's sealed ordering permutation and emit CopyStackItemIntents."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError

    if set(continuation_effect) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Copy-single-target-all-others continuation is malformed")
    actor = continuation_effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Copy-single-target-all-others actor is no longer active")
    target_ref = continuation_effect["_target_stack_ref"]
    if type(target_ref) is not str or not target_ref:
        raise SemanticChoiceError("Copy-single-target-all-others lost its target stack reference")
    parse_effect(
        {
            "op": continuation_effect["op"],
            "stack": continuation_effect["stack"],
            FIELD: continuation_effect[FIELD],
            SPEC_FIELD: continuation_effect[SPEC_FIELD],
        },
        expected_controller="$controller",
    )
    if "targets" in response:
        raise SemanticChoiceError("Copy targets are fixed; submit only the stack order")
    plans = _receiver_plans(target_ref, actor, query)
    if _receiver_ids(plans) != continuation_effect["_copy_receiver_ids"]:
        raise SemanticChoiceError("Eligible copy targets changed before placement completed")
    try:
        chosen_order = validate_copy_order(response.get("order"), tuple(plans))
    except GameRuleError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return SemanticChoiceCompletion(
        intents=_copy_intents(
            actor=actor,
            target_stack_ref=target_ref,
            order=chosen_order,
            plans=plans,
            reason=continuation_effect["_stack_label"],
        ),
    )


__all__ = [
    "CAPABILITY",
    "CopySingleTargetAllOthersResult",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PREDICATE",
    "SPEC_FIELD",
    "STACK_ITEM_KINDS",
    "TEMPLATE",
    "TRIGGER_DEPENDENCIES",
    "VERSION",
    "complete_copy_single_target_all_others",
    "copy_acting_source",
    "effect_spec",
    "eligible_stack_item",
    "entry_cast_was_from_hand",
    "enumerate_other_legal_targets",
    "is_closed_program",
    "is_live_stack_item",
    "is_permanent_or_player",
    "materialize_copy_single_target_all_others",
    "node_capabilities",
    "parse_effect",
    "prepare_copy_single_target_all_others",
    "resolve_copy_single_target_all_others",
    "runtime_dependencies",
    "sole_target_ref",
    "target_schema",
    "validate_copy_order",
]
