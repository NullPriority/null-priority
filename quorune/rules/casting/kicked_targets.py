from __future__ import annotations

"""Bind conditional target cardinality to the already selected Kicker price."""

from copy import deepcopy
from ...kicked_target_model import bound_kicked_target_schema
from ...kicked_target_replacement_model import UNRESTRICTED_KICKED_REPLACEMENT_VERSION
from ...target_cardinality import bind_any_number_target_schema
from .model import CastProposalError


def has_unrestricted_kicked_replacement(program):
    return any(effect.get("op") == "apply_if_public_condition" and effect.get("schema_version") == 11
               and effect.get("target_binding", {}).get("schema_version") == UNRESTRICTED_KICKED_REPLACEMENT_VERSION
               for effect in getattr(program, "effects", ()))


def bind_kicked_targets(program,option,*,target_limit=None):
    from ..kicker_sac_land_prevention import bind_kicked_divided_prevention_option
    divided=bind_kicked_divided_prevention_option(program,option)
    if divided is not None:return divided
    wrappers=[e for e in getattr(program,'effects',()) if e.get('op')=='apply_if_public_condition' and e.get('schema_version') in {10,11}]
    if not wrappers:return option
    if len(wrappers)!=1 or wrappers[0]!=program.effects[-1]:raise ValueError('Kicked targets require one final source-bound instruction')
    if wrappers[0]['schema_version']==11:
        from ..kicked_target_replacement_shapes import kicked_target_replacement_capabilities
        from ...kicked_target_replacement_model import bound_kicked_replacement_schema
        if not kicked_target_replacement_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage):
            raise ValueError('Kicked replacement requires independently closed branch targets')
        expected=bound_kicked_replacement_schema(wrappers[0]['target_binding'],option.get('kind')=='kicker')
        if 'count_parameter' in expected:
            expected=bind_any_number_target_schema(expected,target_limit)
        if option.get('target_schema') is not None and option['target_schema']!=expected:raise ValueError('Kicked target replacement schema changed')
        return {**deepcopy(option),'target_schema':expected}
    from ..kicked_target_shapes import kicked_target_capabilities
    if not kicked_target_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage):
        raise ValueError('Kicked target roles lack complete source closure')
    expected=bound_kicked_target_schema(wrappers[0]['target_binding'],option.get('kind')=='kicker')
    if option.get('target_schema') is not None and option['target_schema']!=expected:raise ValueError('Kicked target option changed its source-bound roles')
    return {**deepcopy(option),'target_schema':expected}


def validate_kicked_target_commit(program,option,*,target_limit=None):
    from ..kicker_sac_land_prevention import extract_kicked_divided_prevention_effect
    if extract_kicked_divided_prevention_effect(getattr(program,'effects',())) is not None:
        expected=bind_kicked_targets(program,{k:v for k,v in option.items() if k!='target_schema'},target_limit=target_limit)
        if expected.get('target_schema')!=option.get('target_schema'):
            raise ValueError('Kicker choice and current target schema no longer agree')
        return
    if not any(e.get('op')=='apply_if_public_condition' and e.get('schema_version') in {10,11} for e in getattr(program,'effects',())):return
    expected=bind_kicked_targets(program,{k:v for k,v in option.items() if k!='target_schema'},target_limit=target_limit)
    if expected.get('target_schema')!=option.get('target_schema'):
        raise ValueError('Kicker choice and current target schema no longer agree')


def revalidate_kicked_target_contract(host, program, option):
    """Rebind the selected Kicker branch using the current target limit."""
    try:
        target_limit = len(host.state.cards) + len(host.state.players) + len(host.state.stack)
        validate_kicked_target_commit(program, option, target_limit=target_limit)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_kicked_targets") from exc
