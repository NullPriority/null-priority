"""Complete self-source damage clauses with one public count for each player."""
from . import regex_working_set as re
from .query_characteristic_templates import query_characteristic_quantity
from ..query_effect_amount_model import PublicQueryAmountSpec
from ..fixed_damage_set_model import PlayerDamageRelation
from ..per_player_query_damage_model import (
    CONTROLLED_FLYING_CREATURE_COUNT, PerPlayerQueryDamageSpec, PER_PLAYER_QUERY_DAMAGE_MECHANIC,
)
from ..rules.source_references import SourceReferenceSpec


def per_player_query_damage_template(text,*,source_name,compile_fixed):
    match=re.fullmatch(r'(?P<source>.+?) deals damage to each (?P<players>player|opponent) equal to '
        r'(?P<twice>twice )?the number of (?P<objects>.+?) (?P<control>they control|that player controls)'
        r'(?P<flying> with flying)?\.',text.strip(),re.I)
    if match is None or not SourceReferenceSpec(source_name).matches(match['source']):return None
    if match["flying"]:
        from .live_battlefield_quantities import resolution_quantity

        if match["objects"].casefold() != "creatures" or match["control"].casefold() != "that player controls":
            return None
        quantity = resolution_quantity("creatures you control with flying", source_name=source_name)
        if quantity != CONTROLLED_FLYING_CREATURE_COUNT:
            return None
    else:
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
    from ..rules.per_player_query_damage import (
        ENTRY_NONBASIC_DAMAGE_DEPENDENCIES, entry_nonbasic_damage_effect, per_player_query_damage_node_capabilities,
    )
    from .gated_node import build_gated_triggered_node

    effects = (entry_nonbasic_damage_effect(),)
    mechanics = (PER_PLAYER_QUERY_DAMAGE_MECHANIC, "fixed-simultaneous-damage", "cr-120-damage",
                 "trigger-event-normalized-zone-change", "cr-603-handling-triggered-abilities")
    required = per_player_query_damage_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics)
    if not required:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=(*required, *ENTRY_NONBASIC_DAMAGE_DEPENDENCIES),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="permanent.enter.self",
        reason="Source entry damage requires the committed entry and per-player nonbasic land damage batch",
        template_id="source-entry-per-player-nonbasic-land-damage-v1",
        effects=effects,
        mechanics=mechanics,
    )
