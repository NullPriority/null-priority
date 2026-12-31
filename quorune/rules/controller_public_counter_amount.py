"""Connect native attack-owned public counter quantities to current game facts."""

from ..native_rules import native as _native

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackTransitionEvent
from ..counter_state import player_counter_snapshot
from ..compiler.earthbend_templates import earthbend_target_schema
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_aftermath_kind


CONTROLLER_PUBLIC_COUNTER_COUNT_KIND = _native.CONTROLLER_PUBLIC_COUNTER_COUNT_KIND
CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY = _native.CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY


def uses_controller_public_counter_count(value):
    return _native.native_uses_controller_counter_count(value)


def controller_public_counter_count_program_dependencies(program):
    return _native.controller_counter_attack_program_dependencies(
        program, contains_aftermath_kind, earthbend_target_schema, thaw_value, CURRENT_ABILITY_FRAGMENT_COVERAGE,
    )


def bind_controller_public_counter_count(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    trusted = program is not None and host.semantic_program_is_current_trusted(program)
    required = controller_public_counter_count_program_dependencies(program) if trusted else ()
    _native.check_ctr_attack_frame(program, item, effect, required, trusted)
    transition = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    counters = player_counter_snapshot(host.state.players[item.controller])
    return _native.bind_controller_counter_attack_native(item, effect, transition, host.active_seats,
                                                       host.state.turn_sequence, counters)
