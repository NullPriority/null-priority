"""Keep the complete Khans and Dragons triggers bound to the entry choice."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY, KHANS_DRAGONS_FACTIONS
from ..replacement.immutable import thaw_value
from .faction_trigger_model import FACTION_CONDITION_FIELD
from .frontier_siege import frontier_siege_branch


FACTION_COVERAGE = "khans_dragons_choice_required"
_COMMON = (ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap")


def khans_dragons_branch(faction):
    chosen = {"field": FACTION_CONDITION_FIELD, "op": "eq", "value": faction}
    controller = "$source.controller"
    if faction == "Khans":
        condition = {"all": [
            {"field": "player", "op": "eq", "value": controller},
            {"field": "step", "op": "eq", "value": "upkeep"},
            chosen,
        ]}
        effects = ({"op": "fixed_impulse_access", "player": "$controller", "count": 1,
                    "duration": "until_end_of_turn"},)
        return ("step.begin", "fixed-typed-effect-step-trigger-v1", condition, effects, None,
                ("fixed-impulse-access",), (*_COMMON, "zone.impulse_access.fixed"))
    if faction == "Dragons":
        condition = {"all": [
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "controller", "op": "eq", "value": controller},
            chosen,
        ]}
        effects = ({"op": "damage", "source": "$source", "target": "$target.0", "amount": 1},)
        target = {"zones": ["player", "battlefield"], "categories": ["player", "permanent"],
                  "predicate": "damageable", "count": 1}
        return ("permanent.leave", "fixed-typed-effect-public-zone-trigger-v1", condition, effects, target,
                ("trigger-event-normalized-zone-change", "cr-115-targets", "cr-120-damage"),
                (*_COMMON, "trigger.event.normalized_zone_change", "trigger.event.qualified_zone_change",
                 "damage.amount.positive", "damage.result.multitype_permanent", "damage.result.player_life",
                 "damage.source.stack_current_or_lki", "target.public.player_or_damageable_permanent"))
    raise ValueError("Unknown Khans or Dragons branch")


def palace_siege_branch(faction):
    chosen = {"field": FACTION_CONDITION_FIELD, "op": "eq", "value": faction}
    condition = {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "upkeep"},
        chosen,
    ]}
    if faction == "Khans":
        effects = ({"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"},)
        target = {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                  "count": 1, "types_any": ["creature"]}
        return ("step.begin", "fixed-typed-effect-step-trigger-v1", condition, effects, target,
                ("return-to-owner-hand", "cr-115-targets"),
                (*_COMMON, "card.return.own_graveyard_to_owner_hand", "target.revalidate_resolution"))
    if faction == "Dragons":
        effects = ({"op": "drain_each_opponent", "amount": 2},)
        return ("step.begin", "fixed-typed-effect-step-trigger-v1", condition, effects, None,
                ("cr-119-life", "cr-101-the-magic-golden-rules"),
                (*_COMMON, "life.change.effect"))
    raise ValueError("Unknown Khans or Dragons branch")


from .citadel_siege import citadel_siege_branch

_LOWERED_SIEGE_BRANCHES = (
    (khans_dragons_branch, "count", "amount"),
    (palace_siege_branch, None, "amount"),
    (citadel_siege_branch, "amount", None),
    (frontier_siege_branch, "amount", None),
)


def _mentions_faction(value):
    if isinstance(value, Mapping):
        return (value.get("field") == FACTION_CONDITION_FIELD and value.get("value") in KHANS_DRAGONS_FACTIONS
                or any(_mentions_faction(child) for child in value.values()))
    return isinstance(value, (tuple, list)) and any(_mentions_faction(child) for child in value)


def khans_dragons_runtime_dependencies(program):
    condition = thaw_value(program.event_condition)
    if FACTION_COVERAGE not in program.coverage and not _mentions_faction(condition):
        return ()
    if (program.active_zone == "battlefield" and not program.handlers and program.cost_schema is None
            and program.trigger_limit is None and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
            and len(program.effects) == 1):
        actual_effect = thaw_value(program.effects[0])
        actual_target = thaw_value(program.target_schema)
        for branch_fn, khans_qty, dragons_qty in _LOWERED_SIEGE_BRANCHES:
            for faction in KHANS_DRAGONS_FACTIONS:
                event, _, expected_condition, (effect,), targets, _, capabilities = branch_fn(faction)
                quantity = khans_qty if faction == "Khans" else dragons_qty
                if (program.event == event and condition == expected_condition and actual_effect == effect
                        and (quantity is None or type(actual_effect[quantity]) is int)
                        and actual_target == targets
                        and (targets is None or type(actual_target["count"]) is int)):
                    return capabilities
    raise ValueError("The Khans and Dragons triggers require their exact chosen faction and resolution result")
