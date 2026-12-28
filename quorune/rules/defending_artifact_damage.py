"""Bind combat outcomes to the defending player or the actual damaged player."""

from .rdup_3_common import (
    SOURCE_ATTACK,
    bind_defending_player_damage,
    defending_player_damage_capabilities,
    defending_player_damage_effect,
    defending_player_damage_runtime_dependencies,
)


CAPABILITY = "damage.amount.defending_player_artifacts"
FIELD = "defending_player_artifact_damage_version"
TEMPLATE = "source-attack-defending-player-artifact-damage-v1"
_LABEL = "Artifact-count damage"


def effect():
    return defending_player_damage_effect(FIELD)


def damage_capabilities(value, target_schema):
    return defending_player_damage_capabilities(value, target_schema, field=FIELD, capability=CAPABILITY)


def runtime_dependencies(program):
    if required := combat_artifact_dependencies(program):
        return required
    return defending_player_damage_runtime_dependencies(program, field=FIELD, capability=CAPABILITY, label=_LABEL)


def _artifact_count(host, item, defender):
    from .event_player_result_shapes import current_artifact_count

    return current_artifact_count(host, defender)


def bind_damage(host, item, raw):
    if raw.get("op") == "choose_cards_apnap" and raw.get("then") == "sacrifice":
        if raw.get("players") in (["$context.target"], ("$context.target",)):
            return bind_combat_sacrifice(host, item, raw)
    if POWER_FIELD in raw:
        return bind_attack_power(host, item, raw)
    return bind_defending_player_damage(
        host, item, raw, field=FIELD, capability=CAPABILITY, label=_LABEL, count_for_defender=_artifact_count
    )


POWER_FIELD = "defending_artifact_power_version"
POWER_CAPABILITY = "trigger.attack.self_power_per_defending_artifact.at_resolution"
SACRIFICE_CAPABILITY = "trigger.combat_damage.player_sacrifice_artifact_treasure.ordered"
POWER_TEMPLATE = "attack-power-per-defending-artifact-v1"
SACRIFICE_TEMPLATE = "combat-player-artifact-sacrifice-then-treasure-v1"
POWER_DEPENDENCIES = (
    POWER_CAPABILITY, "trigger.event.normalized_self_attack", "trigger.placement.apnap",
    "trigger.effect.fixed_event", "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "state_query.permanent.public_state_predicate",
)


def attack_power_effect():
    return {"op": "modify_stats_until_end_of_turn", "card": "$source.zone_object",
            POWER_FIELD: 1, "toughness": 0}


def sacrifice_and_treasure():
    from ..compiler.affected_player_sacrifice_templates import (
        AffectedPlayerSacrificeSubject, FixedAffectedPlayerSacrificeTemplate,
    )
    from ..compiler.event_player_choice_templates import EVENT_PLAYER_CHOICE_MECHANIC
    from ..fixed_token_production import treasure_token_effect
    from ..object_predicate import ObjectQuerySpec
    from .event_player_choice_shapes import event_player_sacrifice_node_capabilities
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    choice = FixedAffectedPlayerSacrificeTemplate(
        subject=AffectedPlayerSacrificeSubject.CONTROLLER, count=1,
        predicate=ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",)),
    )
    sacrifice = {**choice.effects[0], "players": ["$context.target"]}
    token = treasure_token_effect(1)
    mechanics = (*choice.mechanics, EVENT_PLAYER_CHOICE_MECHANIC, "cr-111-tokens")
    first = event_player_sacrifice_node_capabilities(
        effects=(sacrifice,), target_schema=None, mechanic_ids=mechanics,
    )
    second = fixed_token_creation_node_capabilities(
        effects=(token,), target_schema=None, mechanic_ids=("cr-111-tokens",),
    )
    if not first or not second:
        raise ValueError("Combat sacrifice and Treasure require both ordered result owners")
    required = (SACRIFICE_CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
                "trigger.placement.apnap", *first, *second)
    return (sacrifice, token), tuple(dict.fromkeys(required)), mechanics


def combat_artifact_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import thaw_value

    template = (getattr(program, "provenance", None) or {}).get("template_id")
    power = (POWER_CAPABILITY in program.capability_dependencies or template == POWER_TEMPLATE
             or any(POWER_FIELD in row for row in program.effects))
    sacrifice = (SACRIFICE_CAPABILITY in program.capability_dependencies
                 or template == SACRIFICE_TEMPLATE
                 or (len(program.effects) == 2 and program.effects[0].get("then") == "sacrifice"
                     and program.effects[0].get("players") in (["$context.target"], ("$context.target",))
                     and program.effects[1].get("op") == "create_token"))
    if not power and not sacrifice:
        return ()
    if (power == sacrifice or program.active_zone != "battlefield" or program.handlers
            or program.trigger_limit is not None or program.target_schema is not None
            or program.cost_schema is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Artifact combat results require one plain triggered ability")
    effects = tuple(thaw_value(effect) for effect in program.effects)
    if power:
        if (program.event != "creature.attacks" or thaw_value(program.event_condition) != SOURCE_ATTACK
                or effects != (attack_power_effect(),) or type(effects[0][POWER_FIELD]) is not int
                or type(effects[0]["toughness"]) is not int):
            raise ValueError("Attack power requires an unmodified source attack and a live defender")
        return POWER_DEPENDENCIES
    from .event_player_result_shapes import damaged_player_artifact_treasure_condition

    expected, required, _ = sacrifice_and_treasure()
    if (program.event != "damage.dealt.self"
            or thaw_value(program.event_condition) != damaged_player_artifact_treasure_condition()
            or effects != expected or type(effects[0]["count"]) is not int
            or type(effects[1]["quantity"]) is not int):
        raise ValueError("Combat sacrifice requires the damaged player then one controller Treasure")
    return required


def bind_attack_power(host, item, raw):
    from ..replacement.immutable import thaw_value
    from .rdup_3_common import resolving_attack_defender

    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "creature.attacks"
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or combat_artifact_dependencies(program) != POWER_DEPENDENCIES
            or type(raw[POWER_FIELD]) is not int or type(raw.get("toughness")) is not int
            or thaw_value(program.effects[0]) != raw):
        raise ValueError("Artifact power requires its admitted source attack")
    attacker, defender = resolving_attack_defender(host, item, "Artifact power")
    source = host.state.cards.get(attacker.object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != attacker.logical_object_id or defender not in host.active_seats):
        return None
    count = _artifact_count(host, item, defender)
    if not count:
        return None
    return {"op": "modify_stats_until_end_of_turn", "card": "$source.zone_object",
            "power": count, "toughness": 0}


def bind_combat_sacrifice(host, item, raw):
    from ..replacement.immutable import thaw_value
    from .event_player_result_shapes import _damaged_player_artifact_observation

    program = host.semantics.get(item.semantic_key)
    if program is None or SACRIFICE_CAPABILITY not in program.capability_dependencies:
        # A sealed combat choice cannot be reinterpreted as a generic sacrifice.
        if ("combat_sacrifice_observation" in item.context
                or (program is not None and program.provenance.get("template_id") == SACRIFICE_TEMPLATE)):
            raise ValueError("Artifact sacrifice lost its combat authority")
        return raw
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or not host.semantic_program_is_current_trusted(program)
            or not combat_artifact_dependencies(program)
            or type(raw.get("count")) is not int or thaw_value(program.effects[0]) != raw):
        raise ValueError("Artifact sacrifice requires its admitted combat damage trigger")
    from ..event_player_result_values import DamagedPlayerArtifactObservation

    observed = _damaged_player_artifact_observation(item.context.get("event"), item.context)
    sealed = DamagedPlayerArtifactObservation.from_dict(item.context.get("combat_sacrifice_observation"))
    if sealed != observed:
        raise ValueError("Combat sacrifice lost the original player or damage occurrence")
    if observed.player not in host.state.players:
        raise ValueError("Artifact sacrifice lost its damaged player")
    # A departed recipient prevents only the edict. The next instruction still creates a token.
    return raw if observed.player in host.active_seats else None
