from __future__ import annotations

"""Closed source-granted casting permission and its current-turn usage binding."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from ..object_predicate import ObjectQuerySpec
from .fixed_payment_groups import FIXED_DISCARD_SACRIFICE_CAPABILITY

TURN_CAST_GRANT_CAPABILITY = 'casting.permission.source_once_per_turn'
TURN_CAST_GRANT_HANDLER = 'permission.cast.source-once-own-turn.v1'
TURN_CAST_GRANT_EVENT = 'cast.cost'
TURN_CAST_GRANT_FIELD = 'source_cast_grant'
TURN_CAST_EXILE_CAPABILITY = 'casting.permission.source_graveyard_exile'
TURN_CAST_TAPPED_CAPABILITY = 'casting.permission.source_tapped_entry'
TURN_CAST_EXILE_HANDLER = 'permission.cast.source-once-own-turn.graveyard-exile.v1'
TURN_CAST_TAPPED_HANDLER = 'permission.cast.source-once-own-turn.tapped-entry.v1'
TURN_CAST_MILL_CAPABILITY = 'casting.permission.source_current_mill'
TURN_CAST_LIBRARY_SHARED_CAPABILITY = 'casting.permission.source_library_arrival_shared_turn'
TURN_CAST_MILL_HANDLER = 'permission.cast.source-current-mill.v1'
TURN_CAST_LIBRARY_SHARED_HANDLER = 'permission.action.source-library-arrival-shared.v1'
TURN_CAST_NONBATTLEFIELD_CAPABILITY = 'casting.permission.source_nonbattlefield_arrival'
TURN_CAST_NONBATTLEFIELD_HANDLER = 'permission.cast.source-nonbattlefield-arrival.v1'
COMMAND_GRAVEYARD_CAST_CAPABILITY = 'casting.permission.command_owned_graveyard'
COMMAND_GRAVEYARD_CAST_HANDLER = 'permission.cast.command-graveyard-exile.v1'
TURN_CAST_PERMANENT_TYPE_CAPABILITY = 'casting.permission.source_graveyard_permanent_types'
TURN_CAST_PERMANENT_TYPE_HANDLER = 'permission.action.source-graveyard-permanent-types.v1'
TURN_CAST_RETRACE_CAPABILITY = "casting.permission.source_graveyard_retrace"
TURN_CAST_RETRACE_HANDLER = "permission.cast.source-graveyard-retrace.v1"
TURN_CAST_RETRACE_DEPENDENCIES = (TURN_CAST_RETRACE_CAPABILITY,
    "casting.additional_cost.zone_change.fixed_discard", FIXED_DISCARD_SACRIFICE_CAPABILITY)
TURN_CAST_SUBTYPE_RETRACE_CAPABILITY = "casting.permission.source_graveyard_subtype_retrace"
TURN_CAST_SUBTYPE_RETRACE_HANDLER = "permission.cast.source-graveyard-subtype-retrace.v1"
TURN_CAST_SUBTYPE_RETRACE_DEPENDENCIES = (TURN_CAST_SUBTYPE_RETRACE_CAPABILITY,
    "casting.additional_cost.zone_change.fixed_discard", FIXED_DISCARD_SACRIFICE_CAPABILITY)
TURN_CAST_THREE_EXILE_HANDLER = 'permission.cast.own-turn-creature-three-other-exile.v1'
TURN_CAST_THREE_EXILE_CAPABILITY = 'casting.permission.own_turn_creature_graveyard_three_other_exile'
TURN_CAST_SERRA_HANDLER = 'permission.cast.source-once-graveyard-mv3-death-exile-life.v1'
TURN_CAST_SERRA_CAPABILITY = 'casting.permission.source_once_graveyard_mv3_death_exile_life'
GRAVEYARD_SPELL_PERMANENT_TYPES = ('artifact', 'battle', 'creature', 'enchantment', 'planeswalker')
TURN_CAST_GRANT_HANDLERS = frozenset({TURN_CAST_GRANT_HANDLER, TURN_CAST_EXILE_HANDLER, TURN_CAST_TAPPED_HANDLER,
    TURN_CAST_MILL_HANDLER, TURN_CAST_LIBRARY_SHARED_HANDLER, TURN_CAST_NONBATTLEFIELD_HANDLER,
    COMMAND_GRAVEYARD_CAST_HANDLER, TURN_CAST_PERMANENT_TYPE_HANDLER, TURN_CAST_RETRACE_HANDLER,
    TURN_CAST_SUBTYPE_RETRACE_HANDLER,
    TURN_CAST_THREE_EXILE_HANDLER, TURN_CAST_SERRA_HANDLER})
TURN_CAST_RIDER_HANDLERS = {'none': TURN_CAST_GRANT_HANDLER,
    'graveyard_exile': TURN_CAST_EXILE_HANDLER, 'tapped_entry': TURN_CAST_TAPPED_HANDLER}
TURN_CAST_RIDER_CAPABILITIES = {'graveyard_exile': TURN_CAST_EXILE_CAPABILITY, 'tapped_entry': TURN_CAST_TAPPED_CAPABILITY}


class TurnCastGrantScope(StrEnum):
    ONCE_ON_OWN_TURN = "once_on_own_turn"
    COMMAND_UNLIMITED = "command_unlimited"
    RESOLVED_GRAVEYARD_CREATURE = "resolved_graveyard_creature"
    RESOLVED_LINKED_CREATURE = "resolved_linked_creature"
    PER_PERMANENT_TYPE_ON_OWN_TURN = "per_permanent_type_on_own_turn"
    RETRACE_ON_OWN_TURN = "retrace_on_own_turn"
    RETRACE_SUBTYPES_ANY_TURN = "retrace_subtypes_any_turn"
    THREE_OTHER_EXILE_ON_OWN_TURN = "three_other_exile_on_own_turn"
    ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE = "once_graveyard_mv3_death_exile_life"


@dataclass(frozen=True, slots=True)
class TurnCastGrantSpec:
    origins: tuple[str, ...]
    predicates_any: tuple[ObjectQuerySpec, ...]
    without_mana_cost: bool = False
    cast_rider: str = 'none'
    qualification: str = 'none'
    allow_land_play: bool = False
    source_scope: TurnCastGrantScope = TurnCastGrantScope.ONCE_ON_OWN_TURN

    def __post_init__(self):
        object.__setattr__(self, 'origins', tuple(self.origins))
        object.__setattr__(self, 'predicates_any', tuple(self.predicates_any))
        if (not self.origins or len(set(self.origins)) != len(self.origins)
                or not set(self.origins) <= (
                    {'exile'} if self.is_linked_creature else {'hand', 'graveyard', 'library_top'})
                or type(self.without_mana_cost) is not bool):
            raise ValueError('Turn casting grant origins or base price are unsupported')
        if not self.predicates_any or len(self.predicates_any) > 2:
            raise ValueError('Turn casting grants require one or two public spell predicates')
        for predicate in self.predicates_any:
            allowed_fields = dict(
                types_all=predicate.types_all, types_any=predicate.types_any,
                subtypes_all=predicate.subtypes_all, excluded_types=predicate.excluded_types,
            )
            if self.grants_death_exile_life:
                allowed_fields.update(
                    zones=predicate.zones,
                    token=predicate.token,
                    mana_value_max=predicate.mana_value_max,
                )
            if self.grants_subtype_retrace:
                allowed_fields.update(
                    subtypes_any=predicate.subtypes_any,
                )
            if not isinstance(predicate, ObjectQuerySpec) or predicate != ObjectQuerySpec(**allowed_fields):
                raise ValueError('Turn casting grant selector is outside the closed spell grammar')
        if self.cast_rider not in TURN_CAST_RIDER_HANDLERS:
            raise ValueError('Turn casting grant result is unsupported')
        if self.cast_rider != 'none' and (self.origins != ('graveyard',) or self.without_mana_cost):
            raise ValueError('Printed casting follow-ups require an ordinary graveyard grant')
        if self.cast_rider == 'tapped_entry' and any('artifact' not in p.types_all for p in self.predicates_any):
            raise ValueError('Artifact entry follow-up requires an artifact spell selector')
        if self.qualification not in {'none','milled_this_turn','library_arrival_this_turn','nonbattlefield_arrival_this_turn'} or type(self.allow_land_play) is not bool:
            raise ValueError('Turn casting grant qualification is unsupported')
        if self.qualification != 'none' and (self.origins != ('graveyard',) or self.without_mana_cost or self.cast_rider != 'none'):
            raise ValueError('Current-arrival grants require one ordinary graveyard route')
        if self.allow_land_play != (
            self.qualification == 'library_arrival_this_turn'
            or self.per_permanent_type
            or self.grants_death_exile_life
        ):
            raise ValueError('Land permission requires its complete qualified or per-type scope')
        if self.per_permanent_type and (
            self.origins != ("graveyard",)
            or self.predicates_any != (ObjectQuerySpec(types_any=GRAVEYARD_SPELL_PERMANENT_TYPES),)
            or self.qualification != "none" or self.without_mana_cost or self.cast_rider != "none"
        ):
            raise ValueError("Per-type permissions require the unrestricted owned graveyard permanent scope")
        if not isinstance(self.source_scope, TurnCastGrantScope):
            raise ValueError("Casting grants require a typed source scope")
        if self.grants_three_other_exile and (self.origins != ("graveyard",) or self.predicates_any != (ObjectQuerySpec(types_all=("creature",)),) or self.without_mana_cost or self.cast_rider != "none" or self.qualification != "none" or self.allow_land_play):
            raise ValueError("Three-other cast grant requires the exact creature and own-turn scope")
        if self.grants_death_exile_life and (
            self.origins != ("graveyard",)
            or self.predicates_any != (_graveyard_mv3_permanent_query(),)
            or self.without_mana_cost or self.cast_rider != "none"
            or self.qualification != "none" or not self.allow_land_play
        ):
            raise ValueError("Graveyard MV<=3 death-exile-life grants require the exact own-turn permanent scope")
        if self.grants_retrace and not self.grants_subtype_retrace and (
            self.origins != ("graveyard",) or self.predicates_any != (_retrace_card_query(),)
            or self.without_mana_cost or self.cast_rider != "none" or self.qualification != "none"
        ):
            raise ValueError("Retrace grants require the exact own-turn nonland permanent card scope")
        if self.grants_subtype_retrace and (
            self.origins != ("graveyard",)
            or len(self.predicates_any) != 1
            or not self.predicates_any[0].subtypes_any
            or "land" not in self.predicates_any[0].excluded_types
            or self.without_mana_cost or self.cast_rider != "none" or self.qualification != "none"
            or self.allow_land_play
        ):
            raise ValueError("Subtype retrace grants require a nonland subtype graveyard selector")
        if self.source_scope is TurnCastGrantScope.COMMAND_UNLIMITED and (
            self.origins != ("graveyard",)
            or self.predicates_any != (ObjectQuerySpec(types_any=("instant", "sorcery")),)
            or self.without_mana_cost or self.cast_rider != "graveyard_exile"
            or self.qualification != "none" or self.allow_land_play
        ):
            raise ValueError("A command casting grant requires the exact owned graveyard spell and exile scope")

        if self.is_resolved_creature and (
            self.origins != (("exile",) if self.is_linked_creature else ("graveyard",))
            or self.predicates_any != (ObjectQuerySpec(types_all=("creature",)),)
            or self.without_mana_cost or self.cast_rider != "none"
            or self.qualification != "none" or self.allow_land_play
        ):
            raise ValueError("A resolved cast grant requires one ordinary creature spell in its original zone")

    @property
    def is_linked_creature(self):
        return self.source_scope is TurnCastGrantScope.RESOLVED_LINKED_CREATURE

    @property
    def is_resolved_creature(self):
        return self.is_linked_creature or self.source_scope is TurnCastGrantScope.RESOLVED_GRAVEYARD_CREATURE

    @property
    def per_permanent_type(self):
        return self.source_scope is TurnCastGrantScope.PER_PERMANENT_TYPE_ON_OWN_TURN

    @property
    def grants_three_other_exile(self):
        return self.source_scope is TurnCastGrantScope.THREE_OTHER_EXILE_ON_OWN_TURN

    @property
    def grants_subtype_retrace(self):
        return self.source_scope is TurnCastGrantScope.RETRACE_SUBTYPES_ANY_TURN

    @property
    def grants_retrace(self):
        return self.source_scope in (
            TurnCastGrantScope.RETRACE_ON_OWN_TURN,
            TurnCastGrantScope.RETRACE_SUBTYPES_ANY_TURN,
        )

    @property
    def grants_death_exile_life(self):
        return self.source_scope is TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE

    @property
    def handler_id(self):
        if self.grants_death_exile_life:
            return TURN_CAST_SERRA_HANDLER
        if self.grants_three_other_exile:return TURN_CAST_THREE_EXILE_HANDLER
        if self.grants_subtype_retrace:
            return TURN_CAST_SUBTYPE_RETRACE_HANDLER
        if self.grants_retrace:
            return TURN_CAST_RETRACE_HANDLER
        if self.per_permanent_type:
            return TURN_CAST_PERMANENT_TYPE_HANDLER
        if self.source_scope is TurnCastGrantScope.COMMAND_UNLIMITED:
            return COMMAND_GRAVEYARD_CAST_HANDLER
        if self.qualification == 'nonbattlefield_arrival_this_turn':return TURN_CAST_NONBATTLEFIELD_HANDLER
        if self.qualification == 'milled_this_turn':return TURN_CAST_MILL_HANDLER
        if self.qualification == 'library_arrival_this_turn':return TURN_CAST_LIBRARY_SHARED_HANDLER
        return TURN_CAST_RIDER_HANDLERS[self.cast_rider]

    @property
    def capability_dependencies(self):
        if self.grants_death_exile_life:
            return (TURN_CAST_GRANT_CAPABILITY, TURN_CAST_SERRA_CAPABILITY)
        if self.grants_three_other_exile:return (TURN_CAST_GRANT_CAPABILITY, TURN_CAST_THREE_EXILE_CAPABILITY, "casting.additional_cost.zone_change.fixed_exile")
        if self.grants_subtype_retrace:
            return TURN_CAST_SUBTYPE_RETRACE_DEPENDENCIES
        if self.grants_retrace:
            return TURN_CAST_RETRACE_DEPENDENCIES
        if self.per_permanent_type:
            return TURN_CAST_GRANT_CAPABILITY, TURN_CAST_PERMANENT_TYPE_CAPABILITY
        if self.source_scope is TurnCastGrantScope.COMMAND_UNLIMITED:
            return (COMMAND_GRAVEYARD_CAST_CAPABILITY, TURN_CAST_EXILE_CAPABILITY)
        if self.qualification != 'none':
            if self.qualification=='nonbattlefield_arrival_this_turn':return (TURN_CAST_GRANT_CAPABILITY,TURN_CAST_NONBATTLEFIELD_CAPABILITY)
            return (TURN_CAST_GRANT_CAPABILITY,TURN_CAST_MILL_CAPABILITY if self.qualification=='milled_this_turn' else TURN_CAST_LIBRARY_SHARED_CAPABILITY)
        return (TURN_CAST_GRANT_CAPABILITY,) if self.cast_rider == 'none' else (
            TURN_CAST_GRANT_CAPABILITY, TURN_CAST_RIDER_CAPABILITIES[self.cast_rider])

    def to_dict(self):
        if self.grants_death_exile_life:
            version = 10
        elif self.grants_three_other_exile:
            version = 8
        elif self.grants_subtype_retrace:
            version = 11
        elif self.grants_retrace:
            version = 6
        elif self.is_linked_creature:
            version = 9
        elif self.is_resolved_creature:
            version = 7
        elif self.per_permanent_type:
            version = 5
        elif self.source_scope is TurnCastGrantScope.COMMAND_UNLIMITED:
            version = 4
        elif self.qualification != 'none':
            version = 3
        else:
            version = 1 if self.cast_rider == 'none' else 2
        return {
            'schema_version': version,
            'origins': list(self.origins),
            'predicates_any': [p.to_dict() for p in self.predicates_any],
            'without_mana_cost': self.without_mana_cost,
            **({'cast_rider': self.cast_rider} if self.cast_rider != 'none' else {}),
            **({'qualification': self.qualification, 'allow_land_play': self.allow_land_play} if version == 3 else {}),
            **({'source_scope': self.source_scope.value} if version in (4, 5, 6, 7, 8, 9, 10, 11) else {}),
            **({'allow_land_play': self.allow_land_play} if version in (5, 10) else {}),
        }

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError('Turn casting grant must be an object')
        version = value.get('schema_version')
        fields = {'schema_version', 'origins', 'predicates_any', 'without_mana_cost'}
        extended_fields = {
            1: set(),
            2: {'cast_rider'},
            3: {'qualification', 'allow_land_play'},
            4: {'cast_rider', 'source_scope'},
            5: {'source_scope', 'allow_land_play'},
            6: {'source_scope'},
            7: {'source_scope'},
            8: {'source_scope'},
            9: {'source_scope'},
            10: {'source_scope', 'allow_land_play'},
            11: {'source_scope'},
        }
        if (
            type(version) is not int or version not in extended_fields
            or set(value) != fields | extended_fields[version]
            or not isinstance(value['origins'], (list, tuple))
            or not isinstance(value['predicates_any'], (list, tuple))
        ):
            raise ValueError('Turn casting grant descriptor fields are closed')
        spec = cls(
            origins=tuple(value['origins']),
            predicates_any=tuple(ObjectQuerySpec.from_dict(p) for p in value['predicates_any']),
            without_mana_cost=value['without_mana_cost'],
            cast_rider=value.get('cast_rider', 'none'),
            qualification=value.get('qualification', 'none'),
            allow_land_play=value.get('allow_land_play', False),
            source_scope=TurnCastGrantScope(value.get('source_scope', TurnCastGrantScope.ONCE_ON_OWN_TURN)),
        )
        if spec.to_dict()['schema_version'] != version:
            raise ValueError('Turn casting grant version does not match its result')
        return spec


def _graveyard_mv3_permanent_query():
    return ObjectQuerySpec(
        zones=("graveyard",),
        types_any=GRAVEYARD_SPELL_PERMANENT_TYPES,
        token=False,
        mana_value_max=3,
    )


def once_graveyard_mv3_death_exile_life_grant():
    return TurnCastGrantSpec(
        ("graveyard",), (_graveyard_mv3_permanent_query(),),
        allow_land_play=True,
        source_scope=TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE,
    )


def permanent_type_graveyard_grant():
    return TurnCastGrantSpec(
        ("graveyard",), (ObjectQuerySpec(types_any=GRAVEYARD_SPELL_PERMANENT_TYPES),),
        allow_land_play=True, source_scope=TurnCastGrantScope.PER_PERMANENT_TYPE_ON_OWN_TURN,
    )


def _retrace_card_query():
    return ObjectQuerySpec(types_any=GRAVEYARD_SPELL_PERMANENT_TYPES, excluded_types=("land",))


def own_turn_graveyard_retrace_grant():
    return TurnCastGrantSpec(("graveyard",), (_retrace_card_query(),),
                             source_scope=TurnCastGrantScope.RETRACE_ON_OWN_TURN)


def subtype_graveyard_retrace_grant(subtypes):
    normalized = tuple(sorted({str(s).strip().casefold() for s in subtypes if str(s).strip()}))
    return TurnCastGrantSpec(
        ("graveyard",),
        (ObjectQuerySpec(subtypes_any=normalized, excluded_types=("land",)),),
        source_scope=TurnCastGrantScope.RETRACE_SUBTYPES_ANY_TURN,
    )


def resolved_graveyard_creature_grant(*, linked=False):
    return TurnCastGrantSpec(
        ("exile" if linked else "graveyard",), (ObjectQuerySpec(types_all=("creature",)),),
        source_scope=(TurnCastGrantScope.RESOLVED_LINKED_CREATURE if linked
                      else TurnCastGrantScope.RESOLVED_GRAVEYARD_CREATURE),
    )


def cast_grant_usage_key(program, chosen_type=None):
    return program if chosen_type is None else f"{program}:permanent-type:{chosen_type}"


def validate_turn_cast_grant_use(value):
    fields = {'source', 'logical', 'program', 'source_ref', 'source_label', 'turn', 'grant', 'original_cost_id'}
    if (not isinstance(value, Mapping) or not fields <= set(value)
            or any(type(value[k]) is not str or not value[k] for k in ('source', 'logical', 'program', 'source_ref', 'source_label', 'original_cost_id'))
            or type(value['turn']) is not int or value['turn'] < 0):
        raise ValueError('Turn casting grant use has a closed source/turn identity')
    spec = TurnCastGrantSpec.from_dict(value['grant'])
    if (spec.is_resolved_creature != ("grant_id" in value)
            or spec.is_resolved_creature and (type(value["grant_id"]) is not str or not value["grant_id"])):
        raise ValueError("A resolved creature cast must use its original resolving activation allowance")
    if spec.is_resolved_creature:
        fields.add("grant_id")
    chosen = value.get("permanent_type")
    if spec.grants_retrace:
        fields |= {"controller", "graveyard_logical_object_id", "cast_face", "printed_mana_cost"}
        if (any(type(value.get(key)) is not str or not value[key]
                for key in ("controller", "graveyard_logical_object_id"))
                or type(value.get("printed_mana_cost")) is not str
                or value.get("cast_face") is not None and (
                    type(value["cast_face"]) is not str or not value["cast_face"])):
            raise ValueError("Retrace grant use requires its exact graveyard object and chosen face")
    if spec.per_permanent_type:
        fields.add("permanent_type")
    if set(value) != fields:
        raise ValueError("Turn casting grant use fields differ from its scope")
    if spec.per_permanent_type and chosen not in (*GRAVEYARD_SPELL_PERMANENT_TYPES, "land"):
        raise ValueError("A per-type graveyard action requires an exact chosen permanent type")
    return spec
