"""Bind regeneration prohibition to both arms before any creature dies."""
from copy import deepcopy
from . import regex_working_set as re
from .public_state_queries import fixed_public_state_condition
from ..resolution_conditions import RESOLUTION_CONDITION_OPERATION, RESOLUTION_CONDITION_MECHANIC
from ..rules.source_references import SourceReferenceSpec


_THRESHOLD_STAT_DESTROY_RE = re.compile(
    r"^(?P<base>Target .+? creature gets [+-]\d+/[+-]\d+ until end of turn\.) "
    r"If (?P<condition>there are seven or more cards in your graveyard), "
    r"instead destroy that creature\. It can't be regenerated\.$",
    re.I,
)
_THRESHOLD_LAND_DAMAGE_RE = re.compile(
    r"^(?P<base>Destroy target land\.) "
    r"If (?P<condition>there are seven or more cards in your graveyard), "
    r"instead destroy that land and (?P<followup>.+? deals \d+ damage to each creature and each player\.)$",
    re.I,
)
_THRESHOLD_CREATURE_AND_CONTROLLER_DAMAGE_RE = re.compile(
    r"^(?P<base>(?P<src>.+?) deals (?P<base_amt>\d+) damage to target creature\.) "
    r"If (?P<condition>there are seven or more cards in your graveyard), "
    r"instead (?P<alt_src>.+?) deals (?P<c_amt>\d+) damage to that creature "
    r"and (?P<p_amt>\d+) damage to that creature's controller\.$",
    re.I,
)
_THRESHOLD_UNPREVENTABLE_DAMAGE_RE = re.compile(
    r"^(?P<base>(?P<src>.+?) deals (?P<base_amt>\d+) damage to any target\.) "
    r"If (?P<condition>there are seven or more cards in your graveyard|you attacked this turn), "
    r"instead (?P<alt_src>.+?) deals (?P<alt_amt>\d+) damage to that permanent or player "
    r"and the damage can't be prevented\.$",
    re.I,
)
_THRESHOLD_DAMAGE_ROLES_RE = re.compile(
    r"^(?P<base>(?P<src>.+?) deals (?P<base_amt>[1-9][0-9]*) damage to each of up to "
    r"(?P<count>two|three|four|five|six) (?P<kind>targets|target creatures(?: and/or planeswalkers)?)\.) "
    r"If (?P<condition>there are seven or more cards in your graveyard), "
    r"(?:instead (?P<alt_src>.+?) deals (?P<alt_amt>[1-9][0-9]*) damage to each of those permanents and/or players"
    r"|(?P<alt_src2>.+?) deals (?P<alt_amt2>[1-9][0-9]*) damage to each of those permanents and/or players instead)\.$",
    re.I,
)


def _targeted_threshold_stat_destroy(normalized, source_name, compile_component):
    match = _THRESHOLD_STAT_DESTROY_RE.fullmatch(normalized)
    if match is None:
        return None
    query = fixed_public_state_condition(match["condition"], source_name=source_name)
    normal_id, normal_effects, normal_schema, normal_ids = compile_component(match["base"])
    dest_id, dest_effects, dest_schema, dest_ids = compile_component(
        "Destroy target creature. It can't be regenerated."
    )
    if (query is None or normal_id is None or dest_id is None
            or normal_schema is None or normal_schema.get("count") != 1
            or dest_schema is None or dest_schema.get("count") != 1
            or len(normal_effects) != 1 or normal_effects[0].get("op") != "modify_stats_until_end_of_turn"
            or len(dest_effects) != 1 or dest_effects[0].get("op") != "destroy"
            or dest_effects[0].get("regeneration_prohibited") is not True):
        return None
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 8,
        "player": "$controller", "condition": query.to_dict(),
        "target_binding": deepcopy(normal_schema),
        "effects": deepcopy(list(dest_effects)), "mechanic_ids": list(dest_ids),
        "otherwise_effects": deepcopy(list(normal_effects)), "otherwise_mechanic_ids": list(normal_ids),
        "prefix_mechanic_ids": [],
    }
    return ("public-same-target-self-replacement-v1", (wrapper,), deepcopy(normal_schema),
            tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, *normal_ids, *dest_ids))))


def _targeted_threshold_land_damage(normalized, source_name, compile_component):
    match = _THRESHOLD_LAND_DAMAGE_RE.fullmatch(normalized)
    if match is None:
        return None
    source_prefix = re.match(
        rf"^(?:{SourceReferenceSpec(source_name).regex_pattern}|it) deals ",
        match["followup"], re.I,
    )
    if source_prefix is None:
        return None
    query = fixed_public_state_condition(match["condition"], source_name=source_name)
    normal_id, normal_effects, normal_schema, normal_ids = compile_component(match["base"])
    dmg_id, dmg_effects, dmg_schema, dmg_ids = compile_component(match["followup"])
    if (query is None or normal_id is None or dmg_id is None
            or normal_schema is None or normal_schema.get("count") != 1
            or dmg_schema is not None
            or len(normal_effects) != 1 or normal_effects[0].get("op") != "destroy"
            or len(dmg_effects) != 1):
        return None
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 8,
        "player": "$controller", "condition": query.to_dict(),
        "target_binding": deepcopy(normal_schema),
        "effects": deepcopy([*normal_effects, *dmg_effects]),
        "mechanic_ids": list(dict.fromkeys((*normal_ids, *dmg_ids))),
        "otherwise_effects": deepcopy(list(normal_effects)), "otherwise_mechanic_ids": list(normal_ids),
        "prefix_mechanic_ids": [],
    }
    return ("public-same-target-self-replacement-v1", (wrapper,), deepcopy(normal_schema),
            tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, *normal_ids, *dmg_ids))))


def _targeted_threshold_creature_and_controller_damage(normalized, source_name, compile_component):
    match = _THRESHOLD_CREATURE_AND_CONTROLLER_DAMAGE_RE.fullmatch(normalized)
    if match is None:
        return None
    source_spec = SourceReferenceSpec(source_name)
    if (not source_spec.matches(match["src"])
            or not (source_spec.matches(match["alt_src"]) or match["alt_src"].casefold() == "it")):
        return None
    query = fixed_public_state_condition(match["condition"], source_name=source_name)
    normal_id, normal_effects, normal_schema, normal_ids = compile_component(match["base"])
    if (query is None or normal_id is None
            or normal_schema is None or normal_schema.get("count") != 1
            or len(normal_effects) != 1 or normal_effects[0].get("op") != "damage"
            or normal_effects[0].get("target") != "$target.0"):
        return None
    creature_damage = {**normal_effects[0], "amount": int(match["c_amt"])}
    controller_damage = {**normal_effects[0], "target": "$target.current_controller.0", "amount": int(match["p_amt"])}
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 8,
        "player": "$controller", "condition": query.to_dict(),
        "target_binding": deepcopy(normal_schema),
        "effects": deepcopy([creature_damage, controller_damage]),
        "mechanic_ids": list(normal_ids),
        "otherwise_effects": deepcopy(list(normal_effects)), "otherwise_mechanic_ids": list(normal_ids),
        "prefix_mechanic_ids": [],
    }
    return ("public-same-target-self-replacement-v1", (wrapper,), deepcopy(normal_schema),
            tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, *normal_ids))))


def _targeted_threshold_unpreventable_damage(normalized, source_name, compile_component):
    match = _THRESHOLD_UNPREVENTABLE_DAMAGE_RE.fullmatch(normalized)
    if match is None:
        return None
    source_spec = SourceReferenceSpec(source_name)
    if (not source_spec.matches(match["src"])
            or not (source_spec.matches(match["alt_src"]) or match["alt_src"].casefold() == "it")):
        return None
    query = fixed_public_state_condition(match["condition"], source_name=source_name)
    normal_id, normal_effects, normal_schema, normal_ids = compile_component(match["base"])
    if (query is None or normal_id is None
            or normal_schema is None or normal_schema.get("count") != 1
            or len(normal_effects) != 1 or normal_effects[0].get("op") != "damage"
            or normal_effects[0].get("target") != "$target.0"):
        return None
    alt_damage = {**normal_effects[0], "amount": int(match["alt_amt"]), "unpreventable": True}
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 8,
        "player": "$controller", "condition": query.to_dict(),
        "target_binding": deepcopy(normal_schema),
        "effects": deepcopy([alt_damage]),
        "mechanic_ids": list(normal_ids),
        "otherwise_effects": deepcopy(list(normal_effects)), "otherwise_mechanic_ids": list(normal_ids),
        "prefix_mechanic_ids": [],
    }
    return ("public-same-target-self-replacement-v1", (wrapper,), deepcopy(normal_schema),
            tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, *normal_ids))))


def _targeted_threshold_damage_roles(normalized, source_name, compile_component):
    match = _THRESHOLD_DAMAGE_ROLES_RE.fullmatch(normalized)
    if match is None:
        return None
    source_spec = SourceReferenceSpec(source_name)
    alt_src = match["alt_src"] or match["alt_src2"]
    alt_amt = match["alt_amt"] or match["alt_amt2"]
    if (not source_spec.matches(match["src"])
            or not (source_spec.matches(alt_src) or alt_src.casefold() == "it")):
        return None
    query = fixed_public_state_condition(match["condition"], source_name=source_name)
    normal_id, normal_effects, normal_schema, normal_ids = compile_component(match["base"])
    alt_base = f"{match['src']} deals {alt_amt} damage to each of up to {match['count']} {match['kind']}."
    alt_id, alt_effects, alt_schema, alt_ids = compile_component(alt_base)
    if (query is None or normal_id != "fixed-target-role-damage-v1" or alt_id != "fixed-target-role-damage-v1"
            or normal_schema is None or normal_schema != alt_schema
            or len(normal_effects) != 1 or len(alt_effects) != 1
            or normal_effects[0].get("op") != "damage_fixed_set"
            or alt_effects[0].get("op") != "damage_fixed_set"):
        return None
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 8,
        "player": "$controller", "condition": query.to_dict(),
        "target_binding": deepcopy(normal_schema),
        "effects": deepcopy(list(alt_effects)),
        "mechanic_ids": list(alt_ids),
        "otherwise_effects": deepcopy(list(normal_effects)),
        "otherwise_mechanic_ids": list(normal_ids),
        "prefix_mechanic_ids": [],
    }
    return ("public-same-target-self-replacement-v1", (wrapper,), deepcopy(normal_schema),
            tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, *normal_ids, *alt_ids))))


def threshold_destruction(text, source_name, compile_component):
    from .public_self_replacement_templates import normalize_public_replacement_text

    normalized = normalize_public_replacement_text(
        " ".join(text.split()).replace(". Threshold — If ", ". If ").replace(". Raid — If ", ". If ")
    )
    base = "Destroy all creatures. They can't be regenerated."
    condition = "there are seven or more cards in your graveyard"
    reward = "create two 1/1 white Spirit creature tokens with flying"
    expected = f"{base} If {condition}, instead destroy all creatures, then {reward}. Creatures destroyed this way can't be regenerated."
    if normalized != expected:
        for handler in (
            _targeted_threshold_stat_destroy,
            _targeted_threshold_land_damage,
            _targeted_threshold_creature_and_controller_damage,
            _targeted_threshold_unpreventable_damage,
            _targeted_threshold_damage_roles,
        ):
            targeted = handler(normalized, source_name, compile_component)
            if targeted is not None:
                return targeted
        return None
    query = fixed_public_state_condition(condition, source_name=source_name)
    _, destroy, targets, ids = compile_component(base)
    _, tokens, token_targets, token_ids = compile_component("C" + reward[1:] + ".")
    if (query is None or targets is not None or token_targets is not None
            or len(destroy) != 1 or destroy[0].get("op") != "destroy_all"
            or destroy[0].get("regeneration_prohibited") is not True
            or len(tokens) != 1 or tokens[0].get("op") != "create_token"):
        return None
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 9,
        "player": "$controller", "source_binding": "$source", "condition": query.to_dict(),
        "effects": [*destroy, *tokens], "mechanic_ids": [*ids, *token_ids],
        "otherwise_effects": list(destroy), "otherwise_mechanic_ids": list(ids),
        "prefix_mechanic_ids": [],
    }
    return ("public-source-self-replacement-v1", (wrapper,), None,
            (RESOLUTION_CONDITION_MECHANIC, *ids, *token_ids))
