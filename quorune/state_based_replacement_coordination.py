from __future__ import annotations

"""Authenticated suspension of state-based destruction and zone choices."""

from typing import Any, Mapping, Sequence, TYPE_CHECKING
from contextvars import ContextVar
from contextlib import contextmanager

from .replacement.immutable import immutable_fingerprint, thaw_value
from .replacement.model import ReplacementEffectError
from .replacement.ordering import replacement_choice_payload
from .replacement.ordering import ReplacementChoiceRequired
from .state_based_actions import StateBasedActionBatch

if TYPE_CHECKING:
    from .state_based_execution import StateBasedActionRead, StateBasedExecutionPlan

_CURRENT_SELECTIONS: ContextVar[tuple[Any, ...]] = ContextVar("state_based_replacement_selections", default=())
_CURRENT_ZONE_SELECTIONS: ContextVar[tuple[Any, ...]] = ContextVar("state_based_zone_replacement_selections", default=())


def log_state_based_counter_annihilation(host: Any, batch: Any, changes: Sequence[Any]) -> None:
    host._log(None, "state.counters_annihilated",
              "State-based actions removed opposing +1/+1 and -1/-1 counters.",
              {"changes": changes}, importance=2,
              changed_objects=[object_id for object_id, _ in batch.counter_pairs_to_remove
                               if host.state.cards[object_id].zone == "battlefield"])


def prepare_state_based_execution_or_choice(
    host: Any, inputs: StateBasedActionRead,
) -> tuple[StateBasedActionBatch, StateBasedExecutionPlan | None]:
    from .state_based_execution import prepare_state_based_execution
    from .state_based_legend_choices import coordinate_state_based_legend_choices
    from .rules.sectors import coordinate_sectors

    detected = inputs.batch
    if coordinate_sectors(host):
        return detected, None
    batch = coordinate_state_based_legend_choices(
        host, detected, pending=inputs.pending_legend, groups=inputs.legend_groups,
    )
    if batch is None:
        return detected, None
    selected = _CURRENT_SELECTIONS.get()
    zone_selected = _CURRENT_ZONE_SELECTIONS.get()
    _CURRENT_SELECTIONS.set(())
    _CURRENT_ZONE_SELECTIONS.set(())
    try:
        execution=prepare_state_based_execution(host, batch, replacement_selections=selected,
                                             zone_replacement_selections=zone_selected)
        from .composition_state_based_order import prepare_state_based_compositions
        return detected, prepare_state_based_compositions(host, execution, selected, zone_selected)
    except ReplacementChoiceRequired as required:
        issue_state_based_replacement_choice(host, required, selected, zone_selected)
        return detected, None


@contextmanager
def state_based_replacement_selections(destruction,zone):
    token=_CURRENT_SELECTIONS.set(tuple(destruction));zone_token=_CURRENT_ZONE_SELECTIONS.set(tuple(zone))
    try:yield
    finally:
        _CURRENT_SELECTIONS.reset(token);_CURRENT_ZONE_SELECTIONS.reset(zone_token)


def saga_transition_kinds(saga_ids: Sequence[str]):
    """Preserve sacrifice even when another state-based action moves the same object."""
    from .zone_trigger_events import ZoneTransitionKind, uniform_transition_kind_map
    return uniform_transition_kind_map(saga_ids, ZoneTransitionKind.SACRIFICE)


def prepare_state_based_zone_replacements(host, destruction, companions, saga_ids, selections):
    from .destruction import _canonical_selections
    from .semantic_runtime.zone_replacements import prepare_zone_change_replacement_batch
    selected = _canonical_selections(selections)
    order = destruction.destruction_event_order or destruction.destroyed_object_ids
    changes = tuple((object_id, 'graveyard') for object_id in order) + tuple(companions)
    if not changes:return ()
    prepared = prepare_zone_change_replacement_batch(host, changes,
            transition_kinds=saga_transition_kinds(saga_ids),
            selections=tuple(thaw_value(value) for value in selected))
    return tuple(prepared.items())


def state_based_replacement_frame(host: Any, *, include_legend_choices: bool = True) -> dict[str, Any]:
    from .state_based_legend_choices import current_legend_choices
    battlefield = []
    for card in sorted(host.state.cards.values(), key=lambda value: value.object_id):
        if card.zone != "battlefield":
            continue
        data = host._effective_card_data(card)
        from .ability_fragments import canonical_ability_fragment_dicts
        legend = {}
        if getattr(host.state, 'legend_rule_choice_version', None) == 1:
            from .carddb_characteristics import public_object_rules_names

            legend['name'] = data.get('name')
            names = public_object_rules_names(card, data)
            if names and names != (legend['name'],):
                legend['rules_names'] = list(names)
        battlefield.append({
            **legend,
            "object_id": card.object_id, "logical_object_id": card.logical_object_id,
            "controller": card.controller, "phased_out": card.phased_out,
            "attached_to": card.attached_to, "marked_damage": card.marked_damage,
            "counters": dict(card.counters), "regeneration_shields": card.regeneration_shields,
            "type_line": data.get("type_line"), "keywords": list(data.get("keywords", ())),
            "power": data.get("power"), "toughness": data.get("toughness"),
            "ability_fragments": canonical_ability_fragment_dicts(data.get("ability_fragments", ())),
        })
    from .turn_direction import directed_participants

    order, live = directed_participants(host.state, host.active_seats)
    return {**({'legend_choices': current_legend_choices().to_dict()}
               if include_legend_choices and current_legend_choices() is not None else {}),
            "active_player": host.state.active_player, "phase": host.state.phase, "step": host.state.step,
            "turn_sequence": host.state.turn_sequence, "stack_refs": [item.ref for item in host.state.stack],
            "battlefield": battlefield, "turn_order": list(order),
            "active_seats": list(live)}


def issue_state_based_replacement_choice(host: Any, required: Any, selections: Sequence[Any], zone_selections: Sequence[Any] = ()) -> None:
    chooser = required.pending.choice.chooser
    from .semantic_runtime.zone_life_followup import zone_life_is_pending

    event_kinds={event.kind for event in required.batch.events}
    from .semantic_runtime.graveyard_exile import direct_token_is_pending

    zone_choice = (event_kinds == {'zone.change'} or zone_life_is_pending(required.batch)
                   or direct_token_is_pending(required.batch))
    if not zone_choice and event_kinds != {'permanent.destroy'}:
        raise ReplacementEffectError('State-based replacement event domain is unsupported')
    continuation={"replacement_resume_kind": "state_based_zone_change" if zone_choice else "state_based_destruction",
                  "state_based_frame": state_based_replacement_frame(host),
                  "replacement_selections": [thaw_value(value) for value in (zone_selections if zone_choice else selections)],
                  "replacement_batch": required.batch.to_dict(),
                  "replacement_effects": [effect.to_dict() for effect in required.effects]}
    if zone_choice:continuation['state_based_destruction_selections']=[thaw_value(value) for value in selections]
    host.permissions.issue(
        kind="replacement.order", role="pilot", actors=[chooser], allowed_actions=["choose"],
        payload_by_actor={chooser: replacement_choice_payload(required.pending, required.effects)},
        continuation=continuation,
    )


def resume_state_based_replacement(host: Any, restored: Any, selection: Any, *, error_type: type[Exception]) -> None:
    from .state_based_legend_choices import state_based_legend_choices
    with state_based_legend_choices(host, restored.state_based_frame.get('legend_choices')):
        _resume_state_based_replacement(host, restored, selection, error_type=error_type)


def _resume_state_based_replacement(host: Any, restored: Any, selection: Any, *, error_type: type[Exception]) -> None:
    frame = thaw_value(restored.state_based_frame)
    current = state_based_replacement_frame(host)
    if 'turn_order' not in frame:  # Retain the closed legacy frame contract.
        current = {key: value for key, value in current.items() if key not in {'turn_order', 'active_seats'}}
    # Nested counters and flags are typed. Ordinary Python equality lets
    # True pass for a count of one, including on a reloaded continuation.
    if (immutable_fingerprint(frame) != immutable_fingerprint(current)
            or tuple(restored.batch.apnap_order) != tuple(host.apnap_order())):
        raise error_type("State-based replacement inputs changed before resume")
    try:
        zone_choice = restored.resume_kind == 'state_based_zone_change'
        chosen = (*restored.replacement_selections, selection)
        with state_based_replacement_selections(
            restored.state_based_destruction_selections if zone_choice else chosen,
            chosen if zone_choice else (),
        ):
            waiting = host._stabilize()
    except ReplacementEffectError as exc:
        raise error_type(str(exc)) from exc
    if not waiting:
        host._grant_priority(host.state.active_player)


def decode_state_based_replacement(continuation_type, value: Mapping[str, Any], batch: Any, effects: Any):
    frame = value["state_based_frame"]
    expected = {"active_player", "phase", "step", "turn_sequence", "stack_refs", "battlefield"}
    if not isinstance(frame, Mapping) or set(frame) not in (
            expected, expected | {'turn_order', 'active_seats'},
            expected | {'turn_order', 'active_seats', 'legend_choices'}):
        raise ReplacementEffectError("State-based replacement frame fields are malformed")
    if 'legend_choices' in frame:
        from .state_based_legend_model import legend_choices_from_frame
        try:
            legend_choices_from_frame(frame)
        except (TypeError, ValueError) as exc:
            raise ReplacementEffectError('State-based legend selections are malformed') from exc
    if (type(frame['active_player']) is not str or not frame['active_player']
            or type(frame["turn_sequence"]) is not int
            or frame["turn_sequence"] < 0 or not isinstance(frame["battlefield"], (list, tuple))):
        raise ReplacementEffectError("State-based replacement frame identity is malformed")
    if 'turn_order' in frame:
        from .turn_priority_model import apnap_participants
        try:
            if any(not isinstance(frame[key], (list, tuple)) for key in ('turn_order', 'active_seats')):
                raise ValueError('Seat collections must be arrays')
            order = apnap_participants(frame['turn_order'], frame['active_seats'], frame['active_player'])
        except ValueError as exc:
            raise ReplacementEffectError('State-based replacement frame seats are malformed') from exc
        if order != batch.apnap_order:
            raise ReplacementEffectError('State-based replacement participants do not match the batch')
    elif frame['active_player'] not in batch.apnap_order:
        raise ReplacementEffectError('Legacy state-based replacement turn anchor is not a participant')
    zone_choice = value['replacement_resume_kind'] == 'state_based_zone_change'
    from .semantic_runtime.zone_life_followup import zone_life_is_pending

    from .semantic_runtime.graveyard_exile import direct_token_is_pending

    if not (zone_choice and (zone_life_is_pending(batch) or direct_token_is_pending(batch))) and any(
        event.kind != ('zone.change' if zone_choice else 'permanent.destroy') for event in batch.events
    ):
        raise ReplacementEffectError("State-based destruction continuation has wrong event kind")
    from .replacement.replay import _decode_combat_selections
    from .replacement.immutable import FrozenMap
    prior = _decode_combat_selections({'replacement_selections':value['state_based_destruction_selections']}) if zone_choice else ()
    return continuation_type(batch=batch, effects=effects, resume_kind=value['replacement_resume_kind'],
                             state_based_frame=FrozenMap(frame), replacement_selections=_decode_combat_selections(value),
                             state_based_destruction_selections=prior)
