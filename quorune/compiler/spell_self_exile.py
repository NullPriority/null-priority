from __future__ import annotations

"""Connect native terminal spell composition to the existing typed compiler."""

from dataclasses import replace

import _quorune_rules_native as _native

from ..cast_lifecycles import FixedCastLifecycleKind, compile_fixed_cast_lifecycle
from ..rules.overload_shapes import fixed_overload_program_is_closed
from ..rules.source_references import SourceReferenceSpec
from ..rules.spell_self_exile import (
    CONDITIONAL_SPELL_RETURN_MOVES, ConditionalSpellReturn, SELF_BOTTOM, SELF_EXILE, SELF_SHUFFLE,
    terminal_spell_move,
)
from ..whole_hand_discard_model import WHOLE_HAND_DISCARD_OPERATION
from . import regex_working_set as re
from .closed_effect_programs import ClosedEffectProgramTemplate, _top_level_positions
from .damage_templates import fixed_damage_effect_template
from .miracle_nodes import _FIXED_MIRACLE
from .oracle_source_text import without_parenthetical_reminder
from .whole_hand_discard_templates import whole_hand_discard_draw_sequence_template


def _regex_fullmatch(pattern, text, flags):
    return re.fullmatch(pattern, text, flags)


def _regex_escape(text):
    return re.escape(text)


def _fixed_foretell_line(line):
    spec = compile_fixed_cast_lifecycle(
        material_line=without_parenthetical_reminder(line), oracle_line=line, line_index=1,
    )
    return spec is not None and spec.kind is FixedCastLifecycleKind.FORETELL


def terminal_self_exile_body(text, *, source_name):
    return _native.terminal_exile_body(text, source_name, globals())


def terminal_self_shuffle_body(text, *, source_name):
    return _native.terminal_shuffle_body(text, source_name, globals())


def terminal_self_bottom_body(text, *, source_name):
    return _native.terminal_bottom_body(text, source_name, globals())


def conditional_self_return_body(text, *, source_name):
    return _native.terminal_conditional_return_body(text, source_name, globals())


def terminal_spell_move_effect_compiler(compile_effect, *, source_name, oracle_text, ordinary_spell):
    return _native.terminal_spell_compiler(compile_effect, source_name, oracle_text, ordinary_spell, globals())


def closed_terminal_spell_move_program(program, *, body_is_closed, price_is_closed):
    return _native.terminal_spell_program_closed(program, body_is_closed, price_is_closed, globals())
