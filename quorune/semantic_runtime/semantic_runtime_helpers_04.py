"""Shared parameterized card-reader and battlefield-enumeration helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Mapping
import re
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


def shared_card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def shared_is_creature_via_type_line(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
) -> bool:
    tl = type_line_fn(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def shared_card_types_via_type_line(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
) -> frozenset[str]:
    tl = type_line_fn(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def shared_battlefield_creature_refs_from_zone(
    host_or_query: Any,
    *,
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across all players' battlefield zones."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and is_creature_fn(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def shared_battlefield_creature_refs_from_cards(
    host_or_query: Any,
    *,
    is_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across state.cards.values()."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and is_bf_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def shared_controlled_creature_refs_unsorted(
    host_or_query: Any,
    controller: str,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    controller_fn: Callable[[Any], str],
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return battlefield creature refs controlled by ``controller`` in card-map order."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not on_battlefield_fn(card):
            continue
        if controller_fn(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def shared_card_type_line_ann_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``annotations`` then record."""
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_type_line_card_ann_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``card``, ``annotations``, then record."""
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
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_type_line_copied_ann_card_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking copied characteristics, ``annotations``, ``card``, then record."""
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
    rec = record_for_fn(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def shared_card_type_line_ann_card_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``annotations``, ``card``, then record."""
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_type_line_ann_rec_card(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``annotations``, record, then ``card``."""
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    return ""


def shared_ensure_annotations_list_bucket(
    state: Any,
    bucket_key: str,
    *,
    init_when_none: bool = True,
) -> list[dict[str, Any]]:
    """Return a mutable annotation list, creating or bucketing it on ``state``."""
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None and init_when_none:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault(bucket_key, [])
        if not isinstance(bucket, list):
            bucket = []
            ann[bucket_key] = bucket
        return bucket
    return []


def shared_card_colors(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> tuple[str, ...]:
    """Return normalized uppercase color letters (W/U/B/R/G) for ``card``."""
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(str(c).upper() for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(str(c).upper() for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(str(c).upper() for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost and isinstance(anns, Mapping):
        mana_cost = str(anns.get("mana_cost") or "")
    if not mana_cost:
        rec = record_for_fn(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(str(c).upper() for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)

def shared_move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    controller: str,
    tapped: bool = False,
    controller_fn: Callable[[Any], str],
    owner_fn: Callable[[Any], str],
) -> bool:
    """Move ``card`` to ``dest_zone`` (lazily using ``ZoneTransitionOwner``)."""
    state = shared_resolve_state_87928090(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            dest_zone,
            controller=controller,
            tapped=tapped,
        )
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = controller_fn(card)
    card_owner = owner_fn(card)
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

    dst_seat = card_owner if dest_zone in ("graveyard", "hand", "library") else controller
    dst_pstate = players.get(dst_seat)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.setdefault(dest_zone, [])
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = dest_zone
    card.controller = controller
    card.tapped = tapped
    return True


def shared_move_card_to_owner_hand(
    sink: Any,
    card: Any,
    *,
    controller_fn: Callable[[Any], str],
    owner_fn: Callable[[Any], str],
) -> bool:
    """Move ``card`` to its owner's hand (lazily using ``ZoneTransitionOwner``)."""
    state = shared_resolve_state_87928090(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    card_owner = owner_fn(card)
    if not card_owner:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            "hand",
            controller=card_owner,
        )
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = controller_fn(card)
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
            hand_list = zones.setdefault("hand", [])
            if isinstance(hand_list, list) and object_id not in hand_list:
                hand_list.append(object_id)

    card.zone = "hand"
    card.controller = card_owner
    card.tapped = False
    return True


def shared_move_card_zone_fallback(
    state: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    controller: str | None = None,
    owner_fn: Callable[[Any], str],
    controller_fn: Callable[[Any], str],
    remove_from_zone_list_fn: Callable[[list[Any], Any], None],
) -> bool:
    """Fallback zone move updating player zone lists and card zone/controller fields."""
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = owner_fn(card)
    old_ctrl = controller_fn(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            remove_from_zone_list_fn(zones[old_zone], card)

    dst_seat = owner_seat or old_owner
    if destination == "battlefield" and controller:
        dst_seat = controller
    dst_pstate = players.get(dst_seat) or players.get(old_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list):
                remove_from_zone_list_fn(dst_list, card)
                dst_list.append(oid)
    card.zone = destination
    if destination == "battlefield":
        card.controller = controller or old_owner
        card.tapped = False
    return True


def shared_creature_toughness(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    parse_int_fn: Callable[[Any], int | None],
    counter_delta_fn: Callable[[Any], int],
    temp_delta_fn: Callable[..., int],
) -> int:
    """Compute effective toughness for a creature on the battlefield."""
    if card is None:
        return 0
    on_battlefield = str(getattr(card, "zone", "") or "") == "battlefield"

    if on_battlefield:
        eff_fn = getattr(host_or_query, "effective_toughness", None)
        if callable(eff_fn):
            try:
                parsed = parse_int_fn(eff_fn(card))
                if parsed is not None:
                    return parsed
            except Exception:
                pass
        eff_pt_fn = getattr(host_or_query, "effective_pt", None)
        if callable(eff_pt_fn):
            try:
                pt = eff_pt_fn(card)
                if isinstance(pt, (tuple, list)) and len(pt) == 2:
                    parsed = parse_int_fn(pt[1])
                    if parsed is not None:
                        return parsed
            except Exception:
                pass

    base: int | None = None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("effective_toughness", "toughness", "printed_toughness"):
            if key in ann:
                parsed = parse_int_fn(ann.get(key))
                if parsed is not None:
                    base = parsed
                    break

    if base is None:
        rec = record_for_fn(host_or_query, card)
        if rec is not None:
            parsed = parse_int_fn(getattr(rec, "toughness", None))
            if parsed is not None:
                base = parsed

    if base is None:
        parsed = parse_int_fn(getattr(card, "toughness", None))
        if parsed is not None:
            base = parsed

    total = base if base is not None else 0
    if on_battlefield:
        state = shared_resolve_state_87928090(host_or_query)
        turn_seq = parse_int_fn(getattr(state, "turn_sequence", None)) if state is not None else None
        total += counter_delta_fn(card)
        total += temp_delta_fn(card, turn_sequence=turn_seq)
    return total


def shared_card_type_parts_casefold(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
    record_for_fn: Callable[[Any, Any], Any],
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` frozensets for ``card``."""
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = type_line_fn(host_or_query, card)
    if not type_line:
        rec = record_for_fn(host_or_query, card)
        type_line = (
            str(getattr(rec, "type_line", "") or "") if rec is not None else ""
        )
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    return frozenset(), frozenset(), frozenset()


def shared_legal_battlefield_creature_refs_unsorted(
    host_or_query: Any,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    is_creature_fn: Callable[[Any, Any], bool],
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield, optionally excluding ``exclude_ref``."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not on_battlefield_fn(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == exclude_ref:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def shared_legal_own_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    is_legal_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of battlefield creatures controlled by ``controller``."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and is_legal_bf_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def shared_card_keywords_lower(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    current_turn_sequence_fn: Callable[[Any], Any],
) -> set[str]:
    """Collect lowercased keywords for ``card`` including granted end-of-turn keywords."""
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            keywords.add("indestructible")
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = current_turn_sequence_fn(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    return keywords


def shared_parse_mana_value_from_cost(mana_cost: str) -> int:
    """Compute mana value by summing brace-delimited symbols in ``mana_cost``."""
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        sym = token.strip().upper()
        if sym.isdigit():
            total += int(sym)
        elif sym in ("X", "Y", "Z"):
            total += 0
        elif "/" in sym:
            parts = sym.split("/")
            if parts[0].isdigit():
                total += int(parts[0])
            else:
                total += 1
        else:
            total += 1
    return total


def shared_current_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    allowed_kinds: frozenset[str],
) -> Any:
    """Return the currently resolving stack item matching ``stack_ref`` for ``actor``."""
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if (
                item.controller != actor
                or item.kind not in allowed_kinds
                or item.context.get("currently_resolving") is not True
            ):
                raise SemanticNodeError("Stack item is not currently resolving for this actor")
            return item
    raise SemanticNodeError(f"Resolving stack item not found: {stack_ref}")
