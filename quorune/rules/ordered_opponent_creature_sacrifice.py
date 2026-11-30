from __future__ import annotations

from collections.abc import Mapping

from ..apnap_object_payment import ORDER_GRAVEYARD_ARRIVALS
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects
from .graveyard_arrival_order import GRAVEYARD_ARRIVAL_ORDER_CAPABILITY


FIELD = "ordered_opponent_creature_sacrifice"
CAPABILITY = "choice.affected_player.fixed_three_opponent_ordered_sacrifice"
NONTOKEN_CAPABILITY = "choice.affected_player.ordered_nontoken_creature_or_planeswalker"
_COMMON_DEPENDENCIES = (
    "choice.affected_player.fixed_sacrifice", GRAVEYARD_ARRIVAL_ORDER_CAPABILITY,
    "trigger.placement.apnap", "zone.change.destination_replacement",
)
DEPENDENCIES = (CAPABILITY, *_COMMON_DEPENDENCIES)


def ordered_opponent_sacrifice_effect(*, actor="$controller", version=1):
    from ..compiler.affected_player_sacrifice_templates import AffectedPlayerSacrificeSubject, FixedAffectedPlayerSacrificeTemplate

    if type(version) is not int or version not in {1, 2}:
        raise ValueError("Unsupported ordered opponent sacrifice version")
    predicate = (
        ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)) if version == 1 else
        ObjectQuerySpec(zones=("battlefield",), types_any=("creature", "planeswalker"), token=False)
    )
    base = FixedAffectedPlayerSacrificeTemplate(
        AffectedPlayerSacrificeSubject.EACH_OPPONENT, 3 if version == 1 else 1, predicate,
    )
    return {**base.effects[0], "actor": actor, FIELD: version}


def uses_ordered_opponent_sacrifice(effect):
    return isinstance(effect, Mapping) and effect.get("op") == "choose_cards_apnap" and FIELD in effect


def ordered_opponent_sacrifice_is_closed(effect, *, actor="$controller"):
    if not uses_ordered_opponent_sacrifice(effect):
        return False
    version = effect[FIELD]
    return (type(version) is int and version in {1, 2} and type(effect.get("count")) is int
            and thaw_value(effect) == ordered_opponent_sacrifice_effect(actor=actor, version=version))


def ordered_opponent_sacrifice_capabilities(effect):
    if not ordered_opponent_sacrifice_is_closed(effect):
        return ()
    return DEPENDENCIES if effect[FIELD] == 1 else (NONTOKEN_CAPABILITY, *_COMMON_DEPENDENCIES)


def ordered_opponent_sacrifice_program_dependencies(program):
    if (NONTOKEN_CAPABILITY not in program.capability_dependencies
            and not any(uses_ordered_opponent_sacrifice(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = ordered_opponent_sacrifice_capabilities(program.effects[0]) if len(program.effects) == 1 else ()
    if (program.target_schema is not None or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or not required):
        raise ValueError("The opponent sacrifice requires its complete untargeted entry ability")
    if program.effects[0][FIELD] == 2 and (program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError("The nontoken sacrifice requires an unconditional source entry")
    return required


def ordered_opponent_sacrifice_commit_fields(host, item, effect):
    if not uses_ordered_opponent_sacrifice(effect):
        return {}
    if (item is None or item.kind != "triggered_ability" or item.targets
            or item.context.get("event") != "permanent.enter"
            or item.context.get("currently_resolving") is not True
            or not ordered_opponent_sacrifice_is_closed(effect, actor=item.controller)):
        raise GameRuleError("The ordered opponent sacrifice requires its original resolving entry")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not ordered_opponent_sacrifice_program_dependencies(program)
            or program.effects[0][FIELD] != effect[FIELD]):
        raise GameRuleError("The ordered opponent sacrifice requires its admitted original program")
    return {ORDER_GRAVEYARD_ARRIVALS: True}
