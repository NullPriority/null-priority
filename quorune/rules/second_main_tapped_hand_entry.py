"""One Survival private permanent entry with an intervening source tap check."""

from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..extra_combat_model import LATER_MAIN_PHASE_FIELD
from ..hand_entry_queries import PERMANENT_TYPES
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap


CAPABILITY = "trigger.result.second_main_tapped_hand_permanent"
TEMPLATE = "fixed-counter-second-main-tapped-hand-entry-v1"
_REQUIREMENTS = (CAPABILITY, "trigger.condition.fixed_public_state", "trigger.placement.apnap",
                 "zone.move.fixed_private_hand_choice")


def second_main_tapped_hand_entry_condition():
    from .trigger_source_information import tapped_draw_source_condition

    return {"all": [
        {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "main"},
            {"field": "phase", "op": "eq", "value": "postcombat_main"},
            {"field": LATER_MAIN_PHASE_FIELD, "op": "ne", "value": True},
        ]},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
         "condition": tapped_draw_source_condition().to_dict()},
    ]}


def second_main_tapped_hand_entry_effect():
    return {"op": "put_card_from_hand", "player": "$controller", "tapped": False,
            "query": ObjectQuerySpec(zones=("hand",), types_any=PERMANENT_TYPES).canonical_dict()}


def second_main_tapped_hand_entry_program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE:
        return ()
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(second_main_tapped_hand_entry_condition())
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or len(program.effects) != 1 or program.effects[0].get("tapped") is not False
            or FrozenMap(program.effects[0]) != FrozenMap(second_main_tapped_hand_entry_effect())):
        raise ValueError("Survival requires its original tapped source, second main phase and optional hand permanent")
    return _REQUIREMENTS
