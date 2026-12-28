"""Retain counter observations for source-bound draws and casts across zone changes."""


def capture(host, source, program):
    from .discarded_card_cast import discarded_card_cast_source_context
    from .source_time_reward import capture as time_context
    from .public_quantity_mana_shapes import source_counter_mana_trigger_context

    return {
        **source_counter_mana_trigger_context(source, program),
        **discarded_card_cast_source_context(host, source, program),
        **time_context(source, program),
    }


def pin_departures(host, cards, *, error_type):
    from .discarded_card_cast import pin_discarded_card_cast_departure
    from ..counter_placement_events import pin_placement_recipient_departures
    from .source_time_reward import pin_departure
    from .public_quantity_mana_shapes import pin_source_counter_mana_departures

    for observe in (pin_source_counter_mana_departures, pin_discarded_card_cast_departure,
                    pin_departure, pin_placement_recipient_departures):
        observe(host, cards, error_type=error_type)


def check_hand_and_counter_requirements(program, required, blockers, checks):
    from .source_time_reward import program_dependencies
    for check in (*checks, program_dependencies):
        try:
            required.update(check(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_cast_hand_refill_or_matching_discard:invalid:{exc}")
