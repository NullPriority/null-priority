from __future__ import annotations

"""Closed predefined Role creation and explicit token child bindings."""

import re
from collections.abc import Mapping

from ..ability_fragments import GrantedTriggeredAbilitySpec, StaticComponentSpec, canonical_ability_fragments
from ..enchant_spec import SimpleEnchantSpec
from ..targets import TargetGroup

ROLE_TOKEN_CAPABILITY = 'token.creation.predefined_role'
SHARED_ROYAL_TARGET_TEMPLATE = 'predefined-royal-role-hexproof-same-target-v1'
SHARED_MONSTER_TARGET_TEMPLATE = 'predefined-monster-role-stats-same-target-v1'
_ROYAL_GRANT = {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Hexproof"}
_MONSTER_GRANT = {"op": "modify_stats_until_end_of_turn", "card": "$target.0", "power": 2, "toughness": 0}
_MONSTER_TARGET = {
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"],
}
_ROYAL_TARGET = {**_MONSTER_TARGET, "controller_relation": "you"}


def role_token_node_capabilities(*, effects, target_schema, mechanics):
    from ..replacement.immutable import thaw_value

    if len(effects) == 2:
        grant, role = effects
        role_name = role.get("name")
        if role_name == "Royal":
            if (thaw_value(grant) != _ROYAL_GRANT or thaw_value(target_schema) != _ROYAL_TARGET
                    or "hexproof" not in mechanics):
                return ()
        elif role_name == "Monster":
            if (thaw_value(grant) != _MONSTER_GRANT or thaw_value(target_schema) != _MONSTER_TARGET
                    or any(type(grant.get(key)) is not int for key in ("power", "toughness"))):
                return ()
        else:
            return ()
        if not {"cr-611-continuous-effects", "cr-115-targets", "cr-111-tokens"} <= set(mechanics):
            return ()
        role_requirements = role_token_node_capabilities(
            effects=(role,), target_schema=target_schema, mechanics=mechanics,
        )
        if not role_requirements:
            return ()
        return (*role_requirements, "continuous.resolution.fixed_characteristics_until_end_of_turn",
                *(("target.protection.hexproof_permanent",) if role_name == "Royal" else ()))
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



def _shared_role_target_runtime_dependencies(program, *, template, role):
    marked = program.provenance.get("template_id") == template
    effects = program.effects
    composite = len(effects) > 1 and any(
        effect.get("op") == "create_role_token" and effect.get("name") == role for effect in effects
    )
    if not marked and not composite:
        return ()
    required = role_token_node_capabilities(
        effects=effects, target_schema=program.target_schema, mechanics=program.coverage,
    )
    if (not marked or len(effects) != 2 or effects[1].get("name") != role or not required
            or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None or program.event_condition is not None or program.handlers):
        raise ValueError("The Role must follow the original grant on the spell's single announced creature")
    return required


def shared_royal_target_runtime_dependencies(program):
    return _shared_role_target_runtime_dependencies(program, template=SHARED_ROYAL_TARGET_TEMPLATE, role="Royal")


def shared_monster_target_runtime_dependencies(program):
    return _shared_role_target_runtime_dependencies(program, template=SHARED_MONSTER_TARGET_TEMPLATE, role="Monster")
