"""Detached output construction for a certified token repeat."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from .loop_token_outcome import token_cycle_outcome
from .model import CardInstance, DelayedTrigger
from .turn_history_model import TurnHistoryEvent

if TYPE_CHECKING:
    from .engine import CommanderEngine
    from .loop_entry_ping import EntryPing
    from .model import GameState


@dataclass(frozen=True, slots=True)
class TokenOutputProjection:
    """Rules-owned outputs only. The caller owns closure, consent and commitment."""

    tokens: tuple[CardInstance, ...]
    delayed: tuple[DelayedTrigger, ...]
    facts: tuple[TurnHistoryEvent, ...]
    timestamp_sequence: int
    ref_counters: dict[str, int]


def project_token_outputs(
    host: CommanderEngine, before: GameState, seat: str, *, additional_repeats: int,
    ping: EntryPing | None = None,
) -> TokenOutputProjection:
    """Rebind a native witness to fresh identities without modifying a game."""
    after = host.state
    if (type(additional_repeats) is not int or additional_repeats < 0
            or not token_cycle_outcome(before, after, seat, ping=ping)):
        raise ValueError("A token projection requires one verified native repeat.")
    assert before.turn_history is not None and after.turn_history is not None
    prior_board = before.players[seat].zones["battlefield"]
    token_templates = [after.cards[ref] for ref in after.players[seat].zones["battlefield"][len(prior_board):]]
    delayed_templates = after.delayed_triggers[len(before.delayed_triggers):]
    fact_templates = after.turn_history.events[len(before.turn_history.events):]
    timestamp_stride = after.timestamp_sequence - before.timestamp_sequence
    increments = {key: after.ref_counters.get(key, 0) - before.ref_counters.get(key, 0)
                  for key in before.ref_counters.keys() | after.ref_counters.keys()
                  if key != "decision" and after.ref_counters.get(key, 0) != before.ref_counters.get(key, 0)}
    if (increments.get("T") != len(token_templates) or increments.get("DT", 0) != len(delayed_templates)
            or set(increments) - {"T", "DT", "S", "TB", "yield_change:public", "yield_change:stack"}
            or any(delta <= 0 for delta in increments.values())):
        raise ValueError("The witness does not have a closed reference-allocation shape.")
    for offset, card in enumerate(token_templates, start=1):
        expected = f"T{before.ref_counters.get('T', 0) + offset}"
        if card.ref != expected or card.object_id != host._stable_runtime_id("token-object", expected):
            raise ValueError("The witness token does not match the native allocation sequence.")
    for offset, trigger in enumerate(delayed_templates, start=1):
        expected = f"DT{before.ref_counters.get('DT', 0) + offset}"
        if trigger.ref != expected or trigger.trigger_id != host._stable_runtime_id("delayed-trigger", expected):
            raise ValueError("The witness cleanup does not match the native allocation sequence.")

    tokens, delayed, facts = [], [], []
    for repeat in range(additional_repeats):
        bindings = {}
        for offset, template in enumerate(token_templates, start=1):
            ref = f"T{after.ref_counters['T'] + repeat * len(token_templates) + offset}"
            card = replace(template, ref=ref, object_id=host._stable_runtime_id("token-object", ref))
            bindings.update({template.ref: card.ref, template.object_id: card.object_id,
                             template.logical_object_id: card.logical_object_id})
        for offset, template in enumerate(delayed_templates, start=1):
            ref = f"DT{after.ref_counters['DT'] + repeat * len(delayed_templates) + offset}"
            bindings.update({template.ref: ref, template.trigger_id: host._stable_runtime_id("delayed-trigger", ref)})
        for template in token_templates:
            row = rebind_output_identities(template.to_dict(), bindings)
            row["zone_timestamp"] += (repeat + 1) * timestamp_stride
            if "acquired_control_timestamp" in row:
                row["acquired_control_timestamp"] += (repeat + 1) * timestamp_stride
            tokens.append(CardInstance.from_dict(row))
        delayed.extend(DelayedTrigger.from_dict(rebind_output_identities(template.to_dict(), bindings)) for template in delayed_templates)
        facts.extend(TurnHistoryEvent.from_dict(rebind_output_identities(template.to_dict(), bindings)) for template in fact_templates)
    counters = dict(after.ref_counters)
    for key, delta in increments.items():
        counters[key] += delta * additional_repeats
    return TokenOutputProjection(tuple(tokens), tuple(delayed), tuple(facts),
                                 after.timestamp_sequence + timestamp_stride * additional_repeats, counters)


def rebind_output_identities(value: Any, bindings: dict[str, str]) -> Any:
    if isinstance(value, str):
        return bindings.get(value, value)
    if isinstance(value, (list, tuple)):
        return [rebind_output_identities(entry, bindings) for entry in value]
    if isinstance(value, dict):
        return {bindings.get(key, key): rebind_output_identities(entry, bindings) for key, entry in value.items()}
    return value
