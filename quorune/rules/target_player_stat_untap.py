"""Adapt native stat/untap contracts to the incumbent typed effect host."""

from __future__ import annotations

from dataclasses import dataclass

from ..creature_subtypes import canonical_creature_subtype
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


TARGET_PLAYER_STAT_UNTAP_VERSION = "target_player_stat_untap_version"
TARGET_PLAYER_STAT_UNTAP_CAPABILITY = "continuous.resolution.target_player_stats_then_untap"
TARGET_PLAYER_STAT_UNTAP_MECHANICS = ("cr-115-targets", "cr-611-continuous-effects", "tap-and-untap")
CONTROLLER_SUBTYPE_STAT_UNTAP_CAPABILITY = "continuous.resolution.controller_subtype_stats_then_untap"
CONTROLLER_CREATURE_STAT_UNTAP_CAPABILITY = "continuous.resolution.controller_creature_stats_then_untap"
CONTROLLER_SUBTYPE_STAT_UNTAP_MECHANICS = (
    "cr-611-continuous-effects", "tap-and-untap", "trigger-event-normalized-spell-cast",
)


def target_player_stat_untap_schema():
    return native.player_stat_untap_target_schema()


@dataclass(frozen=True, slots=True)
class TargetPlayerStatUntapSpec:
    power: int
    toughness: int

    def __post_init__(self):
        native.validate_player_stat_untap_deltas(self.power, self.toughness)

    def to_effect(self):
        return native.encode_player_stat_untap(self.power, self.toughness, False, None)

    @staticmethod
    def receivers(player):
        return native.player_stat_untap_receivers(player, None, ObjectQuerySpec)


@dataclass(frozen=True, slots=True)
class ControllerSubtypeStatUntapSpec:
    """Controller-scoped effects narrow to the typed subtypes, or to creatures when absent."""

    power: int
    toughness: int
    subtypes: tuple[str, ...] | None

    def __post_init__(self):
        native.validate_player_stat_untap_deltas(self.power, self.toughness)
        native.validate_stat_untap_subtypes(self.subtypes, canonical_creature_subtype)

    def to_effect(self):
        return native.encode_player_stat_untap(self.power, self.toughness, True, self.subtypes)

    def receivers(self, player):
        return native.player_stat_untap_receivers(player, self.subtypes, ObjectQuerySpec)


def decode_target_player_stat_untap(effect, *, resolved=False):
    return native.decode_player_stat_untap(effect, resolved, TargetPlayerStatUntapSpec, ControllerSubtypeStatUntapSpec)


def target_player_stat_untap_node_capabilities(*, effects, target_schema, mechanic_ids):
    return tuple(native.player_stat_untap_node_dependencies(
        effects, target_schema, set(mechanic_ids), TargetPlayerStatUntapSpec, ControllerSubtypeStatUntapSpec, thaw_value,
    ))


def target_player_stat_untap_runtime_dependencies(program):
    if not contains_nested_key((program.effects, program.handlers), TARGET_PLAYER_STAT_UNTAP_VERSION):
        return ()
    return tuple(native.player_stat_untap_program_dependencies(
        program, TargetPlayerStatUntapSpec, ControllerSubtypeStatUntapSpec, thaw_value, FrozenMap,
    ))
