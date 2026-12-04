"""Select a Dwarf and optionally attach any legal controlled Equipment to it."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.vehicle_dwarf_equipment import CAPABILITY, COMMIT_FIELD, OPERATION, VERSION, choice, validate_choice
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


def _dwarves(query, actor):
    return {row.ref: row.logical_object_id for row in query.objects(zones=("battlefield",), controller=actor)
            if "dwarf" in row.subtypes}


def _instruction(effect):
    try:
        return validate_choice(effect)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class DwarfEquipmentChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.attachment.dwarf-equipment.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("CR 115.10", "CR 301.5", "CR 608.2c", "CR 608.2d", "CR 701.3")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "recipient", "incarnation", "candidates")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "recipient")
    mutation_path: tuple[str, ...] = ("apply_equipment_result", "commit_object_attachment_moves")
    replay_fixture: str = "dwarf-equipment-resolution"
    test_modules: tuple[str, ...] = ("tests.test_ordinary_saddle",)

    def prepare(self, effect, context):
        recipient, identity = _instruction(effect)
        dwarves = _dwarves(context.query, context.actor)
        if recipient is None:
            candidates = dwarves
        elif dwarves.get(recipient) == identity:
            candidates = {ref: row.logical_object_id for ref in context.query.choice_candidate_refs()
                          if (row := context.query.object(ref, zones=("battlefield",))) is not None}
        else:
            candidates = {}
        if not candidates:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("There are no eligible objects for this instruction"),
            )
        choose_dwarf = recipient is None
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=("Choose a Dwarf you control." if choose_dwarf else
                        "Choose any Equipment you control to attach to this Dwarf."),
                choice=ObjectChoice("cards", tuple(sorted(candidates)), ("battlefield",),
                                    minimum=1 if choose_dwarf else 0,
                                    maximum=1 if choose_dwarf else len(candidates), optional=not choose_dwarf),
                public_context=FrozenMap({"stack": context.stack_ref, "operation": OPERATION,
                                          **({"recipient": recipient} if not choose_dwarf else {})}),
            ),
            continuation_effect=FrozenMap({**effect, "candidates": candidates}),
        )

    def complete(self, continuation, response, query):
        sealed = continuation.effect
        actor = continuation.semantic_frame.controller
        recipient, identity = _instruction({key: value for key, value in sealed.items() if key != "candidates"})
        candidates = sealed.get("candidates")
        refs = response.get("cards", ())
        if (not isinstance(candidates, Mapping) or not isinstance(refs, (list, tuple))
                or any(type(ref) is not str or ref not in candidates for ref in refs)
                or len(refs) != len(set(refs)) or actor not in query.active_seats):
            raise SemanticChoiceError("Choose only from the original eligible objects")
        dwarves = _dwarves(query, actor)
        if recipient is None:
            if len(refs) != 1 or dwarves.get(refs[0]) != candidates[refs[0]]:
                raise SemanticChoiceError("Choose one current original Dwarf you control")
            ref, = refs
            return SemanticChoiceCompletion(prepend_effects=(FrozenMap(choice(recipient=ref, incarnation=candidates[ref])),))
        if not refs:
            return SemanticChoiceCompletion()
        if (dwarves.get(recipient) != identity
                or any((row := query.object(ref, zones=("battlefield",))) is None
                       or row.logical_object_id != candidates[ref] for ref in refs)):
            raise SemanticChoiceError("A chosen permanent changed during the attachment")
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            "op": "attach", COMMIT_FIELD: VERSION, "recipient": recipient, "incarnation": identity,
            "selected": [(ref, candidates[ref]) for ref in refs],
        }),))
