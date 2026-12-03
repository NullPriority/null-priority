from __future__ import annotations

"""Closed live player and attached-recipient quantities for static modifiers."""

from . import regex_working_set as re
from dataclasses import replace
from ..characteristic_fragments import (CharacteristicQuantitySpec,CharacteristicQuantityScope as Scope,
    CharacteristicQuantityReduction as Reduction)
from ..object_predicate import ObjectQuerySpec
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .collection_quantity_templates import recipient_attachment_quantity


def source_modifier_quantity(text):
    text=' '.join(text.strip().rstrip('.').split())
    if text.casefold()=='your life total':
        return CharacteristicQuantitySpec(Scope.CONTROLLER_LIFE_TOTAL,schema_version=4)
    if text.casefold() == "opponent whose life total is less than half their starting life total":
        return CharacteristicQuantitySpec(Scope.OPPONENTS_BELOW_HALF_STARTING_LIFE, schema_version=4)
    if re.fullmatch(r'poison counters? your opponents have',text,re.I):
        return CharacteristicQuantitySpec(Scope.OPPONENT_POISON_COUNTERS,schema_version=4)
    if re.fullmatch(r'Auras? and Equipment attached to (?:it|this creature)',text,re.I):
        return CharacteristicQuantitySpec(Scope.ATTACHED_TO_SOURCE,
            query=ObjectQuerySpec(zones=('battlefield',),types_any=('artifact','enchantment'),
                subtypes_any=('aura','equipment')),schema_version=2)
    return None


def attached_object_quantity(text):
    text=' '.join(text.strip().rstrip('.').split()).casefold()
    reduction = {"of its colors": Reduction.DISTINCT_COLORS, "its mana value": Reduction.MAXIMUM_MANA_VALUE,
                 "counter on it": Reduction.TOTAL_COUNTERS}.get(text)
    return CharacteristicQuantitySpec(Scope.ATTACHED_OBJECT,schema_version=4,reduction=reduction) if reduction is not None else None


def _explicit_source_attachment_quantity(text: str, *, source_name: str | None) -> CharacteristicQuantitySpec | None:
    match = re.fullmatch(r"(?P<objects>.+?) attached to (?P<reference>.+)", text, re.I)
    if match is None:
        return None
    reference = match["reference"]
    if not source_self_permanent_type(reference) and not (source_name and SourceReferenceSpec(source_name).matches(reference)):
        return None
    quantity = recipient_attachment_quantity(f"{match['objects']} attached to it")
    return replace(quantity, scope=Scope.ATTACHED_TO_SOURCE) if quantity is not None else None


def _controlled_count_base_stats(text):
    from .public_state_queries import fixed_characteristic_battlefield_query_subject
    from ..semantic_runtime.controlled_count_base_stats import ControlledCountBaseStatsHandler

    match = re.fullmatch(
        r"(?P<subject>.+?) have base power and toughness each equal to the number of (?P<counted>.+?)\.",
        text.strip(), re.I,
    )
    if match is None:
        return None
    parsed = tuple(fixed_characteristic_battlefield_query_subject(match[name]) for name in ("subject", "counted"))
    if any(cohort is None or cohort[0] != "source_controller" or cohort[2] for cohort in parsed):
        return None
    predicate, counted = (cohort[1] for cohort in parsed)
    handler = ControlledCountBaseStatsHandler()
    descriptor = {
        "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
        "predicate": predicate.to_dict(),
        "quantity": CharacteristicQuantitySpec(Scope.CONTROLLER_ZONE, query=counted).to_dict(),
    }
    try:
        handler.validate(descriptor)
    except (TypeError, ValueError):
        return None
    return "static-controlled-count-base-stats-v1", descriptor, handler.capability_dependencies


def quantified_public_modifier_handler(text, *, source_name: str | None = None):
    base_stats = _controlled_count_base_stats(text)
    if base_stats is not None:
        return base_stats
    from .public_state_queries import fixed_characteristic_battlefield_query_subject
    from .query_characteristic_templates import query_characteristic_quantity,query_characteristic_value
    from .continuous_templates import fixed_query_keyword_grant_handler
    from .creature_subtypes import canonical_creature_subtype_surface
    from ..semantic_runtime.quantified_anthems import (
        QuantifiedAnthemHandler, QUANTIFIED_ANTHEM_HANDLER, QUANTIFIED_ANTHEM_CAPABILITY,
        RECIPIENT_ATTACK_ANTHEM_CAPABILITY, recipient_attack_anthem_descriptor,
        controlled_dual_zone_subtype_quantity, dual_zone_subtype_anthem_dependencies,
    )
    if " ".join(text.split()).casefold() == "each creature you control gets +1/+0 for each time it has attacked this turn.":
        return ("continuous-recipient-attack-anthem-v1", (recipient_attack_anthem_descriptor(),),
                (*QuantifiedAnthemHandler().capability_dependencies, RECIPIENT_ATTACK_ANTHEM_CAPABILITY))
    fixed=re.fullmatch(r'(?P<subject>.+?) gets? (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) for each '
        r'(?P<quantity>.+?)(?: and ha(?:ve|s) (?P<abilities>.+?))?\.',text.strip(),re.I)
    variable=re.fullmatch(r'(?P<subject>.+?) gets? (?P<power>[+-](?:X|0))/(?P<toughness>[+-](?:X|0)), '
        r'where X is (?P<quantity>.+?)\.',text.strip(),re.I)
    match=fixed or variable
    if match is None:return None
    if match['subject'].casefold() in {'this creature','equipped creature','enchanted creature','enchanted permanent','fortified land'}:
        return None
    subject=fixed_characteristic_battlefield_query_subject(match['subject'])
    if subject is None:return None
    relation,predicate,exclude_source=subject
    if (predicate.state_predicate is not None and predicate.state_predicate.attacking is True
            and not predicate.types_all and predicate.subtypes_all):
        predicate = replace(predicate, types_all=("creature",))
    phrase=match['quantity'];exclude_recipient=False
    other=re.fullmatch(r'other (?P<subtype>[A-Za-z]+) on the battlefield',phrase,re.I)
    dual = None if fixed is None else re.fullmatch(
        r"(?P<controlled>[a-z]+) you control and each (?P<buried>[a-z]+) card in your graveyard",
        phrase, re.I,
    )
    if dual is not None:
        subtype = canonical_creature_subtype_surface(dual["controlled"])
        if subtype is None or subtype != canonical_creature_subtype_surface(dual["buried"]):
            return None
        quantity = controlled_dual_zone_subtype_quantity(subtype)
    elif other is not None:
        subtype=canonical_creature_subtype_surface(other['subtype'])
        if subtype is None:return None
        quantity=CharacteristicQuantitySpec(Scope.ALL_ZONES,
            query=ObjectQuerySpec(zones=('battlefield',),subtypes_all=(subtype,)),schema_version=2)
        exclude_recipient=True
    elif variable is not None:
        quantity=query_characteristic_value(phrase,source_name='source')
    else:
        quantity = _explicit_source_attachment_quantity(phrase, source_name=source_name)
        if quantity is None:
            quantity = query_characteristic_quantity(phrase, source_name='source', definition_extensions=True)
    if quantity is None:return None
    coefficient=lambda value:0 if value.endswith('0') else -1 if value.startswith('-') else 1
    power=coefficient(match['power']) if variable is not None else int(match['power'])
    toughness=coefficient(match['toughness']) if variable is not None else int(match['toughness'])
    descriptor={'handler_id':QUANTIFIED_ANTHEM_HANDLER,'schema_version':1,'event':'characteristics.evaluate',
        'condition':{'target_controller':relation,'predicate':predicate.to_dict(),'exclude_source':exclude_source},
        'modifier':{'power':power,'toughness':toughness,'quantity':quantity.to_dict(),'exclude_recipient':exclude_recipient}}
    try:QuantifiedAnthemHandler().validate(descriptor)
    except (TypeError,ValueError):return None
    descriptors=[descriptor]
    capabilities={'continuous.power_toughness.fixed_anthem',QUANTIFIED_ANTHEM_CAPABILITY,
                  *dual_zone_subtype_anthem_dependencies(descriptor)}
    abilities=match.groupdict().get('abilities')
    if abilities:
        keyword=fixed_query_keyword_grant_handler(f"{match['subject']} have {abilities}.")
        if keyword is None:return None
        descriptors.append(keyword[1]);capabilities.update(keyword[2])
    return 'continuous-public-query-anthem-v1',tuple(descriptors),tuple(sorted(capabilities))
