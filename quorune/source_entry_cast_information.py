from __future__ import annotations

"""Immutable cast receipt and noncopiable original-entry information."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from .continuous_effect_model import ContinuousObjectIdentity
from .spell_mana_counts import MANA_TYPES, SpellManaSpentCounts

SOURCE_ENTRY_CAST_INFORMATION_FIELD='source_entry_cast_information'
PAID_WHITE_ENTRY_TARGET_CAPABILITY = "counter.producer.paid_white_pairs_self_entry_targets"
PAID_WHITE_ENTRY_TARGET_MECHANIC = "paid-white-pairs-self-entry-targets"
PAID_WHITE_ENTRY_AMOUNT_KIND = "source_entry_paid_white_pairs"
SOURCE_ENTRY_CAST_CONDITION='source_entry_cast_by_controller'
SOURCE_ENTRY_CAST_COVERAGE='source_entry_cast_intervening'
SOURCE_ENTRY_CAST_CAPABILITY='trigger.condition.source_entry_cast'
SOURCE_ENTRY_CAST_MECHANIC='source-entry-cast-condition'
PAID_COLOR_SACRIFICE_MECHANIC = "source-entry-sacrifice-unless-paid"
PAID_COLOR_CONDITION_MECHANIC = "source-entry-paid-color"
PAID_TREASURE_CONDITION_MECHANIC = "source-entry-paid-treasure"
SOURCE_ENTRY_ESCAPE_SACRIFICE_CAPABILITY='trigger.result.source_entry_escape_sacrifice'
SOURCE_ENTRY_CAST_HAND_CAPABILITY='trigger.condition.source_entry_cast_hand'
SOURCE_ENTRY_CAST_HAND_COVERAGE='source_entry_cast_hand_intervening'
SOURCE_ENTRY_CAST_HAND_MECHANIC='source-entry-cast-hand-condition'
_CAST_ORIGINS=frozenset({'hand','library','graveyard','exile','command','outside'})


def source_entry_cast_condition(*,origin=None,any_caster=False,spent_color=None,paid_treasure=False,graveyard_subtype_minimum=None):
    value={'field':SOURCE_ENTRY_CAST_CONDITION,'op':'eq','value':True}
    if origin is not None:value['origin']=origin
    if any_caster:value['caster']='any'
    if spent_color is not None:value['spent_color']=spent_color
    if paid_treasure:value['paid_treasure']=True
    if graveyard_subtype_minimum is not None:value['graveyard_subtype_minimum']=graveyard_subtype_minimum
    validate_source_entry_cast_condition(value)
    return value


def validate_source_entry_cast_condition(value):
    if isinstance(value, Mapping) and "minimum_other_creatures" in value:
        count = value["minimum_other_creatures"]
        if type(count) is not int or count != 5 or value.get("origin") != "hand":
            raise ValueError("Only the hand-cast five-other-creatures condition is supported")
        value = {k: v for k, v in value.items() if k != "minimum_other_creatures"}
    if isinstance(value, Mapping) and "paid_treasure" in value:
        if value["paid_treasure"] is not True or "spent_color" in value:
            raise ValueError("Treasure-paid entry requires the exact true predicate")
        value = {k: v for k, v in value.items() if k != "paid_treasure"}
        if value.get("caster") != "any":
            raise ValueError("A Treasure-paid entry checks the original spell regardless of its caster")
    if isinstance(value, Mapping) and "graveyard_subtype_minimum" in value:
        spec = value["graveyard_subtype_minimum"]
        if (
            not isinstance(spec, Mapping)
            or set(spec) != {"subtypes", "minimum"}
            or type(spec["minimum"]) is not int
            or spec["minimum"] < 1
            or not isinstance(spec["subtypes"], (list, tuple))
            or not spec["subtypes"]
            or any(type(s) is not str or not s or s != s.casefold().strip() for s in spec["subtypes"])
            or list(spec["subtypes"]) != sorted(set(spec["subtypes"]))
        ):
            raise ValueError("Graveyard subtype minimum requires sorted unique subtypes and a positive minimum")
        value = {k: v for k, v in value.items() if k != "graveyard_subtype_minimum"}
    if isinstance(value, Mapping) and "spent_color" in value:
        color = value["spent_color"]
        if type(color) is not str or len(color) != 1 or color not in MANA_TYPES:
            raise ValueError("Entry payment requires one actual mana type")
        value = {k: v for k, v in value.items() if k != "spent_color"}
        if value.get("caster") != "any":
            raise ValueError("A paid-color entry checks the original spell regardless of its caster")
    if (not isinstance(value,Mapping) or set(value) not in ({'field','op','value'},{'field','op','value','origin'},{'field','op','value','caster'})
            or 'caster' in value and value['caster']!='any'
            or 'origin' in value and value['origin']!='hand'
            or value['field']!=SOURCE_ENTRY_CAST_CONDITION or value['op']!='eq' or value['value'] is not True):
        raise ValueError('Source-entry cast conditions have one closed controller-relative predicate')


def source_entry_cast_program_dependencies(program):
    def mentions(value):
        if isinstance(value,Mapping):return value.get('field')==SOURCE_ENTRY_CAST_CONDITION or any(mentions(child) for child in value.values())
        return isinstance(value,(list,tuple)) and any(mentions(child) for child in value)
    present=mentions(program.event_condition);marker=SOURCE_ENTRY_CAST_COVERAGE in program.coverage
    hand_claim=SOURCE_ENTRY_CAST_HAND_COVERAGE in program.coverage or SOURCE_ENTRY_CAST_HAND_MECHANIC in program.coverage
    if not present and not marker and SOURCE_ENTRY_CAST_MECHANIC not in program.coverage and not hand_claim:return ()
    validate_source_entry_cast_condition(program.event_condition)
    paid = "spent_color" in program.event_condition
    if paid != (PAID_COLOR_CONDITION_MECHANIC in program.coverage):
        raise ValueError("Entry mana counts require the exact sealed color condition")
    treasure = "paid_treasure" in program.event_condition
    if treasure != (PAID_TREASURE_CONDITION_MECHANIC in program.coverage):
        raise ValueError("Treasure-paid entry requires the exact sealed Treasure condition")
    if (not marker or 'intervening_condition' not in program.coverage or program.event!='permanent.enter.self'
            or program.active_zone!='battlefield'):
        raise ValueError('Source-entry cast information requires its complete self-entry/intervening contract')
    hand=program.event_condition.get('origin')=='hand'
    if hand!=(SOURCE_ENTRY_CAST_HAND_COVERAGE in program.coverage) or hand_claim and not hand:
        raise ValueError('A hand-origin cast condition requires its explicit predicate and coverage')
    if treasure:
        from .rules.treasure_paid_cast import CAPABILITY as TREASURE_PAID_CAST_CAPABILITY

        return SOURCE_ENTRY_CAST_CAPABILITY, TREASURE_PAID_CAST_CAPABILITY
    if paid:
        from .spell_mana_counts import MANA_SPENT_COUNTS_CAPABILITY

        return SOURCE_ENTRY_CAST_CAPABILITY, MANA_SPENT_COUNTS_CAPABILITY
    return (SOURCE_ENTRY_CAST_CAPABILITY,SOURCE_ENTRY_CAST_HAND_CAPABILITY) if hand else (SOURCE_ENTRY_CAST_CAPABILITY,)


def source_entry_cast_runtime_coverage(condition):
    if not isinstance(condition,Mapping) or condition.get('field')!=SOURCE_ENTRY_CAST_CONDITION:return ()
    validate_source_entry_cast_condition(condition)
    return ('intervening_condition',SOURCE_ENTRY_CAST_COVERAGE,*((SOURCE_ENTRY_CAST_HAND_COVERAGE,) if condition.get('origin')=='hand' else ()))


def _text(value):
    return type(value) is str and bool(value) and value.strip()==value


def _logical_identity(value):
    return _text(value) and re.fullmatch(r'.+@(?:0|[1-9][0-9]*)',value) is not None


@dataclass(frozen=True,slots=True)
class CastSpellReceipt:
    caster: str
    origin: str
    origin_owner: str
    stack_ref: str
    stack_logical_object_id: str
    schema_version: int=1
    escaped: bool=False

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version not in (1,2)
                or type(self.escaped) is not bool or (self.schema_version == 2) is not self.escaped
                or self.escaped and self.origin != "graveyard"
                or not all(_text(value) for value in
                    (self.caster,self.origin,self.origin_owner,self.stack_ref))
                or self.origin not in _CAST_ORIGINS or not _logical_identity(self.stack_logical_object_id)):
            raise ValueError('A cast receipt requires its caster, origin, owner and exact stack incarnation')

    def to_dict(self):
        return {'schema_version':self.schema_version,'caster':self.caster,'origin':self.origin,
            'origin_owner':self.origin_owner,'stack_ref':self.stack_ref,
            'stack_logical_object_id':self.stack_logical_object_id,
            **({"escaped": True} if self.escaped else {})}

    @classmethod
    def from_dict(cls,value):
        fields = {'schema_version','caster','origin','origin_owner','stack_ref','stack_logical_object_id'}
        if isinstance(value, Mapping) and value.get("schema_version") == 2:
            fields.add("escaped")
        if not isinstance(value,Mapping) or set(value) != fields:
            raise ValueError('A cast receipt has a closed versioned wire shape')
        return cls(**dict(value))


@dataclass(frozen=True,slots=True)
class EntryCastInformation:
    source: ContinuousObjectIdentity
    cast: CastSpellReceipt | None
    schema_version: int=1
    mana_spent_counts: SpellManaSpentCounts | None = None

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version not in (1, 2)
                or not isinstance(self.source,ContinuousObjectIdentity)
                or not _text(self.source.object_id) or not _logical_identity(self.source.logical_object_id)
                or self.source.logical_object_id.rsplit('@',1)[0]!=self.source.object_id
                or self.cast is not None and not isinstance(self.cast,CastSpellReceipt)):
            raise ValueError('Entry information requires its original incarnation and an explicit cast/noncast fact')
        payment = self.mana_spent_counts
        if payment is not None and (
            self.schema_version != 2 or not isinstance(payment, SpellManaSpentCounts)
            or payment.object_id != self.source.object_id
            or not _logical_identity(payment.logical_object_id)
            or payment.logical_object_id.rsplit("@", 1)[0] != payment.object_id
            or self.cast is not None and payment.logical_object_id != self.cast.stack_logical_object_id
        ):
            raise ValueError("Entry payment requires its original resolving spell incarnation")

    def was_paid_with(self, color, *, source):
        if (type(color) is not str or len(color) != 1 or color not in MANA_TYPES
                or self.source != source):
            raise ValueError("A payment check requires the entering incarnation and an exact mana type")
        if self.cast is None:
            return False
        if self.schema_version != 2 or self.mana_spent_counts is None:
            raise ValueError("The entry lost the original spell's mana payment")
        return self.mana_spent_counts.amounts[MANA_TYPES.index(color)] > 0

    def was_cast_by(self,controller,*,source,origin=None):
        if not _text(controller) or not isinstance(source,ContinuousObjectIdentity) or source!=self.source:
            raise ValueError('A cast condition requires its controller and original entry incarnation')
        if origin not in (None,'hand'):raise ValueError('Only an explicit hand-origin restriction is represented')
        return self.cast is not None and self.cast.caster==controller and (
            origin is None or self.cast.origin==origin and self.cast.origin_owner==controller)

    def to_dict(self):
        value = {'schema_version':self.schema_version,'source':{'object_id':self.source.object_id,
            'logical_object_id':self.source.logical_object_id},'cast':self.cast.to_dict() if self.cast else None}
        if self.schema_version == 2:
            value["mana_spent_counts"] = self.mana_spent_counts.to_dict() if self.mana_spent_counts else None
        return value

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value, Mapping):
            raise ValueError("Entry cast information must be a mapping")
        fields = {"schema_version", "source", "cast"}
        if value.get("schema_version") == 2:
            fields.add("mana_spent_counts")
        if (set(value) != fields or not isinstance(value["source"], Mapping)
                or set(value["source"]) != {"object_id", "logical_object_id"}):
            raise ValueError("Entry cast information has a closed versioned wire shape")
        payment = value.get("mana_spent_counts")
        return cls(
            ContinuousObjectIdentity(**dict(value["source"])),
            CastSpellReceipt.from_dict(value["cast"]) if value["cast"] is not None else None,
            value["schema_version"],
            SpellManaSpentCounts.from_dict(payment) if payment is not None else None,
        )


def paid_white_entry_amount():
    return {"kind": PAID_WHITE_ENTRY_AMOUNT_KIND, "schema_version": 1}


def uses_paid_white_entry_amount(value):
    return isinstance(value, Mapping) and value.get("kind") == PAID_WHITE_ENTRY_AMOUNT_KIND


def validate_paid_white_entry_amount(value):
    if (not uses_paid_white_entry_amount(value) or set(value) != {"kind", "schema_version"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1):
        raise ValueError("Expected the original versioned white entry payment amount")


def original_entry_white_pairs(value, item):
    validate_paid_white_entry_amount(value)
    context = item.context
    info = EntryCastInformation.from_dict(context.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD))
    if (context.get("event") != "permanent.enter" or info.source.object_id != item.source_object_id
            or info.source.logical_object_id != context.get("card_object_identity")):
        raise ValueError("Paid white pairs lost their original committed entry identity")
    if info.mana_spent_counts is None:
        return 0
    # The occurrence owner has already matched the sealed spell receipt to its
    # exact departure. This read must not consult a current battlefield object.
    return info.mana_spent_counts.amounts[MANA_TYPES.index("W")] // 2
