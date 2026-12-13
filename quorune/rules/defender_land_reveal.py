"""The defending player reveals one card and takes it only if it is a land."""

import _quorune_rules_native as native

from ..replacement.immutable import FrozenMap
from .defending_player_top_exile import DEFENDING_PLAYER_TOP_ATTACK_CONDITION
from .effect_shape_walkers import nested_effects

VERSION = native.DEFENDER_LAND_VERSION
CAPABILITY = "library.reveal.defending_player_land_hand"
DEPENDENCIES = (
    CAPABILITY, "library.select.fixed_controller", "trigger.event.normalized_self_attack",
    "trigger.placement.apnap", "trigger.effect.fixed_event", "zone.change.destination_replacement",
)


def is_reveal(effect):
    return effect.get("op") == "fixed_library_selection" and effect.get("schema_version") == VERSION


def attack_template(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("creature.attacks", "source_attacks", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != DEFENDING_PLAYER_TOP_ATTACK_CONDITION):
        return None
    effect = native.defending_land_template(body)
    return ("defending-player-land-reveal-v1", (effect,), None, ("fixed-library-selection",)) if effect else None


def reveal_dependencies(effect):
    native.validate_defending_land(effect, "$context.defending_player")
    return DEPENDENCIES


def program_dependencies(program):
    effects = tuple(program.effects)
    marked = tuple(e for e in nested_effects((*effects, *program.handlers)) if is_reveal(e))
    if not marked and CAPABILITY not in program.capability_dependencies:
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or len(marked) != 1 or effects != marked or "fixed-library-selection" not in program.coverage
            or FrozenMap(program.event_condition or {}) != DEFENDING_PLAYER_TOP_ATTACK_CONDITION):
        raise ValueError("A defender's land reveal requires the original self-attack trigger")
    return reveal_dependencies(effects[0])


def scoped_defender_library(host, item, actor, effect):
    """The defender acts on their own library. The attack remains the authority."""
    if not is_reveal(effect):
        return
    from ..semantic_choices.model import SemanticChoiceError

    try:
        if item is None or item.kind != "triggered_ability":
            raise ValueError("A defending reveal requires a resolving trigger")
        player = effect.get("player")
        native.validate_defending_land(effect, player)
        native.defending_land_owner(actor, item.controller, item.context.get("defending_player"),
                                    player, item.context.get("event"), item.context.get("currently_resolving") is True,
                                    bool(item.targets))
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or program_dependencies(program) != DEPENDENCIES or player not in host.state.players):
            raise ValueError("An unbound trigger cannot inspect a defending library")
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
