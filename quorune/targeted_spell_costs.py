from __future__ import annotations

"""Typed static spell costs that inspect the announced target set."""

from collections.abc import Mapping
from dataclasses import dataclass,replace
from enum import StrEnum
from .replacement.immutable import FrozenMap,thaw_value
from .object_predicate import ObjectQuerySpec
from .stack_spell_targeting import StackSpellTargetPredicate, stack_spell_target_predicate
from .target_cost_subject import TargetCostSubjectSpec

TARGETED_SPELL_COST_CAPABILITY='casting.cost.targeted_fixed_generic'
TARGETED_SPELL_COST_HANDLER='modification.cast-cost.targeted-fixed.v1'
TARGETED_SPELL_COST_EVENT='cast.cost.modify'
SELF_TARGET_REDUCTION_CAPABILITY='casting.cost.self_target_generic_reduction'
BATTLEFIELD_TARGET_REDUCTION_CAPABILITY='casting.cost.battlefield_target_generic_reduction'
PUBLIC_TARGET_COST_CAPABILITY='casting.cost.public_target_subject'
DISTINCT_TARGET_COST_CAPABILITY='casting.cost.distinct_target_generic'
TARGETED_SPELL_LIFE_COST_CAPABILITY = 'casting.cost.targeted_fixed_life'


class TargetedCostSubject(StrEnum):
    SOURCE='source'
    CONTROLLED_COMMANDER='controlled_commander'
    SPELL_TARGET='spell_target'
    PUBLIC_TARGET='public_target'
    DISTINCT_TARGETS='distinct_targets'


@dataclass(frozen=True,slots=True)
class TargetedSpellCostSpec:
    subject: TargetedCostSubject
    generic: int
    schema_version: int=1
    target_schema: FrozenMap | None=None
    caster_relation: str | None=None
    target_subject: TargetCostSubjectSpec | None=None
    spell_predicate: ObjectQuerySpec | None=None
    counted_targets: str | None=None
    life: int = 0
    mana_reduction: FrozenMap | None = None

    def __post_init__(self):
        if not isinstance(self.subject,TargetedCostSubject):raise ValueError('Target-dependent spell cost subject must be typed')
        if type(self.generic) is not int or type(self.schema_version) is not int:raise ValueError('Target-dependent cost requires exact integers')
        if self.schema_version == 7:
            _validate_colored_self_target_reduction(self)
            return
        if self.mana_reduction is not None:
            raise ValueError('Historical target cost schemas reserve mana_reduction')
        if self.schema_version == 6:
            if (self.subject is not TargetedCostSubject.SOURCE or self.generic != 0
                    or type(self.life) is not int or self.life != 3
                    or any(value is not None for value in (self.target_schema, self.caster_relation,
                        self.target_subject, self.spell_predicate, self.counted_targets))):
                raise ValueError("Fixed targeted life cost requires the exact source and life price")
            return
        if type(self.life) is not int or self.life != 0:
            raise ValueError("Historical target cost schemas reserve the life field")
        if self.schema_version == 5:
            _validate_distinct_target_cost(self)
            return
        if self.counted_targets is not None:
            raise ValueError('Historical target modifiers reserve the counted-target field')
        if self.schema_version == 4:
            _validate_public_target_cost(self)
            return
        if self.target_subject is not None or self.spell_predicate is not None:
            raise ValueError('Historical target cost schemas reserve public subject fields')
        if self.schema_version == 3:
            if self.generic >= 0 or self.caster_relation not in {'any', 'source_controller', 'source_opponents'}:
                raise ValueError('Battlefield target reduction requires a negative fixed adjustment and typed caster relation')
            if self.subject is TargetedCostSubject.SOURCE:
                if self.target_schema is not None:
                    raise ValueError('Source target reduction cannot carry a different target predicate')
            elif self.subject is TargetedCostSubject.SPELL_TARGET:
                expected = {'zones': ['battlefield'], 'categories': ['permanent'], 'types_any': ['creature'], 'count': 1}
                if (self.caster_relation != 'source_controller' or not isinstance(self.target_schema, FrozenMap)
                        or type(self.target_schema.get('count')) is not int or thaw_value(self.target_schema) != expected):
                    raise ValueError('Global target reduction requires its closed current-creature predicate')
            else:
                raise ValueError('Battlefield target reduction has an unrepresented subject')
            return
        if self.caster_relation is not None:
            raise ValueError('Historical target cost schemas retain their implicit caster relation')
        if self.subject is TargetedCostSubject.SPELL_TARGET:
            if self.schema_version!=2 or self.generic>=0 or not isinstance(self.target_schema,FrozenMap):
                raise ValueError('Self target reduction requires its version-two sealed predicate and negative adjustment')
            schema=thaw_value(self.target_schema)
            if schema.get('predicate') == StackSpellTargetPredicate.STACK_CONTROLLED_POWER_SEVEN.value:
                stack_spell_target_predicate(schema)
                return
            allowed={'zones','categories','count','types_any','types_all','types_none','subtypes_any','subtypes_none',
                'supertypes_any','supertypes_none','keywords_all','keywords_none','colors_any','colors_none','colorless',
                'color_count_min','color_count_equal','mana_value','mana_value_min','mana_value_max','numeric_characteristic',
                'state_predicate','controller_relation','source_exclusion','token','commander','combat_state','damage_history'}
            domain=(schema.get('zones'),schema.get('categories'))
            if (set(schema)-allowed or domain not in ((['battlefield'],['permanent']),(['graveyard'],['card']),(['stack'],['spell']))
                    or type(schema.get('count')) is not int or schema['count']!=1):
                raise ValueError('Self target reduction requires one public permanent, graveyard card or spell predicate')
            # The rules-owned target authority validates the sealed leaf fields
            # at component admission; this domain value owns its outer contract.
        elif (self.schema_version!=1 or self.target_schema is not None or self.generic<1
                or self.subject not in {TargetedCostSubject.SOURCE,TargetedCostSubject.CONTROLLED_COMMANDER}):
            raise ValueError('Historical target-dependent cost requires a positive fixed generic increase')

    def to_dict(self):
        if self.schema_version == 7:
            return {'schema_version': 7, 'subject': self.subject.value,
                'target_schema': thaw_value(self.target_schema),
                'mana_reduction': thaw_value(self.mana_reduction)}
        if self.schema_version == 6:
            return {"schema_version": 6, "subject": self.subject.value, "life": self.life}
        if self.schema_version == 5:
            return {'schema_version':5,'subject':self.subject.value,'generic':self.generic,
                'caster_relation':self.caster_relation,'spell_predicate':self.spell_predicate.to_dict(),
                'counted_targets':self.counted_targets}
        if self.schema_version == 4:
            return {'schema_version':4,'subject':self.subject.value,'generic':self.generic,
                'caster_relation':self.caster_relation,'target_subject':self.target_subject.to_dict(),
                'spell_predicate':self.spell_predicate.to_dict()}
        return {'schema_version':self.schema_version,'subject':self.subject.value,'generic':self.generic,
            **({'target_schema':thaw_value(self.target_schema)} if self.schema_version in {2, 3} else {}),
            **({'caster_relation':self.caster_relation} if self.schema_version==3 else {})}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping):raise ValueError('Target-dependent spell cost requires an object')
        if type(value.get('schema_version')) is int and value['schema_version'] == 7:
            if set(value) != {'schema_version', 'subject', 'target_schema', 'mana_reduction'}:
                raise ValueError('Colored self-target reductions have a closed schema')
            if not isinstance(value['target_schema'], Mapping) or not isinstance(value['mana_reduction'], Mapping):
                raise ValueError('Colored self-target reduction requires closed mappings')
            return cls(TargetedCostSubject(value['subject']), 0, 7,
                target_schema=FrozenMap(value['target_schema']),
                mana_reduction=FrozenMap(value['mana_reduction']))
        if type(value.get("schema_version")) is int and value["schema_version"] == 6:
            if set(value) != {"schema_version", "subject", "life"}:
                raise ValueError("Targeted life costs have a closed schema")
            return cls(TargetedCostSubject(value["subject"]), 0, 6, life=value["life"])
        if type(value.get('schema_version')) is int and value['schema_version']==5:
            if set(value)!={'schema_version','subject','generic','caster_relation','spell_predicate','counted_targets'}:
                raise ValueError('Distinct-target spell costs have a closed schema')
            return cls(TargetedCostSubject(value['subject']),value['generic'],5,caster_relation=value['caster_relation'],
                spell_predicate=ObjectQuerySpec.from_dict(value['spell_predicate']),counted_targets=value['counted_targets'])
        if type(value.get('schema_version')) is int and value['schema_version']==4:
            if set(value)!={'schema_version','subject','generic','caster_relation','target_subject','spell_predicate'}:
                raise ValueError('Public target spell costs have a closed schema')
            return cls(TargetedCostSubject(value['subject']),value['generic'],4,caster_relation=value['caster_relation'],
                target_subject=TargetCostSubjectSpec.from_dict(value['target_subject']),
                spell_predicate=ObjectQuerySpec.from_dict(value['spell_predicate']))
        version=value.get('schema_version');expected={'schema_version','subject','generic'}|({'target_schema'} if version in {2,3} else set())|({'caster_relation'} if version==3 else set())
        if set(value)!=expected or type(version) is not int or version not in (1,2,3):raise ValueError('Target-dependent spell cost fields are closed')
        if version==2 and not isinstance(value['target_schema'],Mapping):raise ValueError('Self target reduction predicate requires an object')
        if version==3 and value['target_schema'] is not None and not isinstance(value['target_schema'],Mapping):raise ValueError('Battlefield target predicate requires a closed object or null')
        return cls(TargetedCostSubject(value['subject']),value['generic'],version,
            FrozenMap(value['target_schema']) if version in {2,3} and value['target_schema'] is not None else None,
            value['caster_relation'] if version==3 else None)


def _validate_colored_self_target_reduction(spec):
    if (spec.subject is not TargetedCostSubject.SPELL_TARGET or spec.generic != 0 or spec.life != 0
            or spec.caster_relation is not None or spec.target_subject is not None
            or spec.spell_predicate is not None or spec.counted_targets is not None
            or not isinstance(spec.target_schema, FrozenMap)
            or not isinstance(spec.mana_reduction, FrozenMap) or not spec.mana_reduction):
        raise ValueError('Colored self-target reduction requires exact target_schema and mana_reduction')
    allowed_symbols = {'GENERIC', 'W', 'U', 'B', 'R', 'G', 'C'}
    for k, v in spec.mana_reduction.items():
        if k not in allowed_symbols or type(v) is not int or v < 1:
            raise ValueError('Colored self-target reduction map must use positive mana counts')
    schema = thaw_value(spec.target_schema)
    if (schema.get('zones'), schema.get('categories')) != (['stack'], ['spell']) or schema.get('count') != 1:
        raise ValueError('Colored self-target reduction requires one stack spell predicate')


def _validate_public_target_cost(spec):
    if (spec.subject is not TargetedCostSubject.PUBLIC_TARGET or not spec.generic
            or type(spec.caster_relation) is not str or spec.caster_relation not in {'any','source_controller','source_opponents'}
            or spec.target_schema is not None or not isinstance(spec.target_subject,TargetCostSubjectSpec)
            or not isinstance(spec.spell_predicate,ObjectQuerySpec) or spec.spell_predicate.zones):
        raise ValueError('Public target spell cost requires its fixed typed source, spell and target roles')
    TargetCostSubjectSpec('query',replace(spec.spell_predicate,zones=('battlefield',)))


def _validate_distinct_target_cost(spec):
    if (spec.subject is not TargetedCostSubject.DISTINCT_TARGETS or not spec.generic
            or type(spec.counted_targets) is not str or spec.counted_targets not in {'all','creatures'}
            or type(spec.caster_relation) is not str or spec.caster_relation not in {'any','source_controller','source_opponents'}
            or spec.target_schema is not None or spec.target_subject is not None
            or not isinstance(spec.spell_predicate,ObjectQuerySpec) or spec.spell_predicate.zones):
        raise ValueError('Distinct-target modifier requires fixed caster, spell and counting roles')
    TargetCostSubjectSpec('query',replace(spec.spell_predicate,zones=('battlefield',)))


def is_granted_source_tax(spec):
    """The represented static grant protects its receiver from opponent spells."""
    if not isinstance(spec,TargetedSpellCostSpec) or spec.generic < 1:
        return False
    return (spec.schema_version == 1 and spec.subject is TargetedCostSubject.SOURCE
        or spec.schema_version == 4 and spec.subject is TargetedCostSubject.PUBLIC_TARGET
        and spec.target_subject.relation == 'source' and spec.spell_predicate == ObjectQuerySpec()
        and spec.caster_relation == 'source_opponents')


@dataclass(frozen=True,slots=True)
class TargetedSpellCostSource:
    source_ref: str
    source_identity: str
    controller: str
    component_id: str
    spec: TargetedSpellCostSpec
    eligible_target_refs: tuple[str,...]

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.source_ref,self.source_identity,self.controller,self.component_id))
                or not isinstance(self.spec,TargetedSpellCostSpec) or type(self.eligible_target_refs) is not tuple
                or any(type(ref) is not str or not ref for ref in self.eligible_target_refs)
                or len(set(self.eligible_target_refs))!=len(self.eligible_target_refs)):
            raise ValueError('Target-dependent cost source requires captured public identities')

    def matches_target(self,ref):
        return self.spec.schema_version==5 and self.spec.counted_targets=='all' or ref in self.eligible_target_refs

    def adjustment(self,targets):
        count=sum(self.matches_target(ref) for ref in set(targets))
        return self.spec.generic * (count if self.spec.schema_version==5 else bool(count))

    def life_payment(self, targets):
        return self.spec.life if self.source_ref in targets else 0

    def applies(self,targets):
        if self.spec.schema_version == 7:
            return any(self.matches_target(ref) for ref in set(targets))
        return bool(self.adjustment(targets) or self.life_payment(targets))

    def mana_reduction_map(self, targets):
        if self.spec.schema_version == 7 and self.applies(targets):
            return dict(thaw_value(self.spec.mana_reduction))
        return {}


def validate_targeted_spell_cost_fact(value):
    if not isinstance(value,Mapping):raise ValueError('Target-dependent spell cost fact requires an object')
    version=value.get('schema_version')
    expected = {'schema_version', 'generic', 'sources'}
    if version in (2, 3, 4, 5):
        expected.add('generic_reduction')
    if version == 4:
        expected.add('life')
    if version == 5:
        expected.add('mana_reduction')
    if (set(value)!=expected or type(version) is not int or version not in (1,2,3,4,5)
            or type(value['generic']) is not int or value['generic']<0 or not isinstance(value['sources'],(list,tuple))):
        raise ValueError('Target-dependent spell cost fact fields are closed')
    if version in {2,3,4,5} and (type(value['generic_reduction']) is not int or value['generic_reduction']<0):raise ValueError('Target-dependent reduction must be nonnegative')
    if version == 4 and (type(value["life"]) is not int or value["life"] <= 0):
        raise ValueError("Target-dependent life payment requires a positive integral cost")
    components=set();total=0;reduction=0
    life = 0
    mana_total: dict[str, int] = {}
    row_fields = {'component_id', 'source_ref', 'source_identity', 'controller', 'generic'}
    if version == 4:
        row_fields.add('life')
    if version == 5:
        row_fields.add('mana_reduction')
    for source in value['sources']:
        if (not isinstance(source,Mapping) or set(source)!=row_fields
                or any(type(source[key]) is not str or not source[key] for key in ('component_id','source_ref','source_identity','controller'))
                or type(source['generic']) is not int or source['component_id'] in components
                or (source['generic'] < 1 if version == 1 else version not in {4, 5} and source['generic'] == 0)):
            raise ValueError('Target-dependent spell cost repeats or loses its captured source')
        if version == 4:
            cost = source["life"]
            if type(cost) is not int or cost not in (0, 3) or bool(cost) == bool(source["generic"]):
                raise ValueError("A targeted source must contribute its exact mana or life price")
            life += cost
        if version == 5:
            mr = source['mana_reduction']
            if not isinstance(mr, Mapping):
                raise ValueError('Target-dependent mana_reduction must be a mapping')
            for mk, mv in mr.items():
                if mk not in {'GENERIC', 'W', 'U', 'B', 'R', 'G', 'C'} or type(mv) is not int or mv < 1:
                    raise ValueError('Target-dependent mana_reduction has invalid entry')
                mana_total[mk] = mana_total.get(mk, 0) + mv
        components.add(source['component_id']);total+=max(0,source['generic']);reduction+=max(0,-source['generic'])
    if (value['generic'] != total or version in {2, 3, 4, 5} and value['generic_reduction'] != reduction
            or version == 4 and value['life'] != life
            or version == 5 and dict(value['mana_reduction']) != mana_total):
        raise ValueError('Target-dependent spell cost differs from its source total')
    return total


def targeted_spell_life_payment(option):
    fact = option.get("targeted_cost")
    if not isinstance(fact, Mapping) or fact.get("schema_version") != 4:
        return 0
    validate_targeted_spell_cost_fact(fact)
    return fact["life"]


def self_target_reduction_runtime_dependencies(program):
    required=()
    for descriptor in program.handlers:
        if descriptor.get('handler_id')!=TARGETED_SPELL_COST_HANDLER:continue
        spec=TargetedSpellCostSpec.from_dict(descriptor.get('modifier'))
        if spec.schema_version == 6:
            if program.active_zone != 'battlefield' or program.event != TARGETED_SPELL_COST_EVENT:
                raise ValueError('Targeted life payment requires a current battlefield cost source')
            required = tuple(sorted({*required,TARGETED_SPELL_LIFE_COST_CAPABILITY,TARGETED_SPELL_COST_CAPABILITY}))
            continue
        if spec.schema_version==5:
            if program.active_zone!='battlefield' or program.event!=TARGETED_SPELL_COST_EVENT:
                raise ValueError('Distinct-target spell cost requires current battlefield source activity')
            required=tuple(sorted({*required,DISTINCT_TARGET_COST_CAPABILITY,TARGETED_SPELL_COST_CAPABILITY}))
            continue
        if spec.schema_version==4:
            if program.active_zone!='battlefield' or program.event!=TARGETED_SPELL_COST_EVENT:
                raise ValueError('Public target spell cost requires current battlefield source activity')
            required=tuple(sorted({*required,PUBLIC_TARGET_COST_CAPABILITY,TARGETED_SPELL_COST_CAPABILITY}))
            continue
        if spec.schema_version==3:
            if program.active_zone!='battlefield' or program.event!=TARGETED_SPELL_COST_EVENT:
                raise ValueError('Battlefield target reduction requires its current source activity contract')
            required=tuple(sorted({*required,BATTLEFIELD_TARGET_REDUCTION_CAPABILITY,TARGETED_SPELL_COST_CAPABILITY}))
            continue
        if spec.subject is not TargetedCostSubject.SPELL_TARGET:continue
        if program.active_zone!='all' or program.event!=TARGETED_SPELL_COST_EVENT or 'self_cast_cost_reduction' not in program.coverage:
            raise ValueError('Self target reduction requires its source-face cost contract')
        required=tuple(sorted({*required,SELF_TARGET_REDUCTION_CAPABILITY,TARGETED_SPELL_COST_CAPABILITY}))
    return required
