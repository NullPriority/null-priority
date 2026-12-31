"""Python model seams for the native announced graveyard animation owner."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..native_rules import native
AnnouncedGraveyardAnimation = native.AnnouncedGraveyardAnimation

from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent

if TYPE_CHECKING:
    from ..continuous_effect_state import ResolutionEffectSource


MECHANIC = "announced-graveyard-set-animated-entry"
FIELD = "announced_graveyard_animation"
VERSION = 67
CAPABILITY = "zone.reanimate.announced_prospective_animation"


@dataclass(frozen=True, slots=True, kw_only=True)
class AnnouncedGraveyardAnimationIntent(MoveObjectsSimultaneouslyIntent):
    source: ResolutionEffectSource
    announced_x: int
    threshold: int
    power: int
    toughness: int

    def __post_init__(self) -> None:
        MoveObjectsSimultaneouslyIntent.__post_init__(self)
        AnnouncedGraveyardAnimation.validate_intent(self)


def uses_announced_graveyard_animation(effect):
    return AnnouncedGraveyardAnimation.marks(effect)


def has_announced_graveyard_animation_target(schema):
    return AnnouncedGraveyardAnimation.marked_schema(schema)


def announced_graveyard_animation_target():
    return AnnouncedGraveyardAnimation.schema()


def bind_announced_graveyard_animation_target(schema, x):
    return AnnouncedGraveyardAnimation.bind(schema, x)


def announced_graveyard_animation_result(threshold, power, toughness):
    return AnnouncedGraveyardAnimation.effect(threshold, power, toughness)


def announced_graveyard_animation_capabilities(effects, schema, mechanics):
    return AnnouncedGraveyardAnimation.node(effects, schema, mechanics)


def lower_announced_graveyard_animation(effect, context):
    return AnnouncedGraveyardAnimation.lower(effect, context)


def prepare_announced_graveyard_animation_entry(host, intent, cards):
    return AnnouncedGraveyardAnimation.entry(host, intent, cards)
