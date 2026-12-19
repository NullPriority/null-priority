from __future__ import annotations

"""Additive execution version for complete stack-ability source information."""

from collections.abc import Mapping

ABILITY_SOURCE_INFORMATION_VERSION = 4
PUBLIC_SOURCE_NAME_ZONES = frozenset({"battlefield", "stack", "graveyard"})
ABILITY_SOURCE_INFORMATION_CAPABILITY = 'target.ability_source.current_or_lki'
DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER = "different_legendary_noncommander_ability_source"
DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_CAPABILITY = "target.ability_source.another_legendary_noncommander"
ENCHANTMENT_ABILITY_SOURCE_FILTER = "enchantment_ability_source"
ENCHANTMENT_ABILITY_SOURCE_CAPABILITY = "target.ability_source.controlled_enchantment"
QUALIFIED_COPY_SOURCE_FILTERS = frozenset({
    'artifact_ability_source', 'colorless_ability_source', DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER,
    ENCHANTMENT_ABILITY_SOURCE_FILTER,
})
ACTIVATED_PUBLIC_PERMANENT_SOURCE_FILTER = "activated_artifact_creature_enchantment_land_source"
ACTIVATED_PUBLIC_PERMANENT_SOURCE_TYPES = frozenset({"artifact", "creature", "enchantment", "land"})
ARTIFACT_OR_ENCHANTMENT_ABILITY_SOURCE_FILTER = "artifact_or_enchantment_ability_source"
ABILITY_SOURCE_FILTERS = frozenset({
    "activated_artifact_source", "noncreature_ability_source", ACTIVATED_PUBLIC_PERMANENT_SOURCE_FILTER,
    ARTIFACT_OR_ENCHANTMENT_ABILITY_SOURCE_FILTER,
    *QUALIFIED_COPY_SOURCE_FILTERS,
})


def ability_source_information_version(value):
    if value is not None and (type(value) is not int or value not in {1, 2, 3, ABILITY_SOURCE_INFORMATION_VERSION}):
        raise ValueError('Unsupported ability-source information version')
    return value


def complete_ability_source_information(state):
    return ability_source_information_version(getattr(state,'ability_source_information_version',None)) is not None


def retains_original_source_tap_status(state):
    version = ability_source_information_version(getattr(state, "ability_source_information_version", None))
    return version in {2, 3, ABILITY_SOURCE_INFORMATION_VERSION}


def retains_ability_source_commander_status(state):
    version = ability_source_information_version(getattr(state, "ability_source_information_version", None))
    return version in {3, ABILITY_SOURCE_INFORMATION_VERSION}


def public_source_name(state, card, zone, characteristics):
    """Keep earlier checkpoints and private zones free of name-bearing facts."""
    version = ability_source_information_version(getattr(state, "ability_source_information_version", None))
    if version != ABILITY_SOURCE_INFORMATION_VERSION or zone not in PUBLIC_SOURCE_NAME_ZONES:
        return None
    if getattr(card, "face_down", False):
        return "" if zone in {"battlefield", "stack"} else None
    name = characteristics.get("name")
    return name if type(name) is str else None


def ability_source_filter_dependencies(value):
    if (not isinstance(value,Mapping) or not isinstance(value.get('predicate'),str)
            or value['predicate'] not in ABILITY_SOURCE_FILTERS):
        return ()
    fields = {'zones','categories','source_exclusion','predicate','count'}
    if value['predicate'] in QUALIFIED_COPY_SOURCE_FILTERS:
        fields.add('controller_relation')
        if value.get('controller_relation') != 'you':
            raise ValueError('Qualified ability-copy sources require controlled abilities')
    if (set(value)!=fields
            or type(value['zones']) not in (list, tuple) or tuple(value['zones'])!=('stack',)
            or type(value['categories']) not in (list, tuple) or tuple(value['categories'])!=('ability',)
            or value['source_exclusion'] is not True or type(value['count']) is not int or value['count']!=1):
        raise ValueError('Ability-source counter filters require their closed stack target schema')
    if value["predicate"] == DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER:
        return (ABILITY_SOURCE_INFORMATION_CAPABILITY, DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_CAPABILITY)
    if value["predicate"] == ENCHANTMENT_ABILITY_SOURCE_FILTER:
        return (ABILITY_SOURCE_INFORMATION_CAPABILITY, ENCHANTMENT_ABILITY_SOURCE_CAPABILITY)
    return (ABILITY_SOURCE_INFORMATION_CAPABILITY,)
