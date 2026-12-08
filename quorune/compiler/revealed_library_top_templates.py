"""Adapt native public top-card composition to the existing literal compilers."""

import _quorune_rules_native as _native

from ..replacement.immutable import FrozenMap
from ..rules.one_revealed_card_placement import OneRevealedCardPlacement
from ..rules.revealed_library_top import RevealedLibraryTopSpec
from ..rules.revealed_creature_statistics import REVEALED_CREATURE_MECHANIC, revealed_creature_effect
from . import regex_working_set as re
from .oracle_source_text import without_ability_word_label
from .scry_templates import fixed_scry_effect_template


def _regex_fullmatch(pattern, text, flags):
    return re.fullmatch(pattern, text, flags)


def _regex_sub(pattern, replacement, text, *, flags):
    return re.sub(pattern, replacement, text, flags=flags)


def reveal_top_result_template(text, *, compile_literal):
    return _native.native_public_reveal_result_template(text, compile_literal, globals())


def one_revealed_card_placement_template(text):
    return _native.native_private_placement_template(text, globals())


def scry_revealed_creature_template(text):
    return _native.native_scry_creature_template(text, globals())


def scry_revealed_land_or_draw_template(text):
    return _native.native_scry_land_template(text, globals())


def public_top_reveal_template(text, *, folded, compile_literal):
    return _native.native_public_reveal_template(text, folded, compile_literal, globals())
