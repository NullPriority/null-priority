"""Search for an Equipment or Vehicle and compare the original paid object after the move."""

from ..card_program_faces import prospective_face_view
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import PAID_SACRIFICE_MANA_VALUE_CAPABILITY, PAID_SACRIFICE_MANA_VALUE_CONTEXT
from .casting_additional_costs import fixed_single_sacrifice_price


CAPABILITY = "library.search.paid_artifact_or_creature_equipment_vehicle"
MECHANIC = "paid-equipment-vehicle-search-and-scry"
OPERATION = "search_paid_equipment_or_vehicle"
TEMPLATE = "paid-equipment-vehicle-search-and-scry-v1"
DEPENDENCIES = (
    CAPABILITY, PAID_SACRIFICE_MANA_VALUE_CAPABILITY, "library.search.fixed_counted",
    "library.scry.fixed_controller", "zone.change.destination_replacement",
)
_SUBTYPES = frozenset({"equipment", "vehicle"})
_TEXT = (
    "search your library for an equipment or vehicle card, put that card onto the battlefield, then shuffle. "
    "if it has mana value less than the sacrificed permanent's mana value, scry 2."
)


def search_effect():
    return {"op": OPERATION, "schema_version": 1, "phase": "search",
            "paid": "$context." + PAID_SACRIFICE_MANA_VALUE_CONTEXT}


def compiled_search(text):
    if " ".join(text.casefold().replace("’", "'").split()) == _TEXT:
        return TEMPLATE, (search_effect(),), None, (MECHANIC,)
    return None


def is_paid_equipment_search(effect):
    return effect.get("op") == OPERATION and effect.get("phase") == "search"


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 1
            or type(effects[0].get("schema_version")) is not int or FrozenMap(effects[0]) != FrozenMap(search_effect())):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(effect.get("op") == OPERATION for effect in program.effects)):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    payment = fixed_single_sacrifice_price(program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or payment is None or payment.predicate.types_any != ("artifact", "creature")
            or program.event_condition is not None or program.handlers):
        raise ValueError("Equipment or Vehicle search requires its exact original artifact-or-creature sacrifice")
    return required


def is_closed_paid_equipment_search_program(program):
    try:
        required = program_dependencies(program)
    except ValueError:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def qualifying_library_refs(host, actor, scoped_object_ids):
    refs = []
    for object_id in scoped_object_ids:
        card = host.state.cards[object_id]
        if not card.is_card_object or card.zone != "library" or card.owner != actor:
            continue
        record = host.card_record(card)
        face = record.faces[0].get("name") if record is not None and record.faces else None
        visible = host._effective_card_data(prospective_face_view(record, card, face))
        _types, subtypes, _supertypes = host._type_parts(visible.get("type_line") or "")
        if _SUBTYPES.intersection(subtypes):
            refs.append(card.ref)
    return tuple(refs)
