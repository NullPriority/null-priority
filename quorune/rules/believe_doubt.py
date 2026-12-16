"""Typed paired death and end-step results, validated as a complete instruction."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_designations import BELIEVE_DOUBT_FACTIONS, ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY
from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name
from ..replacement.immutable import thaw_value
from .additional_end_step import controller_end_step_condition
from .controlled_return import CONTROLLED_RETURN_MECHANIC, OWNED_RETURN_DRAW, owned_return_draw
from .faction_trigger_model import FACTION_CONDITION_FIELD
from .linked_death_upkeep import DEATH_CONDITION


COVERAGE = "believe_doubt_choice_required"
_COMMON = (ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap")


def branch(choice):
    selected = {"field": FACTION_CONDITION_FIELD, "op": "eq", "value": choice}
    if choice == "Believe":
        token = {
            "op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Horror"),
            "quantity": 1, "characteristics": fixed_creature_token_characteristics(
                ("Creature", "Enchantment"), "Horror", ["B"], "2", "2",
            ),
        }
        return ("creature.dies", "fixed-typed-effect-public-zone-trigger-v1",
                {"all": [*DEATH_CONDITION["all"], selected]}, (token,), None,
                ("trigger-event-normalized-zone-change", "fixed-token-production"),
                (*_COMMON, "trigger.event.normalized_zone_change", "trigger.event.qualified_zone_change",
                 "token.creation.fixed_definition"))
    if choice == "Doubt":
        return ("step.begin", "fixed-typed-effect-step-trigger-v1",
                {"all": [*controller_end_step_condition()["all"], selected]}, (owned_return_draw().effect(),), None,
                (CONTROLLED_RETURN_MECHANIC,),
                (*_COMMON, OWNED_RETURN_DRAW, "permanent.return.owner_hand", "zone.draw.library_to_hand"))
    raise ValueError("Unknown paired choice")


def dependencies(program):
    if COVERAGE not in program.coverage:
        return ()
    if (program.active_zone == "battlefield" and not program.handlers and program.cost_schema is None
            and program.trigger_limit is None and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
            and program.target_schema is None and len(program.effects) == 1):
        actual = thaw_value(program.effects[0])
        for choice in BELIEVE_DOUBT_FACTIONS:
            event, _, condition, (effect,), _, _, required = branch(choice)
            if (program.event == event and thaw_value(program.event_condition) == condition and actual == effect):
                if choice == "Believe":
                    if (type(actual["quantity"]) is not int
                            or type(actual["characteristics"]["literal_token_name_version"]) is not int):
                        raise ValueError("Invalid token version or quantity")
                else:
                    from .controlled_return import ControlledReturn

                    ControlledReturn.from_effect(actual, actor="$controller")
                return required
    raise ValueError("Paired triggers require their exact designation, event and effect")
