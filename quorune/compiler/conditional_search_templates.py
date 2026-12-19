"""Revealed found-card placement after a single closed library search."""
from . import regex_working_set as re
from ..conditional_search_model import ConditionalSearchSpec,CONDITIONAL_SEARCH_MECHANIC
from ..library_search_model import FixedCountedLibrarySearchTemplate,search_selector,FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID
from ..replacement.immutable import FrozenMap
from .library_search_templates import _search_query
from .public_state_queries import fixed_public_state_condition


def conditional_search_effect_template(text,*,source_name):
    if re.fullmatch(
        r"Search your library for a creature card, reveal it, put it into your hand or graveyard, then shuffle\.",
        text.strip(), re.I,
    ):
        spec = ConditionalSearchSpec(
            FixedCountedLibrarySearchTemplate(1, False, FrozenMap({"types": ["creature"]}), "hand", True),
            FrozenMap({"kind": "hand_or_graveyard", "enters_tapped": False}),
        )
        return ("revealed-search-destination-v1", (spec.effect(),), None,
                (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, CONDITIONAL_SEARCH_MECHANIC))
    head=re.fullmatch(r'Search your library for (?:a|an) (?P<quality>.+?) card and reveal it\. (?P<tail>.+)',text.strip(),re.I)
    if head is None:return None
    query=_search_query(head['quality'],destination='hand')
    if query is None:return None
    placement=None;tail=head['tail']
    optional = re.fullmatch(
        r"If (?P<condition>an opponent controls more lands than you), you may put that card onto the battlefield tapped\. "
        r"If you don't put the card onto the battlefield, put it into your hand\. Then shuffle\.",
        tail, re.I,
    )
    public=re.fullmatch(r'If (?P<condition>[^.]+?), put it onto the battlefield(?P<tapped> tapped)?\. Otherwise, put it into your hand\. Then shuffle\.',tail,re.I)
    amount=re.fullmatch(r'Put it onto the battlefield(?P<tapped> tapped)? if its mana value is (?P<amount>[0-9]+) or less\. Otherwise, put it into your hand\. (?:Then shuffle|If you search your library this way, shuffle)\.',tail,re.I)
    card_type=re.fullmatch(r"Put it onto the battlefield(?P<tapped> tapped)? if it['’]s a (?P<type>land|creature|artifact|enchantment|battle|planeswalker) card\. Otherwise, put it into your hand\. Then shuffle\.",tail,re.I)
    if optional is not None:
        condition = fixed_public_state_condition(optional["condition"], source_name=source_name)
        if condition is None:
            return None
        placement = {"kind": "optional_public_state", "condition": condition.to_dict(), "enters_tapped": True}
    elif public is not None:
        condition=fixed_public_state_condition(public['condition'],source_name=source_name)
        if condition is None:return None
        placement={'kind':'public_state','condition':condition.to_dict(),'enters_tapped':bool(public['tapped'])}
    elif amount is not None:placement={'kind':'mana_value_at_most','maximum':int(amount['amount']),'enters_tapped':bool(amount['tapped'])}
    elif card_type is not None:placement={'kind':'card_type','card_type':card_type['type'].casefold(),'enters_tapped':bool(card_type['tapped'])}
    if placement is None:return None
    try:
        spec=ConditionalSearchSpec(FixedCountedLibrarySearchTemplate(1,False,FrozenMap(search_selector(query)),'hand',True),FrozenMap(placement))
    except ValueError:return None
    return ('conditional-search-placement-v1',(spec.effect(),),None,(FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,CONDITIONAL_SEARCH_MECHANIC))


def repeat_plains_search_entry_node(*, node_id, line, material_line, span, card_name,
                                    capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
    from ..library_order_model import SHUFFLE_CAPABILITY
    from ..rules.library_search_rules import (
        REPEAT_PLAINS_SEARCH_TEMPLATE, repeat_plains_land_condition, repeat_plains_search_effects,
    )
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from .dependency_gate import dependency_gate
    from .ir_model import OracleNode, append_residual
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC

    match = re.fullmatch(
        r"When (?P<source>.+?) enters(?: the battlefield)?, if an opponent controls more lands than you, "
        r"you may search your library for a Plains card and put it onto the battlefield tapped[.] "
        r"Then if an opponent controls more lands than you, repeat this process once[.] "
        r"If you search your library this way, shuffle[.]",
        material_line, re.I,
    )
    if match is None or (source_self_permanent_type(match["source"]) is None
                         and not SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    effects = repeat_plains_search_effects()
    mechanics = ("closed-effect-program", FIXED_OPTIONAL_EFFECT_MECHANIC, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,
                 "cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change")
    gate = dependency_gate(mechanics=mechanics, effects=effects, target_schema=None, trusted_mechanics=frozenset(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        explicit_capabilities=(SHUFFLE_CAPABILITY, "trigger.condition.fixed_public_state", "condition.player.opponent_greater_metric"))
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Repeated Plains search requires its public intervening condition and both optional search owners",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter.self", event_condition=repeat_plains_land_condition(), effects=effects,
        lowerable=True, exact=not blocked, template_id=REPEAT_PLAINS_SEARCH_TEMPLATE, residual_ids=blocked,
        mechanics=mechanics,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, "intervening_condition"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
