from __future__ import annotations

"""Closed predefined Role creation and explicit token child bindings."""

import re
from collections.abc import Mapping

from ..ability_fragments import GrantedTriggeredAbilitySpec, StaticComponentSpec, canonical_ability_fragments
from ..enchant_spec import SimpleEnchantSpec
from ..replacement.immutable import thaw_value
from ..targets import TargetGroup

ROLE_TOKEN_CAPABILITY = 'token.creation.predefined_role'
TARGET_HEXPROOF_ROLE_TEMPLATE = "target-hexproof-then-attached-role-v1"
TARGET_STATS_ROLE_TEMPLATE = "fixed-target-stats-and-predefined-role-v1"
_REQUIRED_CREATURE_TARGET = {
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"],
}
_HEXPROOF_EFFECT = {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Hexproof"}


def role_token_node_capabilities(*, effects, target_schema, mechanics):
    if len(effects) == 2 and effects[0] == _HEXPROOF_EFFECT:
        from .node_capability_shapes import fixed_target_characteristics_node_capabilities

        if not isinstance(target_schema, Mapping) or target_schema.get('controller_relation') != 'you':
            return ()
        try:
            group = TargetGroup.from_mapping(target_schema)
        except (TypeError, ValueError):
            return ()
        if group.min_targets != 1 or group.max_targets != 1:
            return ()
        role = role_token_node_capabilities(effects=effects[1:], target_schema=target_schema, mechanics=mechanics)
        grant = fixed_target_characteristics_node_capabilities(
            effects=effects[:1], target_schema=target_schema, mechanic_ids=mechanics,
        )
        return tuple(dict.fromkeys((*grant, *role, 'target.protection.hexproof_permanent'))) if grant and role else ()
    if (len(effects) == 2 and isinstance(effects[0], Mapping)
            and effects[0].get("op") == "modify_stats_until_end_of_turn"):
        from .node_capability_shapes import fixed_target_characteristics_node_capabilities

        if (thaw_value(target_schema) != _REQUIRED_CREATURE_TARGET
                or type(target_schema["count"]) is not int):
            return ()
        stats = fixed_target_characteristics_node_capabilities(
            effects=effects[:1], target_schema=target_schema, mechanic_ids=mechanics,
        )
        role = role_token_node_capabilities(effects=effects[1:], target_schema=target_schema, mechanics=mechanics)
        return tuple(dict.fromkeys((*stats, *role))) if stats and role else ()
    if 'predefined-role-token' not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    if (not isinstance(effect, Mapping) or set(effect) != {'op', 'controller', 'name', 'quantity', 'aura_target_ref', 'characteristics'}
            or effect['op'] != 'create_role_token' or effect['controller'] != '$controller'
            or effect['name'] not in {'Cursed', 'Monster', 'Royal', 'Sorcerer', 'Virtuous', 'Wicked', 'Young Hero'}
            or type(effect['quantity']) is not int or effect['quantity'] != 1):
        return ()
    characteristics = effect['characteristics']
    if (not isinstance(characteristics, Mapping) or set(characteristics) != {'type_line', 'colors', 'ability_fragments'}
            or characteristics['type_line'] != 'Token Enchantment — Aura Role' or characteristics['colors'] != []):
        return ()
    try:
        fragments = canonical_ability_fragments(characteristics['ability_fragments'])
    except (TypeError, ValueError):
        return ()
    if not fragments or sum(isinstance(f, SimpleEnchantSpec) and f.object_kind == 'creature' for f in fragments) != 1:
        return ()
    for fragment in fragments:
        if isinstance(fragment, SimpleEnchantSpec):
            continue
        if isinstance(fragment, StaticComponentSpec):
            if re.fullmatch(r'.+:static:[^:]+:n[0-9]+:role:[1-9][0-9]*', fragment.semantic_key) is None:
                return ()
        elif isinstance(fragment, GrantedTriggeredAbilitySpec):
            if ':token:' not in fragment.ability_id or not fragment.semantic_key.endswith(':' + fragment.ability_id):
                return ()
        else:
            return ()
    if target_schema is None:
        if effect['aura_target_ref'] != '$source.zone_object':
            return ()
    else:
        try:
            group = TargetGroup.from_mapping(target_schema)
        except (TypeError, ValueError):
            return ()
        if (effect['aura_target_ref'] != '$target.0' or group.zones != ('battlefield',)
                or group.categories != ('permanent',) or (group.types_all, group.types_any) not in {
                    (('creature',), ()), ((), ('creature',))}
                or group.min_targets not in {0, 1} or group.max_targets != 1):
            return ()
    return (ROLE_TOKEN_CAPABILITY, 'attachment.aura.simple_object', 'state_based.role_attachment.uniqueness',
        'token.creation.fixed_definition', *(('target.revalidate_resolution',) if target_schema is not None else ()),
        *(('trigger.placement.apnap',) if 'cr-603-handling-triggered-abilities' in mechanics else ()),
        *(('trigger.event.normalized_zone_change',) if 'trigger-event-normalized-zone-change' in mechanics else ()))


def targeted_role_followup_runtime_dependencies(program):
    """Bind the resolving spell's exact ordered, single-target composition."""
    template = program.provenance.get("template_id")
    marked = template in {TARGET_HEXPROOF_ROLE_TEMPLATE, TARGET_STATS_ROLE_TEMPLATE}
    effects = program.effects
    schema = program.target_schema
    ungrouped = not isinstance(schema, Mapping) or "groups" not in schema
    same_target_claim = (
        len(effects) == 2
        and ungrouped
        and any(effect.get("op") == "create_role_token" for effect in effects)
        and any(effect.get("op") == "grant_keyword_until_end_of_turn" and effect.get("keyword") == "Hexproof"
                for effect in effects)
    )
    stats_claim = (
        ungrouped and any(effect.get("op") == "create_role_token" for effect in effects)
        and any(effect.get("op") == "modify_stats_until_end_of_turn" for effect in effects)
    )
    if not marked and not same_target_claim and not stats_claim:
        return ()
    if (not marked or (program.event, program.active_zone) != ("resolve", "stack")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None):
        raise ValueError("Targeted Role composition requires its original resolving spell")
    matching_prefix = len(effects) == 2 and (
        effects[0] == _HEXPROOF_EFFECT if template == TARGET_HEXPROOF_ROLE_TEMPLATE
        else effects[0].get("op") == "modify_stats_until_end_of_turn"
    )
    required = role_token_node_capabilities(effects=effects, target_schema=schema, mechanics=program.coverage) if matching_prefix else ()
    if not required:
        raise ValueError("A targeted Role must follow its declared effect on the same creature in printed order")
    return required
