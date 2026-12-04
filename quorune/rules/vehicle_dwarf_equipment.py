"""Resolve Vehicle animation and an independent two-stage Equipment attachment choice."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import (
    ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
)
from ..errors import GameRuleError
from ..object_query import ObjectQuerySpec, query_objects
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION


CAPABILITY = "resolution.effect.vehicle_animation_dwarf_equipment"
MECHANIC = "vehicle-animation-dwarf-equipment"
TEMPLATE = "vehicle-animation-dwarf-equipment-v1"
ANIMATION_FIELD = "dwarf_equipment_vehicle_animation"
COMMIT_FIELD = "dwarf_equipment_attach_result"
OPERATION = "choose_dwarf_equipment"
VERSION = 1
DEPENDENCIES = (
    CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "attachment.action.fixed_source",
)
_TEXT = (
    "vehicles you control become artifact creatures until end of turn. "
    "choose a dwarf you control. attach any number of equipment you control to it."
)


def animation():
    return {"op": CHARACTERISTIC_OPERATION, ANIMATION_FIELD: VERSION}


def choice(*, recipient=None, incarnation=None):
    return {"op": OPERATION, "schema_version": VERSION,
            **({"recipient": recipient, "incarnation": incarnation} if recipient is not None else {})}


def compiled_result(text):
    if " ".join(text.casefold().split()) == _TEXT:
        return TEMPLATE, (animation(), choice()), None, (MECHANIC, "cr-611-continuous-effects")
    return None


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or target_schema is not None
            or thaw_value(effects) != [animation(), choice()] or type(effects[0].get(ANIMATION_FIELD)) is not int
            or type(effects[1].get("schema_version")) is not int):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(ANIMATION_FIELD in effect or effect.get("op") == OPERATION for effect in program.effects)):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None or program.event_condition is not None or program.handlers):
        raise ValueError("The Vehicle and Dwarf instructions require the complete original nontargeting spell")
    return required


def validate_choice(effect):
    if (effect.get("op") != OPERATION or type(effect.get("schema_version")) is not int
            or effect["schema_version"] != VERSION):
        raise ValueError("Choose from the original Dwarf and Equipment instructions")
    recipient = effect.get("recipient")
    if recipient is None and set(effect) == {"op", "schema_version"}:
        return None, None
    identity = effect.get("incarnation")
    if (set(effect) != {"op", "schema_version", "recipient", "incarnation"}
            or any(type(value) is not str or not value or value.startswith("$") for value in (recipient, identity))):
        raise ValueError("The chosen Dwarf requires an exact public object incarnation")
    return recipient, identity


def _verified_spell(host, item, actor):
    if (item is None or item.kind not in {"spell", "spell_copy"} or actor != item.controller
            or item.targets or item.context.get("currently_resolving") is not True):
        raise GameRuleError("The Vehicle and Dwarf instructions require their original resolving spell")
    program = host.semantics.get(item.semantic_key)
    if program is None or not program_dependencies(program) or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("The Vehicle and Dwarf instructions require their registered native rules")


def _source(host, effect, actor):
    try:
        source = ResolutionEffectSource.from_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    _verified_spell(host, item, actor)
    return source


def apply_vehicle_animation(host, effect, *, actor, reason):
    source = _source(host, effect, actor)
    payload = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
    if payload != animation() or type(payload.get(ANIMATION_FIELD)) is not int:
        raise GameRuleError("Vehicle animation requires its original retaining result")
    spec = ObjectQuerySpec(
        zones=("battlefield",), controller=actor, types_all=("artifact",), subtypes_all=("vehicle",),
    )
    matched = query_objects(host.affected_permanent_object_rows(actor), spec)
    cards = tuple(host.state.cards[row.object_id] for row in matched)
    if not cards:
        return ()
    types = ResolutionContinuousComponent(Layer.TYPE, "4", (
        ContinuousOperation("add_types", ("Artifact", "Creature"), field="card_types"),
    ))
    create_resolution_continuous_effect_components(
        host, source=source, targets=cards, components=(types,), duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    refs = [card.ref for card in cards]
    host._log(actor, "permanent.characteristics", "Vehicles became artifact creatures until end of turn.",
              {"objects": refs, "reason": reason}, importance=1, changed_objects=[card.object_id for card in cards])
    return tuple(refs)


def _eligible_equipment(host, actor, recipient, identity):
    from ..effect_runtime.controlled_attachment_batch import eligible_equipment_for_creature

    target, equipment = eligible_equipment_for_creature(host, actor, recipient)
    if (target is None or target.controller != actor or target.logical_object_id != identity
            or "dwarf" not in host._effective_type_parts(target)[1]):
        return None, {}
    return target, equipment


def equipment_candidates(host, item, actor, effect):
    _verified_spell(host, item, actor)
    instruction = {key: value for key, value in effect.items() if key != "candidates"}
    try:
        recipient, identity = validate_choice(instruction)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if recipient is None:
        return ()
    _target, equipment = _eligible_equipment(host, actor, recipient, identity)
    return tuple(sorted(equipment))


def apply_equipment_result(host, effect, *, actor, reason):
    from ..effect_runtime.controlled_attachment_batch import commit_object_attachment_moves

    _source(host, effect, actor)
    public = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
    if (set(public) != {"op", COMMIT_FIELD, "recipient", "incarnation", "selected"}
            or effect.get("op") != "attach" or type(effect[COMMIT_FIELD]) is not int or effect[COMMIT_FIELD] != VERSION):
        raise GameRuleError("The Equipment result requires the accepted Dwarf and exact choice")
    target, current = _eligible_equipment(host, actor, effect["recipient"], effect["incarnation"])
    selected = effect["selected"]
    if (target is None or not isinstance(selected, (list, tuple)) or not selected
            or any(not isinstance(row, (list, tuple)) or len(row) != 2
                   or any(type(value) is not str for value in row) for row in selected)
            or len({row[0] for row in selected}) != len(selected)
            or any(ref not in current or current[ref].logical_object_id != identity for ref, identity in selected)):
        raise GameRuleError("One chosen Equipment or the original Dwarf is no longer eligible")
    return commit_object_attachment_moves(
        host, actor, target, tuple((current[ref], "equipment") for ref, _identity in selected), reason,
    )
