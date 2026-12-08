"""Authorize only explicitly requested trigger-caused creature-token movement."""

from dataclasses import dataclass, replace
from _quorune_rules_native import native_triggered_creature_token_move_subject, native_triggered_token_move_cause_kind

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_state import ResolutionEffectSource
from ..entry_copy import copiable_oracle_id
from ..triggered_token_movement_model import CAPABILITY, HANDLER, TriggeredTokenMoveProhibitionSpec, TriggeredTokenMovementCause
from .ability_fragments import _fragment
from .context import SemanticNodeError
from .self_entry_counters import program_static_component_is_applicable


@dataclass(frozen=True, slots=True)
class TriggeredTokenMovementAbilityHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = "ability.static.triggered_token_movement_prohibition"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("101.2", "406.2", "603.7b", "608.2c", "701.21a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    def validate(self, descriptor):
        return _fragment(descriptor, handler_id=self.handler_id, event=self.event,
                         expected_type=TriggeredTokenMoveProhibitionSpec)

    def lower(self, descriptor, _context):
        return (self.validate(descriptor),)


def capture_triggered_token_move_cause(host, item, actor):
    if (item is None or actor not in host.active_seats or item.controller not in host.active_seats
            or not native_triggered_token_move_cause_kind(item.kind, item.context.get("currently_resolving"))
            or not any(entry is item for entry in host.state.stack)):
        return None
    return TriggeredTokenMovementCause(item.ref, item.stack_id, item.controller, actor)


def protected_move_cause_from_effect(host, effect, actor):
    if "_runtime_source" not in effect:
        return None
    source = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
    return capture_triggered_token_move_cause(host, item, actor)


def _active_triggered_token_guard(host, controller):
    handler = TriggeredTokenMovementAbilityHandler()
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != controller or source.zone != "battlefield" or source.phased_out:
            continue
        programs = host.semantics.runtime_handler_programs_for_oracle(
            copiable_oracle_id(source), active_zone="battlefield", event="continuous",
        )
        for program in programs:
            descriptors = tuple(value for value in program.handlers if value.get("handler_id") == HANDLER)
            if not descriptors or not host.semantic_program_is_current_trusted(program):
                continue
            if CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or CAPABILITY not in program.capability_dependencies:
                raise SemanticNodeError("Triggered token move protection lost its current static authority")
            if not program_static_component_is_applicable(host, program, source):
                continue
            for descriptor in descriptors:
                handler.validate(descriptor)
            return True
    return False


def _requires_guard(host, card, destination, transition_kind, cause, *, types=None):
    from ..zone_trigger_events import ZoneTransitionKind

    if (cause is None or not card.is_token or card.zone != "battlefield" or card.phased_out
            or card.controller != cause.controller or cause.actor != cause.controller
            or not (destination == "exile" or transition_kind is ZoneTransitionKind.SACRIFICE)):
        return False
    item = next((entry for entry in host.state.stack if entry.ref == cause.stack_ref and entry.stack_id == cause.stack_id), None)
    if capture_triggered_token_move_cause(host, item, cause.actor) != cause:
        raise SemanticNodeError("Requested token movement lost its original triggered authority")
    if types is None:
        types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return native_triggered_creature_token_move_subject(
        cause.controller, cause.actor, card.controller, card.zone, card.is_token, card.phased_out,
        destination, transition_kind is ZoneTransitionKind.SACRIFICE, types,
    )


def denies_triggered_token_move(host, card, destination, transition_kind, cause, *, types=None):
    return (_requires_guard(host, card, destination, transition_kind, cause, types=types)
            and _active_triggered_token_guard(host, cause.controller))


def filter_triggered_token_moves(host, changes, transition_kinds, cause):
    from ..zone_trigger_events import ZoneTransitionKind

    if cause is None:
        return changes, transition_kinds
    candidates = tuple((object_id, destination) for object_id, destination in changes
                       if object_id in host.state.cards and _requires_guard(
                           host, host.state.cards[object_id], destination,
                           (transition_kinds or {}).get(object_id, ZoneTransitionKind.ORDINARY), cause))
    if not candidates or not _active_triggered_token_guard(host, cause.controller):
        return changes, transition_kinds
    denied = frozenset(object_id for object_id, _ in candidates)
    return (tuple((object_id, destination) for object_id, destination in changes if object_id not in denied),
            {key: value for key, value in (transition_kinds or {}).items() if key not in denied})


def seal_triggered_token_move_intents(host, item, intents):
    """Attach cause only to ordinary requested battlefield movement, never a payment/cast/SBA."""
    from .intents import ExilePermanentIntent
    from .zone_move_intent import MoveObjectsSimultaneouslyIntent, MovePublicZoneSetIntent, ZoneMoveIntent
    from ..public_zone_moves import FixedMixedZoneExileSpec, MixedZoneExileScope
    from ..zone_trigger_events import ZoneTransitionKind

    def bind(intent):
        if type(intent) is ExilePermanentIntent:
            requested = True
        elif isinstance(intent, (MoveObjectsSimultaneouslyIntent, ZoneMoveIntent)):
            requested = "battlefield" in intent.expected_zones and (intent.destination == "exile"
                or intent.transition_kind is ZoneTransitionKind.SACRIFICE)
        elif isinstance(intent, MovePublicZoneSetIntent):
            spec = intent.spec
            requested = (spec.scope is MixedZoneExileScope.ARTIFACTS_CREATURES_LANDS_HANDS_AND_GRAVEYARDS
                         if isinstance(spec, FixedMixedZoneExileSpec)
                         else spec.destination.value == "exile" and spec.origin.value == "battlefield")
        else:
            return intent
        if not requested:
            return intent
        cause = capture_triggered_token_move_cause(host, item, intent.actor)
        return replace(intent, triggered_movement_cause=cause) if cause is not None else intent

    return tuple(bind(intent) for intent in intents)
