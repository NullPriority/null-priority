"""One resolution-time choice governing a simultaneous creature exile."""

from collections.abc import Mapping

from ..affected_permanents import AffectedPermanentSetSpec, select_affected_permanents
from ..object_predicate import ObjectQuerySpec
from .effect_shape_walkers import nested_effects
from .spell_closure_common import is_unconditional_direct_spell_program
from .symbol_mana_value import valid_mana_value


CAPABILITY = "spell.resolution.choose_parity_exile_creatures"
DEPENDENCIES = (
    CAPABILITY, "permanent.exile.effect", "zone.change.destination_replacement",
    "zone.composition.departure_order", "trigger.placement.apnap",
)
OPERATION = "choose_creature_mana_parity_exile"
TEMPLATE = "exile-creatures-by-chosen-mana-value-parity-v1"
CHOICES = ("odd", "even")
_CREATURES = AffectedPermanentSetSpec(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)))


def instruction(player="$controller"):
    return {"op": OPERATION, "schema_version": 1, "player": player}


def validate_instruction(value, player):
    if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
            or dict(value) != instruction(player)):
        raise ValueError("The exile instruction cannot supply a choice, target, filter or movement list")


def payload_dependencies(value):
    if value.get("op") != OPERATION:
        return ()
    validate_instruction(value, "$controller")
    return DEPENDENCIES


def _require_choice_owners():
    from ..semantic_choices.apnap_commit import APNAP_OBJECT_COMMIT_OPERATION, ApnapObjectCommitHandler
    from ..semantic_choices.creature_parity_exile import CreatureParityExileHandler
    from ..semantic_choices.defaults import default_semantic_choice_registry

    registry = default_semantic_choice_registry()
    for operation, handler in ((OPERATION, CreatureParityExileHandler),
                               (APNAP_OBJECT_COMMIT_OPERATION, ApnapObjectCommitHandler)):
        current = registry.handler_for_operation(operation)
        if type(current) is not handler or type(current.schema_version) is not int or current != handler():
            raise ValueError("Parity exile requires both the scalar choice and the original APNAP movement")


def runtime_dependencies(program):
    provenance = program.provenance
    if (provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and not any(row.get("op") == OPERATION for row in nested_effects(program.effects))):
        return ()
    face = provenance.get("face_id")
    if (provenance.get("template_id") != TEMPLATE or "components" in provenance
            or type(face) is not str or not face or face != face.strip()
            or type(program.ability_id) is not str or program.ability_id.split(":") != ["spell", face]
            or program.key != f"{program.oracle_id}:{program.ability_id}"
            or not is_unconditional_direct_spell_program(program)
            or program.destination != "graveyard" or program.target_schema is not None
            or program.trigger_limit is not None or len(program.effects) != 1
            or tuple(program.coverage) != ("generated_oracle_ir", "spell_resolution")
            or set(program.capability_dependencies) != set(DEPENDENCIES)):
        raise ValueError("Parity exile requires the entire untargeted resolving spell")
    validate_instruction(program.effects[0], "$controller")
    _require_choice_owners()
    return DEPENDENCIES


def closed(program):
    try:
        return program.provenance.get("template_id") == TEMPLATE and bool(runtime_dependencies(program))
    except (KeyError, TypeError, ValueError):
        return False


def creature_snapshot(query, actor):
    """Pin the current objects and effective battlefield values, in ordinary APNAP order."""
    ring = query.influence_snapshot
    reached = ring.participants(actor, query.active_seats) if ring is not None else None
    objects = select_affected_permanents(
        query.objects(zones=("battlefield",)), _CREATURES, actor=actor,
        active_seats=query.active_seats, apnap_order=query.apnap_order, reached_seats=reached,
    )
    rows = []
    for card in objects:
        if not card.logical_object_id or not valid_mana_value(card.mana_value):
            raise ValueError("A creature must have a current identity and public mana value")
        rows.append((card.ref, card.logical_object_id, card.controller, card.mana_value))
    return tuple(rows)


def matching_refs(rows, parity):
    if type(parity) is not str or parity not in CHOICES:
        raise ValueError("Choose exactly odd or even")
    remainder = 1 if parity == "odd" else 0
    return tuple(ref for ref, _, _, value in rows if value % 2 == remainder)
