"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-338`` (``p2-b7-38``).

Cards covered:
1. Rakdos's Return (Sorcery, {X}{B}{R})
   - ``Rakdos's Return deals X damage to target opponent or planeswalker.
     That player or that planeswalker's controller discards X cards.``

2. Dovin's Dismissal (Instant, {2}{W}{U})
   - ``Put up to one target tapped creature on top of its owner's library.
     You may search your library and/or graveyard for a card named Dovin,
     Architect of Law, reveal it, and put it into your hand. If you search
     your library this way, shuffle.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RAKDOSS_RETURN_NAME = "Rakdos's Return"
RAKDOSS_RETURN_TEMPLATE_ID = "p2-b7-38-rakdoss-return-v1"
RAKDOSS_RETURN_OP = "p2_b7_38_rakdoss_return"
RAKDOSS_RETURN_HANDLER_ID = "choice.p2_b7_38.rakdoss_return.v1"
RAKDOSS_RETURN_CAPABILITY = (
    "spell.rakdoss_return.damage_x_target_opponent_or_planeswalker_and_discard_x"
)
RAKDOSS_RETURN_EVENT = "p2.b7_38.rakdoss_return.resolved"
RAKDOSS_RETURN_STATS_KEY = "p2_b7_38_rakdoss_return_records"

DOVINS_DISMISSAL_NAME = "Dovin's Dismissal"
DOVINS_DISMISSAL_TEMPLATE_ID = "p2-b7-38-dovins-dismissal-v1"
DOVINS_DISMISSAL_OP = "p2_b7_38_dovins_dismissal"
DOVINS_DISMISSAL_HANDLER_ID = "choice.p2_b7_38.dovins_dismissal.v1"
DOVINS_DISMISSAL_CAPABILITY = (
    "spell.dovins_dismissal.tuck_tapped_creature_optional_search_dovin"
)
DOVINS_DISMISSAL_EVENT = "p2.b7_38.dovins_dismissal.resolved"
DOVINS_DISMISSAL_STATS_KEY = "p2_b7_38_dovins_dismissal_records"
DOVINS_DISMISSAL_SEARCH_NAME = "Dovin, Architect of Law"

P2_B7_38_OPS: frozenset[str] = frozenset(
    {RAKDOSS_RETURN_OP, DOVINS_DISMISSAL_OP}
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_6554e55c as _current_turn_sequence


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event


from .semantic_runtime_helpers_02 import shared_card_by_ref_e07b1332 as _card_by_ref


from .semantic_runtime_helpers_02 import shared_card_by_oid_687b2761 as _card_by_oid


from .semantic_runtime_helpers_01 import shared_card_type_line_09ca151d as _card_type_line


def _card_name(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    printed = str(getattr(card, "printed_name", "") or "").strip()
    if printed:
        return printed
    anns = getattr(card, "annotations", None) or {}
    if isinstance(anns, Mapping):
        alt = str(anns.get("name") or "").strip()
        if alt:
            return alt
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                name = getattr(entry, "name", None)
                if isinstance(name, str) and name.strip():
                    return name.strip()
            except Exception:
                pass
    return ""


from .semantic_runtime_helpers_02 import shared_is_creature_card_7d799f5b as _is_creature_card


def _is_planeswalker_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "planeswalker" in types


from .semantic_runtime_helpers_01 import shared_resolve_x_value_0c7b331e as _resolve_x_value


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_ref", "target_player", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "seat", "player", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "target_player", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
            if isinstance(first, Mapping):
                for key in ("ref", "target_ref", "seat", "player", "object_id"):
                    val = first.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
    return ""


def _hand_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    hand = zones.get("hand") or []
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in hand:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


from .semantic_runtime_helpers_02 import shared_move_card_to_zone_6f84c6d5 as _move_card_to_zone


def _resolve_rakdos_target(
    host_or_query: Any,
    controller: str,
    target_ref: str,
) -> tuple[str | None, str | None, Any | None]:
    """Return ``(target_kind, discarding_seat, target_card)`` for Rakdos's Return.

    ``target_kind`` is ``"opponent"``, ``"planeswalker"``, or ``None`` if illegal.
    """
    if not target_ref:
        return None, None, None
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        pstate = players[target_ref]
        if target_ref != controller and bool(getattr(pstate, "in_game", True)):
            return "opponent", target_ref, None
        return None, None, None
    card = _card_by_ref(host_or_query, target_ref) or _card_by_oid(host_or_query, target_ref)
    if (
        card is not None
        and str(getattr(card, "zone", "") or "") == "battlefield"
        and _is_planeswalker_card(host_or_query, card)
    ):
        pw_controller = str(getattr(card, "controller", "") or "")
        if pw_controller in players and bool(getattr(players[pw_controller], "in_game", True)):
            return "planeswalker", pw_controller, card
    return None, None, None


def _is_legal_tapped_creature_target(host_or_query: Any, target_ref: str) -> Any | None:
    if not target_ref:
        return None
    card = _card_by_ref(host_or_query, target_ref) or _card_by_oid(host_or_query, target_ref)
    if card is None:
        return None
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return None
    if not _is_creature_card(host_or_query, card):
        return None
    if not bool(getattr(card, "tapped", False)):
        return None
    return card


def _matching_dovin_refs(
    host_or_query: Any,
    controller: str,
    *,
    search_library: bool,
    search_graveyard: bool,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    cards = getattr(state, "cards", None) or {}
    target_norm = DOVINS_DISMISSAL_SEARCH_NAME.lower()
    refs: list[str] = []
    seen: set[str] = set()
    search_zones: list[str] = []
    if search_library:
        search_zones.append("library")
    if search_graveyard:
        search_zones.append("graveyard")
    for zname in search_zones:
        for oid in zones.get(zname) or ():
            card = cards.get(oid)
            if card is None:
                continue
            if _card_name(host_or_query, card).lower() == target_norm:
                ref = str(getattr(card, "ref", oid))
                if ref not in seen:
                    seen.add(ref)
                    refs.append(ref)
    return tuple(refs)


def _shuffle_library(sink: Any, controller: str, *, context: str) -> bool:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list):
        return False
    if len(library) > 1:
        rng = getattr(sink, "rng", None)
        if isinstance(rng, random.Random):
            rng.shuffle(library)
        else:
            seed = f"p2_b7_38:{controller}:{context}:{len(library)}:{_current_turn_sequence(sink)}"
            random.Random(seed).shuffle(library)
    return True


def _apply_damage_to_planeswalker(card: Any, amount: int) -> int:
    if amount <= 0:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        current = int(counters.get("loyalty", 0) or 0)
        new_val = max(0, current - amount)
        counters["loyalty"] = new_val
        removed = current - new_val
    else:
        anns = getattr(card, "annotations", None)
        if not isinstance(anns, dict):
            anns = dict(anns) if isinstance(anns, Mapping) else {}
            card.annotations = anns
        current = int(anns.get("loyalty", 0) or 0)
        new_val = max(0, current - amount)
        anns["loyalty"] = new_val
        removed = current - new_val
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RakdossReturnIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    x_value: int
    discard_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DovinsDismissalIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    search_library: bool
    search_graveyard: bool
    chosen_ref: str


P2_B7_38_INTENT_TYPES = (
    RakdossReturnIntent,
    DovinsDismissalIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_rakdoss_return(
    sink: Any,
    intent: RakdossReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target_kind, discarding_seat, target_card = _resolve_rakdos_target(
        sink, intent.controller, intent.target_ref
    )
    if target_kind is None or discarding_seat is None:
        details: dict[str, Any] = {
            "card_name": RAKDOSS_RETURN_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "target_ref": intent.target_ref,
            "x_value": max(0, int(intent.x_value)),
            "fizzled": True,
            "damage_dealt": 0,
            "discarded_refs": [],
        }
        _ensure_stats_list(pstate, RAKDOSS_RETURN_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            RAKDOSS_RETURN_EVENT,
            f"{RAKDOSS_RETURN_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    x_val = max(0, int(intent.x_value))
    loyalty_removed = 0
    if x_val > 0:
        if target_kind == "opponent":
            target_pstate = players[discarding_seat]
            target_pstate.life = int(getattr(target_pstate, "life", 0)) - x_val
        elif target_kind == "planeswalker" and target_card is not None:
            loyalty_removed = _apply_damage_to_planeswalker(target_card, x_val)

    # Discard up to X cards from discarding_seat's hand.
    discard_pstate = players[discarding_seat]
    discard_zones = getattr(discard_pstate, "zones", None)
    if not isinstance(discard_zones, dict):
        discard_zones = {}
        discard_pstate.zones = discard_zones
    hand = discard_zones.setdefault("hand", [])
    graveyard = discard_zones.setdefault("graveyard", [])

    discarded_refs: list[str] = []
    if x_val > 0 and hand:
        candidates: list[Any] = []
        seen_oids: set[str] = set()
        for ref in intent.discard_refs:
            card = _card_by_ref(sink, ref) or _card_by_oid(sink, ref)
            if (
                card is not None
                and card.object_id in hand
                and str(card.object_id) not in seen_oids
            ):
                candidates.append(card)
                seen_oids.add(str(card.object_id))
        # Clamp to X cards.
        for card in candidates[:x_val]:
            owner = str(getattr(card, "owner", None) or discarding_seat)
            _move_card_to_zone(sink, card, "graveyard", owner_seat=owner)
            if card.object_id in hand:
                hand.remove(card.object_id)
            if owner == discarding_seat and card.object_id not in graveyard:
                graveyard.append(card.object_id)
            card.zone = "graveyard"
            discarded_refs.append(str(getattr(card, "ref", card.object_id)))

    details = {
        "card_name": RAKDOSS_RETURN_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "discarding_seat": discarding_seat,
        "x_value": x_val,
        "fizzled": False,
        "damage_dealt": x_val,
        "loyalty_removed": loyalty_removed,
        "discarded_refs": discarded_refs,
    }
    _ensure_stats_list(pstate, RAKDOSS_RETURN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        RAKDOSS_RETURN_EVENT,
        f"{RAKDOSS_RETURN_NAME}: dealt {x_val} damage to {target_kind} '{intent.target_ref}', {discarding_seat} discarded {len(discarded_refs)} card(s)",
        details,
    )
    return intent.controller, details


def _execute_dovins_dismissal(
    sink: Any,
    intent: DovinsDismissalIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    tucked_ref = ""
    if intent.target_ref:
        target_card = _is_legal_tapped_creature_target(sink, intent.target_ref)
        if target_card is None:
            # CR 608.2b: sole target became illegal, spell fizzles completely.
            details: dict[str, Any] = {
                "card_name": DOVINS_DISMISSAL_NAME,
                "controller": intent.controller,
                "source_ref": intent.source_ref,
                "source_object_id": intent.source_object_id,
                "target_ref": intent.target_ref,
                "fizzled": True,
                "tucked_ref": "",
                "search_library": False,
                "search_graveyard": False,
                "revealed_ref": "",
                "shuffled": False,
            }
            _ensure_stats_list(pstate, DOVINS_DISMISSAL_STATS_KEY).append(dict(details))
            _log_event(
                sink,
                intent.controller,
                DOVINS_DISMISSAL_EVENT,
                f"{DOVINS_DISMISSAL_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
                details,
            )
            return intent.controller, details

        owner = str(getattr(target_card, "owner", None) or getattr(target_card, "controller", ""))
        _move_card_to_zone(sink, target_card, "library", owner_seat=owner)
        owner_pstate = players.get(owner)
        if owner_pstate is not None:
            owner_zones = getattr(owner_pstate, "zones", None)
            if isinstance(owner_zones, dict):
                lib = owner_zones.setdefault("library", [])
                oid = str(target_card.object_id)
                while oid in lib:
                    lib.remove(oid)
                # Library convention: index -1 is the top.
                lib.append(oid)
        target_card.zone = "library"
        if hasattr(target_card, "tapped"):
            target_card.tapped = False
        tucked_ref = str(getattr(target_card, "ref", target_card.object_id))

    revealed_ref = ""
    found_from_zone = ""
    if intent.chosen_ref and (intent.search_library or intent.search_graveyard):
        chosen_card = _card_by_ref(sink, intent.chosen_ref) or _card_by_oid(sink, intent.chosen_ref)
        if chosen_card is not None:
            czone = str(getattr(chosen_card, "zone", "") or "")
            allowed = (
                (intent.search_library and czone == "library")
                or (intent.search_graveyard and czone == "graveyard")
            )
            if (
                allowed
                and str(getattr(chosen_card, "owner", "") or "") == intent.controller
                and _card_name(sink, chosen_card).lower() == DOVINS_DISMISSAL_SEARCH_NAME.lower()
            ):
                found_from_zone = czone
                _move_card_to_zone(sink, chosen_card, "hand", owner_seat=intent.controller)
                ctrl_zones = getattr(pstate, "zones", None)
                if isinstance(ctrl_zones, dict):
                    src_list = ctrl_zones.get(found_from_zone)
                    if isinstance(src_list, list) and chosen_card.object_id in src_list:
                        src_list.remove(chosen_card.object_id)
                    hand_list = ctrl_zones.setdefault("hand", [])
                    if chosen_card.object_id not in hand_list:
                        hand_list.append(chosen_card.object_id)
                chosen_card.zone = "hand"
                revealed_ref = str(getattr(chosen_card, "ref", chosen_card.object_id))

    shuffled = False
    if intent.search_library:
        shuffled = _shuffle_library(
            sink,
            intent.controller,
            context=f"{DOVINS_DISMISSAL_TEMPLATE_ID}:{intent.source_ref}",
        )

    details = {
        "card_name": DOVINS_DISMISSAL_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "fizzled": False,
        "tucked_ref": tucked_ref,
        "search_library": bool(intent.search_library),
        "search_graveyard": bool(intent.search_graveyard),
        "revealed_ref": revealed_ref,
        "found_from_zone": found_from_zone,
        "shuffled": shuffled,
    }
    _ensure_stats_list(pstate, DOVINS_DISMISSAL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DOVINS_DISMISSAL_EVENT,
        f"{DOVINS_DISMISSAL_NAME}: tucked='{tucked_ref}', found='{revealed_ref}', shuffled={shuffled}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_38_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RakdossReturnIntent):
        return _execute_rakdoss_return(sink, intent)
    if isinstance(intent, DovinsDismissalIntent):
        return _execute_dovins_dismissal(sink, intent)
    raise TypeError(f"Unsupported p2_b7_38 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_38_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_38_OPS:
        return None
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
    target_ref = _resolve_target_ref(raw_effect, item)
    if target_ref:
        bound["target_ref"] = target_ref
    if op == RAKDOSS_RETURN_OP:
        bound["x_value"] = _resolve_x_value(raw_effect, item)
    return bound
