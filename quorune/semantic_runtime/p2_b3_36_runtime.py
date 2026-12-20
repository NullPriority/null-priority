"""Stage B semantic runtime for P2 Bundle ``p2-b3-36`` (``p2-sb-96``).

Cards wired:
1. The Horus Heresy (``fc315174-d063-41dd-9379-11d95c5fd4ed``)
   - ``{3}{U}{B}{R}`` Enchantment — Saga
   - Chapter I: ``For each opponent, gain control of up to one target
     nonlegendary creature that player controls for as long as this Saga
     remains on the battlefield.``
     * Reuses ``ContinuousEffect`` in ``Layer.CONTROL`` with
       ``ContinuousEffectDuration.UNTIL_SOURCE_LEAVES`` tied to the Saga's
       ``object_id`` + ``logical_object_id`` + ``duration_history``.
     * If the Saga left the battlefield before Chapter I resolves, no control
       change starts (CR 611.2b).
   - Chapter II: ``Draw a card for each creature you control but don't own.``
   - Chapter III: ``Starting with you, each player chooses a creature. Destroy
     each creature chosen this way.``
     * Collects one creature choice per active player in APNAP order starting
       with the Saga's controller, then destroys all distinct chosen creatures
       simultaneously via ``quorune.destruction.destroy_permanent_refs``.

2. The Red Terror (``557bd3c9-1c60-480d-9650-30c317506097``)
   - ``{3}{R}`` Legendary Creature — Tyranid (4/3)
   - ``Advanced Species — Whenever a red source you control deals damage to one
     or more permanents and/or players, put a +1/+1 counter on The Red
     Terror.``
     * Triggers once per distinct red source controlled by The Red Terror's
       controller per damage event/batch (even if that source damaged multiple
       recipients at once).
     * Two distinct red sources dealing damage in the same batch trigger twice.
     * Uses effective colors / last-known information when available.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

HORUS_HERESY_ORACLE_ID = "fc315174-d063-41dd-9379-11d95c5fd4ed"
HORUS_HERESY_NAME = "The Horus Heresy"
HORUS_HERESY_CH1_TEMPLATE_ID = "p2-b3-36-the-horus-heresy-ch1-v1"
HORUS_HERESY_CH2_TEMPLATE_ID = "p2-b3-36-the-horus-heresy-ch2-v1"
HORUS_HERESY_CH3_TEMPLATE_ID = "p2-b3-36-the-horus-heresy-ch3-v1"
HORUS_HERESY_CH1_CAPABILITY = "saga.the_horus_heresy.ch1_gain_control_nonlegendary_per_opponent"
HORUS_HERESY_CH2_CAPABILITY = "saga.the_horus_heresy.ch2_draw_per_unowned_creature"
HORUS_HERESY_CH3_CAPABILITY = "saga.the_horus_heresy.ch3_each_player_chooses_destroy"
HORUS_HERESY_CH1_OP = "p2_b3_36_horus_heresy_ch1"
HORUS_HERESY_CH2_OP = "p2_b3_36_horus_heresy_ch2"
HORUS_HERESY_CH3_OP = "p2_b3_36_horus_heresy_ch3"
HORUS_HERESY_CH1_HANDLER_ID = "p2-b3-36-the-horus-heresy-ch1"
HORUS_HERESY_CH3_HANDLER_ID = "p2-b3-36-the-horus-heresy-ch3"
HORUS_HERESY_CONTROL_ANNOTATION = "horus_heresy_control_locks"

RED_TERROR_ORACLE_ID = "557bd3c9-1c60-480d-9650-30c317506097"
RED_TERROR_NAME = "The Red Terror"
RED_TERROR_TEMPLATE_ID = "p2-b3-36-the-red-terror-v1"
RED_TERROR_CAPABILITY = "trigger.damage.red_source_controller_plus_one_counter"
RED_TERROR_OP = "p2_b3_36_red_terror_counter"

P2_B3_36_OPS: frozenset[str] = frozenset({
    HORUS_HERESY_CH1_OP,
    HORUS_HERESY_CH2_OP,
    HORUS_HERESY_CH3_OP,
    RED_TERROR_OP,
})

# ---------------------------------------------------------------------------
# Characteristic & query helpers
# ---------------------------------------------------------------------------


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                types, subtypes, supertypes = type_parts(raw_tl)
                t_set = {str(t).casefold() for t in types if t}
                s_set = {str(s).casefold() for s in subtypes if s}
                sup_set = {str(p).casefold() for p in supertypes if p}
                if eff.get("types"):
                    t_set |= {str(t).casefold() for t in eff["types"] if t}
                if eff.get("subtypes"):
                    s_set |= {str(s).casefold() for s in eff["subtypes"] if s}
                if eff.get("supertypes"):
                    sup_set |= {str(p).casefold() for p in eff["supertypes"] if p}
                if t_set or s_set or sup_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    chars = getattr(card, "characteristics", None)
    if not isinstance(chars, Mapping):
        ann = getattr(card, "annotations", None)
        chars = ann if isinstance(ann, Mapping) else None
    if isinstance(chars, Mapping):
        t_set = {str(t).casefold() for t in (chars.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (chars.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (chars.get("supertypes") or ()) if p}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set or sup_set:
            return t_set, s_set, sup_set

    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    tl = str(getattr(rec, "type_line", "") or "")
                    if tl:
                        types, subtypes, supertypes = type_parts(tl)
                        return (
                            {str(t).casefold() for t in types if t},
                            {str(s).casefold() for s in subtypes if s},
                            {str(p).casefold() for p in supertypes if p},
                        )
            except Exception:
                pass
    return set(), set(), set()


def _is_creature_card(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "creature" in types


def _is_nonlegendary_creature_card(host: Any, card: Any) -> bool:
    types, _, supertypes = _card_type_parts(host, card)
    return "creature" in types and "legendary" not in supertypes


def is_creature_row(row: Any) -> bool:
    """Return True if a ``query.objects`` row is currently a creature."""
    types = getattr(row, "types", None)
    if types is not None:
        if any(str(t).casefold() == "creature" for t in types):
            return True
    tl = str(getattr(row, "type_line", "") or "")
    if tl:
        t_parts, _, _ = type_parts(tl)
        return any(str(t).casefold() == "creature" for t in t_parts)
    return False


def is_nonlegendary_creature_row(row: Any) -> bool:
    """Return True if a ``query.objects`` row is currently a nonlegendary creature."""
    if not is_creature_row(row):
        return False
    supertypes = getattr(row, "supertypes", None)
    if supertypes is not None and any(str(s).casefold() == "legendary" for s in supertypes):
        return False
    tl = str(getattr(row, "type_line", "") or "")
    if tl:
        _, _, sup_parts = type_parts(tl)
        if any(str(s).casefold() == "legendary" for s in sup_parts):
            return False
    return True


def _effective_controller(host: Any, card: Any) -> str:
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping) and eff.get("controller"):
                return str(eff["controller"])
        except Exception:
            pass
    return str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")


def _card_colors(host: Any, card: Any) -> frozenset[str]:
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping) and eff.get("colors") is not None:
                return frozenset(str(c).upper() for c in eff["colors"] if c)
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping) and chars.get("colors") is not None:
        return frozenset(str(c).upper() for c in chars["colors"] if c)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("colors") is not None:
        return frozenset(str(c).upper() for c in ann["colors"] if c)
    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    return frozenset(str(c).upper() for c in (getattr(rec, "colors", ()) or ()) if c)
            except Exception:
                pass
    return frozenset()


def _active_players(state: Any) -> tuple[str, ...]:
    players = getattr(state, "players", {}) or {}
    seats: list[str] = []
    for seat, player in players.items():
        if getattr(player, "eliminated", False):
            continue
        if not getattr(player, "alive", True):
            continue
        seats.append(str(seat))
    return tuple(seats)


def _resolve_card(state: Any, entry: Any) -> Any | None:
    if isinstance(entry, str):
        cards = getattr(state, "cards", None)
        if isinstance(cards, Mapping):
            return cards.get(entry)
        return None
    return entry


def _find_battlefield_card(state: Any, ref: str) -> Any | None:
    for player in (getattr(state, "players", {}) or {}).values():
        zones = getattr(player, "zones", {}) or {}
        for entry in zones.get("battlefield", ()) or ():
            card = _resolve_card(state, entry)
            if card is not None and getattr(card, "ref", None) == ref:
                return card
    return None


def _find_battlefield_card_by_id(state: Any, object_id: str, logical_object_id: str = "") -> Any | None:
    for player in (getattr(state, "players", {}) or {}).values():
        zones = getattr(player, "zones", {}) or {}
        for entry in zones.get("battlefield", ()) or ():
            card = _resolve_card(state, entry)
            if card is not None and getattr(card, "object_id", None) == object_id:
                if logical_object_id and getattr(card, "logical_object_id", None) != logical_object_id:
                    return None
                return card
    return None


def _emit_event(sink: Any, code: str, summary: str, details: Mapping[str, Any]) -> None:
    actor = details.get("actor")
    actor_str = str(actor) if actor is not None else None
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor_str, code, summary, dict(details))
        return


# ---------------------------------------------------------------------------
# Pure domain helpers (for both runtime and unit testing)
# ---------------------------------------------------------------------------


def count_unowned_creatures(host: Any, controller: str) -> int:
    """Count creatures on the battlefield controlled by ``controller`` but owned by another player."""
    state = getattr(host, "state", None)
    if state is None:
        return 0
    count = 0
    for player in (getattr(state, "players", {}) or {}).values():
        for entry in (getattr(player, "zones", {}) or {}).get("battlefield", ()) or ():
            card = _resolve_card(state, entry)
            if card is None:
                continue
            if getattr(card, "phased_out", False):
                continue
            if _effective_controller(host, card) != controller:
                continue
            owner = str(getattr(card, "owner", "") or "")
            if not owner or owner == controller:
                continue
            if _is_creature_card(host, card):
                count += 1
    return count


def count_red_terror_triggers(
    controller: str,
    damage_events: Iterable[Mapping[str, Any]],
) -> int:
    """Count how many times The Red Terror triggers for a single damage batch.

    CR 603.2c / The Red Terror ruling:
    - Triggers once per DISTINCT red source controlled by ``controller`` that
      dealt positive damage to one or more permanents and/or players in the
      batch.
    - Multiple recipients damaged by the same source in one batch trigger once.
    - Multiple distinct red sources dealing damage in the same batch trigger
      once each.
    """
    seen_sources: set[str] = set()
    for ev in damage_events:
        amount = int(ev.get("amount", 0) or 0)
        if amount <= 0:
            continue
        if ev.get("prevented", False):
            continue
        src_controller = str(ev.get("source_controller") or "")
        if src_controller != controller:
            continue
        raw_colors = ev.get("source_colors") or ()
        colors = {str(c).upper() for c in raw_colors if c}
        if "R" not in colors:
            continue
        src_id = str(
            ev.get("source_logical_object_id")
            or ev.get("source_object_id")
            or ev.get("source_ref")
            or ""
        )
        if not src_id:
            continue
        seen_sources.add(src_id)
    return len(seen_sources)


def is_red_source_damage_for_controller(host: Any, source_card: Any, controller: str) -> bool:
    """Return True if ``source_card`` is a red source controlled by ``controller``."""
    if _effective_controller(host, source_card) != controller:
        return False
    return "R" in _card_colors(host, source_card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HorusHeresyChapter1Intent:
    actor: str
    source_object_id: str
    source_logical_object_id: str
    # Sequence of (opponent_seat, target_ref, target_logical_object_id)
    selections: tuple[tuple[str, str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class HorusHeresyChapter2Intent:
    actor: str
    source_object_id: str = ""
    source_logical_object_id: str = ""


@dataclass(frozen=True, slots=True)
class HorusHeresyChapter3Intent:
    actor: str
    target_refs: tuple[str, ...] = ()
    source_object_id: str = ""
    source_logical_object_id: str = ""


@dataclass(frozen=True, slots=True)
class RedTerrorCounterIntent:
    actor: str
    source_object_id: str
    source_logical_object_id: str
    count: int = 1


P2_B3_36_INTENT_TYPES = (
    HorusHeresyChapter1Intent,
    HorusHeresyChapter2Intent,
    HorusHeresyChapter3Intent,
    RedTerrorCounterIntent,
)

# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_36_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_36_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op not in P2_B3_36_OPS:
        return None
    if raw_effect.get("p2_b3_36_version") != 1:
        raise ValueError(f"Unsupported p2_b3_36_version for {op!r}")

    actor = str(raw_effect.get("_actor") or getattr(item, "controller", "") or "")
    source_oid = str(raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or "")
    source_lid = str(
        raw_effect.get("_source_logical_object_id")
        or getattr(item, "source_logical_object_id", "")
        or ""
    )

    if op == HORUS_HERESY_CH1_OP:
        raw_sel = raw_effect.get("_selections") or ()
        selections: list[tuple[str, str, str]] = []
        for entry in raw_sel:
            if isinstance(entry, Mapping):
                opp = str(entry.get("opponent") or "")
                ref = str(entry.get("ref") or "")
                lid = str(entry.get("logical_object_id") or "")
                if opp and ref:
                    selections.append((opp, ref, lid))
            elif isinstance(entry, (tuple, list)) and len(entry) >= 2:
                opp = str(entry[0])
                ref = str(entry[1])
                lid = str(entry[2]) if len(entry) >= 3 else ""
                if opp and ref:
                    selections.append((opp, ref, lid))
        return HorusHeresyChapter1Intent(
            actor=actor,
            source_object_id=source_oid,
            source_logical_object_id=source_lid,
            selections=tuple(selections),
        )

    if op == HORUS_HERESY_CH2_OP:
        return HorusHeresyChapter2Intent(
            actor=actor,
            source_object_id=source_oid,
            source_logical_object_id=source_lid,
        )

    if op == HORUS_HERESY_CH3_OP:
        refs = tuple(str(r) for r in (raw_effect.get("_chosen_refs") or ()) if r)
        return HorusHeresyChapter3Intent(
            actor=actor,
            target_refs=refs,
            source_object_id=source_oid,
            source_logical_object_id=source_lid,
        )

    if op == RED_TERROR_OP:
        count = max(0, int(raw_effect.get("count", 1) or 0))
        return RedTerrorCounterIntent(
            actor=actor,
            source_object_id=source_oid,
            source_logical_object_id=source_lid,
            count=count,
        )

    return None


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def execute_horus_heresy_ch1_intent(sink: Any, intent: HorusHeresyChapter1Intent) -> dict[str, Any]:
    """Gain control of up to one nonlegendary creature per opponent until the Saga leaves."""
    state = sink.state
    saga_card = _find_battlefield_card_by_id(
        state,
        intent.source_object_id,
        intent.source_logical_object_id,
    )
    if saga_card is None:
        # CR 611.2b: if the Saga is no longer on the battlefield when chapter I resolves,
        # the control-change duration never begins.
        _emit_event(
            sink,
            "horus_heresy.ch1.skipped_source_left",
            "The Horus Heresy left the battlefield before Chapter I resolved",
            {"actor": intent.actor, "source_object_id": intent.source_object_id},
        )
        return {"gained": ()}

    from ..continuous_effect_state import commit_continuous_effect
    from ..control_effects import source_continuity_snapshot
    from ..continuous_effects import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
        ObjectQuerySpec,
    )

    source_identity = ContinuousObjectIdentity(
        saga_card.object_id,
        saga_card.logical_object_id,
    )
    history = source_continuity_snapshot(saga_card)
    gained: list[str] = []
    seen_opponents: set[str] = set()

    for opp_seat, target_ref, target_lid in intent.selections:
        if opp_seat == intent.actor or opp_seat in seen_opponents:
            continue
        target_card = _find_battlefield_card(state, target_ref)
        if target_card is None:
            continue
        if getattr(target_card, "phased_out", False):
            continue
        if target_lid and getattr(target_card, "logical_object_id", None) != target_lid:
            continue
        if _effective_controller(sink, target_card) != opp_seat:
            continue
        if not _is_nonlegendary_creature_card(sink, target_card):
            continue

        target_identity = ContinuousObjectIdentity(
            target_card.object_id,
            target_card.logical_object_id,
        )
        next_ref = getattr(sink, "_next_ref", None)
        eff_id = next_ref("CE") if callable(next_ref) else f"CE-HH-{len(gained) + 1}"
        next_ts = getattr(sink, "_next_zone_timestamp", None)
        ts = int(next_ts()) if callable(next_ts) else 0
        control_effect = ContinuousEffect(
            effect_id=eff_id,
            source_id=source_identity.object_id,
            layer=Layer.CONTROL,
            sublayer="2",
            timestamp=ts,
            operations=(ContinuousOperation(op="set_controller", value=intent.actor),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_SOURCE_LEAVES,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(target_identity,),
            duration_source=source_identity,
            duration_history=history,
        )
        committed = commit_continuous_effect(state, control_effect)
        locks = list(target_card.annotations.get(HORUS_HERESY_CONTROL_ANNOTATION, []))
        locks.append({
            "source_object_id": source_identity.object_id,
            "source_logical_object_id": source_identity.logical_object_id,
            "controller": intent.actor,
            "previous_controller": opp_seat,
            "effect_id": committed.effect_id,
        })
        target_card.annotations[HORUS_HERESY_CONTROL_ANNOTATION] = locks
        seen_opponents.add(opp_seat)
        gained.append(target_ref)

    _emit_event(
        sink,
        "horus_heresy.ch1.resolved",
        f"The Horus Heresy Chapter I gained control of {len(gained)} creature(s)",
        {
            "actor": intent.actor,
            "source_object_id": intent.source_object_id,
            "gained_refs": list(gained),
        },
    )
    return {"gained": tuple(gained)}


def execute_horus_heresy_ch2_intent(sink: Any, intent: HorusHeresyChapter2Intent) -> dict[str, Any]:
    """Draw a card for each creature the actor controls but doesn't own."""
    count = count_unowned_creatures(sink, intent.actor)
    drawn = 0
    if count > 0:
        draw_fn = getattr(sink, "draw", None) or getattr(sink, "draw_cards", None)
        if callable(draw_fn):
            drawn_ids = draw_fn(intent.actor, count, reason="The Horus Heresy Chapter II")
            drawn = len(drawn_ids) if isinstance(drawn_ids, (list, tuple)) else count
        else:
            player = sink.state.players[intent.actor]
            library = player.zones["library"]
            hand = player.zones["hand"]
            for _ in range(min(count, len(library))):
                entry = library.pop(0)
                card = _resolve_card(sink.state, entry)
                if card is not None:
                    card.zone = "hand"
                hand.append(entry)
                drawn += 1

    _emit_event(
        sink,
        "horus_heresy.ch2.resolved",
        f"The Horus Heresy Chapter II drew {drawn} card(s) ({count} unowned creature(s))",
        {
            "actor": intent.actor,
            "unowned_count": count,
            "drawn": drawn,
        },
    )
    return {"unowned_count": count, "drawn": drawn}


def execute_horus_heresy_ch3_intent(sink: Any, intent: HorusHeresyChapter3Intent) -> dict[str, Any]:
    """Simultaneously destroy every distinct creature chosen in APNAP order."""
    # Deduplicate while preserving order
    unique_refs: list[str] = []
    seen: set[str] = set()
    for ref in intent.target_refs:
        if ref and ref not in seen:
            seen.add(ref)
            unique_refs.append(ref)

    valid_refs: list[str] = []
    for ref in unique_refs:
        card = _find_battlefield_card(sink.state, ref)
        if card is not None and not getattr(card, "phased_out", False) and _is_creature_card(sink, card):
            valid_refs.append(ref)

    destroyed: list[str] = []
    if valid_refs:
        from ..destruction import destroy_permanent_refs
        result = destroy_permanent_refs(
            sink,
            tuple(valid_refs),
            actor=intent.actor,
            reason="The Horus Heresy Chapter III",
        )
        destroyed = [
            ref
            for ref in valid_refs
            if _find_battlefield_card(sink.state, ref) is None
        ]

    _emit_event(
        sink,
        "horus_heresy.ch3.resolved",
        f"The Horus Heresy Chapter III destroyed {len(destroyed)} creature(s)",
        {
            "actor": intent.actor,
            "chosen_refs": list(unique_refs),
            "destroyed_refs": list(destroyed),
        },
    )
    return {"chosen_refs": tuple(unique_refs), "destroyed_refs": tuple(destroyed)}


def execute_red_terror_counter_intent(sink: Any, intent: RedTerrorCounterIntent) -> dict[str, Any]:
    """Put +1/+1 counter(s) on The Red Terror if it is still on the battlefield."""
    if intent.count <= 0:
        return {"placed": 0}
    card = _find_battlefield_card_by_id(
        sink.state,
        intent.source_object_id,
        intent.source_logical_object_id,
    )
    if card is None:
        _emit_event(
            sink,
            "red_terror.skipped_source_left",
            "The Red Terror left the battlefield before its trigger resolved",
            {"actor": intent.actor, "source_object_id": intent.source_object_id},
        )
        return {"placed": 0}

    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + intent.count
    else:
        raise ValueError("The Red Terror card instance has no mutable counters dict")

    _emit_event(
        sink,
        "red_terror.counter_added",
        f"Put {intent.count} +1/+1 counter(s) on The Red Terror",
        {
            "actor": intent.actor,
            "source_object_id": intent.source_object_id,
            "placed": intent.count,
            "total": counters["+1/+1"],
        },
    )
    return {"placed": intent.count, "total": counters["+1/+1"]}


def execute_p2_b3_36_intent(sink: Any, intent: Any) -> dict[str, Any]:
    """Dispatch any intent belonging to bundle ``p2-b3-36``."""
    if isinstance(intent, HorusHeresyChapter1Intent):
        return execute_horus_heresy_ch1_intent(sink, intent)
    if isinstance(intent, HorusHeresyChapter2Intent):
        return execute_horus_heresy_ch2_intent(sink, intent)
    if isinstance(intent, HorusHeresyChapter3Intent):
        return execute_horus_heresy_ch3_intent(sink, intent)
    if isinstance(intent, RedTerrorCounterIntent):
        return execute_red_terror_counter_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-36 intent: {type(intent).__name__}")


P2_B3_36_HANDLERS: tuple[Any, ...] = ()
