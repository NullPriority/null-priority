"""Bind source-attack damage to one defending player's live artifact count."""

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
    return defending_player_damage_runtime_dependencies(program, field=FIELD, capability=CAPABILITY, label=_LABEL)


def _artifact_count(host, item, defender):
    from .event_player_result_shapes import current_artifact_count

    return current_artifact_count(host, defender)


def bind_damage(host, item, raw):
    return bind_defending_player_damage(
        host, item, raw, field=FIELD, capability=CAPABILITY, label=_LABEL, count_for_defender=_artifact_count
    )
