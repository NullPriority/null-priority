"""Closed native unique-name enchantment copy and committed Aura results."""

from ..native_rules import native
UniqueEnchantmentCopy = native.UniqueEnchantmentCopy


MARKER = "committed_aura_copy_untap_scry"
TARGET_FIELD = "unique_controlled_rules_name"
CAPABILITY = "token.creation.unique_enchantment_copy_aura_followup"


def unique_enchantment_copy_template(text, card_name, source_is_permanent):
    return UniqueEnchantmentCopy.compile(text, card_name, source_is_permanent)


def marks_unique_enchantment_copy(effect):
    return UniqueEnchantmentCopy.marks(effect)


def unique_enchantment_copy_node_capabilities(effects, target_schema, mechanics):
    return UniqueEnchantmentCopy.node(effects, target_schema, mechanics)


def unique_enchantment_copy_dependencies(program):
    return UniqueEnchantmentCopy.dependencies(program)


def unique_controlled_public_name(host, card, controller):
    return UniqueEnchantmentCopy.unique(host, card, controller)


def committed_unique_copy_followup(host, item, effect, created):
    return UniqueEnchantmentCopy.followup(host, item, effect, created)


def authorize_unique_enchantment_copy(host, item, effect):
    UniqueEnchantmentCopy.authorize(host, item, effect)
