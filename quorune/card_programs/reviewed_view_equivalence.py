from __future__ import annotations

"""Consolidated reviewed view equivalence rules for current typed programs."""

from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import replace
import hashlib
from typing import Any

from ..carddb import CardRecord
from ..fixed_token_production import historical_unnamed_token_view
from ..overload_model import (
    OVERLOAD_NORMAL,
    OVERLOAD_PAID,
    FixedManaOverloadSpec,
    overload_body_fingerprint,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.capabilities import CapabilityRegistry
from ..rules.linked_graveyard_aura import (
    LINKED_GRAVEYARD_AURA_ENTRY_TEMPLATE,
    LINKED_GRAVEYARD_AURA_SPELL_TEMPLATE,
    linked_graveyard_aura_entry_effect,
    linked_graveyard_aura_prepare_effect,
    linked_graveyard_aura_spell_handler,
    linked_graveyard_aura_spell_target,
)
from ..semantic_runtime.token_replacements import GenericAdditionalTokenReplacementHandler
from ..semantics import SemanticProgram
from ..targets import target_plan
from .admission import CompleteCardProgramAdmission

_LEGACY_LINK = "animate_dead_creature"


# --- linked_graveyard_aura_equivalence ---

def _reviewed_component_is_equivalent(old, fresh):
    if (old.oracle_id != fresh.oracle_id or old.trust_level != "trusted" or old.requires_arbiter
            or old.provenance.get("review_status") != "reviewed"
            or not fresh.provenance.get("source_oracle_hash") or not fresh.provenance.get("source_rulings_hash")
            or any(old.provenance.get(key) != fresh.provenance[key]
                   for key in ("source_oracle_hash", "source_rulings_hash"))
            or any(getattr(old, field) != getattr(fresh, field) for field in (
                "active_zone", "event", "destination", "cost_schema", "event_condition", "trigger_limit",
                "semantic_schema_version",
            ))):
        return False
    effects = tuple(map(FrozenMap, old.effects))
    if fresh.provenance.get("template_id") == LINKED_GRAVEYARD_AURA_SPELL_TEMPLATE:
        return (
            old.ability_id == "spell:front"
            and tuple(map(FrozenMap, old.handlers)) == (FrozenMap(linked_graveyard_aura_spell_handler(link=_LEGACY_LINK)),)
            and FrozenMap(old.target_schema or {}) == FrozenMap(linked_graveyard_aura_spell_target())
            and effects == (FrozenMap(linked_graveyard_aura_prepare_effect()),)
        )
    return (
        old.ability_id == "trigger:enter" and old.target_schema is None and not old.handlers
        and effects == (FrozenMap(linked_graveyard_aura_entry_effect(
            link=_LEGACY_LINK, event_code="animate_dead.reanimate",
        )),)
    )


def shadowed_reviewed_linked_graveyard_aura_keys(generated, reviewed, *, capability_registry, capability_profile):
    from .binding import bind_semantic_program_runtime

    if capability_registry is None:
        return set()
    expected = {LINKED_GRAVEYARD_AURA_SPELL_TEMPLATE, LINKED_GRAVEYARD_AURA_ENTRY_TEMPLATE}
    candidates = [program for program in generated if program.provenance.get("template_id") in expected]
    if (len(candidates) != 2 or {row.provenance.get("template_id") for row in candidates} != expected
            or any(row.trust_level != "trusted" or not bind_semantic_program_runtime(
                row, capability_registry=capability_registry, profile=capability_profile,
            )["strict"] for row in candidates)):
        return set()
    return {old.key for old in reviewed if any(_reviewed_component_is_equivalent(old, fresh) for fresh in candidates)}


# --- empty_permanent_equivalence ---

def shadowed_reviewed_empty_permanent_keys(
    record: CardRecord,
    generated_programs: Iterable[SemanticProgram],
    reviewed_programs: Iterable[SemanticProgram],
    *,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    oracle_ir=None,
) -> set[str]:
    if (capability_registry is None or record.layout!='normal' or record.faces
            or record.is_land or not record.is_permanent_spell):return set()
    source_views=tuple(p for p in reviewed_programs if p.oracle_id==record.oracle_id)
    reviewed=[p for p in source_views
        if p.trust_level=='trusted'
        and not str(p.provenance.get('authored_by','')).startswith('oracle-ir-v')
        and p.ability_id=='spell:front' and p.active_zone=='stack' and p.event=='resolve'
        and p.destination=='battlefield' and not p.requires_arbiter
        and not p.effects and not p.handlers and p.target_schema is None
        and p.cost_schema is None and p.event_condition is None and p.trigger_limit is None]
    generated=tuple(generated_programs)
    if not reviewed or not generated:return set()
    if oracle_ir is None:
        from ..oracle_ir import compile_oracle_card
        oracle_ir=compile_oracle_card(record,capability_registry=capability_registry,capability_profile=capability_profile)
    oracle_hash=hashlib.sha256(record.oracle_text.encode('utf-8')).hexdigest()
    if (oracle_ir.oracle_id!=record.oracle_id or oracle_ir.oracle_hash!=oracle_hash
            or not CompleteCardProgramAdmission.from_oracle_ir(oracle_ir).admitted):return set()
    from .binding import bind_semantic_program_runtime
    ruling_hashes=set()
    for current in generated:
        if (current.oracle_id!=record.oracle_id or current.trust_level!='trusted'
                or current.requires_arbiter
                or not str(current.provenance.get('authored_by','')).startswith('oracle-ir-v')
                or current.provenance.get('source_oracle_hash')!=oracle_hash
                or not current.provenance.get('source_rulings_hash')):return set()
        if not bind_semantic_program_runtime(current,capability_registry=capability_registry,
                profile=capability_profile)['strict']:return set()
        ruling_hashes.add(current.provenance['source_rulings_hash'])
    if len(ruling_hashes)!=1:return set()
    if any(p.provenance.get('source_oracle_hash')!=oracle_hash
           or p.provenance.get('source_rulings_hash') not in ruling_hashes
           for p in source_views):return set()
    return {p.key for p in reviewed if p.provenance.get('source_oracle_hash')==oracle_hash
        and p.provenance.get('source_rulings_hash') in ruling_hashes}


# --- overload_view_equivalence ---

def _canonical_single_target(schema):
    plan=target_plan(schema)
    if len(plan.groups)!=1:return None
    group=plan.groups[0];all_types=set(group.types_all);none_types=set(group.types_none)
    for field in ('artifact','creature','land','enchantment'):
        value=getattr(group,field)
        if value is not None:
            (all_types if value else none_types).add(field)
    any_types=group.types_any
    if len(any_types)==1:all_types.update(any_types);any_types=()
    if group.permanent is not None and (group.permanent is not True or group.categories!=('permanent',)):return None
    return replace(group,artifact=None,creature=None,land=None,enchantment=None,permanent=None,
        types_all=tuple(sorted(all_types)),types_none=tuple(sorted(none_types)),types_any=any_types)


def shadowed_reviewed_overload_keys(record, generated, reviewed, *, capability_registry, capability_profile):
    if capability_registry is None:return set()
    from .binding import bind_semantic_program_runtime
    values=tuple(generated);shadowed=set()
    oracle_hash=hashlib.sha256(record.oracle_text.encode('utf-8')).hexdigest()
    def strict(p):return bind_semantic_program_runtime(p,capability_registry=capability_registry,profile=capability_profile)['strict']
    for normal in values:
        if (normal.oracle_id!=record.oracle_id or OVERLOAD_NORMAL not in normal.coverage
                or not isinstance(normal.cost_schema,Mapping) or set(normal.cost_schema)!={'overload'}):continue
        try:spec=FixedManaOverloadSpec.from_dict(normal.cost_schema['overload'])
        except (TypeError,ValueError):continue
        paid=next((p for p in values if p.ability_id==normal.ability_id+':overload' and OVERLOAD_PAID in p.coverage),None)
        if (paid is None or paid.oracle_id!=normal.oracle_id or paid.cost_schema!=normal.cost_schema
                or normal.trust_level!='trusted' or paid.trust_level!='trusted'
                or overload_body_fingerprint(normal.effects,normal.target_schema)!=spec.normal_fingerprint
                or overload_body_fingerprint(paid.effects,paid.target_schema)!=spec.overloaded_fingerprint
                or not strict(normal) or not strict(paid)):continue
        if (normal.provenance.get('source_oracle_hash')!=oracle_hash
                or not str(normal.provenance.get('authored_by','')).startswith('oracle-ir-v')
                or normal.provenance.get('authored_by')!=paid.provenance.get('authored_by')):continue
        if any(not normal.provenance.get(field) or normal.provenance[field]!=paid.provenance.get(field)
                for field in ('source_oracle_hash','source_rulings_hash')):continue
        for old in reviewed:
            if (old.key!=normal.key or old.oracle_id!=record.oracle_id or old.trust_level!='trusted' or old.requires_arbiter
                    or old.active_zone!=normal.active_zone or old.event!=normal.event or old.destination!=normal.destination
                    or old.effects!=normal.effects or old.handlers!=normal.handlers or old.event_condition!=normal.event_condition
                    or strict(old) or not isinstance(old.cost_schema,Mapping) or set(old.cost_schema)!={'alternate_costs'}):continue
            if any(old.provenance.get(field) and old.provenance[field]!=normal.provenance.get(field)
                    for field in ('source_oracle_hash','source_rulings_hash')):continue
            prices=old.cost_schema['alternate_costs']
            if not isinstance(prices,(list,tuple)) or len(prices)!=1:continue
            price=prices[0]
            if (not isinstance(price,Mapping) or set(price)!={'id','kind','label','requirements','target_schema','effects'}
                    or price['id']!='overload' or price['kind']!='overload' or type(price['label']) is not str
                    or price['effects']!=paid.effects or price['target_schema']!={'groups':[]}
                    or not isinstance(price['requirements'],Mapping) or set(price['requirements'])-set(spec.requirements)
                    or any(type(n) is not int or n<0 for n in price['requirements'].values())
                    or {k:price['requirements'].get(k,0) for k in spec.requirements}!=dict(spec.requirements)):continue
            try:
                previous=_canonical_single_target(old.target_schema);current=_canonical_single_target(normal.target_schema)
                equal=previous is not None and current is not None and previous==current
            except (ValueError,TypeError,KeyError):continue
            if equal:shadowed.add(old.key)
    return shadowed


# --- kicker_view_equivalence ---

def _schema(value):
    if not isinstance(value,dict):return None
    result=deepcopy(value)
    if result.pop('land',None) is False:
        if result.get('types_none') not in (None,['land']):return None
        result['types_none']=['land']
    if type(result.get('count')) is not int or not 1<=result['count']<=6:return None
    return result


def _effects(values):
    result=[]
    for raw in values:
        value=dict(raw)
        if value.get('op')=='exile':value['op']='exile_permanent'
        result.append(value)
    return result


def shadowed_reviewed_kicker_target_keys(record, generated_programs, reviewed_programs):
    from ..kicked_target_replacement_model import KICKED_TARGET_REPLACEMENT_CAPABILITY
    from ..rules.kicked_target_replacement_shapes import kicked_target_replacement_capabilities
    from ..kicker import KICKER_COST_HANDLER_ID,FixedManaKickerSpec
    reviewed={p.key:p for p in reviewed_programs};result=set()
    kicker=[]
    for p in generated_programs:
        for handler in p.handlers:
            if handler.get('handler_id')==KICKER_COST_HANDLER_ID:
                try:kicker.append(FixedManaKickerSpec.from_dict(handler['kicker']))
                except (TypeError,ValueError):pass
    if len(kicker)!=1:return result
    spec=kicker[0]
    for current in generated_programs:
        old=reviewed.get(current.key)
        if (old is None or current.oracle_id!=old.oracle_id or current.oracle_id!=record.oracle_id
                or current.trust_level!=old.trust_level or current.trust_level!='trusted'
                or not current.capability_closure or current.capability_closure.get('trusted') is not True
                or str(old.provenance.get('authored_by','')).startswith('oracle-ir-v')
                or any(not current.provenance.get(key) or current.provenance[key]!=old.provenance.get(key)
                    for key in ('source_oracle_hash','source_rulings_hash'))
                or any(getattr(current,key)!=getattr(old,key) for key in ('event','active_zone','destination','requires_arbiter','version'))
                or current.key!=old.key
                or current.event!='resolve' or current.active_zone!='stack' or current.event_condition is not None or old.event_condition is not None
                or current.handlers or old.handlers or current.cost_schema is not None
                or KICKED_TARGET_REPLACEMENT_CAPABILITY not in current.capability_dependencies):continue
        requirements=kicked_target_replacement_capabilities(effects=current.effects,target_schema=current.target_schema,mechanic_ids=current.coverage)
        if not requirements or not set(requirements)<=set(current.capability_dependencies):continue
        value=thaw_value(old.cost_schema)
        if not isinstance(value,dict) or set(value)!={'optional_costs'} or len(value['optional_costs'])!=1:continue
        option=value['optional_costs'][0]
        if (set(option)!={'id','kind','label','requirements','target_schema','effects'}
                or option['id']!='kicked' or option['kind']!='kicker' or option['label']!='Kicker '+spec.cost_text):continue
        if (not isinstance(option['requirements'],dict) or set(option['requirements'])-set(spec.mana_cost)
                or any(type(v) is not int or v<0 for v in option['requirements'].values())):continue
        mana={key:0 for key in spec.mana_cost};mana.update(option['requirements'])
        if mana!=dict(spec.mana_cost):continue
        wrapper=current.effects[0];binding=wrapper['target_binding']
        schemas=tuple(_schema(value) for value in (thaw_value(old.target_schema),thaw_value(binding['normal']),
            option['target_schema'],thaw_value(binding['kicked'])))
        if any(schema is None for schema in schemas):continue
        if (schemas[0]!=schemas[1] or schemas[2]!=schemas[3]
                or _effects(old.effects)!=_effects(wrapper['otherwise_effects'])
                or _effects(option['effects'])!=_effects(wrapper['effects'])):continue
        result.add(old.key)
    return result


# --- additional_token_equivalence ---

def _matches_reviewed_token(
    current: Mapping[str, Any], reviewed: Mapping[str, Any],
) -> bool:
    if current == reviewed:
        return True
    token = current["token"]  # The current handler has already passed validation.
    former = historical_unnamed_token_view(token["name"], token)
    if former is None:
        return False
    name, definition = former
    return {**current, "token": {**definition, "name": name}} == reviewed


def shadowed_reviewed_additional_token_keys(
    record: CardRecord,
    generated_programs: Iterable[SemanticProgram],
    reviewed_programs: Iterable[SemanticProgram],
) -> set[str]:
    if record.faces or record.layout!='normal' or record.is_land:return set()
    generated=tuple(generated_programs);reviewed=tuple(reviewed_programs)
    shadowed=set();matched_sources=set()
    handler=GenericAdditionalTokenReplacementHandler()
    fields=('semantic_schema_version','active_zone','event','destination','effects',
            'target_schema','cost_schema','event_condition','trigger_limit','requires_arbiter')
    for current in generated:
        if (current.oracle_id!=record.oracle_id or current.trust_level!='trusted'
                or not current.capability_closure or current.capability_closure.get('trusted') is not True
                or current.capability_closure.get('blockers')!=[]
                or 'token.creation.additional_replacement' not in current.capability_dependencies
                or current.active_zone!='battlefield' or current.event!='token.create'
                or current.requires_arbiter or current.effects or current.target_schema is not None
                or current.cost_schema is not None or current.event_condition is not None
                or current.trigger_limit is not None or len(current.handlers)!=1
                or current.handlers[0].get('handler_id')!=handler.handler_id):
            continue
        handler.validate(current.handlers[0])
        for old in reviewed:
            if (old.oracle_id!=record.oracle_id or old.trust_level!='trusted'
                    or str(old.provenance.get('authored_by','')).startswith('oracle-ir-v')
                    or any(getattr(old,field)!=getattr(current,field) for field in fields)
                    or len(old.handlers)!=1
                    or not _matches_reviewed_token(current.handlers[0], old.handlers[0])):
                continue
            if all(current.provenance.get(key)
                   and current.provenance[key]==old.provenance.get(key)
                   for key in ('source_oracle_hash','source_rulings_hash')):
                shadowed.add(old.key)
                matched_sources.add((old.provenance['source_oracle_hash'],old.provenance['source_rulings_hash']))
    # A source-identical empty compatibility cast has no extra result beyond
    # the existing normal permanent card-form owner. Keep all nonempty views.
    if matched_sources and record.is_permanent_spell and all(
            p.trust_level=='trusted' and not p.requires_arbiter for p in generated):
        for old in reviewed:
            if (old.oracle_id==record.oracle_id and old.trust_level=='trusted'
                    and not str(old.provenance.get('authored_by','')).startswith('oracle-ir-v')
                    and old.ability_id=='spell:front' and old.active_zone=='stack'
                    and old.event=='resolve' and old.destination=='battlefield'
                    and not old.requires_arbiter and not old.effects and not old.handlers
                    and old.target_schema is None and old.cost_schema is None
                    and old.event_condition is None and old.trigger_limit is None
                    and (old.provenance.get('source_oracle_hash'),old.provenance.get('source_rulings_hash')) in matched_sources):
                shadowed.add(old.key)
    return shadowed


__all__ = [
    "shadowed_reviewed_linked_graveyard_aura_keys",
    "shadowed_reviewed_empty_permanent_keys",
    "shadowed_reviewed_overload_keys",
    "shadowed_reviewed_kicker_target_keys",
    "shadowed_reviewed_additional_token_keys",
]
