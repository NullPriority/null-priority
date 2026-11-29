from __future__ import annotations

"""Closed public binding grammar for committed life changes."""

from ..life_change import FIRST_LIFE_GAIN_CAPABILITY, FIRST_LIFE_GAIN_EVENT
from . import regex_working_set as re
from .public_event_binding_spec import (
    FixedPublicEventBindingSpec, public_event_binding as _spec,
    public_event_source_subject as _source_subject,
)


_FIRST_LIFE_GAIN = re.compile(
    r'(?:When|Whenever) you gain life for the first time (each turn|during each of your turns), (?P<body>.+)', re.I,
)


def _first_life_gain_spec(material_line):
    match = _FIRST_LIFE_GAIN.fullmatch(material_line)
    if match is None:
        return None
    condition = {'field': 'player', 'op': 'eq', 'value': '$source.controller'}
    if match[1].casefold() != 'each turn':
        condition = {'all': [condition, {'field': 'active_player', 'op': 'eq', 'value': '$source.controller'}]}
    return _spec(FIRST_LIFE_GAIN_EVENT, 'controller_first_life_gain', match['body'],
        'fixed-counter-controller-first-life-gain-trigger-v1', 'trigger-event-normalized-life-gain',
        condition=condition, capabilities=(FIRST_LIFE_GAIN_CAPABILITY,))


def _opponent_life_gain_paid_graveyard_return_spec(material_line):
    from ..rules.graveyard_self_return import (
        GRAVEYARD_SELF_RETURN_CAPABILITY, graveyard_opponent_life_gain_condition,
    )
    match = re.fullmatch(
        r"Whenever an opponent gains life, "
        r"(?P<body>you may pay \{R\}\. If you do, return this card from your graveyard to your hand\.)",
        material_line, re.I,
    )
    if match is None:
        return None
    return _spec(
        "life.gained", "opponent_life_gain_paid_graveyard_return", match["body"],
        "fixed-opponent-life-gain-paid-graveyard-return-v1", "trigger-event-normalized-life-gain",
        condition=graveyard_opponent_life_gain_condition(),
        capabilities=(GRAVEYARD_SELF_RETURN_CAPABILITY,), active_zone="graveyard",
    )


def _opponent_life_gain_self_counters_spec(material_line):
    match = re.fullmatch(
        r"Whenever an opponent gains life, "
        r"(?P<body>put that many \+1/\+1 counters on this creature\.)",
        material_line, re.I,
    )
    if match is None:
        return None
    return _spec(
        "life.gained", "opponent_life_gain_self_counters", match["body"],
        "fixed-counter-opponent-life-gain-self-counters-v1", "trigger-event-normalized-life-gain",
        condition={"field": "player", "op": "ne", "value": "$source.controller"},
    )


def _opponent_first_own_turn_life_loss_spec(material_line, *, card_name):
    from ..rules.first_own_turn_life_loss import CAPABILITY, EVENT, MECHANIC, TEMPLATE, VARIANT, first_own_turn_loss_condition

    match = re.fullmatch(
        r"Whenever an opponent loses life for the first time during each of their turns, "
        r"(?P<body>put a \+1/\+1 counter on (?P<source>.+?) and draw a card\.)",
        material_line, re.I,
    )
    if match is None or not _source_subject(match["source"], card_name=card_name):
        return None
    return _spec(
        EVENT, VARIANT, match["body"], TEMPLATE, MECHANIC,
        condition=first_own_turn_loss_condition(),
        capabilities=(CAPABILITY, "counter.producer.fixed_effect", "zone.draw.library_to_hand"),
    )


def _opponent_life_loss_spec(material_line):
    from ..life_change import LIFE_LOSS_CAPABILITY, LIFE_LOSS_EVENT
    from ..rules.event_outcome_shapes import opponent_life_loss_condition

    match = re.fullmatch(
        r"(?:When|Whenever) an opponent loses life, "
        r"(?P<body>you gain that much life|that player mills that many cards)\.?", material_line, re.I,
    )
    if match is None:
        return None
    return _spec(LIFE_LOSS_EVENT, "opponent_life_loss", match["body"],
        "fixed-counter-opponent-life-loss-result-v1", "trigger-event-normalized-life-loss",
        condition=opponent_life_loss_condition(), capabilities=(LIFE_LOSS_CAPABILITY,))


def fixed_public_life_event_binding_spec(
    material_line: str, *, card_name: str | None = None,
) -> FixedPublicEventBindingSpec | None:
    return (
        _opponent_first_own_turn_life_loss_spec(material_line, card_name=card_name)
        or _first_life_gain_spec(material_line)
        or _opponent_life_gain_paid_graveyard_return_spec(material_line)
        or _opponent_life_gain_self_counters_spec(material_line)
        or _opponent_life_loss_spec(material_line)
    )
