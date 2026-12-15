"""Validate the persisted same-turn life-gain watcher."""

FIELD = "same_turn_life_gain_opponent_loss"
EVENT = "life.gained"
LABEL = "Each opponent loses the life you gained"


def validate_watcher(trigger):
    if (trigger.condition != {FIELD: 1} or type(trigger.condition[FIELD]) is not int
            or trigger.event_kind != EVENT or trigger.label != LABEL or trigger.once is not False
            or type(trigger.controller) is not str or not trigger.controller
            or type(trigger.active) is not bool or trigger.stack_template != {}
            or type(trigger.created_turn_sequence) is not int or trigger.created_turn_sequence < 0
            or type(trigger.expires_turn_sequence) is not int
            or trigger.expires_turn_sequence != trigger.created_turn_sequence
            or trigger.source_object_id is not None or trigger.source_logical_object_id is not None
            or trigger.referred_object_ids):
        raise ValueError("Life-gain watch requires the exact separate same-turn subscription")


def validate_optional_watcher(trigger):
    if FIELD in trigger.condition:
        validate_watcher(trigger)
