"""Shared exact-clone helpers consolidated from p2_b*_runtime.py (module semantic_runtime_helpers_03)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Mapping as TypingMapping, Sequence as TypingSequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca
from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf
from .semantic_runtime_helpers_01 import shared_card_type_line_774c7385
from .semantic_runtime_helpers_01 import shared_card_type_line_80ceb73c
from .semantic_runtime_helpers_01 import shared_effective_card_data_0d486ff2
from .semantic_runtime_helpers_01 import shared_is_battlefield_permanent_dba5647e
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090
from .semantic_runtime_helpers_02 import shared_card_by_oid_687b2761
from .semantic_runtime_helpers_02 import shared_card_by_ref_e07b1332
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9
from .semantic_runtime_helpers_02 import shared_card_record_b23eec89
from .semantic_runtime_helpers_02 import shared_card_type_line_1c3f39db
from .semantic_runtime_helpers_02 import shared_card_type_line_4b00b89e
from .semantic_runtime_helpers_02 import shared_card_type_line_57c22133
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392
from .semantic_runtime_helpers_02 import shared_card_type_line_e7000627
from .semantic_runtime_helpers_02 import shared_card_type_line_fc3b17f2
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f
from .semantic_runtime_helpers_02 import shared_is_spell_stack_item_f321c337
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812
from .semantic_runtime_helpers_02 import shared_move_card_276ac44c
from .semantic_runtime_helpers_02 import shared_move_card_to_zone_6f84c6d5

def shared_require_current_resolving_item(sink: Any, intent: Any, message: str) -> Any:
    """Require the current top item to match a resolving source and actor."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(message)
    return item


def shared_require_matching_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    """Find the highest stack item with the required ref, actor, and resolving flag."""
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def shared_bind_controller_source_fields(
    item: Any, raw_effect: Mapping[str, Any], op: Any,
) -> tuple[str, str, dict[str, Any]]:
    """Bind the required controller and public source before copying an effect."""
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return controller, source_ref, bound


def shared_bind_controller_source_object_fields(
    item: Any, raw_effect: Mapping[str, Any], op: Any,
) -> tuple[str, str, str, dict[str, Any]]:
    """Read the source object identity before copying the bound effect fields."""
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return controller, source_ref, source_object_id, bound


def shared_bind_actor_source_fields(
    host: Any, item: Any, raw_effect: Mapping[str, Any],
) -> tuple[dict[str, Any], str, str]:
    """Copy an effect before binding its internal actor and source-object fields."""
    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller
    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = shared_card_by_object_id_or_ref_457fd0d8(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref
    return bound, controller, source_ref


def shared_bind_item_controller_first_actor_source(
    item: Any,
    bound: dict[str, Any],
    source_ref: Any = None,
) -> Any:
    """Bind ``_actor`` preferring ``item.controller`` (when non-empty str) and fill ``_source_ref``."""
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor
    if source_ref is None:
        source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref
    return actor


def shared_bind_raw_actor_source_ref(
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy an effect after binding ``_actor`` and direct ``_source_ref`` fallback."""
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


def shared_bind_item_card_actor_source_ref(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy an effect after binding ``item.controller`` and ``card_object_id`` card ref."""
    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


def shared_bind_actor_source_optional_ids(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy an effect and conditionally bind ``_source_ref`` and ``_source_object_id``."""
    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller
    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = shared_card_by_object_id_or_ref_457fd0d8(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid
    return bound


def shared_card_is_creature_2def719e(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    data = shared_effective_card_data_0d486ff2(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return "creature" in types


def shared_player_in_game_cf070c8a(host_or_query: Any, seat: str) -> bool:
    state = shared_resolve_state_87928090(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    return bool(getattr(pstate, "in_game", True))


def shared_card_by_object_id_3c16009b(host_or_query: Any, object_id: str) -> Any | None:
    if not object_id:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(object_id)


def shared_card_type_parts_ab100d0e(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = shared_card_type_line_774c7385(host_or_query, card)
    return type_parts(tl)


def shared_is_creature_card_0c1c29a2(host: Any, card: Any) -> bool:
    tl = shared_card_type_line_80ceb73c(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def shared_log_event_1bf4bccd(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    from ..entity_models import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=shared_current_turn_sequence_3606e6e2(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def shared_card_type_line_53d94f30(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = shared_lookup_card_record_f7917812(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_by_object_id_or_ref_457fd0d8(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return shared_card_by_ref_fb1de3e9(host_or_query, identifier)


def shared_log_event_69e6ee2a(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=shared_current_turn_sequence_d6fcaa9f(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def shared_card_by_object_id_or_ref_2de45d10(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return shared_card_by_ref_fb1de3e9(host_or_query, ident)


def shared_log_event_70ad093b(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=shared_current_turn_sequence_d6fcaa9f(state),
            )
        )


def shared_card_types_and_subtypes_4639e64a(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    tl = shared_card_type_line_e0a3a392(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
        subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added_types if str(t).strip())
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(
                str(s).strip().lower() for s in added_subtypes if str(s).strip()
            )
    return frozenset(types_found), frozenset(subtypes_found)


def shared_log_event_b0ad1a91(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=shared_current_turn_sequence_d6fcaa9f(state),
            )
        )


def shared_log_event_cf5fe302(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=shared_current_turn_sequence_d6fcaa9f(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def shared_card_keywords_d2a2fa31(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    raw_kws = getattr(card, "keywords", None)
    if raw_kws:
        for k in raw_kws:
            kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = shared_lookup_card_record_f7917812(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def shared_card_type_line_e3629961(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = shared_lookup_card_record_f7917812(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def shared_log_event_b593ccdd(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", len(events) + 1) or (len(events) + 1)),
                turn_sequence=shared_current_turn_sequence_d6fcaa9f(sink),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def shared_effective_int_stat_a7bb913a(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas on annotations."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                base = val
        except Exception:
            base = None
    if base is None:
        raw = getattr(card, stat, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            base = raw
        elif isinstance(raw, str) and raw.lstrip("-").isdigit():
            base = int(raw)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = shared_card_record_for_371592cf(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = shared_current_turn_sequence_d6fcaa9f(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        delta_key = f"{stat}_delta"
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            d = entry.get(delta_key)
            if isinstance(d, int) and not isinstance(d, bool):
                delta += d
    return base + delta


def shared_card_printed_power_a656e297(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("power")
    if raw is None:
        rec = shared_lookup_card_record_f7917812(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        return 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def shared_effective_int_stat_1d33af17(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas on annotations."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                base = val
        except Exception:
            base = None
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = shared_card_record_for_371592cf(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = shared_current_turn_sequence_3606e6e2(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        delta_key = f"{stat}_delta"
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            d = entry.get(delta_key)
            if isinstance(d, int) and not isinstance(d, bool):
                delta += d
    return base + delta


def shared_card_types_f2200280(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    tl = shared_card_type_line_e0a3a392(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            found.update(str(t).strip().lower() for t in added if str(t).strip())
    return frozenset(found)


def shared_card_by_object_id_or_ref_f35c3c72(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    card = state.cards.get(identifier)
    if card is not None:
        return card
    return shared_card_by_ref_ed11a9b8(host_or_query, identifier)


def shared_counter_stack_entry_f0e15e04(sink: Any, item: Any, *, countered_by: str, reason: str) -> bool:
    stack_ref = str(getattr(item, "ref", None) or getattr(item, "stack_id", "") or "")
    counter_fn = getattr(sink, "_counter_stack_item", None)
    if callable(counter_fn):
        try:
            counter_fn(stack_ref, reason=reason, countered_by=countered_by)
            return True
        except TypeError:
            pass

    state = shared_resolve_state_87928090(sink)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return False
    removed_idx: int | None = None
    for idx, entry in enumerate(stack):
        if entry is item or (stack_ref and str(getattr(entry, "ref", "") or "") == stack_ref):
            removed_idx = idx
            break
    if removed_idx is None:
        return False
    removed = stack.pop(removed_idx)

    if not shared_is_spell_stack_item_f321c337(removed):
        return True

    card_oid = getattr(removed, "card_object_id", None) or getattr(removed, "source_object_id", None)
    card = shared_card_by_oid_687b2761(sink, str(card_oid)) if card_oid else None
    if card is None and card_oid:
        card = shared_card_by_ref_e07b1332(sink, str(card_oid))
    if card is not None and getattr(card, "zone", None) == "stack":
        owner = str(getattr(card, "owner", None) or getattr(removed, "controller", "") or "")
        shared_move_card_to_zone_6f84c6d5(sink, card, "graveyard", owner_seat=owner)
    return True


def shared_card_types_2a1d806a(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = shared_card_type_line_4b00b89e(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def shared_shuffle_player_library_a70e7f6d(sink: Any, seat: str) -> None:
    if hasattr(sink, "shuffle_library"):
        try:
            sink.shuffle_library(seat)
            return
        except Exception:
            pass
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    lib = zones.get("library")
    if not isinstance(lib, list) or len(lib) <= 1:
        return
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        import random

        seed = getattr(state, "seed", None)
        if seed is None:
            seed = shared_current_turn_sequence_d6fcaa9f(state)
        random.Random(seed).shuffle(lib)


def shared_card_types_f5a10b6c(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = shared_card_type_line_e0a3a392(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def shared_log_event_6423e7b1(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=shared_current_turn_sequence_d6fcaa9f(sink),
            )
        )


def shared_card_has_indestructible_fad24fe8(host_or_query: Any, card: Any) -> bool:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("indestructible") is True:
            return True
        kws = annotations.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    rec = shared_lookup_card_record_f7917812(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", None) or ()
        if any(str(k).lower() == "indestructible" for k in kws):
            return True
    return False


def shared_is_creature_card_50acf67b(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_1c3f39db(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_creature") is True:
        return True
    return False


def shared_is_uncounterable_7e8d8301(host_or_query: Any, item: Any) -> bool:
    ann = getattr(item, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("cant_be_countered"):
        return True
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("cant_be_countered"):
        return True
    src_oid = getattr(item, "card_object_id", None) or getattr(item, "source_object_id", None)
    if src_oid:
        card = shared_card_by_oid_687b2761(host_or_query, str(src_oid)) or shared_card_by_ref_e07b1332(host_or_query, str(src_oid))
        if card is not None:
            card_ann = getattr(card, "annotations", None)
            if isinstance(card_ann, Mapping) and card_ann.get("cant_be_countered"):
                return True
    return False


def shared_is_battlefield_creature_2713b122(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    tl = shared_card_type_line_fc3b17f2(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def shared_card_types_e0011ef4(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = shared_card_type_line_57c22133(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def shared_card_type_line_0bb50f46(host_or_query: Any, card: Any) -> str:
    rec = shared_card_record_b23eec89(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl:
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    return ""


def shared_card_types_e62f1e85(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = shared_card_type_line_e7000627(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def shared_card_types_and_subtypes_3816411c(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    tl = shared_card_type_line_57c22133(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _ = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
    )


def shared_is_creature_card_ae813483(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_53d94f30(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def shared_is_creature_72afb50a(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_e3629961(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
        if ann.get("token_types") and "creature" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def shared_destroy_permanent_14fb7c7d(sink: Any, card: Any) -> bool:
    """Move ``card`` from battlefield to its owner's graveyard (CR 701.7)."""
    if not shared_on_battlefield_b40dc9a3(card):
        return False
    if shared_card_has_indestructible_fad24fe8(sink, card):
        return False
    state = shared_resolve_state_87928090(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    card_owner = shared_card_owner_b8fc6491(card)
    if not object_id or not card_owner:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=card_owner)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = shared_card_controller_0e92d43a(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            gy_list = zones.setdefault("graveyard", [])
            if isinstance(gy_list, list) and object_id not in gy_list:
                gy_list.append(object_id)

    card.zone = "graveyard"
    card.controller = card_owner
    card.tapped = False
    return True


def shared_is_creature_a9791df8(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_53d94f30(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def shared_is_land_card_8c729111(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_53d94f30(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def shared_is_battlefield_creature_f433ba60(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in shared_card_types_f5a10b6c(host_or_query, card)
    )


def shared_draw_one_card_e484da44(sink: Any, seat: str) -> str | None:
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    top_oid = str(lib[-1])
    card = shared_card_by_object_id_or_ref_457fd0d8(state, top_oid)
    if card is None:
        lib.pop()
        return None
    shared_move_card_276ac44c(sink, card, "hand", controller=seat, tapped=False)
    return str(getattr(card, "ref", "") or top_oid)


def shared_effective_power_raw_723e71c6(host_or_query: Any, card: Any) -> int:
    """Compute a creature's effective power without applying Serene Master swaps."""
    if shared_on_battlefield_b40dc9a3(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    base = shared_card_printed_power_a656e297(host_or_query, card)
    counters = getattr(card, "counters", None)
    plus = 0
    minus = 0
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def shared_card_has_any_type_3882a08e(
    host_or_query: Any,
    card: Any,
    wanted_types: frozenset[str],
) -> bool:
    tl = shared_card_type_line_53d94f30(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if any(t in types for t in wanted_types):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        for t in wanted_types:
            if annotations.get(f"is_{t}") is True:
                return True
    return False


def shared_is_artifact_312bca10(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_e3629961(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "artifact" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_artifact") is True:
            return True
        if ann.get("token_types") and "artifact" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def shared_card_is_creature_7c9639e3(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_53d94f30(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_creature") is True:
            return True
    return False


def shared_is_land_64c1fcf1(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_53d94f30(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def shared_is_legal_battlefield_creature_d5c06a33(host_or_query: Any, card: Any) -> bool:
    if not shared_is_battlefield_permanent_dba5647e(card):
        return False
    return "creature" in shared_card_types_2a1d806a(host_or_query, card)


def shared_is_battlefield_creature_b2445c55(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in shared_card_types_f2200280(host_or_query, card)
    )


def shared_is_legal_battlefield_creature_de8a03b1(host_or_query: Any, card: Any) -> bool:
    if not shared_is_battlefield_permanent_dba5647e(card):
        return False
    types, _ = shared_card_types_and_subtypes_3816411c(host_or_query, card)
    return "creature" in types


# Compatibility readers keep their collection, fallback and tuple-order contracts.


def shared_card_type_parts_lower_frozen(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = shared_card_type_line_e0a3a392(host_or_query, card)
    if not type_line:
        rec = shared_card_record_for_1d70c5ca(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, TypingMapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, TypingMapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(str(s).casefold() for s in (ann.get("supertypes") or ()) if s)
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def shared_card_supertypes_types_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    type_line = shared_card_type_line_e0a3a392(host_or_query, card)
    if not type_line:
        rec = shared_card_record_for_1d70c5ca(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, TypingMapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(x).casefold() for x in supertypes),
            frozenset(str(x).casefold() for x in types),
            frozenset(str(x).casefold() for x in subtypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, TypingMapping):
        types_raw = ann.get("types") or ()
        subtypes_raw = ann.get("subtypes") or ()
        supertypes_raw = ann.get("supertypes") or ()
        return (
            frozenset(str(x).casefold() for x in supertypes_raw),
            frozenset(str(x).casefold() for x in types_raw),
            frozenset(str(x).casefold() for x in subtypes_raw),
        )
    return frozenset(), frozenset(), frozenset()


# These adapters retain declaration identity and precedence; payment remains separate.


class SharedTeamworkReadHostAdapter:
    """Minimal read-view adapter so :meth:`TeamworkDeclaration.payment` works
    uniformly with both full engine hosts and lightweight test sinks."""

    def __init__(
        self,
        host_or_query: Any,
        *,
        effective_card_data_fn: Any,
        numeric_power_fn: Any,
        numeric_toughness_fn: Any | None = None,
    ) -> None:
        self._inner = host_or_query
        self.state = shared_resolve_state_87928090(host_or_query)
        self.card_db = getattr(host_or_query, "card_db", None)
        self._effective_card_data_fn = effective_card_data_fn
        self._numeric_power_fn = numeric_power_fn
        self._numeric_toughness_fn = numeric_toughness_fn

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return self._effective_card_data_fn(self._inner, card)

    def _type_parts(self, type_line: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        types, subtypes, supertypes = type_parts(type_line)
        return tuple(types), tuple(subtypes), tuple(supertypes)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = (getattr(self.state, "cards", None) or {}).get(object_id)
        if card is None:
            return 0
        if stat == "power":
            return self._numeric_power_fn(self._inner, card)
        if stat == "toughness" and self._numeric_toughness_fn is not None:
            return self._numeric_toughness_fn(self._inner, card)
        return 0


def shared_legal_teamwork_tap_candidates(
    host_or_query: Any,
    seat: str,
    source_ref: str = "",
    *,
    is_creature_fn: Any,
    controller_fn: Any | None = None,
) -> tuple[str, ...]:
    """Return sorted refs of untapped creatures controlled by ``seat`` excluding source."""
    state = shared_resolve_state_87928090(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if source_ref and str(getattr(card, "ref", "")) == source_ref:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        ctrl = controller_fn(card) if controller_fn is not None else getattr(card, "controller", None)
        if ctrl != seat:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def shared_build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    threshold: int,
    selected_refs: TypingSequence[str] = (),
) -> Any:
    """Construct a :class:`TeamworkDeclaration` from chosen creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    cleaned = tuple(str(r) for r in selected_refs if r)
    if not cleaned:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in cleaned:
        card = shared_card_by_object_id_or_ref_457fd0d8(host_or_query, ref)
        if card is None:
            raise ValueError(f"Unknown teamwork creature: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", None) or card.object_id),
            )
        )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=tuple(identities))


def shared_validate_teamwork_payment(
    host_or_query: Any,
    seat: str,
    source: Any,
    declaration: Any,
    *,
    fallback_adapter: type,
) -> tuple[Any, ...]:
    """Select the existing read host for a declared Teamwork payment."""
    if not declaration.declared:
        return ()
    adapter = (
        host_or_query
        if callable(getattr(host_or_query, "_effective_card_data", None))
        and callable(getattr(host_or_query, "_type_parts", None))
        and callable(getattr(host_or_query, "_numeric_stat", None))
        else fallback_adapter(host_or_query)
    )
    return declaration.payment(adapter, seat, source)


def shared_extract_teamwork_context(item: Any, raw_effect: TypingMapping[str, Any], threshold: int) -> tuple[bool, tuple[str, ...], bool]:
    """Read (used_teamwork, teamwork_refs_or_ids, teamwork_already_paid) from stack item/effect."""
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    ctx = getattr(item, "context", None) if item is not None else None
    sources: list[TypingMapping[str, Any]] = [raw_effect]
    if isinstance(ctx, TypingMapping):
        sources.append(ctx)

    used_teamwork = False
    teamwork_refs: tuple[str, ...] = ()
    already_paid = False
    for src in sources:
        decl = src.get("teamwork_declaration")
        if isinstance(decl, TeamworkDeclaration):
            if decl.threshold != threshold:
                raise SemanticNodeError(
                    f"TeamworkDeclaration threshold mismatch: expected {threshold}, got {decl.threshold}"
                )
            used_teamwork = decl.declared
            teamwork_refs = tuple(row.object_id for row in decl.identities)
            already_paid = bool(src.get("teamwork_already_paid", False))
            return used_teamwork, teamwork_refs, already_paid
        if "used_teamwork" in src:
            used_teamwork = bool(src["used_teamwork"])
        if "teamwork_refs" in src and src["teamwork_refs"]:
            teamwork_refs = tuple(str(r) for r in src["teamwork_refs"] if r)
        if "teamwork_already_paid" in src:
            already_paid = bool(src["teamwork_already_paid"])
    return used_teamwork, teamwork_refs, already_paid


def shared_teamwork_declaration_from_cards(
    cards: TypingSequence[Any],
    *,
    threshold: int,
    declared: bool | None = None,
) -> Any:
    """Build a :class:`TeamworkDeclaration` from live permanent card objects."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    card_tuple = tuple(cards)
    is_declared = bool(card_tuple) if declared is None else declared
    if not is_declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities = tuple(
        FixedTapCostCandidate(
            object_id=str(getattr(card, "object_id", "") or ""),
            object_ref=str(getattr(card, "ref", "") or ""),
            logical_object_id=str(getattr(card, "logical_object_id", "") or getattr(card, "object_id", "") or ""),
        )
        for card in card_tuple
    )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=identities)


def shared_build_teamwork_declaration_explicit(
    host_or_query: Any,
    selected_refs: TypingSequence[str],
    *,
    threshold: int,
    declared: bool | None = None,
    reject_duplicates: bool = False,
    error_cls: type[Exception] = ValueError,
    error_message: str = "Unknown teamwork creature: {ref}",
    duplicate_message: str = "Duplicate teamwork creature ref: {ref}",
    skip_empty: bool = False,
) -> Any:
    """Resolve creature refs into a :class:`TeamworkDeclaration` with explicit error/duplicate policy."""
    refs = tuple(str(r) for r in selected_refs if r) if skip_empty else tuple(selected_refs)
    is_declared = bool(refs) if declared is None else declared
    if not is_declared:
        return shared_teamwork_declaration_from_cards((), threshold=threshold, declared=False)
    resolved: list[Any] = []
    seen_ids: set[str] = set()
    for ref in refs:
        card = shared_card_by_object_id_or_ref_457fd0d8(host_or_query, str(ref))
        if card is None:
            raise error_cls(error_message.format(ref=ref))
        if reject_duplicates:
            oid = str(getattr(card, "object_id", "") or "")
            if oid in seen_ids:
                raise error_cls(duplicate_message.format(ref=ref))
            seen_ids.add(oid)
        resolved.append(card)
    return shared_teamwork_declaration_from_cards(resolved, threshold=threshold, declared=True)


def shared_pay_teamwork_if_needed(
    sink: Any,
    *,
    actor: str,
    source_card: Any,
    threshold: int,
    used_teamwork: bool,
    teamwork_refs: TypingSequence[str],
    teamwork_already_paid: bool,
    validate_fn: Any,
    require_refs: bool = False,
    recheck_tapped: bool = False,
) -> list[str]:
    """Validate and tap declared Teamwork creatures when not already paid."""
    if not used_teamwork or teamwork_already_paid or (require_refs and not teamwork_refs):
        return []
    declaration = shared_build_teamwork_declaration(sink, actor, threshold, teamwork_refs)
    selected = validate_fn(sink, actor, source_card, declaration)
    tapped_refs: list[str] = []
    for item in selected:
        card = shared_card_by_object_id_or_ref_457fd0d8(sink, item.object_id) if recheck_tapped else item
        if card is not None and (not recheck_tapped or not bool(getattr(card, "tapped", False))):
            card.tapped = True
            tapped_refs.append(str(card.ref))
    return tapped_refs

