"""Consolidated P2 Stage B runtime module: tokens_counters_11_runtime.

Bundles: p2_b3_36_runtime, p2_b3_42_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from ..continuous_effect_model import ContinuousObjectIdentity, ContinuousOperation, Layer
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..phasing import phase_out_permanents
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_card_by_ref_974c62ad as _card_by_ref
from .semantic_runtime_helpers_05 import shared_card_has_type_via_parts


# === p2_b3_36_runtime ===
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


# === p2_b3_42_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BESS_ORACLE_ID = "df72b5d6-6f9e-4d6b-acf6-7dec4ff35468"
BESS_NAME = "Bess, Soul Nourisher"
BESS_ETB_CAPABILITY = "trigger.bess_soul_nourisher.etb_base_1_1_counter"
BESS_ATTACK_CAPABILITY = "trigger.bess_soul_nourisher.attack_base_1_1_pump"
BESS_ETB_TEMPLATE_ID = "p2-b3-42-bess-etb-v1"
BESS_ATTACK_TEMPLATE_ID = "p2-b3-42-bess-attack-v1"
BESS_ETB_OP = "p2_b3_42_bess_etb"
BESS_ATTACK_OP = "p2_b3_42_bess_attack"
BESS_ETB_HANDLER_ID = "choice.p2_b3_42.bess_etb.v1"
BESS_ATTACK_HANDLER_ID = "choice.p2_b3_42.bess_attack.v1"
BESS_ETB_EVENT = "p2.b3_42.bess.etb_counter"
BESS_ATTACK_EVENT = "p2.b3_42.bess.attack_pump"
BESS_BATCH_ANNOTATION_KEY = "_p2_b3_42_seen_etb_batches"

CHANGE_OF_PLANS_ORACLE_ID = "b2f43df5-ec64-4375-b67f-b198732ab0b1"
CHANGE_OF_PLANS_NAME = "Change of Plans"
CHANGE_OF_PLANS_CAPABILITY = "spell.change_of_plans.x_targets_connive_and_phase_out"
CHANGE_OF_PLANS_TEMPLATE_ID = "p2-b3-42-change-of-plans-v1"
CHANGE_OF_PLANS_OP = "p2_b3_42_change_of_plans"
CHANGE_OF_PLANS_HANDLER_ID = "choice.p2_b3_42.change_of_plans.v1"
CHANGE_OF_PLANS_EVENT = "p2.b3_42.change_of_plans.resolved"
CHANGE_OF_PLANS_CONNIVE_EVENT = "p2.b3_42.change_of_plans.connive"

P2_B3_42_ORACLE_IDS: dict[str, str] = {
    BESS_NAME: BESS_ORACLE_ID,
    CHANGE_OF_PLANS_NAME: CHANGE_OF_PLANS_ORACLE_ID,
}

P2_B3_42_OPS: frozenset[str] = frozenset(
    {
        BESS_ETB_OP,
        BESS_ATTACK_OP,
        CHANGE_OF_PLANS_OP,
    }
)


# ---------------------------------------------------------------------------
# Characteristic & identity helpers
# ---------------------------------------------------------------------------



def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
        except Exception:
            data = None
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def is_creature_card(host: Any, card: Any) -> bool:
    return shared_card_has_type_via_parts(
        host,
        card,
        "creature",
        card_type_line_fn=_card_type_line,
        type_parts_fn=type_parts,
    )


def is_land_card(host: Any, card: Any) -> bool:
    return shared_card_has_type_via_parts(
        host,
        card,
        "land",
        card_type_line_fn=_card_type_line,
        type_parts_fn=type_parts,
    )


def _parse_base_stat(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def base_power_and_toughness(host: Any, card: Any) -> tuple[int, int] | None:
    """Return a creature's base power and toughness, ignoring +1/+1 counters
    and temporary/anthem layer 7c modifiers (CR 208 / CR 613.4b)."""
    if card is None or not is_creature_card(host, card):
        return None

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        # Explicit base P/T override (e.g., layer 7b effect or token metadata)
        base_pt = ann.get("set_base_pt")
        if isinstance(base_pt, (list, tuple)) and len(base_pt) == 2:
            bp = _parse_base_stat(base_pt[0])
            bt = _parse_base_stat(base_pt[1])
            if bp is not None and bt is not None:
                return (bp, bt)
        if "base_power" in ann and "base_toughness" in ann:
            bp = _parse_base_stat(ann.get("base_power"))
            bt = _parse_base_stat(ann.get("base_toughness"))
            if bp is not None and bt is not None:
                return (bp, bt)
        # Copy overrides carry printed P/T when present
        copy_overrides = ann.get("copy_overrides")
        if isinstance(copy_overrides, Mapping):
            cp = _parse_base_stat(copy_overrides.get("power"))
            ct = _parse_base_stat(copy_overrides.get("toughness"))
            if cp is not None and ct is not None:
                return (cp, ct)
        # Token / synthetic card power & toughness annotations
        if "power" in ann and "toughness" in ann:
            ap = _parse_base_stat(ann.get("power"))
            at = _parse_base_stat(ann.get("toughness"))
            if ap is not None and at is not None:
                return (ap, at)

    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None:
            rp = _parse_base_stat(getattr(rec, "power", None))
            rt = _parse_base_stat(getattr(rec, "toughness", None))
            if rp is not None and rt is not None:
                return (rp, rt)
    return None


def is_base_1_1_creature(host: Any, card: Any) -> bool:
    pt = base_power_and_toughness(host, card)
    return pt == (1, 1)


def _plus_one_counter_count(card: Any) -> int:
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    return max(0, int(counters.get("+1/+1", 0) or 0))


def _record_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_objects: list[str] | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            details,
            importance=1,
            changed_objects=changed_objects or [],
        )


def _add_plus_one_counter(card: Any, amount: int = 1) -> int:
    if amount <= 0:
        return _plus_one_counter_count(card)
    counters = dict(getattr(card, "counters", None) or {})
    new_count = int(counters.get("+1/+1", 0) or 0) + amount
    counters["+1/+1"] = new_count
    card.counters = counters
    return new_count


def _extract_entering_refs(event_context: Mapping[str, Any] | None) -> tuple[str, ...]:
    if not isinstance(event_context, Mapping):
        return ()
    refs: list[str] = []
    for list_key in ("cards", "entering_cards", "objects"):
        raw = event_context.get(list_key)
        if isinstance(raw, (list, tuple)):
            for entry in raw:
                if isinstance(entry, str) and entry:
                    refs.append(entry)
                elif isinstance(entry, Mapping):
                    ref = entry.get("card") or entry.get("ref")
                    if isinstance(ref, str) and ref:
                        refs.append(ref)
    if not refs:
        single = event_context.get("card") or event_context.get("ref")
        if isinstance(single, str) and single:
            refs.append(single)
    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for ref in refs:
        if ref not in seen:
            seen.add(ref)
            ordered.append(ref)
    return tuple(ordered)


def _target_is_legal_controlled_creature(
    host: Any,
    card: Any | None,
    *,
    actor: str,
    expected_logical_id: str | None,
) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    if getattr(card, "controller", None) != actor:
        return False
    if expected_logical_id and getattr(card, "logical_object_id", None) != expected_logical_id:
        return False
    return is_creature_card(host, card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BessEtbCounterIntent:
    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    entering_refs: tuple[str, ...]
    batch_key: str | None = None
    reason: str = BESS_NAME


@dataclass(frozen=True, slots=True)
class BessAttackPumpIntent:
    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    lki_plus_one_counters: int = 0
    stack_ref: str | None = None
    reason: str = BESS_NAME


@dataclass(frozen=True, slots=True)
class ChangeOfPlansDrawIntent:
    actor: str
    target_ref: str
    reason: str = CHANGE_OF_PLANS_NAME


@dataclass(frozen=True, slots=True)
class ChangeOfPlansDiscardIntent:
    actor: str
    target_ref: str
    expected_target_logical_id: str | None
    discard_ref: str
    reason: str = CHANGE_OF_PLANS_NAME


@dataclass(frozen=True, slots=True)
class ChangeOfPlansPhaseOutIntent:
    actor: str
    phase_out_refs: tuple[str, ...]
    legal_refs: tuple[str, ...]
    reason: str = CHANGE_OF_PLANS_NAME


P2_B3_42_INTENT_TYPES = (
    BessEtbCounterIntent,
    BessAttackPumpIntent,
    ChangeOfPlansDrawIntent,
    ChangeOfPlansDiscardIntent,
    ChangeOfPlansPhaseOutIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bess_etb(sink: Any, intent: BessEtbCounterIntent) -> tuple[str, dict[str, Any]]:
    source = (
        sink.state.cards.get(intent.source_object_id)
        if intent.source_object_id
        else None
    )
    if (
        source is None
        or getattr(source, "zone", None) != "battlefield"
        or getattr(source, "phased_out", False)
        or (
            intent.source_logical_object_id
            and getattr(source, "logical_object_id", None) != intent.source_logical_object_id
        )
    ):
        details = {"triggered": False, "reason": "source_left_battlefield", "counters_added": 0}
        _record_event(sink, intent.actor, BESS_ETB_EVENT, f"{BESS_NAME} is no longer on the battlefield.", details)
        return intent.actor, details

    # Deduplicate simultaneous batch triggers if a batch_key was supplied
    if intent.batch_key:
        ann = dict(getattr(source, "annotations", None) or {})
        seen_batches = list(ann.get(BESS_BATCH_ANNOTATION_KEY) or ())
        if intent.batch_key in seen_batches:
            details = {
                "triggered": False,
                "reason": "duplicate_batch",
                "batch_key": intent.batch_key,
                "counters_added": 0,
            }
            _record_event(sink, intent.actor, BESS_ETB_EVENT, f"{BESS_NAME} already triggered for this batch.", details)
            return intent.actor, details
        seen_batches.append(intent.batch_key)
        ann[BESS_BATCH_ANNOTATION_KEY] = seen_batches
        source.annotations = ann

    qualifying: list[str] = []
    for ref in intent.entering_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if card.object_id == source.object_id or card.ref == source.ref:
            continue
        if getattr(card, "controller", None) != intent.actor:
            continue
        if getattr(card, "zone", None) != "battlefield":
            continue
        if is_base_1_1_creature(sink, card):
            qualifying.append(card.ref)

    if not qualifying:
        details = {"triggered": False, "reason": "no_qualifying_base_1_1", "counters_added": 0}
        _record_event(sink, intent.actor, BESS_ETB_EVENT, f"{BESS_NAME}: no qualifying base 1/1 creature entered.", details)
        return intent.actor, details

    new_count = _add_plus_one_counter(source, 1)
    details = {
        "triggered": True,
        "source": source.ref,
        "qualifying_refs": qualifying,
        "counters_added": 1,
        "total_plus_one_counters": new_count,
    }
    _record_event(
        sink,
        intent.actor,
        BESS_ETB_EVENT,
        f"Put a +1/+1 counter on {BESS_NAME} (now {new_count}).",
        details,
        changed_objects=[source.object_id],
    )
    return intent.actor, details


def _execute_bess_attack(sink: Any, intent: BessAttackPumpIntent) -> tuple[str, dict[str, Any]]:
    source = (
        sink.state.cards.get(intent.source_object_id)
        if intent.source_object_id
        else None
    )
    source_on_bf = (
        source is not None
        and getattr(source, "zone", None) == "battlefield"
        and not getattr(source, "phased_out", False)
        and (
            not intent.source_logical_object_id
            or getattr(source, "logical_object_id", None) == intent.source_logical_object_id
        )
    )
    x = _plus_one_counter_count(source) if source_on_bf else max(0, int(intent.lki_plus_one_counters))

    affected_cards: list[Any] = []
    if x > 0:
        for oid in sink.state.players[intent.actor].zones["battlefield"]:
            card = sink.state.cards.get(oid)
            if card is None or getattr(card, "phased_out", False):
                continue
            if getattr(card, "controller", None) != intent.actor:
                continue
            if intent.source_object_id and card.object_id == intent.source_object_id:
                continue
            if is_base_1_1_creature(sink, card):
                affected_cards.append(card)

    affected_refs = [card.ref for card in affected_cards]
    if x > 0 and affected_cards:
        if getattr(sink.state, "continuous_effects", None) is not None:
            res_source = ResolutionEffectSource(
                stack_ref=intent.stack_ref or f"bess-attack:{intent.source_object_id or ''}",
                object_id=intent.source_object_id,
                logical_object_id=intent.source_logical_object_id,
            )
            create_resolution_continuous_effect(
                sink,
                source=res_source,
                targets=tuple(affected_cards),
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                operations=(
                    ContinuousOperation("modify_power_toughness", [x, x]),
                ),
            )
        else:
            for card in affected_cards:
                until_end = card.annotations.setdefault("until_end_of_turn", {})
                until_end["power"] = int(until_end.get("power", 0)) + x
                until_end["toughness"] = int(until_end.get("toughness", 0)) + x

    details = {
        "x": x,
        "affected_refs": affected_refs,
        "source_on_battlefield": source_on_bf,
    }
    _record_event(
        sink,
        intent.actor,
        BESS_ATTACK_EVENT,
        f"{BESS_NAME} gave {len(affected_refs)} other base 1/1 creature(s) +{x}/+{x} until end of turn.",
        details,
        changed_objects=[card.object_id for card in affected_cards],
    )
    return intent.actor, details


def _execute_change_of_plans_draw(sink: Any, intent: ChangeOfPlansDrawIntent) -> tuple[str, dict[str, Any]]:
    draw_fn = getattr(sink, "_draw_cards", None)
    drawn: list[str] = []
    if callable(draw_fn):
        result = draw_fn(intent.actor, 1, reason=intent.reason)
        if isinstance(result, (list, tuple)):
            drawn = [str(x) for x in result]
    else:
        lib = sink.state.players[intent.actor].zones["library"]
        if lib:
            top_oid = lib[-1]
            move_fn = getattr(sink, "move_card", None)
            if callable(move_fn):
                move_fn(top_oid, "hand", controller=intent.actor, reason=intent.reason)
                drawn = [top_oid]
    details = {"target_ref": intent.target_ref, "drawn_count": len(drawn)}
    return intent.actor, details


def _execute_change_of_plans_discard(sink: Any, intent: ChangeOfPlansDiscardIntent) -> tuple[str, dict[str, Any]]:
    discard_card = _card_by_ref(sink, intent.discard_ref)
    if discard_card is None or getattr(discard_card, "zone", None) != "hand":
        raise SemanticNodeError(f"Connive discard card {intent.discard_ref!r} is not in hand")
    if getattr(discard_card, "owner", None) != intent.actor:
        raise SemanticNodeError(f"Connive discard card {intent.discard_ref!r} is not owned by {intent.actor}")

    discard_is_nonland = not is_land_card(sink, discard_card)
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(
            discard_card.object_id,
            "graveyard",
            controller=discard_card.owner,
            reason=f"{intent.reason} (connive discard)",
        )
    else:
        hand = sink.state.players[intent.actor].zones["hand"]
        if discard_card.object_id in hand:
            hand.remove(discard_card.object_id)
        gy = sink.state.players[discard_card.owner].zones["graveyard"]
        gy.append(discard_card.object_id)
        discard_card.zone = "graveyard"

    counter_added = False
    target_card = _card_by_ref(sink, intent.target_ref)
    if (
        discard_is_nonland
        and target_card is not None
        and _target_is_legal_controlled_creature(
            sink,
            target_card,
            actor=intent.actor,
            expected_logical_id=intent.expected_target_logical_id,
        )
    ):
        _add_plus_one_counter(target_card, 1)
        counter_added = True

    details = {
        "target_ref": intent.target_ref,
        "discarded_ref": intent.discard_ref,
        "discarded_nonland": discard_is_nonland,
        "counter_added": counter_added,
    }
    changed = [discard_card.object_id]
    if counter_added and target_card is not None:
        changed.append(target_card.object_id)
    _record_event(
        sink,
        intent.actor,
        CHANGE_OF_PLANS_CONNIVE_EVENT,
        f"{intent.target_ref} connived (discarded {intent.discard_ref}, nonland={discard_is_nonland}).",
        details,
        changed_objects=changed,
    )
    return intent.actor, details


def _execute_change_of_plans_phase_out(sink: Any, intent: ChangeOfPlansPhaseOutIntent) -> tuple[str, dict[str, Any]]:
    identities: list[ContinuousObjectIdentity] = []
    for ref in intent.phase_out_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "battlefield"
            and not getattr(card, "phased_out", False)
            and getattr(card, "controller", None) == intent.actor
        ):
            identities.append(ContinuousObjectIdentity(card.object_id, card.logical_object_id))

    phased_refs: tuple[str, ...] = ()
    if identities:
        phased_refs = phase_out_permanents(
            sink,
            tuple(identities),
            actor=intent.actor,
            reason=intent.reason,
        )

    details = {
        "legal_refs": list(intent.legal_refs),
        "chosen_phase_out_refs": list(intent.phase_out_refs),
        "phased_out_refs": list(phased_refs),
    }
    _record_event(
        sink,
        intent.actor,
        CHANGE_OF_PLANS_EVENT,
        f"{CHANGE_OF_PLANS_NAME} resolved: {len(intent.legal_refs)} connived, {len(phased_refs)} phased out.",
        details,
        changed_objects=[ident.object_id for ident in identities],
    )
    return intent.actor, details


def execute_p2_b3_42_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BessEtbCounterIntent):
        return _execute_bess_etb(sink, intent)
    if isinstance(intent, BessAttackPumpIntent):
        return _execute_bess_attack(sink, intent)
    if isinstance(intent, ChangeOfPlansDrawIntent):
        return _execute_change_of_plans_draw(sink, intent)
    if isinstance(intent, ChangeOfPlansDiscardIntent):
        return _execute_change_of_plans_discard(sink, intent)
    if isinstance(intent, ChangeOfPlansPhaseOutIntent):
        return _execute_change_of_plans_phase_out(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_42 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_42_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_42_OPS:
        return None
    if raw_effect.get("p2_b3_42_version") != 1:
        raise ValueError(f"{op} requires p2_b3_42_version == 1")

    ctx = getattr(item, "context", None) or {}
    actor = str(raw_effect.get("_actor") or item.controller)

    if op == BESS_ETB_OP:
        event_ctx = ctx.get("event_context") if isinstance(ctx.get("event_context"), Mapping) else {}
        entering_refs = tuple(raw_effect.get("_entering_refs") or _extract_entering_refs(event_ctx))
        batch_key = raw_effect.get("_batch_key")
        if batch_key is None and isinstance(event_ctx, Mapping):
            raw_bk = event_ctx.get("batch_key") or event_ctx.get("event_batch_id")
            if raw_bk is not None:
                batch_key = str(raw_bk)
        return {
            **dict(raw_effect),
            "_actor": actor,
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
            "_entering_refs": entering_refs,
            "_batch_key": batch_key,
        }

    if op == BESS_ATTACK_OP:
        source_oid = getattr(item, "source_object_id", None)
        source_card = host.state.cards.get(source_oid) if source_oid else None
        lki_counters = int(
            raw_effect.get(
                "_lki_plus_one_counters",
                ctx.get("source_plus_one_counters", _plus_one_counter_count(source_card)),
            )
            or 0
        )
        return {
            **dict(raw_effect),
            "_actor": actor,
            "_source_object_id": source_oid,
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
            "_lki_plus_one_counters": lki_counters,
            "_stack_ref": getattr(item, "ref", None),
        }

    if op == CHANGE_OF_PLANS_OP:
        if "_phase" in raw_effect:
            return {
                **dict(raw_effect),
                "_actor": actor,
                "_target_refs": tuple(raw_effect.get("_target_refs") or ()),
                "_target_logical_ids": tuple(raw_effect.get("_target_logical_ids") or ()),
                "_legal_refs": tuple(raw_effect.get("_legal_refs") or ()),
                "_target_index": int(raw_effect.get("_target_index", 0)),
            }
        raw_targets = tuple(
            raw_effect.get("_target_refs")
            or ctx.get("target_refs")
            or getattr(item, "targets", ())
            or ()
        )
        target_refs: list[str] = []
        target_logical_ids: list[str] = []
        for t in raw_targets:
            ref = str(t)
            if not ref:
                continue
            card = _card_by_ref(host, ref)
            target_refs.append(ref)
            target_logical_ids.append(card.logical_object_id if card is not None else "")
        return {
            **dict(raw_effect),
            "_actor": actor,
            "_phase": "connive",
            "_subphase": "draw",
            "_target_refs": tuple(target_refs),
            "_target_logical_ids": tuple(target_logical_ids),
            "_legal_refs": (),
            "_target_index": 0,
        }

    return None


__all__ = [
    "BESS_ATTACK_CAPABILITY",
    "BESS_ATTACK_EVENT",
    "BESS_ATTACK_HANDLER_ID",
    "BESS_ATTACK_OP",
    "BESS_ATTACK_TEMPLATE_ID",
    "BESS_BATCH_ANNOTATION_KEY",
    "BESS_ETB_CAPABILITY",
    "BESS_ETB_EVENT",
    "BESS_ETB_HANDLER_ID",
    "BESS_ETB_OP",
    "BESS_ETB_TEMPLATE_ID",
    "BESS_NAME",
    "BESS_ORACLE_ID",
    "BessAttackPumpIntent",
    "BessEtbCounterIntent",
    "CHANGE_OF_PLANS_CAPABILITY",
    "CHANGE_OF_PLANS_CONNIVE_EVENT",
    "CHANGE_OF_PLANS_EVENT",
    "CHANGE_OF_PLANS_HANDLER_ID",
    "CHANGE_OF_PLANS_NAME",
    "CHANGE_OF_PLANS_OP",
    "CHANGE_OF_PLANS_ORACLE_ID",
    "CHANGE_OF_PLANS_TEMPLATE_ID",
    "ChangeOfPlansDiscardIntent",
    "ChangeOfPlansDrawIntent",
    "ChangeOfPlansPhaseOutIntent",
    "P2_B3_42_INTENT_TYPES",
    "P2_B3_42_OPS",
    "P2_B3_42_ORACLE_IDS",
    "base_power_and_toughness",
    "bind_p2_b3_42_effect",
    "execute_p2_b3_42_intent",
    "is_base_1_1_creature",
    "is_creature_card",
    "is_land_card",
]
