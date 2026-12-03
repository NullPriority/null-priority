from __future__ import annotations

"""Consume a terminal spell move without changing body ownership."""

from dataclasses import replace
from . import regex_working_set as re

from ..rules.source_references import SourceReferenceSpec
from ..rules.spell_self_exile import (
    CONDITIONAL_SPELL_RETURN_MOVES, ConditionalSpellReturn, SELF_BOTTOM, SELF_EXILE, SELF_SHUFFLE,
    terminal_spell_move,
)
from .closed_effect_programs import _top_level_positions
from .miracle_nodes import fixed_miracle_declaration
from .oracle_source_text import without_parenthetical_reminder


_SELF_EXILE = re.compile(r'Exile (?P<source>.+?)\.', re.I)
_SELF_SHUFFLE = re.compile(r"Shuffle (?P<source>.+?) into its owner['’]s library\.", re.I)

_SELF_BOTTOM = re.compile(r"Put (?P<source>.+?) on the bottom of its owner['’]s library\.", re.I)


def _terminal_body(text, *, source_name, instruction_pattern, allow_spell_reference=False):
    material = " ".join(without_parenthetical_reminder(text).split())
    positions = _top_level_positions(material, '. ')
    if not positions:
        return None
    boundary = positions[-1]
    match = instruction_pattern.fullmatch(material[boundary + 2:])
    if match is None:
        return None
    subject = match['source']
    named_spell = allow_spell_reference and subject.casefold() == 'this spell'
    if not named_spell and not SourceReferenceSpec(source_name).matches(subject):
        return None
    return material[:boundary + 1]


def terminal_self_exile_body(text, *, source_name):
    body = _terminal_body(text, source_name=source_name, instruction_pattern=_SELF_EXILE)
    if body is not None or not isinstance(source_name, str):
        return body
    full_name = " ".join(source_name.split())
    if not full_name.endswith(("!", "?")):
        return None
    punctuated = re.compile(rf"Exile (?P<source>{re.escape(full_name)})", re.IGNORECASE)
    return _terminal_body(text, source_name=source_name, instruction_pattern=punctuated)


def terminal_self_shuffle_body(text, *, source_name):
    return _terminal_body(
        text, source_name=source_name, instruction_pattern=_SELF_SHUFFLE, allow_spell_reference=True,
    )


def terminal_self_bottom_body(text, *, source_name):
    return _terminal_body(
        text, source_name=source_name, instruction_pattern=_SELF_BOTTOM, allow_spell_reference=True,
    )


_CONDITIONAL_SELF_RETURN = re.compile(
    r"Then if (?P<condition>.+?), return (?P<source>.+?) to its owner['’]s hand\.",
    re.IGNORECASE,
)
_CONDITIONAL_RETURN_TEXT = {
    "an opponent has more life than you": ConditionalSpellReturn.OPPONENT_LIFE,
    "that player or that planeswalker's controller has more life than you": ConditionalSpellReturn.TARGET_OR_CONTROLLER_LIFE,
    "an opponent has more cards in hand than you": ConditionalSpellReturn.OPPONENT_HAND,
    "that player has more cards in hand than you": ConditionalSpellReturn.TARGET_HAND,
    "an opponent controls more creatures than you": ConditionalSpellReturn.OPPONENT_CREATURES,
}


def conditional_self_return_body(text, *, source_name):
    material = text.strip()
    positions = _top_level_positions(material, ". ")
    if not positions:
        return None
    boundary = positions[-1]
    match = _CONDITIONAL_SELF_RETURN.fullmatch(material[boundary + 2:])
    if match is None or not (
        match["source"].casefold() == "this spell" or SourceReferenceSpec(source_name).matches(match["source"])
    ):
        return None
    condition = _CONDITIONAL_RETURN_TEXT.get(match["condition"].casefold().replace("’", "'"))
    return (material[:boundary + 1], CONDITIONAL_SPELL_RETURN_MOVES[condition]) if condition is not None else None


def _parse_terminal_spell_move(text, source_name):
    conditional = conditional_self_return_body(text, source_name=source_name)
    if conditional is not None:
        return conditional
    parsers = ((terminal_self_exile_body, SELF_EXILE), (terminal_self_shuffle_body, SELF_SHUFFLE),
               (terminal_self_bottom_body, SELF_BOTTOM))
    for parser, move in parsers:
        body = parser(text, source_name=source_name)
        if body is not None:
            return body, move
    return None


def terminal_spell_move_effect_compiler(compile_effect, *, source_name, oracle_text, ordinary_spell):
    expected = _parse_terminal_spell_move(oracle_text, source_name) if ordinary_spell else None
    if expected is None and ordinary_spell:
        rows = tuple(line for line in oracle_text.splitlines() if line.strip())
        if len(rows) == 2 and fixed_miracle_declaration(rows[1]) is not None:
            # The separate as-drawn declaration is not a spell resolution instruction.
            expected = _parse_terminal_spell_move(rows[0], source_name)
    if expected is None:
        return compile_effect
    _, move = expected

    def compile_spell(text, **kwargs):
        existing = compile_effect(text,**kwargs)
        if existing[0] is not None:
            return existing
        parsed = _parse_terminal_spell_move(text, source_name)
        if parsed is None or parsed[1] != move:
            return existing
        compiled = compile_effect(parsed[0],**kwargs)
        if compiled[0] is None and move is SELF_EXILE:
            compiled = _closed_whole_hand_draw_opponent_damage(parsed[0], source_name=source_name) or compiled
        if compiled[0] is None or not compiled[1] or not compiled[3]:
            return existing
        return (move.template+'+'+compiled[0],compiled[1],compiled[2],
                tuple(dict.fromkeys((*compiled[3],move.mechanic))))
    return compile_spell


def _closed_whole_hand_draw_opponent_damage(text, *, source_name):
    from ..whole_hand_discard_model import WHOLE_HAND_DISCARD_OPERATION
    from .closed_effect_programs import ClosedEffectProgramTemplate
    from .damage_templates import fixed_damage_effect_template
    from .whole_hand_discard_templates import whole_hand_discard_draw_sequence_template

    positions = _top_level_positions(text, ". ")
    if positions is None or len(positions) != 1:
        return None
    boundary, = positions
    redraw = text[:boundary + 1]
    if ", then " not in redraw.casefold():
        return None
    hand = whole_hand_discard_draw_sequence_template(redraw)
    if hand is None or hand[2] is not None:
        return None
    discard, draw = hand[1]
    if (discard != {"op": WHOLE_HAND_DISCARD_OPERATION, "actor": "$controller", "players": ["$controller"]}
            or draw.get("op") != "draw" or draw.get("player") != "$controller" or draw.get("private") is not True):
        return None
    damage = fixed_damage_effect_template(text[boundary + 2:], card_name=source_name)
    if damage is None:
        return None
    damage_id, damage_effects, damage_targets, damage_mechanics = damage.compiled()
    if damage_id != "damage-each-opponent-v1" or damage_targets is not None:
        return None
    return ClosedEffectProgramTemplate(
        component_template_ids=(hand[0], damage_id),
        component_effect_counts=(2, 1),
        _effects=(*hand[1], *damage_effects),
        _target_schema=None,
        mechanic_ids=tuple(dict.fromkeys((*hand[3], *damage_mechanics))),
    ).compiled()


def closed_terminal_spell_move_program(program, *, body_is_closed, price_is_closed):
    move = terminal_spell_move(program.coverage)
    if move is None or move.capability not in program.capability_dependencies:
        return False
    if (getattr(program,'event',None)!='resolve' or getattr(program,'active_zone',None)!='stack'
            or not str(getattr(program,'ability_id','')).startswith('spell:') or program.destination!=move.destination):
        return False
    template = str(program.provenance.get('template_id') or '')
    prefix = move.template+'+'
    if not template.startswith(prefix):
        # The existing price owner checks its exact descriptor and prefix first.
        return price_is_closed(program,recognizers=(body_is_closed,))
    if program.cost_schema is not None:
        from ..rules.overload_shapes import fixed_overload_program_is_closed
        return fixed_overload_program_is_closed(program)
    body = replace(program,destination='graveyard',
        provenance={**program.provenance,'template_id':template[len(prefix):]},
        coverage=[value for value in program.coverage if value!=move.mechanic])
    return body_is_closed(body)
