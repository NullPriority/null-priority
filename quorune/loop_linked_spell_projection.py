"""Preserve copy incarnations and spell facts between native repeats."""

from collections import Counter
from dataclasses import replace

from .loop_priority_interval import (
    PriorityInterval, at_projected_priority, open_projected_priority, settle_projected_window,
)
from .mana import ManaPlanError, auto_plan_payment


def project_linked_spell_repeats(session, before, plan, extra: int, holds) -> bool:
    host, state = session.engine, session.state
    seat = plan.seat
    if extra < 1 or before.turn_history is None or state.turn_history is None:
        return False
    phases = plan.phases()
    casts_per_repeat = len(phases)
    new_cards = state.cards.keys() - before.cards.keys()
    if len(new_cards) != casts_per_repeat:
        return False
    counters = state.ref_counters
    copies = {state.cards[oid].ref: state.cards[oid] for oid in new_cards}
    expected_refs = [f"O{counters.get('O', 0) - index}" for index in reversed(range(casts_per_repeat))]
    if set(copies) != set(expected_refs):
        return False
    templates = [copies[ref] for ref in expected_refs]
    if any(copy.zone != "outside" or not copy.is_card_copy or copy.annotations.get("copied_from") != plan.original
           or set(copy.annotations) != {"copied_from", "copy_overrides"} or copy.active_face is not None
           or copy.zone_change_counter != 2 or copy.object_id != host._stable_runtime_id("copy-object", copy.ref)
           for copy in templates):
        return False
    interval = PriorityInterval.measure(before, state)
    timestamp_step = state.timestamp_sequence - before.timestamp_sequence
    if (interval is None or not interval.has_reopening_steps() or not interval.changes_only("O", "S")
            or (interval.refs.get("O"), interval.refs.get("S"), timestamp_step)
            != (casts_per_repeat, 2 * casts_per_repeat, 3 * casts_per_repeat)):
        return False

    facts = state.turn_history.events[len(before.turn_history.events):]
    if len(facts) != casts_per_repeat or any(
        fact.kind != "spell_cast" or fact.actor != seat or fact.origin != "exile"
        or fact.object_incarnation != f"{copy.object_id}@1" or fact.target is not None or fact.target_object_incarnation is not None
        for copy, fact in zip(templates, facts, strict=True)
    ):
        return False
    old_ledger, ledger = before.spell_resolution_name_ledger, state.spell_resolution_name_ledger
    if (old_ledger is None or ledger is None or old_ledger.cast_history is None or ledger.cast_history is None
            or old_ledger.pending or ledger.pending):
        return False
    expected_history = old_ledger.cast_history
    for copy in templates:
        expected_history = expected_history.note_cast(caster=seat, names=(copy.printed_name,))
    if replace(old_ledger, cast_history=expected_history) != ledger:
        return False
    for actor, player in state.players.items():
        if {key: val for key, val in player.stats.items() if key != "decision_optimization"} != {
            key: val for key, val in before.players[actor].stats.items() if key != "decision_optimization"
        }:
            return False

    # The ordinary allocator can alternate which colors it spends as the
    # pool grows. Verify each omitted payment against its actual public pool.
    generated: Counter[str] = Counter()
    for _, _, bundle in plan.mana_actions:
        generated.update(dict(bundle))
    pool = dict(state.players[seat].mana_pool)
    for _ in range(extra):
        for phase in phases:
            available = {color: count + generated[color] for color, count in pool.items()}
            try:
                payment = auto_plan_payment({"GENERIC": 2}, (), starting_pool=available).payment
            except ManaPlanError:
                return False
            after = {color: count - payment[color] for color, count in available.items()}
            gain = dict(phase.gain)
            if any(after[color] - count != gain.get(color, 0) for color, count in pool.items()):
                return False
            pool = after

    cast_history = ledger.cast_history
    for index in range(1, extra + 1):
        for offset, (copy, fact) in enumerate(zip(templates, facts, strict=True), 1):
            ref = f"O{counters['O'] + (index - 1) * casts_per_repeat + offset}"
            oid = host._stable_runtime_id("copy-object", ref)
            if oid in state.cards:
                return False
            state.cards[oid] = replace(copy, ref=ref, object_id=oid, zone_timestamp=copy.zone_timestamp + timestamp_step * index)
            state.turn_history.events.append(replace(fact, object_incarnation=f"{oid}@1"))
            cast_history = cast_history.note_cast(caster=seat, names=(copy.printed_name,))
    state.spell_resolution_name_ledger = replace(ledger, cast_history=cast_history)
    state.players[seat].mana_pool.update(pool)
    state.timestamp_sequence += timestamp_step * extra
    interval.advance(state, extra)
    if not settle_projected_window(host):
        return False
    host._log(seat, "loop.linked_spell", f"Cast and resolved {extra * casts_per_repeat} approved linked copies.",
              {"repeats": extra, "source": plan.source, "mana_gain": {color: amount * extra for color, amount in plan.total_gain()}},
              changed_players=[seat])
    open_projected_priority(host, seat, holds)
    return at_projected_priority(state, seat)
