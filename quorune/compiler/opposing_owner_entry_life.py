"""Bind owner and previous-controller results to their printed zone changes."""

from . import regex_working_set as re
from ..replacement.immutable import thaw_value
from ..rules.opposing_owner_entry_life import (
    OPPOSING_OWNER_ENTRY_EVENT, OPPOSING_OWNER_ENTRY_LIFE_MECHANIC, OPPOSING_OWNER_ENTRY_VARIANT,
    opposing_owner_entry_condition, opposing_owner_entry_life_effect,
)


_TRIGGER = re.compile(
    r"Whenever a nonland permanent an opponent owns enters(?: the battlefield)? under your control, (?P<body>.+)",
    re.IGNORECASE,
)
_OWNER_DEPARTURE = re.compile(
    r"Whenever a nontoken permanent is put into a player['’]s graveyard from the battlefield, "
    r"(?P<body>that player loses 1 life[.])",
    re.IGNORECASE,
)
_OWNER_VARIANT = "nontoken_permanent_graveyard_owner"
_BODY = "they lose life equal to its mana value."
_TEMPLATE = "fixed-opposing-owner-entry-mana-value-life-v1"


def opposing_owner_entry_binding(material_line, *, spec):
    if departure := _OWNER_DEPARTURE.fullmatch(material_line):
        from ..rules.event_player_result_shapes import NONTOKEN_OWNER_LOSS_TEMPLATE, nontoken_graveyard_condition

        return spec(
            "permanent.graveyard", _OWNER_VARIANT, departure["body"], NONTOKEN_OWNER_LOSS_TEMPLATE,
            "trigger-event-normalized-zone-change", condition=nontoken_graveyard_condition(),
        )
    match = _TRIGGER.fullmatch(material_line)
    if match is None:
        return None
    return spec(
        OPPOSING_OWNER_ENTRY_EVENT, OPPOSING_OWNER_ENTRY_VARIANT, match["body"],
        _TEMPLATE, "trigger-event-normalized-zone-change", condition=opposing_owner_entry_condition(),
    )


def opposing_owner_entry_result(binding, body):
    if binding.active_zone != "battlefield" or body != binding.body:
        return None
    if binding.event.value == "permanent.graveyard" and binding.variant == _OWNER_VARIANT:
        from ..rules.event_player_result_shapes import (
            NONTOKEN_OWNER_LOSS_TEMPLATE, nontoken_graveyard_condition, nontoken_owner_loss_effect,
        )
        from .event_player_results import EVENT_PLAYER_RESULT_MECHANIC

        condition = binding.event_condition
        if (body.casefold() == "that player loses 1 life." and condition == nontoken_graveyard_condition()
                and condition["value"] is False):
            return (NONTOKEN_OWNER_LOSS_TEMPLATE, (nontoken_owner_loss_effect(),), None,
                    ("cr-119-life", EVENT_PLAYER_RESULT_MECHANIC))
        return None
    if (binding.event.value == "artifact.graveyard" and binding.variant == "opponent_controlled_artifact_graveyard"
            and binding.event_condition == {"field": "previous_controller", "op": "ne", "value": "$source.controller"}
            and body.casefold() == "this creature deals 1 damage to that player."):
        from .event_player_results import EVENT_PLAYER_DAMAGE_MECHANIC, EVENT_PLAYER_RESULT_MECHANIC

        damage = {"op": "damage", "source": "$source", "target": "$context.previous_controller", "amount": 1}
        return ("fixed-event-player-damage-v1", (damage,), None,
                ("cr-120-damage", EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC))
    if (
        (binding.event.value, binding.variant) != (OPPOSING_OWNER_ENTRY_EVENT, OPPOSING_OWNER_ENTRY_VARIANT)
        or thaw_value(binding.event_condition) != opposing_owner_entry_condition()
        or " ".join(body.split()).casefold() != _BODY
    ):
        return None
    return _TEMPLATE, (opposing_owner_entry_life_effect(),), None, (OPPOSING_OWNER_ENTRY_LIFE_MECHANIC,)
