from __future__ import annotations

"""APNAP choice handler for The Legend of Yangchen chapter I."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.legend_of_yangchen import (
    YANGCHEN_CH1_CAPABILITY,
    YANGCHEN_CH1_MIN_MANA_VALUE,
    YANGCHEN_CH1_OPERATION,
)
from .apnap_commit import APNAP_OBJECT_COMMIT_OPERATION
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


_ROOT_FIELDS = {"op", "schema_version", "player", "min_mana_value"}
_STAGE_FIELDS = _ROOT_FIELDS | {"controller", "order", "chosen", "step_index"}


def _player_order(query, controller: str) -> tuple[str, ...]:
    seats = tuple(query.apnap_order)
    if controller not in seats:
        return ()
    idx = seats.index(controller)
    return seats[idx:] + seats[:idx]


def _eligible_refs(query, controller: str, min_mv: int) -> tuple[str, ...]:
    refs: list[str] = []
    for obj in query.objects(zones=("battlefield",)):
        if obj.phased_out or obj.controller == controller:
            continue
        mv = getattr(obj, "mana_value", None)
        if mv is None:
            continue
        if mv >= min_mv:
            refs.append(obj.ref)
    return tuple(sorted(set(refs)))


def _commit_effects(controller: str, chosen: tuple[str, ...]):
    unique = tuple(dict.fromkeys(chosen))
    if not unique:
        return ()
    return (
        FrozenMap(
            {
                "op": APNAP_OBJECT_COMMIT_OPERATION,
                "actor": controller,
                "object_refs": list(unique),
                "expected_zones": ["battlefield"],
                "destination": "exile",
                "reason": "The Legend of Yangchen chapter I",
                "event_code": "choice.exile",
                "message": "Exiled the chosen permanents with mana value 3 or greater.",
            }
        ),
    )


@dataclass(frozen=True, slots=True)
class YangchenChapterOneHandler:
    operation: str = YANGCHEN_CH1_OPERATION
    handler_id: str = "choice.apnap.yangchen-chapter-one.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "701.13a")
    capability_dependencies: tuple[str, ...] = (YANGCHEN_CH1_CAPABILITY,)
    private_data: tuple[str, ...] = ()
    test_modules: tuple[str, ...] = ("tests.test_fam_p1_legend_of_yangchen",)

    def prepare(self, effect: Mapping[str, object], context) -> SemanticChoicePreparation:
        query = context.query
        fields = set(effect)
        if fields not in (_ROOT_FIELDS, _STAGE_FIELDS):
            raise SemanticChoiceError("Yangchen chapter I choice fields are malformed")
        min_mv = effect.get("min_mana_value")
        if (
            effect.get("op") != YANGCHEN_CH1_OPERATION
            or effect.get("schema_version") != 1
            or type(min_mv) is not int
            or min_mv != YANGCHEN_CH1_MIN_MANA_VALUE
        ):
            raise SemanticChoiceError("Yangchen chapter I choice shape is malformed")
        if "order" not in effect:
            controller = context.stack_controller
            if effect.get("player") != controller:
                raise SemanticChoiceError("Yangchen chapter I must start with its resolving controller")
            order = _player_order(query, controller)
            chosen: tuple[str, ...] = ()
            step_index = 0
        else:
            controller = str(effect["controller"])
            order = tuple(effect["order"])
            chosen = tuple(effect["chosen"])
            step_index = effect["step_index"]
            if (
                controller != context.stack_controller
                or type(step_index) is not int
                or step_index < 0
                or not order
                or order != _player_order(query, controller)
            ):
                raise SemanticChoiceError("Yangchen chapter I continuation changed controller or order")

        eligible = _eligible_refs(query, controller, min_mv)
        if step_index >= len(order) or not eligible:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": YANGCHEN_CH1_OPERATION,
                        "schema_version": 1,
                        "player": controller,
                        "min_mana_value": min_mv,
                        "controller": controller,
                        "order": order,
                        "chosen": chosen,
                        "step_index": step_index,
                    }
                ),
                auto_continue=AutoContinue(
                    reason="Finish Yangchen chapter I exile choices.",
                    prepend_effects=_commit_effects(controller, chosen),
                ),
            )
        chooser = order[step_index]
        stored = FrozenMap(
            {
                "op": YANGCHEN_CH1_OPERATION,
                "schema_version": 1,
                "player": chooser,
                "min_mana_value": min_mv,
                "controller": controller,
                "order": order,
                "chosen": chosen,
                "step_index": step_index,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose up to one permanent with mana value 3 or greater controlled by an opponent of the Saga's controller.",
                choice=ObjectChoice(
                    field_name="cards",
                    legal_refs=eligible,
                    minimum=0,
                    maximum=1,
                    zones=("battlefield",),
                ),
                public_context=FrozenMap({"stack": context.stack_ref, "chooser": chooser}),
            ),
            continuation_effect=stored,
        )

    def complete(self, continuation, response: Mapping[str, object], query) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        order = tuple(effect["order"])
        chosen = tuple(effect["chosen"])
        step_index = int(effect["step_index"])
        min_mv = int(effect["min_mana_value"])
        if step_index >= len(order):
            raise SemanticChoiceError("Yangchen chapter I choice already completed")
        eligible = set(_eligible_refs(query, controller, min_mv))
        selected = response.get("cards", ())
        if (
            not isinstance(selected, (list, tuple))
            or len(selected) > 1
            or any(type(ref) is not str or ref not in eligible for ref in selected)
        ):
            raise SemanticChoiceError("Choose up to one legal permanent with mana value 3 or greater")
        next_chosen = chosen + tuple(selected)
        next_index = step_index + 1
        if next_index >= len(order):
            return SemanticChoiceCompletion(prepend_effects=_commit_effects(controller, next_chosen))
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": YANGCHEN_CH1_OPERATION,
                        "schema_version": 1,
                        "player": order[next_index],
                        "min_mana_value": min_mv,
                        "controller": controller,
                        "order": order,
                        "chosen": next_chosen,
                        "step_index": next_index,
                    }
                ),
            )
        )


__all__ = ["YangchenChapterOneHandler"]
