"""Read the exact legal attachment pair and continue through ordinary effects."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.equipment_unattach_protection import (
    DEPENDENCIES, OPERATION, equipment_unattach_protection_effect,
)
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)


def _equipment_pairs(query, player):
    battlefield = tuple(row for row in query.objects(zones=("battlefield",)) if not row.phased_out)
    managed_creatures = {
        row.ref: row for row in battlefield if row.controller == player and "creature" in row.types
    }
    pairs = {}
    for equipment in battlefield:
        creature = managed_creatures.get(equipment.attached_to_ref)
        if (creature is None or "equipment" not in equipment.subtypes or "artifact" not in equipment.types
                or not equipment.logical_object_id or not creature.logical_object_id):
            continue
        pairs[equipment.ref] = (equipment.logical_object_id, creature.ref, creature.logical_object_id)
    return FrozenMap(pairs)


def _exact_choice_effect(effect, controller):
    return (type(effect.get("schema_version")) is int
            and effect == FrozenMap(equipment_unattach_protection_effect(controller)))


@dataclass(frozen=True, slots=True)
class EquipmentUnattachProtectionHandler:
    operation: str = OPERATION
    handler_id: str = "choice.effect.unattach-equipment-protect-creature.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("301.5", "608.2c", "608.2d", "701.3d", "702.12")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "pairs")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("unattach", "tap", "grant_keyword_until_end_of_turn")
    replay_fixture: str = "equipment-unattach-protection"
    test_modules: tuple[str, ...] = ("tests.test_equipment_unattach_protection",)

    def prepare(self, effect, context):
        player = context.actor
        if (not _exact_choice_effect(FrozenMap(effect), player)
                or player != context.stack_controller or player not in context.query.active_seats):
            raise SemanticChoiceError("Only the resolving controller may unattach Equipment")
        pairs = _equipment_pairs(context.query, player)
        if not pairs:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No Equipment is attached to a creature you control."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may unattach one Equipment from a creature you control.",
                choice=ObjectChoice("cards", tuple(sorted(pairs)), ("battlefield",),
                                    minimum=0, maximum=1, optional=True),
            ),
            continuation_effect=FrozenMap({**effect, "pairs": pairs}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        player = continuation.semantic_frame.controller
        base = FrozenMap({key: value for key, value in effect.items() if key != "pairs"})
        if ("pairs" not in effect or not _exact_choice_effect(base, player)
                or player not in query.active_seats):
            raise SemanticChoiceError("The original Equipment choice is unavailable")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one Equipment")
        if not selected:
            return SemanticChoiceCompletion()
        ref, = selected
        if type(ref) is not str or ref not in effect["pairs"]:
            raise SemanticChoiceError("Choose an offered Equipment")
        pair = _equipment_pairs(query, player).get(ref)
        if pair is None or pair != effect["pairs"][ref]:
            raise SemanticChoiceError("The original attachment has changed")
        _, creature, _ = pair
        return SemanticChoiceCompletion(prepend_effects=(
            FrozenMap({"op": "unattach", "source": ref}),
            FrozenMap({"op": "tap", "card": creature}),
            FrozenMap({"op": "grant_keyword_until_end_of_turn", "card": creature, "keyword": "Indestructible"}),
        ))
