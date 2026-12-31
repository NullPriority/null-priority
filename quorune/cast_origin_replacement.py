from __future__ import annotations

"""Fixed self-replacements based on an original spell's actual cast."""

from dataclasses import dataclass

from .native_rules import native as _native

from .graveyard_cast_reanimation_copy import (
    GRAVEYARD_REANIMATION_COPY_VERSION, validate_graveyard_reanimation_copy_results,
)
from .object_predicate import ObjectQuerySpec
from .library_search_model import FixedCountedLibrarySearchTemplate
from .replacement.immutable import FrozenMap, thaw_value


GRAVEYARD_CAST_REPLACEMENT_VERSION = 23
EXILE_CAST_REPLACEMENT_VERSION = 24
GRAVEYARD_CAST_COPY_REPLACEMENT_VERSION = 25
EXILE_CAST_ADDITIVE_PREVENTION_VERSION = 65
NONHAND_CAST_SELECTION_VERSION = 83
CAST_ORIGIN_BY_VERSION = {
    GRAVEYARD_CAST_REPLACEMENT_VERSION: "graveyard",
    EXILE_CAST_REPLACEMENT_VERSION: "exile",
    EXILE_CAST_ADDITIVE_PREVENTION_VERSION: "exile",
    GRAVEYARD_CAST_COPY_REPLACEMENT_VERSION: "graveyard",
    GRAVEYARD_REANIMATION_COPY_VERSION: "graveyard",
    NONHAND_CAST_SELECTION_VERSION: "nonhand",
}
CAST_ORIGIN_REPLACEMENT_VERSIONS = frozenset(CAST_ORIGIN_BY_VERSION)
CAST_ORIGIN_REFERENCE = "$context.cast_origin"
MAIN_PHASE_CAST_REPLACEMENT_VERSION = 26
MAIN_PHASE_CAST_ADDITIVE_VERSION = 27
MAIN_PHASE_CAST_PREPARATION_VERSION = 28
MAIN_PHASE_CAST_UNTAP_VERSION = 29
MAIN_PHASE_CAST_DISCARD_VERSION = 30
MAIN_PHASE_OPTIONAL_EXILE_VERSION = 44
MAIN_PHASE_OPTIONAL_EXILE_CAPABILITY = "resolution.effect.main_phase_optional_permanent_exile"
MAIN_PHASE_OPTIONAL_EXILE_TEMPLATE = "cast-main-phase-optional-permanent-exile-v1"
EXILE_MECHANICS = ("exile", "cr-115-targets")
OPTIONAL_EXILE_MECHANICS = (*EXILE_MECHANICS, "fixed-optional-effect-choice")
PRIMARY_EXILE_REF = "$target_group.target_0.0"
BONUS_EXILE_REF = "$target_group.target_1.0"


MAIN_PHASE_CAST_VERSIONS = {
    MAIN_PHASE_CAST_REPLACEMENT_VERSION, MAIN_PHASE_CAST_ADDITIVE_VERSION, MAIN_PHASE_CAST_PREPARATION_VERSION,
    MAIN_PHASE_CAST_UNTAP_VERSION, MAIN_PHASE_CAST_DISCARD_VERSION, MAIN_PHASE_OPTIONAL_EXILE_VERSION,
}
CAST_REPLACEMENT_VERSIONS = CAST_ORIGIN_REPLACEMENT_VERSIONS | MAIN_PHASE_CAST_VERSIONS
MAIN_PHASE_CAST_CONTEXT = "main_phase_cast"
MAIN_PHASE_CAST_REFERENCE = "$context.main_phase_cast"
CREATURE_TARGET = {
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"],
}


@dataclass(frozen=True, slots=True)
class CastOriginCondition:
    nonhand_selection_version = NONHAND_CAST_SELECTION_VERSION

    origin: str
    schema_version: int = 1

    def to_dict(self):
        return _native.origin_condition_wire(self.origin, self.schema_version)


@dataclass(frozen=True, slots=True)
class MainPhaseCastCondition:
    def to_dict(self):
        return _native.main_phase_condition_wire()


@dataclass(frozen=True, slots=True)
class MainPhaseCastFact:
    caster: str
    own_main_phase: bool

    def __post_init__(self):
        _native.cast_fact_validate(self.caster, self.own_main_phase)

    @classmethod
    def from_event(cls, event):
        return _native.cast_fact_from_event(cls, event)

    @classmethod
    def from_dict(cls, raw):
        return _native.cast_fact_from_wire(cls, raw)

    def to_dict(self):
        return _native.wire_main_phase_cast_fact(self)


COHORT_ADDENDUM_FIELD = "creature_cohort_addendum"


_EXILE_DAMAGE_GROUPS = [
    {"kind": "players", "relation": "opponents"},
    {"kind": "permanents", "controller_relation": "opponents", "target_controller": None,
     "query": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).canonical_dict()},
]


_TAPPED_CREATURE_TARGET = {
    **CREATURE_TARGET, "state_predicate": {
        "entered_this_turn": False, "tapped": True, "counter_name": None, "minimum_counter_count": None,
    },
}
_PLAYER_TARGET = {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
_ALL_CREATURE_PLAYER_DAMAGE_GROUPS = [
    {"kind": "permanents", "controller_relation": "any", "target_controller": None,
     "query": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).canonical_dict()},
    {"kind": "players", "relation": "all"},
]


_MAIN_PHASE_FIGHT_TARGET = {
    "groups": [
        {**CREATURE_TARGET, "id": "fighter", "controller_relation": "you"},
        {**CREATURE_TARGET, "id": "opponent", "controller_relation": "opponent"},
    ],
    "globally_distinct": True,
}


def is_main_phase_cast_replacement(effect):
    return _native.is_main_phase_cast_wire(effect, MAIN_PHASE_CAST_VERSIONS)


def needs_own_main_phase_cast_fact(effect):
    return _native.needs_main_phase_cast_wire(effect, MAIN_PHASE_CAST_VERSIONS, COHORT_ADDENDUM_FIELD)


def was_cast_during_own_main_phase(item):
    return _native.actual_main_phase_cast(item, MainPhaseCastFact, MAIN_PHASE_CAST_CONTEXT)


def was_cast_from_origin(item, version):
    return _native.actual_origin_cast(item, version, CAST_ORIGIN_BY_VERSION)


def validate_cast_origin_replacement(effect, *, bound=False):
    return _native.validate_origin_cast_wire(effect, bound, globals())


def validate_nonhand_selection(normal, alternate, player):
    """Both procedures look at the same three cards privately for the resolving controller."""
    common = {
        "op": "fixed_library_selection", "player": player, "look_count": 3,
        "public_reveal": False, "selected_reveal": False,
        "remainder_destination": "library_bottom", "remainder_order": "chosen",
    }
    one = dict(common, selection_policy="fixed_any", minimum=1, maximum=1, predicate_groups=[])
    library = ObjectQuerySpec(zones=("library",))
    all_cards = dict(common, selection_policy="all_matching", minimum=0, maximum=3,
                     predicate_groups=[[library.to_dict()]])
    for actual, expected in ((normal, one), (alternate, all_cards)):
        if actual != expected or any(type(actual[key]) is not type(value) for key, value in expected.items()):
            raise ValueError("Nonhand casting requires the exact private one-card and all-card procedures")
    # Mapping equality alone treats numeric zero as False in the nested query.
    if ObjectQuerySpec.from_dict(alternate["predicate_groups"][0][0]) != library:
        raise ValueError("Nonhand selection requires an unrestricted library query")


def validate_main_phase_cast_replacement(effect, *, bound=False):
    return _native.validate_main_phase_wire(effect, bound, globals())


def artifact_or_enchantment_exile_schema():
    return _native.origin_artifact_enchantment_schema()


def main_phase_optional_exile_target_schema():
    return _native.origin_optional_exile_schema()


def main_phase_exile_instruction(card):
    return _native.origin_exile_instruction(card)


def optional_exile_instruction(card, *, player="$controller"):
    return _native.origin_optional_exile_instruction(card, player)


def validate_main_phase_optional_exile(normal, alternate, *, player, bound):
    return _native.validate_origin_main_exile(normal, alternate, player, bound, PRIMARY_EXILE_REF, BONUS_EXILE_REF)


def available_main_phase_optional_exile_effects(alternate):
    return _native.available_origin_main_exile(alternate)
