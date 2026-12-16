"""Close the face-paired private instant imprint and paid resolving copy."""

from collections.abc import Mapping

from ..linked_exile_return_model import validate_linked_ability_binding
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects


IMPRINT_CAPABILITY = "zone.exile.linked_hand_instant_imprint"
COPY_CAPABILITY = "casting.resolution.linked_exile_copies"
IMPRINT_CHOICE = "choose_linked_instant_imprint"
PAIR_FIELD = "linked_hand_instant_pair"
COPY_CHOICE = "offer_linked_exile_copy"
COPY_COMMIT = "commit_linked_exile_copies"
CAST_OFFER = "offer_linked_exile_copy_casts"
IMPRINT_REQUIREMENTS = (
    IMPRINT_CAPABILITY, "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
    "trigger.event.normalized_zone_change",
)
COPY_REQUIREMENTS = (
    COPY_CAPABILITY, "zone.exile.linked_ability_pair", "casting.permission.one_shot_exile_without_mana",
)
IMPRINT_RULES = ("400.7", "406.3", "607.2a", "607.3", "709.4", "712.8a")
COPY_RULES = ("118.8c", "400.7", "602.2", "607.2a", "607.3", "608.2g", "704.5e", "707.12", "707.12a")
IMPRINT_TEXT = "when this artifact enters, you may exile an instant card with mana value 2 or less from your hand."
COPY_TEXT = "{2}, {t}: you may copy the exiled card. if you do, you may cast the copy without paying its mana cost."


def paired_effect(operation, pair, *, actor="$controller"):
    if operation not in {IMPRINT_CHOICE, COPY_CHOICE}:
        raise ValueError("Unknown linked instant instruction")
    validate_linked_ability_binding(pair)
    return {"op": operation, "schema_version": 1, "player": actor, PAIR_FIELD: pair}


def effect_pair(effect, operation, *, actor="$controller"):
    if not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int:
        raise ValueError("Linked instant instruction requires its exact version")
    pair = effect.get(PAIR_FIELD)
    if thaw_value(effect) != paired_effect(operation, pair, actor=actor):
        raise ValueError("Linked instant instruction changed its original controller or ability pair")
    return pair


def instant_imprint_eligible(types, mana_value, *, physical):
    return physical and "instant" in types and type(mana_value) in {int, float} and 0 <= mana_value <= 2


def _validate_activation_catalog(program):
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1 or len(program.handlers) != 1:
        raise ValueError("The linked copy activation requires its single printed price")
    ability, = abilities
    if (ability.cost_text != "{2}, {T}" or not ability.tap_source or ability.zones != ("battlefield",)
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or ability.activation_limit is not None or ability.uncompiled_costs or ability.choices
            or {color: count for color, count in ability.mana.items() if count} != {"GENERIC": 2}):
        raise ValueError("The linked copy activation lost its original two-mana tap price")


def linked_hand_copy_requirements(program):
    marked = tuple(row for row in nested_effects((program.effects, program.handlers))
                   if row.get("op") in {IMPRINT_CHOICE, COPY_CHOICE, COPY_COMMIT, CAST_OFFER})
    if not marked and not {IMPRINT_CAPABILITY, COPY_CAPABILITY}.intersection(program.capability_dependencies):
        return ()
    if (len(marked) != 1 or tuple(program.effects) != marked or program.active_zone != "battlefield"
            or program.event_condition is not None or program.target_schema is not None):
        raise ValueError("A linked instant program requires one exact untargeted instruction")
    operation = marked[0].get("op")
    effect_pair(marked[0], operation)
    if operation == IMPRINT_CHOICE:
        if program.event != "permanent.enter.self" or program.handlers or program.cost_schema is not None:
            raise ValueError("The linked instant imprint requires its own original enters trigger")
        return IMPRINT_REQUIREMENTS
    if program.event != "activate":
        raise ValueError("The linked instant copy requires an original activated ability")
    if program.handlers:
        _validate_activation_catalog(program)
    return COPY_REQUIREMENTS


def is_closed_linked_hand_copy_program(program):
    try:
        required = linked_hand_copy_requirements(program)
        return bool(required) and set(required) <= set(program.capability_dependencies)
    except (TypeError, ValueError, KeyError):
        return False


def validate_linked_hand_copy_group(abilities):
    from .imprint_tokens import validate_group
    validate_group(abilities)
    imprints, copies = [], []
    for program in abilities:
        if not linked_hand_copy_requirements(program):
            continue
        effect, = program.effects
        operation = effect["op"]
        identity = (program.provenance.get("face_id") or "front", effect_pair(effect, operation))
        if operation == IMPRINT_CHOICE:
            imprints.append(identity)
        else:
            _validate_activation_catalog(program)
            copies.append(identity)
    if (imprints or copies) and (len(imprints) != 1 or imprints != copies):
        raise ValueError("The linked instant imprint and copy must share one printed face and ability pair")
