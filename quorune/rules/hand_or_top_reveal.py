"""A controller reveals one current hand or top card and puts a creature onto the battlefield."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..activation_condition_model import ActivationCondition, ActivationConditionKind
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects


FIELD = "hand_or_library_top_creature_reveal"
MECHANIC = "hand-or-library-top-creature-reveal"
CAPABILITY = "zone.entry.revealed_hand_or_library_top_creature"
TEXT = (
    "Reveal a card from your hand or the top card of your library. "
    "If you reveal a creature card this way, put it onto the battlefield."
)
COST_TEXT = "{G}, {T}, Tap two untapped creatures you control"
TURN_CONDITIONS = (ActivationCondition(ActivationConditionKind.CONTROLLERS_TURN),)
_TAP_QUERY = ObjectQuerySpec(
    zones=("battlefield",), controller="$actor", exclude_ref="$source",
    known_to_actor=True, tapped=False, types_all=("creature",),
)
_COST = {
    "text": COST_TEXT,
    "mana": {**dict.fromkeys(("B", "C", "GENERIC", "R", "U", "W"), 0), "G": 1},
    "complex_symbols": [],
    "tap_source": True,
    "untap_source": False,
    "discard_source": False,
    "sacrifice_source": False,
    "exile_source": False,
    "life_payment": 0,
    "energy_payment": 0,
    "loyalty_delta": None,
    "source_counter_removal_cost": None,
    "choices": [{"k": "tap", "n": 2, "z": "battlefield", "other": 1, "q": _TAP_QUERY.to_dict()}],
    "uncompiled_costs": [],
}


def reveal_effect(player="$controller"):
    return {"op": "choose_option", "player": player, FIELD: {"schema_version": 1}}


def exact_reveal_effect(effect, *, player="$controller"):
    marker = effect.get(FIELD)
    return (isinstance(marker, Mapping) and type(marker.get("schema_version")) is int
            and thaw_value(effect) == reveal_effect(player))


def exact_reveal_price(cost):
    from ..util import stable_json

    return stable_json(thaw_value(cost)) == stable_json(_COST)


def exact_reveal_activation(ability):
    return (
        ability.cost_text == COST_TEXT
        and ability.effect_text == f"{TEXT} Activate only during your turn."
        and ability.zones == ("battlefield",)
        and ability.activation_conditions == TURN_CONDITIONS
        and not (ability.mana_ability or ability.sorcery_speed or ability.target_schema)
        and ability.activation_limit is None
    )


def reveal_program_dependencies(program):
    marks = tuple(effect for effect in nested_effects(
        (program.effects, program.handlers, program.target_schema)
    ) if FIELD in effect)
    if not marks and CAPABILITY not in program.capability_dependencies:
        return ()
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if (
        (program.event, program.active_zone) != ("activate", "battlefield")
        or program.target_schema is not None or program.event_condition is not None
        or program.trigger_limit is not None or MECHANIC not in program.coverage
        or len(marks) != 1 or marks != tuple(program.effects) or not exact_reveal_effect(marks[0])
        or not exact_reveal_price(program.cost_schema)
        or len(program.handlers) != 1 or len(abilities) != 1
        or not exact_reveal_activation(abilities[0])
        or len(abilities[0].choices) != 1 or abilities[0].uncompiled_costs
        or thaw_value(abilities[0].choices[0].compact()) != _COST["choices"][0]
        or dict(abilities[0].mana) != _COST["mana"] or not abilities[0].tap_source
    ):
        raise ValueError("Hand-or-top reveal requires the complete original paid activation")
    return (CAPABILITY,)


def is_closed_hand_or_top_reveal_program(program):
    try:
        dependencies = reveal_program_dependencies(program)
    except (TypeError, KeyError, ValueError):
        return False
    return bool(dependencies) and set(dependencies).issubset(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class RevealSelectedHandCardIntent:
    actor: str
    stack_ref: str
    source_ref: str
    object_id: str
    logical_object_id: str
    ref: str
