"""Fixed printed-order atomic clauses sharing one targeted player."""
from . import regex_working_set as re
from .draw_templates import fixed_draw_effect_template
from .mill_templates import fixed_mill_effect_template
from .life_templates import fixed_life_effect_template
from .affected_player_discard_templates import (
    fixed_affected_player_discard_effect_template, fixed_affected_player_hand_exile_effect_template,
    fixed_affected_player_hand_top_effect_template,
)
from .counter_placement_templates import fixed_player_counter_placement_effect_template

TARGET_PLAYER_SEQUENCE_CAPABILITY='resolution.effect.fixed_target_player_sequence'
TARGET_PLAYER_SEQUENCE_MECHANIC='fixed-target-player-effect-sequence'


def _leaf(text):
    if re.fullmatch(r"Target player reveals their hand[.]?", text, re.I):
        from .hand_inspection_templates import FixedHandInspectionTemplate, HandInspectionAction, HandInspectionMode

        return FixedHandInspectionTemplate(
            relation="any", mode=HandInspectionMode.REVEAL, action=HandInspectionAction.OBSERVE,
        ).compiled()
    for compiler in (fixed_draw_effect_template,fixed_mill_effect_template,fixed_life_effect_template,
            fixed_affected_player_discard_effect_template,fixed_affected_player_hand_exile_effect_template,
            fixed_affected_player_hand_top_effect_template, fixed_player_counter_placement_effect_template):
        value=compiler(text)
        if value is not None:return value if isinstance(value,tuple) else value.compiled()
    return None


def _half_library_draw_life_sequence(normalized):
    if normalized.casefold() != (
        "target player draws cards equal to half the number of cards in their library "
        "and loses half their life. round up each time."
    ):
        return None
    from ..fractional_quantity_model import HALF_LIBRARY_DRAW_MECHANIC, half_library_draw_effect
    from .fractional_player_templates import fractional_player_result_template

    loss = fractional_player_result_template("Target player loses half their life, rounded up.")
    effects = (half_library_draw_effect(), *loss.effects)
    mechanics = (
        TARGET_PLAYER_SEQUENCE_MECHANIC, HALF_LIBRARY_DRAW_MECHANIC, "cr-121-drawing-a-card", *loss.mechanics,
    )
    return "fixed-target-player-effect-sequence-v1", effects, loss.target_schema, mechanics


def opponent_sacrifice_discard_trigger_result(binding, body):
    from ..rules.target_player_sequences import OPPONENT_SACRIFICE_DISCARD_TEMPLATE, opponent_sacrifice_discard_sequence

    if ((binding.event.value, binding.variant, binding.active_zone) !=
            ("permanent.enter", "source_enters_or_attacks", "battlefield")
            or body != binding.body or " ".join(body.split()).casefold() != (
                "target opponent sacrifices a creature or planeswalker of their choice, discards a card, "
                "and loses 3 life. you draw a card and gain 3 life."
            )):
        return None
    effects, schema, mechanics = opponent_sacrifice_discard_sequence()
    return OPPONENT_SACRIFICE_DISCARD_TEMPLATE, effects, schema, mechanics


def fixed_target_player_sequence_template(text):
    normalized=' '.join(text.strip().split())
    if fractional := _half_library_draw_life_sequence(normalized):
        return fractional
    match=re.fullmatch(r'Target (?P<relation>player|opponent) (?P<body>.+)',normalized,re.I)
    if match is None or any(token in normalized for token in ('"','(',')','{')):return None
    verbs = r"(?:draws|mills|discards|exiles|loses|gains|gets|chooses|reveals|puts(?=\s+(?:a|one|two|three)\s))"
    parts = re.split(
        rf",?\s+(?:and|then)\s+(?={verbs}\b)|,\s+(?={verbs}\b)|\.\s+(?=You (?:gain|lose)\b)",
        match["body"].replace(", and ", " and "), flags=re.I,
    )
    if not 2<=len(parts)<=4:return None
    relation=match['relation'].casefold();effects=[];mechanics=[];schema=None
    for part in parts:
        clause=part.strip().rstrip('.')+'.'
        controller=bool(re.match(r'You (?:gain|lose)\b',clause,re.I))
        if not controller:clause='Target '+relation+' '+clause
        compiled=_leaf(clause)
        if compiled is None or len(compiled[1])!=1:return None
        if controller:
            if compiled[2] is not None or compiled[1][0].get('op')!='life' or compiled[1][0].get('player')!='$controller':return None
        else:
            child_schema={**compiled[2],'player_relation':compiled[2].get('player_relation','any')} if compiled[2] is not None else None
            if child_schema is None or schema is not None and schema!=child_schema:return None
            schema=child_schema
        effects.extend(compiled[1]);mechanics.extend(compiled[3])
    return ('fixed-target-player-effect-sequence-v1',tuple(effects),schema,
        tuple(dict.fromkeys((TARGET_PLAYER_SEQUENCE_MECHANIC,*mechanics))))
