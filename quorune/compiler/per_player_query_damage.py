"""Complete self-source damage clauses with one public count for each player."""
from . import regex_working_set as re
from .query_characteristic_templates import query_characteristic_quantity
from ..query_effect_amount_model import PublicQueryAmountSpec
from ..fixed_damage_set_model import PlayerDamageRelation
from ..per_player_query_damage_model import PerPlayerQueryDamageSpec,PER_PLAYER_QUERY_DAMAGE_MECHANIC
from ..rules.source_references import SourceReferenceSpec


def per_player_query_damage_template(text,*,source_name,compile_fixed):
    match=re.fullmatch(r'(?P<source>.+?) deals damage to each (?P<players>player|opponent) equal to '
        r'(?P<twice>twice )?the number of (?P<objects>.+?) (?:they control|that player controls)\.',text.strip(),re.I)
    if match is None or not SourceReferenceSpec(source_name).matches(match['source']):return None
    quantity=query_characteristic_quantity(match['objects']+' you control',source_name=source_name)
    if quantity is None:return None
    relation=PlayerDamageRelation.ALL if match['players'].casefold()=='player' else PlayerDamageRelation.OPPONENTS
    try:spec=PerPlayerQueryDamageSpec(PublicQueryAmountSpec(quantity,2 if match['twice'] else 1),relation)
    except (TypeError,ValueError):return None
    fixed=compile_fixed(source_name+' deals 1 damage to each player.')
    if fixed[0] is None or len(fixed[1])!=1:return None
    effect=dict(fixed[1][0])
    if effect.get('op')!='damage_fixed_set' or effect.get('amount')!=1 or fixed[2] is not None:return None
    effect.update(amount=spec.to_dict(),groups=[{'kind':'players','relation':relation.value}])
    return 'per-player-public-query-damage-v1',(effect,),None,tuple(dict.fromkeys((PER_PLAYER_QUERY_DAMAGE_MECHANIC,*fixed[3])))


def entry_nonbasic_damage_node(*, node_id, line, material_line, span, capability_registry,
                                capability_profile, residuals):
    from ..native_rules import native

    if not native.matches_source_entry_nonbasic_land_damage(" ".join(material_line.split())):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.per_player_query_damage import (
        ENTRY_NONBASIC_DAMAGE_DEPENDENCIES, entry_nonbasic_damage_effect, per_player_query_damage_node_capabilities,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    effects = (entry_nonbasic_damage_effect(),)
    mechanics = (PER_PLAYER_QUERY_DAMAGE_MECHANIC, "fixed-simultaneous-damage", "cr-120-damage",
                 "trigger-event-normalized-zone-change", "cr-603-handling-triggered-abilities")
    required = per_player_query_damage_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics)
    if not required:
        return None
    gate = explicit_capabilities_gate((*required, *ENTRY_NONBASIC_DAMAGE_DEPENDENCIES),
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Source entry damage requires the committed entry and per-player nonbasic land damage batch",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter.self", effects=effects, lowerable=True, exact=not blocked,
        template_id="source-entry-per-player-nonbasic-land-damage-v1", residual_ids=blocked, mechanics=mechanics,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
