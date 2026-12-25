"""Shared exact-clone helpers consolidated from p2_b*_runtime.py (module semantic_runtime_helpers_02)."""
from __future__ import annotations

from collections.abc import Callable, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a
from .semantic_runtime_helpers_01 import shared_card_db_b94565c3
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca
from .semantic_runtime_helpers_01 import shared_card_record_for_232dc343
from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf
from .semantic_runtime_helpers_01 import shared_card_record_for_53d234fe
from .semantic_runtime_helpers_01 import shared_card_record_for_cd29ebf8
from .semantic_runtime_helpers_01 import shared_card_type_line_09ca151d
from .semantic_runtime_helpers_01 import shared_card_type_line_7f5749e7
from .semantic_runtime_helpers_01 import shared_effective_card_data_08a00de1
from .semantic_runtime_helpers_01 import shared_effective_card_data_0d486ff2
from .semantic_runtime_helpers_01 import shared_ensure_card_annotations_dict_904696f3
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6
from .semantic_runtime_helpers_01 import shared_lookup_card_record_21d55f0a
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090

def shared_ensure_stats_dict_ccdd921b(player_state: Any, key: str) -> dict[str, Any]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


def shared_ensure_stats_list_87463cd5(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if stats is None:
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def shared_ensure_stats_list_f601924e(player_state: Any, key: str) -> list[dict[str, Any]]:
    return shared_ensure_stats_list_789c30e6(player_state, key)


def shared_get_player_stats_5cb5fe5f(state: Any, seat: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    return stats


def shared_in_graveyard_4c762151(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


def shared_remove_from_zone_list_70e942e6(zone_list: list[Any], card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    zone_list[:] = [x for x in zone_list if x != oid and x != ref]


def shared_card_by_ref_21aea180(sink: Any, ref: str) -> Any | None:
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def shared_card_controller_62e1619e(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


def shared_card_controller_811a1a86(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")


def shared_card_owner_2134a8d8(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")


def shared_active_opponent_order_319cf913(host: Any, caster: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if caster not in seats:
        raise ValueError(f"Caster {caster!r} is not in turn order")
    ordered = apnap_order(seats, caster)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != caster and seat in active)


def shared_card_by_ref_5158c88d(host: Any, ref: str) -> Any | None:
    if not isinstance(ref, str) or not ref:
        return None
    return next(
        (card for card in host.state.cards.values() if card.ref == ref),
        None,
    )


def shared_card_owner_fb9a405c(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")


def shared_ensure_card_annotations_dict_ce18c6ba(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        return ann
    new_ann = dict(ann) if isinstance(ann, Mapping) else {}
    card.annotations = new_ann
    return new_ann


def shared_ensure_counters_dict_7ffcf549(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    counters = {}
    setattr(card, "counters", counters)
    return counters


def shared_find_card_by_object_id_1ec87c90(state: Any, object_id: str | None) -> CardInstance | None:
    if not object_id:
        return None
    return state.cards.get(object_id)


def shared_is_spell_stack_item_f321c337(entry: Any) -> bool:
    if entry is None:
        return False
    kind = str(getattr(entry, "kind", "") or "").lower()
    if "ability" in kind:
        return False
    return True


def shared_is_targetable_by_3d89c6d0(host: Any, card: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in host._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def shared_is_token_a892f160(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("is_token")):
        return True
    return False


def shared_current_turn_sequence_fc903167(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0))


def shared_ensure_counters_e15ad74f(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


def shared_ensure_counters_dict_f50d16b0(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters or {})
        card.counters = counters
    return counters


def shared_ensure_counters_dict_a7ebb22b(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


def shared_is_creature_on_battlefield_4c77e470(host: Any, card: Any | None) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    eff = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(eff.get("type_line") or ""))
    return "creature" in types


def shared_logical_incarnation_613ac2d5(card: Any) -> str:
    lid = getattr(card, "logical_object_id", None)
    if isinstance(lid, str) and lid:
        return lid
    oid = getattr(card, "object_id", None)
    return str(oid) if oid is not None else ""


def shared_next_token_object_id_02d20422(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"


def shared_on_battlefield_19a2d8a1(card: Any) -> bool:
    return getattr(card, "zone", None) == "battlefield"


def shared_find_card_by_ref_0d9f2447(state: Any, ref: str) -> Any | None:
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def shared_find_resolving_stack_item_350a8a8c(sink: Any, stack_ref: str) -> Any | None:
    """Locate the resolving stack item by ref, scanning top-down."""
    for candidate in reversed(sink.state.stack):
        if candidate.ref == stack_ref:
            return candidate
    return None


def shared_in_exile_1ce0ba5a(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "exile"


def shared_in_hand_1a27f09d(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "hand"


def shared_in_library_320add69(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "library"


def shared_program_has_op_458e1482(program: Any, op: str) -> bool:
    if program is None:
        return False
    effects = getattr(program, "effects", ()) or ()
    return any(isinstance(e, Mapping) and e.get("op") == op for e in effects)


def shared_card_by_ref_fb1de3e9(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def shared_lookup_card_record_f7917812(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = shared_resolve_card_db_d6935d21(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def shared_current_turn_sequence_d6fcaa9f(host_or_query: Any) -> int:
    state = shared_resolve_state_87928090(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def shared_current_turn_sequence_3606e6e2(host_or_query: Any) -> int:
    state = shared_resolve_state_87928090(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def shared_card_type_line_e0a3a392(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_1d70c5ca(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_by_ref_ed11a9b8(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def shared_card_type_line_4b00b89e(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_371592cf(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_move_card_to_graveyard_aed72672(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = shared_resolve_state_87928090(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def shared_move_card_safely_ac5233ae(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "",
) -> bool:
    state = shared_resolve_state_87928090(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    if dest.lower() == "exile" and exiling_controller is not None:
        owner = getattr(sink, "zone_transition_owner", None)
        if owner is None:
            try:
                from ..zone_transitions import ZoneTransitionOwner

                engine = getattr(sink, "engine", None)
                if engine is not None and hasattr(ZoneTransitionOwner, "move_card"):
                    try:
                        owner = ZoneTransitionOwner(engine)
                    except Exception:
                        owner = None
                elif hasattr(sink, "state") and hasattr(ZoneTransitionOwner, "move_card"):
                    try:
                        owner = ZoneTransitionOwner(sink)
                    except Exception:
                        owner = None
            except Exception:
                owner = None
        if owner is not None and callable(getattr(owner, "move_card", None)):
            try:
                owner.move_card(
                    object_id,
                    dest,
                    exiling_controller=exiling_controller,
                )
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            if controller is not None:
                move_fn(object_id, dest, controller=controller)
            else:
                move_fn(object_id, dest)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    engine = getattr(sink, "engine", None)
    if engine is not None and callable(getattr(engine, "move_card", None)):
        try:
            if controller is not None:
                engine.move_card(object_id, dest, controller=controller)
            else:
                engine.move_card(object_id, dest)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    # Fallback zone list manipulation for lightweight state tests
    players = getattr(state, "players", None) or {}
    card_owner = shared_card_owner_b8fc6491(card)
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            old_list = zones.get(prev_zone)
            if isinstance(old_list, list) and object_id in old_list:
                old_list.remove(object_id)
            dest_list = zones.get(dest.lower())
            if isinstance(dest_list, list) and object_id not in dest_list:
                dest_list.append(object_id)
    card.zone = dest.lower()
    if controller is not None:
        card.controller = controller
    return True


def shared_current_turn_sequence_6554e55c(host_or_query: Any) -> int:
    state = shared_resolve_state_87928090(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return 0


def shared_draw_one_card_dcb33937(sink: Any, controller: str) -> bool:
    """Draw 1 card for ``controller``, returning True iff a card was drawn."""
    state = shared_resolve_state_87928090(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    library = pstate.zones.get("library")
    if not library:
        return False
    top_oid = library[-1]
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(top_oid, "hand")
    else:
        library.pop()
        hand = pstate.zones.setdefault("hand", [])
        hand.append(top_oid)
        card = (getattr(state, "cards", None) or {}).get(top_oid)
        if card is not None:
            card.zone = "hand"
            card.controller = controller
    return True


def shared_card_type_line_57c22133(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_371592cf(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_by_ref_e07b1332(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def shared_card_type_line_1c3f39db(host_or_query: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = shared_lookup_card_record_21d55f0a(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def shared_move_card_276ac44c(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    tapped: bool = False,
) -> bool:
    """Move ``card`` to ``destination`` (using ``ZoneTransitionOwner`` when available)."""
    state = shared_resolve_state_87928090(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest_controller = controller if controller is not None else shared_card_owner_b8fc6491(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination, controller=dest_controller, tapped=tapped)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = shared_card_controller_0e92d43a(card)
    card_owner = shared_card_owner_b8fc6491(card)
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

    target_seat = dest_controller if destination == "battlefield" else card_owner
    dst_pstate = players.get(target_seat) or players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = destination
    if destination == "battlefield":
        card.controller = dest_controller
        card.tapped = tapped
    else:
        card.controller = card_owner
        card.tapped = False
    return True


def shared_card_by_ref_a5850602(host_or_query: Any, ref: str) -> Any | None:
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def shared_move_card_to_zone_6f84c6d5(sink: Any, card: Any, dest_zone: str, *, owner_seat: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if callable(getattr(sink, "active_seats", None)) and callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=owner_seat)
        return
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, dest_zone, controller=owner_seat)
        return
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", "") or owner_seat)
    old_pstate = players.get(old_owner)
    if old_pstate is not None and old_zone:
        old_list = (getattr(old_pstate, "zones", None) or {}).get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    dest_pstate = players.get(owner_seat)
    if dest_pstate is not None:
        dest_zones = getattr(dest_pstate, "zones", None)
        if isinstance(dest_zones, dict):
            dest_list = dest_zones.setdefault(dest_zone, [])
            if oid not in dest_list:
                dest_list.append(oid)
    card.zone = dest_zone


def shared_card_by_oid_687b2761(host_or_query: Any, oid: str) -> Any | None:
    if not oid:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def shared_card_type_line_fc3b17f2(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_1d70c5ca(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_move_card_to_zone_7d1a2196(
    sink: Any,
    card: Any,
    destination: str,
    dest_controller: str,
) -> None:
    state = shared_resolve_state_87928090(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or dest_controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid, destination, controller=dest_controller
        )
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(dest_controller)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault(destination, [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = destination
    card.controller = dest_controller
    card.tapped = False


def shared_draw_one_card_7018ca30(sink: Any, actor: str) -> tuple[bool, str | None]:
    """Draw a single card for ``actor`` using engine API when available."""
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False, None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return False, None
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return False, None

    top_id = str(library[-1])
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            draw_fn(actor, 1)
            return True, top_id
        except Exception:
            pass

    library.pop()
    hand = zones.get("hand")
    if not isinstance(hand, list):
        hand = []
        zones["hand"] = hand
    hand.append(top_id)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(top_id)
    if card is not None:
        card.zone = "hand"
        card.controller = actor
    return True, top_id


def shared_card_by_ref_cbfd3851(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def shared_numeric_power_3480fd76(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, "power"))
    data = shared_effective_card_data_0d486ff2(host_or_query, card)
    raw = data.get("power")
    base = 0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        base = int(raw)
    elif isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            base = int(stripped)
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def shared_is_creature_b91ed467(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_7f5749e7(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def shared_apply_temp_pt_mod_ca767931(
    card: Any,
    power_delta: int,
    toughness_delta: int,
    source_tag: str,
    turn_seq: int,
) -> dict[str, Any]:
    anns = shared_ensure_card_annotations_dict_904696f3(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        mods = list(mods) if isinstance(mods, (tuple, list)) else []
    entry = {
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "layer": "7c",
        "duration": "until_end_of_turn",
        "source_tag": source_tag,
        "turn_sequence": turn_seq,
    }
    mods.append(entry)
    anns["pt_modifiers"] = mods
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + int(power_delta)
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + int(toughness_delta)
    return entry


def shared_remove_temp_pt_mods_by_tag_ee677077(card: Any, source_tag: str) -> int:
    anns = shared_ensure_card_annotations_dict_904696f3(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        return 0
    removed = [
        m for m in mods if isinstance(m, Mapping) and m.get("source_tag") == source_tag
    ]
    if not removed:
        return 0
    remaining = [
        m for m in mods if not (isinstance(m, Mapping) and m.get("source_tag") == source_tag)
    ]
    anns["pt_modifiers"] = remaining
    for m in removed:
        anns["power_mod"] = int(anns.get("power_mod", 0) or 0) - int(m.get("power_delta", 0) or 0)
        anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) - int(m.get("toughness_delta", 0) or 0)
    return len(removed)


def shared_spend_generic_mana_e0f61c0e(sink: Any, seat: str, amount: int, *, context: str) -> bool:
    if amount <= 0:
        return True
    state = shared_resolve_state_87928090(sink)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return False
    from ..mana_provenance import ManaProvenanceError, spend_mana
    from ..util import normalize_mana_bundle, pay_mana_from_pool, spendable_total

    pool = normalize_mana_bundle(getattr(player, "mana_pool", None) or {})
    if spendable_total(pool) < amount:
        return False
    remaining, spent = pay_mana_from_pool(pool, {"GENERIC": amount})
    try:
        spend_mana(
            player,
            spent,
            snow_payment=None,
            restriction_allows=lambda _origin, _ctx: True,
            spend_context=context,
        )
    except ManaProvenanceError:
        player.mana_pool = remaining
    return True


def shared_card_by_object_id_or_ref_8f7d3371(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return next(
        (c for c in cards.values() if getattr(c, "ref", None) == identifier),
        None,
    )


def shared_card_record_b23eec89(host_or_query: Any, card: Any) -> Any | None:
    db = shared_card_db_b94565c3(host_or_query)
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id:
        lookup_oid = getattr(db, "by_oracle_id", None)
        if callable(lookup_oid):
            try:
                rec = lookup_oid(oracle_id)
                if rec is not None:
                    return rec
            except Exception:
                pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name:
        lookup_name = getattr(db, "lookup", None)
        if callable(lookup_name):
            try:
                return lookup_name(name)
            except Exception:
                pass
    return None


def shared_top_library_refs_d623cc8d(host_or_query: Any, controller: str, count: int) -> tuple[str, ...]:
    if count <= 0:
        return ()
    state = shared_resolve_state_87928090(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    if take <= 0:
        return ()
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def shared_card_mana_value_22d210e8(host_or_query: Any, card: Any) -> float | None:
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    rec = shared_card_record_for_371592cf(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    return None


def shared_card_type_line_484f5633(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_232dc343(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_type_line_a6e0f76f(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_53d234fe(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_active_players_de2d3fa3(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = shared_resolve_state_87928090(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    ordered = apnap_order(turn_order, actor if actor in turn_order else turn_order[0])
    result: list[str] = []
    for seat in ordered:
        pstate = players.get(seat)
        if pstate is None or not bool(getattr(pstate, "in_game", True)):
            continue
        result.append(seat)
    return tuple(result)


def shared_is_creature_card_7d799f5b(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_09ca151d(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def shared_card_type_line_e4b918c3(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_cd29ebf8(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_type_line_e7000627(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_232dc343(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_find_stack_item_b31b7cc6(host_or_query: Any, target_ref: str) -> tuple[int, Any] | tuple[None, None]:
    if not target_ref:
        return None, None
    state = shared_resolve_state_87928090(host_or_query)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return None, None
    for idx, entry in enumerate(stack):
        ref = str(getattr(entry, "ref", "") or "")
        sid = str(getattr(entry, "stack_id", "") or "")
        if ref == target_ref or sid == target_ref:
            return idx, entry
    return None, None


def shared_card_type_line_d4ecff37(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = shared_card_record_for_1d70c5ca(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def shared_card_by_object_id_or_ref_644054e1(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ident),
        None,
    )


def shared_game_seed_93ed2d1b(host_or_query: Any) -> int:
    state = shared_resolve_state_87928090(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    return int(seed) if isinstance(seed, int) and not isinstance(seed, bool) else 0


def shared_card_has_type_5b589095(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = shared_effective_card_data_08a00de1(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return card_type.lower() in types


def shared_bind_effect_player_and_source(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
    *,
    card_by_oid_or_ref_fn: Callable[[Any, str], Any],
) -> tuple[str, str, str, dict[str, Any]]:
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(
        raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = card_by_oid_or_ref_fn(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    return controller, source_oid, source_ref, bound


def shared_resolve_item_controller_source_and_turn(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
    *,
    resolve_state_fn: Callable[[Any], Any],
    turn_seq_fn: Callable[[Any], int],
) -> tuple[str, str, Any, str, int]:
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = resolve_state_fn(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(
        getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid
    )
    turn_seq = turn_seq_fn(host)
    return controller, source_oid, source_card, source_ref, turn_seq


def shared_require_controller_and_bind_source(
    item: Any,
    raw_effect: Mapping[str, Any],
    op: str,
    *,
    error_cls: type[Exception],
) -> tuple[str, str, dict[str, Any]]:
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise error_cls(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return controller, source_ref, bound


def shared_resolve_intent_actor_source_turn(
    sink: Any,
    intent: Any,
    *,
    resolve_state_fn: Callable[[Any], Any],
    card_by_ref_fn: Callable[[Any, str], Any],
    turn_seq_fn: Callable[[Any], int],
) -> tuple[Any, dict[str, Any], str, Any, Any, str, int]:
    state = resolve_state_fn(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = card_by_ref_fn(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or turn_seq_fn(sink)
    return state, players, actor, actor_pstate, source, source_oid, turn_seq


def shared_graveyard_to_battlefield_zone_move_intent(
    intent: Any,
    card: Any,
    *,
    zone_move_cls: type[Any],
    entry_counter_cls: type[Any],
) -> Any:
    return zone_move_cls(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            entry_counter_cls(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )


def shared_validate_intent_actor_source_target(
    intent: Any,
    intent_name: str,
    *,
    error_cls: type[Exception],
) -> None:
    if type(intent.actor) is not str or not intent.actor:
        raise error_cls(f"{intent_name} requires a valid actor")
    if type(intent.source_ref) is not str or not intent.source_ref:
        raise error_cls(f"{intent_name} requires a valid source_ref")
    if type(intent.target_ref) is not str or not intent.target_ref:
        raise error_cls(f"{intent_name} requires a valid target_ref")
