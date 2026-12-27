from __future__ import annotations

"""Closed graveyard redirections over current kind, type, origin and relation."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from .zone_object_qualifications import ZONE_OBJECT_QUALIFICATIONS_V1

GRAVEYARD_EXILE_HANDLER = 'replacement.zone.graveyard-exile.v1'
GRAVEYARD_EXILE_CAPABILITY = 'zone.change.qualified_graveyard_exile'
GRAVEYARD_EXILE_DEPENDENCIES = (GRAVEYARD_EXILE_CAPABILITY,'zone.change.destination_replacement')


class GraveyardExileScope(StrEnum):
    CARD_OR_TOKEN = 'card_or_token'
    OPPONENT_CARD = 'opponent_card'
    PERMANENT = 'permanent'
    OPPONENT_CREATURE_CARD = 'opponent_creature_card'
    INSTANT_OR_SORCERY_CARD = 'instant_or_sorcery_card'
    OPPONENT_CONTROLLED_CREATURE = 'opponent_controlled_creature'
    SOURCE_DIES = 'source_dies'
    OPPONENT_CONTROLLED_NONTOKEN_CREATURE = 'opponent_controlled_nontoken_creature'


@dataclass(frozen=True, slots=True)
class GraveyardExileSpec:
    scope: GraveyardExileScope
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or not isinstance(self.scope, GraveyardExileScope)):
            raise ValueError('Graveyard exile requires one closed version1 subject')

    def to_dict(self):
        return {'schema_version':1,'scope':self.scope.value}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version','scope'}:
            raise ValueError('Graveyard exile subject has unknown or missing fields')
        return cls(GraveyardExileScope(value['scope']),value['schema_version'])

    def descriptor(self):
        return {'handler_id':GRAVEYARD_EXILE_HANDLER,'schema_version':1,'event':'zone.change',
                'subject':self.to_dict(),'destination':'exile'}

    @classmethod
    def from_descriptor(cls,value):
        if (not isinstance(value, Mapping) or set(value) != {'handler_id','schema_version','event','subject','destination'}
                or value['handler_id'] != GRAVEYARD_EXILE_HANDLER or type(value['schema_version']) is not int
                or value['schema_version'] != 1 or value['event'] != 'zone.change' or value['destination'] != 'exile'):
            raise ValueError('Qualified graveyard exile requires its complete versioned descriptor')
        spec = cls.from_dict(value['subject'])
        if spec.scope is GraveyardExileScope.OPPONENT_CONTROLLED_NONTOKEN_CREATURE:
            raise ValueError("The nontoken subject requires its immediate token result")
        return spec

    def conditions(self, source_controller, *, source_ref=None, logical_id=None):
        if type(source_controller) is not str or not source_controller:
            raise ValueError('Graveyard exile requires its current source controller')
        result={'destination':{'eq':'graveyard'}}
        if self.scope is GraveyardExileScope.SOURCE_DIES:
            if not all(type(value) is str and value for value in (source_ref, logical_id)):
                raise ValueError("Source death requires a current battlefield incarnation")
            result.update(origin={"eq": "battlefield"}, object_ref={"eq": source_ref},
                          logical_object_id={"eq": logical_id})
        elif self.scope is GraveyardExileScope.CARD_OR_TOKEN:
            result[ZONE_OBJECT_QUALIFICATIONS_V1]={'contains':'card_or_token'}
        elif self.scope is GraveyardExileScope.OPPONENT_CARD:
            result.update(object_kind={'eq':'card'},owner={'not_in':[source_controller]})
            result[ZONE_OBJECT_QUALIFICATIONS_V1]={'contains':'card'}
        elif self.scope is GraveyardExileScope.PERMANENT:
            result['origin']={'eq':'battlefield'}
            result[ZONE_OBJECT_QUALIFICATIONS_V1]={'contains':'permanent'}
        elif self.scope is GraveyardExileScope.OPPONENT_CREATURE_CARD:
            # Whole permanent scope: do not opt into the legacy card-component
            # projection for a token-carried merged permanent (CR730.3e).
            result[ZONE_OBJECT_QUALIFICATIONS_V1]={'contains_any':[
                'nontoken_creature_permanent','creature_card_not_battlefield']}
            result['owner']={'not_in':[source_controller]}
        elif self.scope is GraveyardExileScope.INSTANT_OR_SORCERY_CARD:
            result.update(object_kind={'eq':'card'},object_types={'contains_any':['instant','sorcery']})
            result[ZONE_OBJECT_QUALIFICATIONS_V1]={'contains':'card'}
        else:
            # On a battlefield departure, the canonical event chooser is the
            # affected permanent's controller, independently of its owner.
            result.update(origin={'eq':'battlefield'},object_types={'contains':'creature'},
                          chooser={'not_in':[source_controller]})
            qualification = ('nontoken_creature_permanent'
                             if self.scope is GraveyardExileScope.OPPONENT_CONTROLLED_NONTOKEN_CREATURE
                             else 'creature_permanent')
            result[ZONE_OBJECT_QUALIFICATIONS_V1] = {'contains': qualification}
        return result


DIRECT_TOKEN_HANDLER = "replacement.zone.graveyard-exile-create-token.v1"
DIRECT_TOKEN_FIELD = "zone_replacement_create_token"
DIRECT_TOKEN_CAPABILITY = "replacement.dies.opponent_nontoken_exile_create_zombie"
DIRECT_TOKEN_DEPENDENCIES = (*GRAVEYARD_EXILE_DEPENDENCIES, DIRECT_TOKEN_CAPABILITY, "token.creation.fixed_definition")


def direct_token_descriptor():
    from .fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name

    spec = GraveyardExileSpec(GraveyardExileScope.OPPONENT_CONTROLLED_NONTOKEN_CREATURE)
    return {**spec.descriptor(), "handler_id": DIRECT_TOKEN_HANDLER, "creation": {
        "op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Zombie"),
        "quantity": 1, "characteristics": fixed_creature_token_characteristics(
            ("Creature",), "Zombie", ["B"], "2", "2",
        ),
    }}


def validate_direct_token_descriptor(descriptor):
    from .replacement.immutable import thaw_value

    def exact(actual, expected):
        if isinstance(expected, dict):
            return (isinstance(actual, Mapping) and set(actual) == set(expected)
                    and all(exact(actual[key], value) for key, value in expected.items()))
        if isinstance(expected, list):
            return isinstance(actual, (tuple, list)) and list(actual) == expected
        return type(actual) is type(expected) and actual == expected

    if not exact(thaw_value(descriptor), direct_token_descriptor()):
        raise ValueError("Immediate token creation requires the complete fixed token and death subject")
    return GraveyardExileSpec.from_dict(descriptor["subject"])


@dataclass(frozen=True, slots=True)
class DirectTokenResult:
    ref: str
    object_id: str
    logical_object_id: str
    controller: str
    component_id: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in self.to_dict().values()):
            raise ValueError("Immediate replacement requires its original source and component")

    def to_dict(self):
        return {"ref": self.ref, "object_id": self.object_id, "logical_object_id": self.logical_object_id,
                "controller": self.controller, "component_id": self.component_id}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"ref", "object_id", "logical_object_id",
                                                             "controller", "component_id"}:
            raise ValueError("Malformed immediate replacement source")
        return cls(**value)

    @property
    def effect_id(self):
        return f"{DIRECT_TOKEN_HANDLER}:{self.ref}:{self.component_id}"

    def validate_application(self, event, payload, effect_id):
        from .replacement.applicability import condition_matches

        spec = GraveyardExileSpec(GraveyardExileScope.OPPONENT_CONTROLLED_NONTOKEN_CREATURE)
        if (self.effect_id != effect_id or event.kind != "zone.change" or DIRECT_TOKEN_FIELD in payload
                or payload.get("destination") != "exile" or not condition_matches(spec.conditions(self.controller), event)):
            raise ValueError("Immediate token result requires the selected qualifying exile")
