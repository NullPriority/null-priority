"""Win when the exact opponent designated on the current transformed face loses."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..player_result_events import PLAYER_LOST_GAME_EVENT
from ..replacement.immutable import thaw_value
from .transform_opponent_designation import CAPABILITY as DESIGNATION_CAPABILITY, current_transform_opponent


CAPABILITY = "trigger.event.linked_transform_opponent_loss"
TEMPLATE = "transformed-opponent-loss-controller-win-v1"
FIELD = "linked_transform_opponent_lost"
DEPENDENCIES = (CAPABILITY, DESIGNATION_CAPABILITY, "effect.player.game_win", "trigger.placement.apnap")


def transform_opponent_win_condition():
    return {"field": FIELD, "op": "truthy", "value": True}


def transform_opponent_win_effect():
    return {"op": "win_game", "player": "$controller"}


def transform_opponent_win_runtime_dependencies(program):
    condition = thaw_value(program.event_condition)
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and (not isinstance(condition, dict) or condition.get("field") != FIELD)):
        return ()
    if ((program.event, program.active_zone) != (PLAYER_LOST_GAME_EVENT, "battlefield")
            or condition != transform_opponent_win_condition() or condition["value"] is not True
            or thaw_value(program.effects) != [transform_opponent_win_effect()]
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or program.provenance.get("template_id") != TEMPLATE
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage):
        raise ValueError("The transformed win requires its original untargeted chosen-opponent loss trigger")
    return DEPENDENCIES



def victory_runtime_dependencies(program):
    """Dispatch the scoped win programs while retaining upkeep-specific recognition."""
    from .upkeep_game_win import upkeep_game_win_runtime_dependencies
    from .selected_untap_price import selected_untap_win_runtime_dependencies
    from .state_triggers import SOURCE_CHARGE_WIN_CAPABILITY, state_trigger_runtime_dependencies

    if SOURCE_CHARGE_WIN_CAPABILITY in program.capability_dependencies:
        return state_trigger_runtime_dependencies(program)
    return (transform_opponent_win_runtime_dependencies(program) or selected_untap_win_runtime_dependencies(program)
            or upkeep_game_win_runtime_dependencies(program))


def chosen_transform_opponent_lost(state, source, condition, occurrence):
    if condition != transform_opponent_win_condition() or condition.get("value") is not True:
        raise ValueError("The transform opponent loss condition is malformed")
    player, reason = occurrence.get("player"), occurrence.get("reason")
    if (type(player) is not str or player not in state.players or state.players[player].in_game
            or type(reason) is not str or not reason):
        raise ValueError("The chosen opponent comparison requires a committed player loss")
    return current_transform_opponent(source) == player
