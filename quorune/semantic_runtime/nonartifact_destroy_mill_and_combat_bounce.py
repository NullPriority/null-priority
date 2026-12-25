"""Semantic runtime handlers for Grisly Spectacle (destroy target nonartifact
creature; its controller mills cards equal to that creature's power) and
Leyline Phantom (when this creature deals combat damage, return it to its
owner's hand).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_on_battlefield_b40dc9a3 as _on_battlefield,
    shared_resolve_state_87928090 as _resolve_state,
)
from .zone_move_intent import remove_from_all_player_zones as _remove_from_all_zones
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812

def _effective_power_raw(host_or_query: Any, card: Any) -> int:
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
        base = 0
    elif isinstance(raw, int) and not isinstance(raw, bool):
        base = raw
    else:
        s = str(raw).strip()
        base = int(s) if s.lstrip("-").isdigit() else 0
    counters = getattr(card, "counters", None)
    plus = 0
    minus = 0
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _has_indestructible(host_or_query: Any, card: Any) -> bool:
    from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812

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

def _destroy_permanent(sink: Any, card: Any) -> bool:
    """Move ``card`` from battlefield to its owner's graveyard (CR 701.7)."""
    from .semantic_runtime_helpers_01 import (
        shared_card_controller_0e92d43a,
        shared_card_owner_b8fc6491,
        shared_on_battlefield_b40dc9a3,
        shared_resolve_state_87928090,
    )
    from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812

    if not shared_on_battlefield_b40dc9a3(card):
        return False
    if _has_indestructible(sink, card):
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
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields
from ..characteristic_evaluation import type_parts

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRISLY_SPECTACLE_NAME = "Grisly Spectacle"
GRISLY_SPECTACLE_ORACLE_ID = "8c83d21a-6138-409f-8e00-75dcd14388e2"
GRISLY_SPECTACLE_TEMPLATE_ID = "grisly-spectacle-destroy-nonartifact-mill-power-v1"
GRISLY_SPECTACLE_OP = "grisly_spectacle_destroy_nonartifact_creature_mill"
GRISLY_SPECTACLE_HANDLER_ID = "choice.nonartifact_destroy_mill.grisly_spectacle.v1"
GRISLY_SPECTACLE_CAPABILITY = (
    "spell.destroy_nonartifact_creature_controller_mills_power"
)
GRISLY_SPECTACLE_EVENT = "nonartifact_destroy_mill.grisly_spectacle.resolved"
GRISLY_SPECTACLE_STATS_KEY = "grisly_spectacle_records"

LEYLINE_PHANTOM_NAME = "Leyline Phantom"
LEYLINE_PHANTOM_ORACLE_ID = "af642b8d-a085-4a07-8a1d-ca385d4700f7"
LEYLINE_PHANTOM_TEMPLATE_ID = "leyline-phantom-combat-damage-return-hand-v1"
LEYLINE_PHANTOM_OP = "leyline_phantom_combat_damage_return_to_hand"
LEYLINE_PHANTOM_HANDLER_ID = "choice.combat_bounce.leyline_phantom.v1"
LEYLINE_PHANTOM_CAPABILITY = "trigger.combat_damage.return_self_to_owners_hand"
LEYLINE_PHANTOM_EVENT = "combat_bounce.leyline_phantom.resolved"
LEYLINE_PHANTOM_STATS_KEY = "leyline_phantom_records"

NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_OPS: frozenset[str] = frozenset(
    {
        GRISLY_SPECTACLE_OP,
        LEYLINE_PHANTOM_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GrislySpectacleIntent:
    """Intent for Grisly Spectacle: destroy target nonartifact creature; its
    controller mills cards equal to that creature's last-known power on the
    battlefield.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    had_target: bool = False


@dataclass(frozen=True)
class LeylinePhantomBounceIntent:
    """Intent for Leyline Phantom's triggered ability: when it deals combat
    damage, return it to its owner's hand if it is still on the battlefield.
    """

    controller: str
    source_ref: str
    damage_amount: int = 0
    is_combat_damage: bool = True
    expected_object_id: str = ""


NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_INTENT_TYPES: tuple[type[Any], ...] = (
    GrislySpectacleIntent,
    LeylinePhantomBounceIntent,
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


from .semantic_runtime_helpers_01 import shared_state_cards_list_tuple as _iter_state_cards


def _card_types_normalized(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return casefolded MTG card types for ``card``."""
    if card is None:
        return frozenset()
    tl = _card_type_line(host_or_query, card)
    if not tl:
        rec = _card_record_for(host_or_query, card)
        tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    ann = getattr(card, "annotations", None)
    if not tl and isinstance(ann, Mapping):
        tl = str(ann.get("type_line") or "")
    if tl:
        return frozenset(str(t).casefold() for t in type_parts(tl)[0] if str(t))
    if isinstance(ann, Mapping):
        return frozenset(str(t).casefold() for t in (ann.get("types") or ()) if str(t))
    return frozenset()


def is_nonartifact_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a phased-in nonartifact creature on the battlefield."""
    if card is None or not _on_battlefield(card):
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    types = _card_types_normalized(host_or_query, card)
    return "creature" in types and "artifact" not in types


def legal_nonartifact_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Sorted refs of all phased-in nonartifact creatures on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_nonartifact_creature_on_battlefield(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def _find_card_by_identifier(state: Any, ident: str) -> Any | None:
    if state is None or not ident:
        return None
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        if ident in cards:
            return cards[ident]
        for card in cards.values():
            if (
                str(getattr(card, "object_id", "") or "") == ident
                or str(getattr(card, "ref", "") or "") == ident
            ):
                return card
    elif isinstance(cards, (list, tuple)):
        for card in cards:
            if (
                str(getattr(card, "object_id", "") or "") == ident
                or str(getattr(card, "ref", "") or "") == ident
            ):
                return card
    return None


def _mill_cards_for_player(
    sink: Any,
    state: Any,
    seat: str,
    count: int,
) -> list[str]:
    """Move up to ``count`` cards from the top of ``seat``'s library into their
    graveyard (CR 701.17a). Milling past an empty library simply stops without
    causing a draw-from-empty-library loss.
    """
    if state is None or not seat or count <= 0:
        return []
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []

    zones = getattr(pstate, "zones", None)
    lib_list: list[str] | None = None
    gy_list: list[str] | None = None
    if isinstance(zones, dict):
        raw_lib = zones.get("library")
        if isinstance(raw_lib, list):
            lib_list = raw_lib
        raw_gy = zones.get("graveyard")
        if isinstance(raw_gy, list):
            gy_list = raw_gy
        else:
            gy_list = []
            zones["graveyard"] = gy_list
    if lib_list is None:
        raw_lib = getattr(pstate, "library", None)
        if isinstance(raw_lib, list):
            lib_list = raw_lib
    if gy_list is None:
        raw_gy = getattr(pstate, "graveyard", None)
        if isinstance(raw_gy, list):
            gy_list = raw_gy
    if not lib_list:
        return []

    milled: list[str] = []
    global_gy = getattr(state, "graveyard", None)
    to_mill = min(int(count), len(lib_list))
    for _ in range(to_mill):
        # Support both top-at-index-0 and top-at-end conventions gracefully:
        # match repository convention where pop(0) is top of library if ZoneTransitionOwner
        # is unavailable, otherwise delegate via ZoneTransitionOwner.
        ident = str(lib_list[0])
        card = _find_card_by_identifier(state, ident)
        moved_via_owner = False
        if card is not None:
            oid = str(getattr(card, "object_id", "") or ident)
            try:
                from ..zone_transitions import ZoneTransitionOwner

                owner = ZoneTransitionOwner(sink)
                owner.move_card(oid, "graveyard", controller=_card_owner(card) or seat)
                moved_via_owner = True
            except Exception:
                moved_via_owner = False
        if not moved_via_owner:
            if lib_list and str(lib_list[0]) == ident:
                lib_list.pop(0)
            if card is not None:
                oid = str(getattr(card, "object_id", "") or "")
                if oid:
                    _remove_from_all_zones(state, oid)
                card.zone = "graveyard"
                card.controller = _card_owner(card) or seat
            if isinstance(gy_list, list) and ident not in gy_list:
                gy_list.append(ident)
            if isinstance(global_gy, list) and ident not in global_gy:
                global_gy.append(ident)
        milled.append(ident)
    return milled


def _consume_regeneration_shield(card: Any) -> bool:
    """If ``card`` has an active regeneration shield (CR 701.19), consume one,
    tap it, clear marked damage, and return True.
    """
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        return False
    shields = ann.get("regeneration_shields", 0)
    try:
        shield_count = int(shields or 0)
    except (TypeError, ValueError):
        return False
    if shield_count <= 0:
        return False
    ann["regeneration_shields"] = shield_count - 1
    if hasattr(card, "tapped"):
        card.tapped = True
    if hasattr(card, "marked_damage"):
        card.marked_damage = 0
    return True


def _return_permanent_to_owners_hand(sink: Any, state: Any, card: Any) -> tuple[bool, str]:
    """Return a battlefield permanent to its owner's hand (CR 400.7)."""
    owner_seat = _card_owner(card)
    if not owner_seat:
        return False, "missing_owner"
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    ident = oid or ref
    if not ident:
        return False, "missing_identifier"

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(ident, "hand", controller=owner_seat)
        if hasattr(card, "tapped"):
            card.tapped = False
        if hasattr(card, "marked_damage"):
            card.marked_damage = 0
        return True, "returned"
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, owner_seat)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [x for x in src_list if x != oid and x != ref]
        raw_bf = getattr(pstate, "battlefield", None)
        if isinstance(raw_bf, list):
            raw_bf[:] = [x for x in raw_bf if x != oid and x != ref]

    if oid:
        _remove_from_all_zones(state, oid)

    dst_pstate = players.get(owner_seat)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            hand_list = zones.setdefault("hand", [])
            if isinstance(hand_list, list) and ident not in hand_list:
                hand_list.append(ident)
        else:
            raw_hand = getattr(dst_pstate, "hand", None)
            if isinstance(raw_hand, list) and ident not in raw_hand:
                raw_hand.append(ident)

    card.zone = "hand"
    card.controller = owner_seat
    if hasattr(card, "tapped"):
        card.tapped = False
    if hasattr(card, "marked_damage"):
        card.marked_damage = 0
    return True, "returned"


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_grisly_spectacle(
    sink: Any,
    intent: GrislySpectacleIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target_ref = str(intent.target_ref or "")
    had_target = bool(intent.had_target or target_ref)
    card = _card_by_ref(sink, target_ref) if target_ref else None

    if not had_target or not is_nonartifact_creature_on_battlefield(sink, card):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "had_target": had_target,
            "fizzled": True,
            "destroyed": False,
            "survive_reason": None,
            "target_controller": "",
            "raw_power": 0,
            "mill_requested": 0,
            "milled_count": 0,
            "milled_refs": [],
        }
        players = getattr(state, "players", None) or {}
        ctrl_state = players.get(intent.controller)
        if ctrl_state is not None:
            _ensure_stats_list(ctrl_state, GRISLY_SPECTACLE_STATS_KEY).append(
                dict(details)
            )
        _log_event(
            sink,
            intent.controller,
            GRISLY_SPECTACLE_EVENT,
            f"{GRISLY_SPECTACLE_NAME}: fizzled_illegal_target",
            details,
        )
        return intent.controller, details

    # Snapshot last-known controller and power BEFORE destruction (CR 608.2h).
    target_controller = _card_controller(card)
    raw_power = int(_effective_power_raw(sink, card))
    mill_requested = max(0, raw_power)

    # Attempt destruction (indestructible / regeneration keep the permanent
    # on the battlefield, but the spell still resolves and its controller mills).
    destroyed = False
    survive_reason: str | None = None
    if _has_indestructible(sink, card):
        survive_reason = "indestructible"
    elif _consume_regeneration_shield(card):
        survive_reason = "regenerated"
    else:
        destroyed = bool(_destroy_permanent(sink, card))
        if not destroyed:
            survive_reason = "not_destroyed"

    milled_refs = _mill_cards_for_player(sink, state, target_controller, mill_requested)

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "had_target": True,
        "fizzled": False,
        "destroyed": destroyed,
        "survive_reason": survive_reason,
        "target_controller": target_controller,
        "raw_power": raw_power,
        "mill_requested": mill_requested,
        "milled_count": len(milled_refs),
        "milled_refs": milled_refs,
    }
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, GRISLY_SPECTACLE_STATS_KEY).append(
            dict(details)
        )
    _log_event(
        sink,
        intent.controller,
        GRISLY_SPECTACLE_EVENT,
        (
            f"{GRISLY_SPECTACLE_NAME}: destroyed={destroyed}; "
            f"{target_controller} milled {len(milled_refs)}"
        ),
        details,
    )
    return intent.controller, details


def _execute_leyline_phantom(
    sink: Any,
    intent: LeylinePhantomBounceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    damage_amount = int(intent.damage_amount or 0)
    is_combat = bool(intent.is_combat_damage)
    card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None

    returned = False
    owner_seat = _card_owner(card) if card is not None else ""
    controller_seat = _card_controller(card) if card is not None else intent.controller
    reason = ""

    if not is_combat:
        reason = "not_combat_damage"
    elif damage_amount <= 0:
        reason = "zero_damage"
    elif card is None:
        reason = "missing_source"
    elif not _on_battlefield(card):
        reason = "did_not_survive_combat"
    elif bool(getattr(card, "phased_out", False)):
        reason = "phased_out"
    elif (
        intent.expected_object_id
        and str(getattr(card, "object_id", "") or "") != intent.expected_object_id
    ):
        reason = "object_changed"
    else:
        returned, reason = _return_permanent_to_owners_hand(sink, state, card)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": controller_seat,
        "owner": owner_seat,
        "damage_amount": damage_amount,
        "is_combat_damage": is_combat,
        "returned": returned,
        "reason": reason,
    }
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, LEYLINE_PHANTOM_STATS_KEY).append(
            dict(details)
        )
    _log_event(
        sink,
        intent.controller,
        LEYLINE_PHANTOM_EVENT,
        f"{LEYLINE_PHANTOM_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_nonartifact_destroy_mill_and_combat_bounce_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GrislySpectacleIntent):
        return _execute_grisly_spectacle(sink, intent)
    if isinstance(intent, LeylinePhantomBounceIntent):
        return _execute_leyline_phantom(sink, intent)
    raise TypeError(
        "Unsupported nonartifact_destroy_mill_and_combat_bounce intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_nonartifact_destroy_mill_and_combat_bounce_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_OPS:
        return None
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)

    item_ctx = getattr(item, "context", None)
    if op == GRISLY_SPECTACLE_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "target_refs", "had_target"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound and "target_refs" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    elif op == LEYLINE_PHANTOM_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("damage_amount", "is_combat_damage", "expected_object_id"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "GRISLY_SPECTACLE_CAPABILITY",
    "GRISLY_SPECTACLE_EVENT",
    "GRISLY_SPECTACLE_HANDLER_ID",
    "GRISLY_SPECTACLE_NAME",
    "GRISLY_SPECTACLE_OP",
    "GRISLY_SPECTACLE_ORACLE_ID",
    "GRISLY_SPECTACLE_STATS_KEY",
    "GRISLY_SPECTACLE_TEMPLATE_ID",
    "GrislySpectacleIntent",
    "LEYLINE_PHANTOM_CAPABILITY",
    "LEYLINE_PHANTOM_EVENT",
    "LEYLINE_PHANTOM_HANDLER_ID",
    "LEYLINE_PHANTOM_NAME",
    "LEYLINE_PHANTOM_OP",
    "LEYLINE_PHANTOM_ORACLE_ID",
    "LEYLINE_PHANTOM_STATS_KEY",
    "LEYLINE_PHANTOM_TEMPLATE_ID",
    "LeylinePhantomBounceIntent",
    "NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_INTENT_TYPES",
    "NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_OPS",
    "bind_nonartifact_destroy_mill_and_combat_bounce_effect",
    "execute_nonartifact_destroy_mill_and_combat_bounce_intent",
    "is_nonartifact_creature_on_battlefield",
    "legal_nonartifact_creature_refs",
)
