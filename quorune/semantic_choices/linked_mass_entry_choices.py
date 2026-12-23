"""Retain each controller's choices for an Acrobatics return."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from ..linked_exile_return_model import ExiledObjectIdentity, LINKED_EXILE_RETURN_CAPABILITY, LINKED_RETURN_OPERATION
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.batched_entry_choices import BatchEntryChoice, validate_timestamp_permutation
from ..rules.laezels_acrobatics import (
    ENTRY_ORDER_FIELD, ENTRY_POINTER_FIELD, ENTRY_PROTECTOR_FIELD, MARKER_FIELD, REPLACEMENT_PHASE,
    effect_spec, return_effect_spec,
)
from .model import (
    OrderingChoice, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .model import requested_preparation


OPERATION = "choose_linked_mass_entry"


def entry_choice_effect(required, original, pointer):
    return {
        "op": OPERATION, "player": required.choice.actor, "choice": asdict(required.choice),
        "original": {**original, ENTRY_POINTER_FIELD: original.get(ENTRY_POINTER_FIELD, pointer)},
    }


def _read_choice(effect, query, actor):
    if set(effect) != {"op", "player", "choice", "original"} or effect["op"] != OPERATION:
        raise SemanticChoiceError("The linked entry order changed its continuation")
    try:
        choice = BatchEntryChoice(**effect["choice"])
        original = effect["original"]
        if not isinstance(original, Mapping) or type(original.get(ENTRY_POINTER_FIELD)) is not int:
            raise ValueError("The original mass entry instruction is missing")
        raw = {key: thaw_value(value) for key, value in original.items() if key not in {
            ENTRY_ORDER_FIELD, ENTRY_POINTER_FIELD, ENTRY_PROTECTOR_FIELD, REPLACEMENT_PHASE,
            "_aura_target_refs", "_replacement_selections",
        }}
        if raw.get("op") == LINKED_RETURN_OPERATION:
            cohort = ExiledObjectIdentity.decode_batch(raw.get("objects"))
            if raw != return_effect_spec(cohort) or choice.object_ref not in {identity.ref for identity in cohort}:
                raise ValueError("The entry choice changed the original delayed return")
        elif type(raw.get(MARKER_FIELD)) is not int or raw != effect_spec():
            raise ValueError("The timestamp choice has an unrelated parent instruction")
        if choice.actor != actor or effect["player"] != actor or actor not in query.active_seats:
            raise ValueError("The entry choice belongs to a different controller")
        anchor = query.object(choice.object_ref, zones=("exile",))
        if anchor is None or (anchor.object_id, anchor.logical_object_id) != (choice.object_id, choice.logical_object_id):
            raise ValueError("A linked entrant changed before its timestamp order")
        rows = [query.object(ref, zones=("exile",)) for ref in choice.options] if choice.kind == "timestamp" else [anchor]
        if any(row is None for row in rows) or choice.kind == "timestamp" and (
            choice.object_ref not in choice.options or len(choice.options) < 2
        ):
            raise ValueError("The linked timestamp order changed its exile cohort")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return choice, rows


@dataclass(frozen=True, slots=True)
class LinkedMassEntryChoice:
    operation: str = OPERATION
    handler_id: str = "choice.linked-mass-entry.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("303.4f", "310.11a", "613.7m")
    capability_dependencies: tuple[str, ...] = (LINKED_EXILE_RETURN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "choice", "original")
    private_data: tuple[str, ...] = ("controller timestamp ordering response",)
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("ZoneTransitionOwner.move_cards_simultaneously",)
    replay_fixture: str = "laezels-acrobatics-linked-timestamps"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave11_e2e_and_acrobatics",)

    def prepare(self, effect, context):
        choice, rows = _read_choice(effect, context.query, context.actor)
        if choice.kind == "timestamp":
            prompt = "Order your entering permanents by timestamp, earliest first."
            answer = OrderingChoice("cards", choice.options, visibility="actor_private",
                                    schema_extras=FrozenMap({"order": "earliest_first"}))
        else:
            prompt = ("Choose what the returning Aura will enchant." if choice.kind == "attachment"
                      else "Choose the opponent who will protect the returning Siege.")
            answer = ScalarChoice(choice.kind, choice.options)
        return requested_preparation(
            prompt=prompt,
            choice=answer,
            public_context=FrozenMap({"stack": context.stack_ref, "operation": OPERATION,
                       "objects": tuple({"id": row.ref, "name": row.printed_name} for row in rows)}),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        choice, _ = _read_choice(effect, query, effect["player"])
        field = "cards" if choice.kind == "timestamp" else choice.kind
        if set(response) - {"action", "action_id", "choice_schema", field}:
            raise SemanticChoiceError("The linked entry response has unknown fields")
        selected = response.get(field)
        original = thaw_value(effect["original"])
        if choice.kind == "timestamp":
            validate_timestamp_permutation(selected, choice.options)
            recorded = original.get(ENTRY_ORDER_FIELD, [])
            original[ENTRY_ORDER_FIELD] = [*recorded, [choice.actor, list(selected)]]
        else:
            if type(selected) is not str or selected not in choice.options:
                raise SemanticChoiceError("Choose one available attachment or Siege protector")
            field = "_aura_target_refs" if choice.kind == "attachment" else ENTRY_PROTECTOR_FIELD
            recorded = original.setdefault(field, {})
            if choice.object_id in recorded:
                raise SemanticChoiceError("The linked entrant already received this choice")
            recorded[choice.object_id] = selected
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(original),))
