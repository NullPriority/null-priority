from __future__ import annotations

"""Choose one paid subject before resolving ordinary single-object Connive."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..connive import ConnivingObject
from ..replacement.immutable import FrozenMap
from ..rules.convoked_connive import DEPENDENCIES, GROUPS, OPERATION, bound_connive_step, effects
from .connive import next_subject, subject_groups
from .model import (
    AutoContinue, OrderingChoice, ReferenceSetChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, requested_preparation


def _offer(effect, actor, query):
    offer = effect[GROUPS]
    if (set(offer) != {"schema_version", "rows"} or type(offer["schema_version"]) is not int
            or offer["schema_version"] != 2
            or not isinstance(offer["rows"], (tuple, list)) or not offer["rows"]
            or actor != effect.get("player") or actor not in query.active_seats):
        raise SemanticChoiceError("The paid Connive choice is unavailable")
    try:
        rows = tuple(ConnivingObject.from_dict(row) for row in offer["rows"])
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError("Malformed paid creature identity") from exc
    groups = subject_groups(query.apnap_order, rows,
                            lambda row: query.object(row.ref, zones=("battlefield",)))
    if groups != ((actor, rows),) or any(row.controller != actor for row in rows):
        raise SemanticChoiceError("The paid creatures changed controller before the choice")
    return groups


def _next_steps(selected):
    # Only the binder can determine that the original receipt is exhausted.
    return FrozenMap(bound_connive_step(selected)), FrozenMap(effects()[1])


def _legacy_group(effect, actor):
    groups = effect.get(GROUPS)
    if (not isinstance(groups, (list, tuple)) or not groups or not groups[0]
            or effect.get("player") != actor):
        raise SemanticChoiceError("The next paid Connive group is unavailable to this controller")
    # A historical suffix is one receipt partition. Validate across controllers
    # before scheduling even the first step of an old pending permutation.
    from ..rules.convoked_connive import read_convoked_connive_objects

    if any(not isinstance(group, (tuple, list)) or not group for group in groups):
        raise SemanticChoiceError("Malformed historical Connive group")
    try:
        rows = read_convoked_connive_objects({
            "schema_version": 1, "rows": tuple(row for group in groups for row in group),
        })
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError("Malformed historical Connive receipt") from exc
    current = rows[:len(groups[0])]
    by_ref = {row.ref: row for row in current}
    if any(row.controller != actor for row in current):
        raise SemanticChoiceError("Paid Connive order requires distinct creatures under the issued controller")
    return by_ref, tuple(groups[1:])


def _legacy_steps(effect, current, remaining, order):
    steps = tuple(FrozenMap(bound_connive_step(current[ref])) for ref in order)
    return (*steps, FrozenMap({
        **effect, GROUPS: remaining, "player": remaining[0][0]["controller"],
    })) if remaining else steps


@dataclass(frozen=True, slots=True)
class ConvokedConniveChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.connive.committed-convoke-order.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "701.50b", "701.50c", "702.51a", "707.10")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("controller", "player", GROUPS)
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("stack", "operation", "objects")
    mutation_path: tuple[str, ...] = ("FixedConniveChoiceHandler", "committed paid Convoke receipt")
    replay_fixture: str = "committed-convokers-connive"
    test_modules: tuple[str, ...] = ("tests.test_fixed_controller_effect_sequences",)

    def prepare(self, effect, context):
        if effect.get("controller") != context.stack_controller:
            raise SemanticChoiceError("Paid Connive lost the resolving spell controller")
        single = isinstance(effect.get(GROUPS), Mapping)
        if single:
            groups = _offer(effect, context.actor, context.query)
            current = {row.ref: row for row in groups[0][1]}
        else:
            current, remaining = _legacy_group(effect, context.actor)
        if len(current) == 1:
            steps = (_next_steps(next(iter(current.values()))) if single
                     else _legacy_steps(effect, current, remaining, current))
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="One paid creature connives.",
                prepend_effects=steps,
            )
        objects = []
        for reference, original in current.items():
            row = context.query.object(reference, zones=("battlefield",))
            label = (row.printed_name if row is not None and row.logical_object_id == original.logical_object_id
                     else "Departed paid creature")
            objects.append({"id": reference, "name": label})
        return requested_preparation(
            prompt="Choose one paid creature to connive." if single else "Order your paid creatures to connive.",
            choice=ReferenceSetChoice("cards", tuple(current), minimum=1, maximum=1) if single
             else OrderingChoice("cards", tuple(current), visibility="public"),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": OPERATION, "objects": objects}),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect.get("player")
        cards = response.get("cards")
        if isinstance(effect.get(GROUPS), Mapping):
            if set(response) - {"action", "action_id", "cards", "choice_schema"}:
                raise SemanticChoiceError("Unexpected fields in paid Connive choice")
            selected = next_subject(_offer(effect, actor, query), actor, cards)
            return SemanticChoiceCompletion(prepend_effects=_next_steps(selected))
        current, remaining = _legacy_group(effect, actor)
        if (actor not in query.active_seats or set(response) - {"action", "action_id", "cards", "choice_schema"}
                or not isinstance(cards, (list, tuple)) or any(type(ref) is not str for ref in cards)
                or len(cards) != len(current) or set(cards) != set(current)):
            raise SemanticChoiceError("Choose the complete order of the original paid creatures")
        return SemanticChoiceCompletion(prepend_effects=_legacy_steps(effect, current, remaining, cards))
