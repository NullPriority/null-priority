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
    mana_sources = {ref: (ability, dict(bundle)) for ref, ability, bundle in plan.mana_actions}

    def _valid_unrestricted_lots(stats, expected_pool):
        lots = stats.get("mana_provenance_v1")
        if lots is None:
            return not any(expected_pool.values())
        if not isinstance(lots, list):
            return False
        totals: Counter[str] = Counter()
        for lot in lots:
            if (not isinstance(lot, dict)
                    or set(lot) != {"bundle", "snow", "restriction", "source_ref", "producer_identity"}
                    or lot["snow"] is not False or lot["restriction"] is not None
                    or lot["source_ref"] not in mana_sources
                    or not isinstance(lot["bundle"], dict) or not lot["bundle"]
                    or any(type(v) is not int or v <= 0 for v in lot["bundle"].values())):
                return False
            totals.update(lot["bundle"])
        return all(totals.get(color, 0) == count for color, count in expected_pool.items())

    for actor, player in state.players.items():
        cur_stats = {key: val for key, val in player.stats.items() if key not in {"decision_optimization", "mana_provenance_v1"}}
        old_stats = {key: val for key, val in before.players[actor].stats.items() if key not in {"decision_optimization", "mana_provenance_v1"}}
        if cur_stats != old_stats:
            return False
        if actor != seat:
            if player.stats.get("mana_provenance_v1") != before.players[actor].stats.get("mana_provenance_v1"):
                return False
        elif (not _valid_unrestricted_lots(before.players[actor].stats, before.players[actor].mana_pool)
              or not _valid_unrestricted_lots(player.stats, player.mana_pool)):
            return False

    # The ordinary allocator can alternate which colors it spends as the
    # pool grows. Verify each omitted payment against its actual public pool.
    generated: Counter[str] = Counter()
    for _, _, bundle in plan.mana_actions:
        generated.update(dict(bundle))
    pool = dict(state.players[seat].mana_pool)
    lots = (
        [{"bundle": dict(lot["bundle"]), **{k: v for k, v in lot.items() if k != "bundle"}}
         for lot in state.players[seat].stats["mana_provenance_v1"]]
        if isinstance(state.players[seat].stats.get("mana_provenance_v1"), list)
        else None
    )
    producer_templates = []
    if lots is not None:
        for ref, _, bundle in plan.mana_actions:
            card = next((c for c in state.cards.values() if c.ref == ref and c.zone == "battlefield"), None)
            if card is None:
                return False
            producer_templates.append({
                "bundle": dict(bundle),
                "snow": False,
                "restriction": None,
                "source_ref": ref,
                "producer_identity": [card.object_id, card.logical_object_id],
            })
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
            if lots is not None:
                lots.extend({"bundle": dict(tpl["bundle"]), **{k: v for k, v in tpl.items() if k != "bundle"}}
                            for tpl in producer_templates)
                remaining_pay = Counter({color: amount for color, amount in payment.items() if amount})
                kept = []
                for lot in lots:
                    new_bundle = {}
                    for color, amount in lot["bundle"].items():
                        take = min(amount, remaining_pay.get(color, 0))
                        if take:
                            remaining_pay[color] -= take
                        if amount - take > 0:
                            new_bundle[color] = amount - take
                    if new_bundle:
                        kept.append({**lot, "bundle": new_bundle})
                if any(remaining_pay.values()):
                    return False
                lots = kept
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
    if lots is not None:
        state.players[seat].stats["mana_provenance_v1"] = lots
    state.timestamp_sequence += timestamp_step * extra
    interval.advance(state, extra)
    if not settle_projected_window(host):
        return False
    host._log(seat, "loop.linked_spell", f"Cast and resolved {extra * casts_per_repeat} approved linked copies.",
              {"repeats": extra, "source": plan.source, "mana_gain": {color: amount * extra for color, amount in plan.total_gain()}},
              changed_players=[seat])
    open_projected_priority(host, seat, holds)
    return at_projected_priority(state, seat)
