from __future__ import annotations

from . import regex_working_set as re
from ..rules.source_references import SourceReferenceSpec
from ..source_damage_death import SOURCE_DAMAGE_DEATH_CAPABILITY, SOURCE_DAMAGE_DEATH_FIELD
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec


SOURCE_DAMAGE_DEATH_VARIANT = 'source_damage_death_history'


def source_damage_death_binding(text, *, card_name):
    source = SourceReferenceSpec(card_name).regex_pattern if card_name else r'(?!)'
    if re.fullmatch(
        r"Whenever a creature an opponent controls dies, if "
        rf"(?:this creature|{source}) dealt damage to it this turn, draw a card\.",
        text, re.I,
    ):
        from ..source_damage_death import (
            OPPOSING_DEATH_DRAW_CAPABILITY, OPPOSING_DEATH_DRAW_TEMPLATE, opposing_death_draw_condition,
        )

        return FixedPublicEventBindingSpec(
            event="creature.dies", variant=SOURCE_DAMAGE_DEATH_VARIANT, body="Draw a card.",
            template_id=OPPOSING_DEATH_DRAW_TEMPLATE, mechanic="trigger-event-normalized-zone-change",
            condition=opposing_death_draw_condition(),
            capabilities=(SOURCE_DAMAGE_DEATH_CAPABILITY, OPPOSING_DEATH_DRAW_CAPABILITY),
        )
    match = re.fullmatch(r'Whenever a creature(?P<flying> with flying)? dealt damage by '
        rf'(?:this creature|{source}) this turn dies, (?P<body>.+)', text, re.I)
    if match is None:
        return None
    condition = {'field': SOURCE_DAMAGE_DEATH_FIELD, 'op': 'eq', 'value': True}
    if match['flying']:
        condition = {'all': [condition, {'field': 'keywords', 'op': 'contains_any', 'value': ['flying']}]}
    return FixedPublicEventBindingSpec(event='creature.dies', variant=SOURCE_DAMAGE_DEATH_VARIANT,
        body=match['body'], template_id='fixed-counter-source-damage-death-trigger-v1',
        mechanic='trigger-event-normalized-zone-change', condition=condition,
        capabilities=(SOURCE_DAMAGE_DEATH_CAPABILITY,))
