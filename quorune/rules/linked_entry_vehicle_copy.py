"""Copy the actual card exiled as this physical Vehicle entered."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..defined_token_faces import single_face_copy_values
from ..errors import GameRuleError
from ..linked_ability_exile_state import current_linked_ability_exile
from ..replacement.immutable import FrozenMap, thaw_value
from ..token_copy_recipes import TokenCopyExceptionSpec, apply_copy_exception
from .linked_graveyard_entry import LINKED_VEHICLE_IMPRINT_CAPABILITY, LINKED_VEHICLE_IMPRINT_HANDLER, LINKED_VEHICLE_IMPRINT_PAIR


FIELD = "linked_entry_vehicle_copy"
CAPABILITY = "continuous.resolution.linked_entry_vehicle_copy"
MECHANIC = "paid-linked-entry-vehicle-copy"
TEMPLATE = MECHANIC + "-v1"
COST_TEXT = "Tap two untapped creatures you control"
BODY = ("Until end of turn, this Vehicle becomes a copy of the exiled card, "
        "except it's a Vehicle artifact in addition to its other types.")
DEPENDENCIES = (
    CAPABILITY, LINKED_VEHICLE_IMPRINT_CAPABILITY, "zone.exile.linked_ability_pair",
    "continuous.resolution.temporary_self_copy", "activation.selected_tap.fixed",
)
_COPY_EXCEPTION = TokenCopyExceptionSpec(add_card_types=("artifact",), add_subtypes=("vehicle",))


def instruction():
    return {"op": "copy_until_end_of_turn", "source": "$source.zone_object", FIELD: 1}


def uses_instruction(effect):
    return FIELD in effect


def _closed_price(cost):
    from ..compiler.activated_tap_costs import fixed_tap_activation_cost_choice

    expected = {
        "text": COST_TEXT, "mana": dict.fromkeys(("GENERIC", *"WUBRGC"), 0),
        "complex_symbols": [], "tap_source": False, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None, "source_counter_removal_cost": None,
        "choices": [fixed_tap_activation_cost_choice(COST_TEXT).compact()], "uncompiled_costs": [],
    }
    return isinstance(cost, Mapping) and thaw_value(cost) == expected


def compile_result(ability, text, *, public_timing):
    from ..compiler.activated_costs import activated_ability_cost

    if (public_timing is not None or ability.zones != ("battlefield",) or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or " ".join(text.replace("’", "'").split()).casefold() != BODY.casefold()
            or not _closed_price(activated_ability_cost(ability, public_timing=public_timing))):
        return None
    return TEMPLATE, (instruction(),), None, (MECHANIC,)


def node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema, active_zone):
    if (MECHANIC not in mechanic_ids or target_schema is not None or active_zone != "battlefield"
            or not _closed_price(cost_schema) or len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(instruction())):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(uses_instruction(effect) for effect in program.effects):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
                                 cost_schema=program.cost_schema, active_zone=program.active_zone)
    if not required or program.event != "activate" or program.event_condition is not None or len(program.handlers) != 1:
        raise ValueError("Linked Vehicle copy requires its original two-creature tap activation")
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..compiler.activated_costs import activated_ability_cost

    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None
            or not _closed_price(activated_ability_cost(ability))):
        raise ValueError("Linked Vehicle copy lost its pinned two-creature tap payment")
    return required


def is_closed_program(program):
    try:
        required = program_dependencies(program)
    except ValueError:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def pair_blockers(abilities):
    producers, consumers = {}, {}
    for ability in abilities:
        face = (ability.oracle_id, ability.provenance.get("face_id"))
        producers[face] = producers.get(face, 0) + sum(
            row.get("handler_id") == LINKED_VEHICLE_IMPRINT_HANDLER for row in ability.handlers
        )
        consumers[face] = consumers.get(face, 0) + sum(uses_instruction(effect) for effect in ability.effects)
    if any((producers[face], consumers[face]) not in {(0, 0), (1, 1)} for face in producers):
        return ("runtime_linked_entry_vehicle_copy:incomplete pair",)
    return ()


def prepare_temporary_copy(host, effect, actor):
    from ..effect_runtime.persistent_copy import resolving_persistent_copy_item

    source_ref = effect.get("source")
    if (set(effect) - {"_runtime_source", "reason"} != set(instruction())
            or effect.get("op") != instruction()["op"] or type(effect.get(FIELD)) is not int or effect[FIELD] != 1
            or (source_ref is not None and (type(source_ref) is not str or not source_ref))):
        raise ValueError("Linked Vehicle copy has an invalid resolving source descriptor")
    item = resolving_persistent_copy_item(host, effect, actor=actor, kinds=("activated_ability", "activated_ability_copy"))
    semantic = host.semantics.get(item.semantic_key)
    if (item.context.get("currently_resolving") is not True or semantic is None
            or not is_closed_program(semantic) or not host.semantic_program_is_current_trusted(semantic)):
        raise GameRuleError("Linked Vehicle copy requires its strictly admitted original activation")
    source = host.state.cards.get(item.source_object_id)
    if (source_ref is None or source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        return "", (), {}
    if source_ref != source.ref:
        raise GameRuleError("Linked Vehicle copy does not belong to the current source")
    identities = current_linked_ability_exile(
        host, source=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
        ability_pair=LINKED_VEHICLE_IMPRINT_PAIR,
    )
    if not identities:
        return "", (), {}
    if len(identities) != 1:
        raise GameRuleError("Linked Vehicle copy can use only its one actual original exile")
    target = host.state.cards[identities[0].object_id]
    values = single_face_copy_values(host._copyable_characteristics(target))
    return target.ref, (source,), apply_copy_exception(values, _COPY_EXCEPTION)
