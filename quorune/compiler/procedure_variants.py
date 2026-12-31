"""Connect native library procedures to the existing typed compiler adapters."""

from copy import deepcopy
from dataclasses import dataclass

from ..native_rules import native as _native

from ..resolution_conditions import (
    RESOLUTION_CONDITION_MECHANIC, cast_fact_result_is_fixed, resolution_condition_is_closed,
)
from . import regex_working_set as re
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .public_state_queries import fixed_public_state_condition


@dataclass(frozen=True, slots=True)
class LiteralProcedureVariant:
    normal: str
    alternative: str
    condition: str

    def expanded(self):
        return _native.expand_library_procedure(self)


def _regex_compile(pattern, flags):
    return re.compile(pattern, flags)


def _regex_sub(pattern, replacement, body, *, flags):
    return re.sub(pattern, replacement, body, flags=flags)


_REVEALED_HAND_LIMIT = re.compile(
    r"(?P<window>Reveal the top five cards of your library\.) "
    r"(?P<normal>You may put a creature card from among them into your hand\.) "
    r"(?P<remainder>Put the rest into your graveyard\.) "
    r"(?:Spell mastery — )?If (?P<condition>there are two or more instant and/or sorcery cards in your graveyard), "
    r"put up to two creature cards from among the revealed cards into your hand instead of one\.",
    re.IGNORECASE,
)
_PRIVATE_HAND_LIMIT = re.compile(
    r"(?:Infusion — )?(?P<window>Look at the top four cards of your library\.) "
    r"(?P<normal>You may reveal a creature or land card from among them and put it into your hand\.) "
    r"If (?P<condition>you gained life this turn), you may instead reveal "
    r"(?P<pair>two creature and/or land cards from among them and put them into your hand\.) "
    r"(?P<remainder>Put the rest on the bottom of your library in a random order\.)",
    re.IGNORECASE,
)


def literal_procedure_variant(text):
    variant = _native.literal_library_procedure(text, globals())
    if variant is not None:
        return variant
    material = " ".join(text.split())
    if match := _REVEALED_HAND_LIMIT.fullmatch(material):
        alternative = "Put up to two creature cards from among them into your hand."
    elif match := _PRIVATE_HAND_LIMIT.fullmatch(material):
        # The original zero-or-one choice stays available alongside the pair.
        alternative = "You may reveal up to " + match["pair"]
    else:
        return None
    return LiteralProcedureVariant(
        normal=f"{match['window']} {match['normal']} {match['remainder']}",
        alternative=f"{match['window']} {alternative} {match['remainder']}",
        condition=match["condition"],
    )


def compiled_procedure_branches(variant, compile_component):
    return _native.compile_library_procedure_branches(variant, compile_component, globals())


def public_procedure_variant(text, *, source_name, compile_component):
    return _native.public_library_procedure(text, source_name, compile_component, globals())
