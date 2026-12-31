"""Closed query and recipient scope for one qualified attack declaration."""

from dataclasses import dataclass
from collections.abc import Mapping

from .attack_recipient_model import AttackRecipientKind
from .object_predicate import ObjectQuerySpec

QUALIFIED_ATTACK_BATCH_CAPABILITY='trigger.event.qualified_attack_batch'
QUALIFIED_ATTACK_BATCH_VARIANT='one_or_more_qualified_attack'
ATTACK_BATCH_CONDITION='qualified_attack_match_count'
ATTACK_BATCH_CONTEXT='declared_attacker_snapshots'
ANY_PLAYER_ATTACK_BATCH_VARIANT = "any_player_attack_batch"
OPTIONAL_ATTACK_BATCH_STRIKE_CAPABILITY = "trigger.combat.any_attack_batch_optional_double_strike"
OPTIONAL_ATTACK_BATCH_STRIKE_COVERAGE = "any_attack_batch_optional_double_strike"
DECLARED_ATTACK_POWER_FIELD = "declared_attacker_total_power"
DECLARED_ATTACK_POWER_COVERAGE = "declared_attacker_total_power_intervening"
DECLARED_ATTACK_POWER_CAPABILITY = "trigger.condition.declared_attacker_total_power"
DIRECT_PLAYER_ATTACK_EVENT = "combat.player_attacked"
DIRECT_PLAYER_ATTACK_CAPABILITY = "trigger.event.direct_player_attack"
ATTACKED_PERMANENT_CAPABILITY = "trigger.event.declared_attack_on_source_permanent"
ATTACHED_PLAYER_ATTACK_VARIANT = "enchanted_player_attacked"
DIRECT_PLAYER_ATTACK_VARIANTS = ("controller_attacks_player", "controller_attacks_initiative_holder",
                                 "opponent_attacks_controller", "opponent_attacks_controller_with_two",
                                 "any_player_attacks_opponent",
                                 ATTACHED_PLAYER_ATTACK_VARIANT)


@dataclass(frozen=True, slots=True)
class AttackedPermanentSpec:
    """A source permanent receives each declaration or one grouped occurrence."""

    kind: AttackRecipientKind
    grouped: bool

    def __post_init__(self):
        if not isinstance(self.kind, AttackRecipientKind) or self.kind is AttackRecipientKind.PLAYER:
            raise ValueError("The attacked source must be a battle or planeswalker")
        if type(self.grouped) is not bool:
            raise ValueError("Attack multiplicity must be explicit")

    def condition(self):
        return {"field": "declared_attack_on_source", "op": "eq", "value": True,
                "recipient_kind": self.kind.value, "grouped": self.grouped, "schema_version": 1}

    @classmethod
    def from_condition(cls, condition):
        if not isinstance(condition, Mapping) or condition.get("field") != "declared_attack_on_source":
            return None
        if type(condition.get("recipient_kind")) is not str:
            raise ValueError("An attacked permanent requires a recipient kind")
        spec = cls(AttackRecipientKind(condition["recipient_kind"]), condition.get("grouped"))
        if (type(condition.get("schema_version")) is not int or condition.get("value") is not True
                or dict(condition) != spec.condition()):
            raise ValueError("An attacked permanent requires its original declaration condition")
        return spec

    @classmethod
    def subscription(cls, condition):
        """Reject wrappers that would decouple multiplicity from the event."""
        if spec := cls.from_condition(condition):
            return spec
        if isinstance(condition, Mapping):
            children = condition.values()
        elif isinstance(condition, (tuple, list)):
            children = condition
        else:
            return None
        if any(cls.subscription(child) for child in children):
            raise ValueError("Attacked permanent subscriptions cannot be nested")
        return None


def direct_player_attack_condition(variant: str) -> dict:
    if variant not in DIRECT_PLAYER_ATTACK_VARIANTS:
        raise ValueError("Direct player attack requires a represented subject")
    if variant == ATTACHED_PLAYER_ATTACK_VARIANT:
        return {"field": "source_attached_player", "op": "eq", "value": "$context.defender"}
    if variant == "any_player_attacks_opponent":
        return {"field": "defender_is_source_opponent", "op": "eq", "value": True}
    field = "player" if variant.startswith("controller_attacks_") else "defender"
    relation = {"field": field, "op": "eq", "value": "$source.controller"}
    if variant == "controller_attacks_initiative_holder":
        return {"all": [relation, {"field": "defender_has_initiative", "op": "eq", "value": True}]}
    if variant == "opponent_attacks_controller_with_two":
        return {"all": [relation, {"field": "attacker_count", "op": "gte", "value": 2}]}
    return relation


def declared_attack_power_condition(minimum: int) -> dict:
    if type(minimum) is not int or minimum < 1:
        raise ValueError("Declared attack power requires a positive fixed threshold")
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": DECLARED_ATTACK_POWER_FIELD, "op": "gte", "value": minimum},
    ]}


def validate_attack_characteristic_query(query):
    projected=ObjectQuerySpec(zones=('battlefield',),types_all=query.types_all,types_any=query.types_any,
        excluded_types=query.excluded_types,subtypes_all=query.subtypes_all,subtypes_any=query.subtypes_any,
        excluded_subtypes=query.excluded_subtypes,colors_all=query.colors_all,colors_any=query.colors_any,
        colorless=query.colorless,supertypes_all=query.supertypes_all,keywords_all=query.keywords_all,
        keywords_none=query.keywords_none,token=query.token,state_predicate=query.state_predicate,
        numeric_characteristic=query.numeric_characteristic,commander=query.commander)
    if query!=projected:
        raise ValueError('Attack subjects require a closed public creature characteristic query')
    return query


@dataclass(frozen=True,slots=True)
class QualifiedAttackBatchSpec:
    query:ObjectQuerySpec
    minimum:int=1
    grouping:str='declaration'
    exclude_source:bool=False
    schema_version:int=1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version not in (1, 2):
            raise ValueError("Unknown attack batch version")
        if self.schema_version == 2 and (self.grouping != "declaration" or self.exclude_source
                                         or self.query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))):
            raise ValueError("Exact declarations count all declared creatures including the source")
        if type(self.minimum) is not int or not 1<=self.minimum<=10:raise ValueError('Attack batch minimum must be1through10')
        if self.grouping not in {'declaration','player','player_or_planeswalker','opponent_or_their_planeswalker'}:raise ValueError('Unknown attack recipient grouping')
        if type(self.exclude_source) is not bool:raise ValueError('Attack source exclusion must be boolean')
        if not isinstance(self.query,ObjectQuerySpec):raise ValueError('Attack batch requires an immutable object query')
        validate_attack_characteristic_query(self.query)
        if 'creature' not in self.query.types_all:raise ValueError('Attack batches require the creature type gate')
        if self.query.state_predicate is not None and self.query.state_predicate.counter_name is not None and self.query.state_predicate.minimum_counter_count!=1:
            raise ValueError('Named attack counter qualification requires positive presence')
        if self.query.numeric_characteristic is not None and self.query.numeric_characteristic.characteristic.value not in {'power','toughness'}:
            raise ValueError('Attack numeric predicates require one characteristic')

    def to_dict(self):
        count = "exactly" if self.schema_version == 2 else "minimum"
        return {"schema_version": self.schema_version, "query": self.query.to_dict(), count: self.minimum,
                "grouping": self.grouping, "exclude_source": self.exclude_source}

    @classmethod
    def from_dict(cls,value):
        count = "exactly" if isinstance(value, Mapping) and value.get("schema_version") == 2 else "minimum"
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "query", count, "grouping", "exclude_source"}:
            raise ValueError('Attack batch specification has a closed field set')
        return cls(ObjectQuerySpec.from_dict(value["query"]), value[count], value["grouping"],
                   value["exclude_source"], value["schema_version"])


def attack_batch_conditions(value):
    result=[]
    def visit(node):
        if isinstance(node,Mapping):
            if node.get('field')==ATTACK_BATCH_CONDITION:
                if set(node)!={'field','op','value','attack_batch'} or type(node['value']) is not int:
                    raise ValueError('Attack count conditions require one closed numeric comparison')
                spec=QualifiedAttackBatchSpec.from_dict(node['attack_batch'])
                if node["op"] != ("eq" if spec.schema_version == 2 else "gte"):
                    raise ValueError("Attack comparison differs from its immutable specification")
                if node['value']!=spec.minimum:raise ValueError('Attack threshold differs from its immutable specification')
                result.append(spec)
            for child in node.values():visit(child)
        elif isinstance(node,(tuple,list)):
            for child in node:visit(child)
    visit(value)
    if len(result)>1:raise ValueError('An attack batch has one qualification and grouping')
    return tuple(result)
