from __future__ import annotations

"""Bind one graveyard-exile occurrence to its separate source color reader."""

from collections.abc import Mapping
from hashlib import sha256

from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_exile_return_model import validate_linked_ability_binding
from ..replacement.immutable import FrozenMap, thaw_value
from ..native_rules import native


CAPABILITY = "mana.activated.linked_graveyard_colors"
MANA_HANDLER = "ability.activated.mana.linked-graveyard-colors.v1"
PAIR_FIELD = "linked_graveyard_mana_pair"
SOURCE_FIELD = "linked_graveyard_mana_source"
LINKED_GRAVEYARD_COUNT_PAIR = "ability-exile:" + sha256(b"activated-graveyard-exile-characteristics-v1").hexdigest()[:24]
COLOR_RELATION = "linked_graveyard_exile"
ENTRY = "when this land enters, exile up to three target cards from graveyards."
OUTPUT = "add one mana of any of the exiled cards' colors."
PRODUCER_REQUIREMENTS = (
    CAPABILITY, "card.exile.public_graveyard", "resolution.effect.fixed_homogeneous_target_set",
    "target.revalidate_resolution", "trigger.placement.apnap", "trigger.event.normalized_zone_change",
    "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
)
READER_REQUIREMENTS = (CAPABILITY, "mana.activated.color_set", "zone.exile.linked_ability_pair")
COUNT_PRODUCER_REQUIREMENTS = (
    "card.exile.public_graveyard", "resolution.effect.fixed_homogeneous_target_set",
    "target.revalidate_resolution", "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
)


def linked_graveyard_count_schema():
    return {**graveyard_target_schema(), "up_to": 2, "same_owner": True}


def linked_graveyard_count_effect():
    return {**linked_graveyard_exile_instruction(LINKED_GRAVEYARD_COUNT_PAIR), "maximum_targets": 2}


def is_count_producer(effect):
    return effect.get(PAIR_FIELD) == LINKED_GRAVEYARD_COUNT_PAIR


def linked_graveyard_count_capabilities(effects, target_schema, cost_schema):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed

    if (tuple(map(thaw_value, effects)) == (linked_graveyard_count_effect(),)
            and thaw_value(target_schema) == linked_graveyard_count_schema()
            and plain_tap_activation_price_is_closed(cost_schema)):
        return COUNT_PRODUCER_REQUIREMENTS
    return ()


def capture_graveyard_count_exile_source(source, program):
    if program is None or not any(is_count_producer(effect) for effect in program.effects):
        return {}
    if not linked_graveyard_mana_program_dependencies(program):
        raise ValueError("Linked graveyard exile requires its exact activation")
    return {SOURCE_FIELD: {
        "source": ContinuousObjectIdentity(source.object_id, source.logical_object_id).to_dict(),
        "pair": native.linked_graveyard_count_binding(source, LINKED_GRAVEYARD_COUNT_PAIR),
    }}


def graveyard_target_schema():
    return {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "any", "up_to": 3}


def graveyard_exile_instruction():
    return {"op": "exile_public_graveyard_targets", "cards": "$targets", "maximum_targets": 3}


def linked_graveyard_exile_instruction(pair):
    validate_linked_ability_binding(pair)
    return {**graveyard_exile_instruction(), PAIR_FIELD: pair, SOURCE_FIELD: "$context." + SOURCE_FIELD}


def _producer_pair(effect):
    if (not isinstance(effect, Mapping) or type(effect.get("maximum_targets")) is not int
            or FrozenMap(effect) != FrozenMap(linked_graveyard_exile_instruction(effect.get(PAIR_FIELD)))):
        raise ValueError("Linked graveyard mana requires its complete optional target exile")
    return effect[PAIR_FIELD]


def _reader_descriptor(program):
    readers = tuple(handler for handler in program.handlers if handler.get("handler_id") == MANA_HANDLER)
    catalogs = tuple(handler for handler in program.handlers if handler.get("handler_id") == "activation.catalog.pinned.v1")
    catalog = catalogs[0].get("ability", {}).get("color_set_mana_output") if len(catalogs) == 1 else None
    has_catalog_reader = isinstance(catalog, Mapping) and catalog.get("relation") == COLOR_RELATION
    if not readers and not has_catalog_reader:
        return None
    if (len(readers) != 1 or len(catalogs) > 1 or len(program.handlers) != 1 + len(catalogs)
            or catalogs and catalog != readers[0].get("ability")
            or program.effects or program.target_schema is not None
            or (program.event, program.active_zone) != ("activate", "battlefield")):
        raise ValueError("Linked graveyard mana requires its exact non-targeted battlefield reader")
    from ..color_set_mana_abilities import ColorSetActivatedManaAbilitySpec, ColorSetRelation

    spec = ColorSetActivatedManaAbilitySpec.from_dict(readers[0]["ability"])
    if spec.relation is not ColorSetRelation.LINKED_GRAVEYARD_EXILE:
        raise ValueError("The graveyard mana reader lost its exact color source")
    return spec


def linked_graveyard_mana_program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if any(is_count_producer(effect) for effect in program.effects):
        owned = linked_graveyard_count_capabilities(program.effects, program.target_schema, program.cost_schema)
        if (not owned or (program.event, program.active_zone) != ("activate", "battlefield")
                or len(program.handlers) != 1):
            raise ValueError("Linked graveyard exile requires the original public activation")
        return owned
    marked = contains_nested_key((program.effects, program.handlers), PAIR_FIELD)
    reader = _reader_descriptor(program)
    if reader is not None and not marked:
        return READER_REQUIREMENTS
    if not marked:
        return ()
    if (reader is not None or len(program.effects) != 1 or program.handlers
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or program.cost_schema is not None
            or program.trigger_limit is not None or not isinstance(program.target_schema, Mapping)
            or type(program.target_schema.get("up_to")) is not int
            or FrozenMap(program.target_schema) != FrozenMap(graveyard_target_schema())):
        raise ValueError("Linked graveyard mana requires its original three-target entry producer")
    _producer_pair(program.effects[0])
    return PRODUCER_REQUIREMENTS


def is_closed_linked_graveyard_mana_producer(program):
    if not any(PAIR_FIELD in effect for effect in program.effects):
        return False
    try:
        required = linked_graveyard_mana_program_dependencies(program)
        return bool(required) and set(required) <= set(program.capability_dependencies)
    except (TypeError, ValueError, KeyError):
        return False


def validate_linked_graveyard_mana_group(programs):
    producers, readers = [], []
    for program in programs:
        if any(is_count_producer(effect) for effect in program.effects):
            continue
        if not linked_graveyard_mana_program_dependencies(program):
            continue
        face = program.provenance.get("face_id") or "front"
        if program.event == "activate":
            readers.append((face, _reader_descriptor(program).linked_exile_pair))
        else:
            producers.append((face, _producer_pair(program.effects[0])))
    if (producers or readers) and (len(producers) != 1 or producers != readers):
        raise ValueError("Linked graveyard mana must share one compiled face and ability pair")


def linked_graveyard_mana_source_context(source, program, event):
    if not any(PAIR_FIELD in effect for effect in program.effects):
        return {}
    if event != "permanent.enter" or not is_closed_linked_graveyard_mana_producer(program):
        raise ValueError("Linked graveyard source must be sealed at its own entry")
    identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    return {SOURCE_FIELD: identity.to_dict(), "source_logical_object_id": identity.logical_object_id}


def bound_linked_graveyard_mana_pair(effect):
    pair = effect.get(PAIR_FIELD)
    validate_linked_ability_binding(pair)
    if any(field in effect for field in ("announced_target_count", "target_roles")):
        raise ValueError("Linked graveyard mana cannot reuse another target-set mode")
    receipt = thaw_value(effect.get(SOURCE_FIELD))
    if is_count_producer(effect):
        if not isinstance(receipt, Mapping) or set(receipt) != {"source", "pair"}:
            raise ValueError("Linked graveyard count lost the bound source and pair")
        pair = receipt["pair"]
        validate_linked_ability_binding(pair)
        receipt = receipt["source"]
    source = ContinuousObjectIdentity.from_dict(receipt)
    return source, pair


def validate_linked_graveyard_mana_exile_commit(host, intent):
    from ..errors import GameRuleError

    parent = next((item for item in host.state.stack if item.ref == intent.parent_stack_ref), None)
    program = host.semantics.get(parent.semantic_key) if parent is not None else None
    from .linked_play_damage import is_entry, validate_choice_commit

    if program is not None and program.effects and is_entry(program.effects[0]):
        return validate_choice_commit(host, program, parent, intent)
    if program is not None and any(is_count_producer(effect) for effect in program.effects):
        if (parent.kind not in {"activated_ability", "activated_ability_copy"} or parent.controller != intent.actor
                or parent.context.get("currently_resolving") is not True
                or parent.context.get("targets_revalidated") is not True
                or parent.context.get(SOURCE_FIELD) != {"source": intent.source.to_dict(), "pair": intent.pair}
                or tuple(ref for ref in parent.targets if ref is not None) != intent.object_refs
                or not host.semantic_program_is_current_trusted(program)
                or not linked_graveyard_mana_program_dependencies(program)):
            raise GameRuleError("Linked graveyard cards require the resolving same-graveyard activation")
        return
    if (parent is None or parent.kind != "triggered_ability" or parent.controller != intent.actor
            or parent.context.get("currently_resolving") is not True
            or parent.context.get(SOURCE_FIELD) != intent.source.to_dict()
            or tuple(ref for ref in parent.targets if ref is not None) != intent.object_refs):
        raise GameRuleError("Linked graveyard mana lost its resolving targeted entry trigger")
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_linked_graveyard_mana_producer(program)
            or program.effects[0].get(PAIR_FIELD) != intent.pair):
        raise GameRuleError("Linked graveyard mana requires its admitted original producer")
