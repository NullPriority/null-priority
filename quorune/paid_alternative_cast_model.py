"""Versioned sealed payment facts; Kicker and unmarked casts keep their contracts."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from .continuous_effect_values import ContinuousObjectIdentity

PAID_ALTERNATIVE_CAST_FIELD = 'paid_alternative_cast'
PAID_ALTERNATIVE_CAST_CAPABILITY = 'casting.fact.fixed_alternative_paid'
PAID_ALTERNATIVE_CAST_MECHANIC = 'paid-alternative-cast-results'
PAID_ALTERNATIVE_RESULT_VERSION = 18
PAID_ALTERNATIVE_ENTRY_FIELD = 'paid_alternative_entry_information'
PAID_ALTERNATIVE_ENTRY_CONDITION = 'paid_alternative_cast_method'


PAID_PLAIN_MANA_METHOD = "plain_mana"
PAID_OPPONENT_DRAW_EXILE_CAPABILITY = "casting.result.paid_alternative_opponent_draw_before_exile"


def _validate_method(method, version, cost_text, line_index):
    if type(version) is not int or type(method) is not str:
        raise ValueError("Paid alternative casting requires its typed method and version")
    if method == "surge" and version == 1 and cost_text is None and line_index is None:
        return
    if (method == PAID_PLAIN_MANA_METHOD and version == 2
            and type(cost_text) is str and re.fullmatch(r"(?:\{(?:[0-9]+|[WUBRGC])\})+", cost_text)
            and type(line_index) is int and line_index >= 0):
        return
    raise ValueError("Unrepresented paid alternative casting method")


def _plain_price_fields(version, cost_text, line_index):
    return {"cost_text": cost_text, "line_index": line_index} if version == 2 else {}


def _paid_method_fields(value, *, kind, fact=False):
    fields = {"kind", "schema_version", "method"}
    if fact:
        fields.add("paid")
    if isinstance(value, Mapping) and value.get("schema_version") == 2:
        fields.update({"cost_text", "line_index"})
    if not isinstance(value, Mapping) or set(value) != fields or value["kind"] != kind:
        raise ValueError("Paid alternative method fields are closed")


@dataclass(frozen=True, slots=True)
class PaidAlternativeCastRequirement:
    method: str
    schema_version: int = 1
    cost_text: str | None = None
    line_index: int | None = None

    def __post_init__(self):
        _validate_method(self.method, self.schema_version, self.cost_text, self.line_index)

    def to_dict(self):
        return {"kind": "paid_alternative_cast_requirement", "schema_version": self.schema_version,
                "method": self.method, **_plain_price_fields(self.schema_version, self.cost_text, self.line_index)}

    @classmethod
    def from_dict(cls, value):
        _paid_method_fields(value, kind="paid_alternative_cast_requirement")
        return cls(value["method"], value["schema_version"], value.get("cost_text"), value.get("line_index"))


@dataclass(frozen=True, slots=True)
class PaidAlternativeCastFact:
    method: str
    paid: bool
    schema_version: int = 1
    cost_text: str | None = None
    line_index: int | None = None

    def __post_init__(self):
        _validate_method(self.method, self.schema_version, self.cost_text, self.line_index)
        if type(self.paid) is not bool:
            raise ValueError("Paid alternative fact needs its exact paid boolean")

    def to_dict(self):
        return {"kind": "paid_alternative_cast_fact", "schema_version": self.schema_version,
                "method": self.method, "paid": self.paid,
                **_plain_price_fields(self.schema_version, self.cost_text, self.line_index)}

    @classmethod
    def from_dict(cls, value):
        _paid_method_fields(value, kind="paid_alternative_cast_fact", fact=True)
        return cls(value["method"], value["paid"], value["schema_version"], value.get("cost_text"), value.get("line_index"))

    def requirement(self):
        return PaidAlternativeCastRequirement(self.method, self.schema_version, self.cost_text, self.line_index)

    def satisfies(self, requirement):
        if not isinstance(requirement, PaidAlternativeCastRequirement):
            raise ValueError("Paid alternative condition requires its typed request")
        return self.requirement() == requirement and self.paid


def paid_opponent_draw_exile_requirement():
    return PaidAlternativeCastRequirement(PAID_PLAIN_MANA_METHOD, 2, "{1}{B}", 0)


def paid_alternative_opponent_draw_effect(player="opponent"):
    return {"op": "draw", "count": 1, "player": player, "private": True}


@dataclass(frozen=True, slots=True)
class PaidAlternativeEntryInformation:
    source: ContinuousObjectIdentity
    fact: PaidAlternativeCastFact
    stack_logical_object_id: str | None = None
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version!=1
                or not isinstance(self.source,ContinuousObjectIdentity) or not isinstance(self.fact,PaidAlternativeCastFact)
                or self.fact.method != 'surge'
                or type(self.source.object_id) is not str or not self.source.object_id
                or type(self.source.logical_object_id) is not str
                or not self.source.logical_object_id.startswith(self.source.object_id+'@')
                or not self.source.logical_object_id.rsplit('@',1)[-1].isdigit()):
            raise ValueError('Paid entry requires its exact new source incarnation and typed fact')
        stack=self.stack_logical_object_id
        if (stack is not None and (type(stack) is not str or not stack.startswith(self.source.object_id+'@')
                or not stack.rsplit('@',1)[-1].isdigit()) or self.fact.paid and stack is None):
            raise ValueError('A paid entry requires the original resolving stack incarnation')

    def to_dict(self):
        return {'kind':'paid_alternative_entry_information','schema_version':1,
            'source':{'object_id':self.source.object_id,'logical_object_id':self.source.logical_object_id},
            'fact':self.fact.to_dict(),'stack_logical_object_id':self.stack_logical_object_id}

    @classmethod
    def from_dict(cls,value):
        if (not isinstance(value,Mapping)
                or set(value)!={'kind','schema_version','source','fact','stack_logical_object_id'}
                or value['kind']!='paid_alternative_entry_information' or not isinstance(value['source'],Mapping)
                or set(value['source'])!={'object_id','logical_object_id'}):
            raise ValueError('Paid entry information fields are closed')
        return cls(ContinuousObjectIdentity(**dict(value['source'])),PaidAlternativeCastFact.from_dict(value['fact']),
            value['stack_logical_object_id'],value['schema_version'])


def validate_paid_alternative_instruction(effect,*,allow_bound=False):
    fields={'op','schema_version','player','condition','cast_fact','effects','mechanic_ids','prefix_mechanic_ids'}
    if (not isinstance(effect,Mapping) or set(effect)!=fields or effect['op']!="apply_if_public_condition"
            or type(effect['schema_version']) is not int or effect['schema_version']!=PAID_ALTERNATIVE_RESULT_VERSION
            or type(effect['player']) is not str or not effect['player']):
        raise ValueError('Paid alternative result instruction fields are closed')
    requirement=PaidAlternativeCastRequirement.from_dict(effect['condition'])
    if effect['cast_fact']!="$context.paid_alternative_cast":
        if not allow_bound:raise ValueError('Paid result needs its sealed casting context reference')
        fact=PaidAlternativeCastFact.from_dict(effect['cast_fact'])
        if fact.requirement()!=requirement:raise ValueError('Paid result method changed')
    for name in ('mechanic_ids','prefix_mechanic_ids'):
        values=effect[name]
        if (not isinstance(values,(list,tuple)) or any(type(v) is not str or not v for v in values)
                or len(set(values))!=len(values) or PAID_ALTERNATIVE_CAST_MECHANIC in values or 'fixed-resolution-public-condition' in values):
            raise ValueError('Paid alternative result component mechanics changed')
    children=effect['effects']
    if (not isinstance(children,(list,tuple)) or not 1<=len(children)<=8
            or any(not isinstance(c,Mapping) or c.get('op')=="apply_if_public_condition" for c in children)
            or not effect['mechanic_ids']):raise ValueError('Paid result requires bounded fixed child effects')
    if requirement.method == PAID_PLAIN_MANA_METHOD:
        if (requirement != paid_opponent_draw_exile_requirement()
                or tuple(children) != (paid_alternative_opponent_draw_effect(),)
                or type(children[0]["count"]) is not int or children[0]["private"] is not True
                or tuple(effect["mechanic_ids"]) != ("cr-121-drawing-a-card",) or effect["prefix_mechanic_ids"]):
            raise ValueError("The paid price requires its exact later opponent draw")
        return requirement, tuple(children)
    from .resolution_conditions import cast_fact_result_is_fixed
    if not cast_fact_result_is_fixed(children,effect['mechanic_ids']):
        raise ValueError('Paid result child quantities or references are unrepresented')
    return requirement,tuple(children)


def validated_paid_entry_occurrence(occurrence):
    value=getattr(occurrence,PAID_ALTERNATIVE_ENTRY_FIELD)
    if value is None:return None
    info=PaidAlternativeEntryInformation.from_dict(value)
    if (occurrence.destination!='battlefield' or info.source!=ContinuousObjectIdentity(occurrence.object_id,occurrence.current_logical_object_id)
            or info.stack_logical_object_id is not None and (occurrence.origin!='stack'
                or info.stack_logical_object_id!=occurrence.previous_logical_object_id)):
        raise ValueError('Paid entry information differs from the actual committed occurrence')
    from .replacement.immutable import FrozenMap
    return FrozenMap(info.to_dict())
