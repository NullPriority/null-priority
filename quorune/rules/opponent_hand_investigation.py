"""Resolve the public hand-size comparison once before sequential Investigates."""

from ..player_maximum import current_player_metric_values
from ..player_maximum_model import PlayerMaximumSpec
from ..team import TeamLedger
from .p2_sa_13 import wojek_investigator_clue_count


def bind_upkeep_investigation(state, item, effect):
    if (item.kind != "triggered_ability" or item.context.get("event") != "step.begin"
            or item.context.get("step") != "upkeep" or item.context.get("currently_resolving") is not True):
        raise ValueError("Hand-size investigation requires an upkeep trigger")
    actor = item.controller
    ledger = TeamLedger.read(state)
    values = current_player_metric_values(state, PlayerMaximumSpec("hand_count"))
    sizes = {seat: count for seat, count in values if seat == actor or ledger.are_opponents(actor, seat)}
    return {**effect, "count": wojek_investigator_clue_count(controller=actor, hand_sizes=sizes)}
