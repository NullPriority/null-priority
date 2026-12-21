"""Runtime handler and intent executor for Trench Gorger.

Oracle text (CMD *Mirror Mastery*):
    Trample
    When this creature enters, you may search your library for any number of
    land cards, exile them, then shuffle. If you do, this creature has base
    power and base toughness each equal to the number of cards exiled this way.

Key rules invariants:
- CR 603.5: The "you may" decision controls whether the search+exile+shuffle
  occurs. Declining leaves the library unsearched/unshuffled and Trench Gorger
  at printed base 6/6.
- Choosing to search and selecting 0 land cards STILL performs the search and
  shuffle, so "If you do" is true and base P/T becomes 0/0.
- CR 607.2a: Exiled cards are linked to the specific Trench Gorger object
  instance via ``exiled_with_ref``; only cards actually exiled this way count
  toward the Layer 7b base P/T value.
- CR 613.4b (Layer 7b): Indefinite continuous effect setting base power and
  base toughness each equal to the exiled count while the permanent remains on
  the battlefield.
- CR 400.7 (LKI): If Trench Gorger leaves the battlefield before the ETB
  trigger resolves, the controller may still search, exile any number of land
  cards, and shuffle; no base P/T override is applied to a missing or new
  object.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..entity_models import Event
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRENCH_GORGER_NAME = "Trench Gorger"
TRENCH_GORGER_ORACLE_ID = "a5e37c6e-ae42-4c98-ba20-840ea3c4a6ab"
TRENCH_GORGER_TEMPLATE_ID = "trench-gorger-etb-land-exile-pt-v1"
TRENCH_GORGER_OP = "trench_gorger_etb_land_exile"
TRENCH_GORGER_HANDLER_ID = "choice.trench_gorger.etb_land_exile.v1"
TRENCH_GORGER_CAPABILITY = "trigger.etb.trench_gorger_exile_any_lands_set_base_pt"
TRENCH_GORGER_EVENT = "trench_gorger.etb_land_exile.resolved"
TRENCH_GORGER_STATS_KEY = "trench_gorger_etb_records"
TRENCH_GORGER_EXILED_KEY = "trench_gorger_exiled_cards"
TRENCH_GORGER_BASE_PT_ANNOTATION = "trench_gorger_base_pt"
TRENCH_GORGER_EXILED_WITH_ANNOTATION = "exiled_with_trench_gorger_ref"

TRENCH_GORGER_OPS: frozenset[str] = frozenset({TRENCH_GORGER_OP})


# ---------------------------------------------------------------------------
# Typed intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TrenchGorgerExileLandsIntent:
    """Resolve Trench Gorger's optional ETB library-search/exile/shuffle/base-P/T trigger."""

    controller: str
    source_ref: str
    do_search: bool = False
    selected_card_refs: tuple[str, ...] = ()
    shuffle_tag: str = ""


# ---------------------------------------------------------------------------
# Pure state/query helpers
# ---------------------------------------------------------------------------


def _resolve_state(host_or_query: Any) -> Any:
    state = getattr(host_or_query, "state", None)
    if state is not None:
        return state
    host = getattr(host_or_query, "host", None)
    if host is not None:
        state = getattr(host, "state", None)
        if state is not None:
            return state
    return host_or_query


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _card_by_ref(host_or_query: Any, card_ref: str) -> Any | None:
    if not card_ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    direct = cards.get(card_ref)
    if direct is not None:
        return direct
    for card in cards.values():
        if getattr(card, "ref", None) == card_ref or getattr(card, "object_id", None) == card_ref:
            return card
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = _resolve_card_db(host_or_query)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id and hasattr(db, "by_oracle_id"):
        try:
            rec = db.by_oracle_id(oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if db is not None and name and hasattr(db, "lookup"):
        try:
            rec = db.lookup(name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def is_land_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has the Land card type."""
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "land" in {t.casefold() for t in types}


def _card_key(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _zone_list(pstate: Any, zone_name: str, *, create: bool = False) -> list[Any] | None:
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        lst = zones.get(zone_name)
        if isinstance(lst, list):
            return lst
        if create:
            new_lst: list[Any] = []
            zones[zone_name] = new_lst
            return new_lst
    direct = getattr(pstate, zone_name, None)
    if isinstance(direct, list):
        return direct
    return None


def _player_library_cards(host_or_query: Any, seat: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []
    library_ids = list(_zone_list(pstate, "library") or ())
    if library_ids:
        resolved: list[Any] = []
        seen: set[str] = set()
        for entry in library_ids:
            card = _card_by_ref(host_or_query, str(entry))
            if card is None:
                continue
            key = _card_key(card)
            if key and key not in seen:
                seen.add(key)
                resolved.append(card)
        return resolved
    cards = getattr(state, "cards", None) or {}
    return [
        card
        for card in cards.values()
        if str(getattr(card, "zone", "") or "").casefold() == "library"
        and str(getattr(card, "owner", "") or "") == seat
    ]


def legal_library_land_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted legal land card refs currently in ``controller``'s library."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _player_library_cards(host_or_query, controller):
        zone = str(getattr(card, "zone", "") or "").casefold()
        owner = str(getattr(card, "owner", "") or "")
        if zone != "library" or owner != controller:
            continue
        if not is_land_card(host_or_query, card):
            continue
        ref = _card_key(card)
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(sorted(refs))


def _ensure_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(card, "annotations", ann)
    return ann


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(
    host_or_query: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(host_or_query, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(host_or_query)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=int(getattr(state, "turn_sequence", 0) or 0),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main1") or "main1"),
                step=str(getattr(state, "step", "main1") or "main1"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _deterministic_shuffle_library(
    host_or_query: Any,
    controller: str,
    shuffle_tag: str = "",
) -> bool:
    """Deterministically shuffle ``controller``'s library in place."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return False
    library = _zone_list(pstate, "library")
    if not isinstance(library, list):
        return False
    config = getattr(state, "config", None)
    base_seed = int(getattr(config, "seed", 0) or 0)
    turn_seq = int(getattr(state, "turn_sequence", 0) or 0)
    revision = int(getattr(state, "revision", 0) or 0)
    event_count = len(getattr(state, "events", None) or ())
    material = f"{base_seed}:{turn_seq}:{revision}:{event_count}:{controller}:{shuffle_tag}"
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    rng.shuffle(library)
    return True


def _remove_from_library(pstate: Any, card: Any) -> None:
    library = _zone_list(pstate, "library")
    if not isinstance(library, list):
        return
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    library[:] = [entry for entry in library if str(entry) != oid and str(entry) != ref]


def _append_to_exile(pstate: Any, card: Any) -> None:
    exile = _zone_list(pstate, "exile", create=True)
    if not isinstance(exile, list):
        return
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    token = oid or ref
    if token and token not in exile and oid not in exile and ref not in exile:
        exile.append(token)


def base_power_toughness_override(
    host_or_query: Any,
    card_ref: str,
) -> tuple[int, int] | None:
    """Return the active Layer 7b base (power, toughness) set by Trench Gorger, if any."""
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return None
    if str(getattr(card, "zone", "") or "").casefold() != "battlefield":
        return None
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return None
    entry = ann.get(TRENCH_GORGER_BASE_PT_ANNOTATION)
    if not isinstance(entry, Mapping):
        return None
    if entry.get("source_ref") != card_ref:
        return None
    power = entry.get("base_power")
    toughness = entry.get("base_toughness")
    if isinstance(power, bool) or isinstance(toughness, bool):
        return None
    if isinstance(power, int) and isinstance(toughness, int):
        return (power, toughness)
    return None


def cards_exiled_with(host_or_query: Any, source_ref: str) -> tuple[str, ...]:
    """Return card refs currently linked as exiled with ``source_ref``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    linked: list[str] = []
    for card in cards.values():
        if str(getattr(card, "zone", "") or "").casefold() != "exile":
            continue
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping) and ann.get(TRENCH_GORGER_EXILED_WITH_ANNOTATION) == source_ref:
            ref = _card_key(card)
            if ref:
                linked.append(ref)
    return tuple(sorted(linked))


# ---------------------------------------------------------------------------
# Binding & execution
# ---------------------------------------------------------------------------


def bind_trench_gorger_effect(effect: Mapping[str, Any]) -> str:
    op = str(effect.get("op") or "")
    if op not in TRENCH_GORGER_OPS:
        raise SemanticNodeError(f"Unsupported Trench Gorger operation: {op!r}")
    return op


def execute_trench_gorger_intent(
    host_or_query: Any,
    intent: TrenchGorgerExileLandsIntent,
) -> tuple[bool, dict[str, Any]]:
    """Execute ``TrenchGorgerExileLandsIntent`` and return ``(changed, details)``."""
    if not isinstance(intent, TrenchGorgerExileLandsIntent):
        raise SemanticNodeError(
            f"Unsupported Trench Gorger intent: {type(intent).__name__}"
        )

    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"{TRENCH_GORGER_NAME}: unknown controller seat {intent.controller!r}"
        )

    if not intent.do_search:
        details = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "do_search": False,
            "exiled_refs": [],
            "exiled_count": 0,
            "shuffled": False,
            "base_pt_set": False,
            "base_power": None,
            "base_toughness": None,
            "source_on_battlefield": _source_on_battlefield(host_or_query, intent.source_ref),
            "reason": "declined_search",
        }
        _ensure_stats_list(pstate, TRENCH_GORGER_STATS_KEY).append(dict(details))
        _log_event(
            host_or_query,
            intent.controller,
            TRENCH_GORGER_EVENT,
            f"{TRENCH_GORGER_NAME}: controller declined library search",
            details,
        )
        return False, details

    # Validate selected refs are unique land cards currently in controller's library.
    seen: set[str] = set()
    to_exile: list[Any] = []
    for raw_ref in intent.selected_card_refs:
        ref = str(raw_ref)
        if not ref or ref in seen:
            raise SemanticNodeError(
                f"{TRENCH_GORGER_NAME}: duplicate or empty selected card ref {raw_ref!r}"
            )
        seen.add(ref)
        card = _card_by_ref(host_or_query, ref)
        if card is None:
            raise SemanticNodeError(
                f"{TRENCH_GORGER_NAME}: selected card {ref!r} not found"
            )
        zone = str(getattr(card, "zone", "") or "").casefold()
        owner = str(getattr(card, "owner", "") or "")
        if zone != "library" or owner != intent.controller:
            raise SemanticNodeError(
                f"{TRENCH_GORGER_NAME}: selected card {ref!r} is not in {intent.controller}'s library"
            )
        if not is_land_card(host_or_query, card):
            raise SemanticNodeError(
                f"{TRENCH_GORGER_NAME}: selected card {ref!r} is not a land card"
            )
        to_exile.append(card)

    # Exile selected lands (respecting optional host exile replacement hook).
    exiled_refs: list[str] = []
    replace_hook = getattr(host_or_query, "resolve_exile_destination", None)
    for card in to_exile:
        dest = "exile"
        if callable(replace_hook):
            dest = str(replace_hook(card, "exile", intent.source_ref) or "exile").casefold()
        _remove_from_library(pstate, card)
        card.zone = dest
        if dest == "exile":
            _append_to_exile(pstate, card)
            card_ann = _ensure_annotations(card)
            card_ann[TRENCH_GORGER_EXILED_WITH_ANNOTATION] = intent.source_ref
            exiled_refs.append(_card_key(card))
        elif dest == "graveyard":
            gy = _zone_list(pstate, "graveyard", create=True)
            if isinstance(gy, list):
                gy.append(str(getattr(card, "object_id", "") or _card_key(card)))

    # Shuffle controller's library (always performed when do_search=True, even for 0 lands).
    shuffled = _deterministic_shuffle_library(
        host_or_query,
        intent.controller,
        shuffle_tag=intent.shuffle_tag or intent.source_ref,
    )

    exiled_count = len(exiled_refs)
    if exiled_refs:
        _ensure_stats_list(pstate, TRENCH_GORGER_EXILED_KEY).append(
            {
                "source_ref": intent.source_ref,
                "card_refs": list(exiled_refs),
                "count": exiled_count,
            }
        )

    # Apply Layer 7b base P/T if the exact source permanent is still on the battlefield.
    source_card = _card_by_ref(host_or_query, intent.source_ref)
    on_bf = (
        source_card is not None
        and str(getattr(source_card, "zone", "") or "").casefold() == "battlefield"
    )
    base_pt_set = False
    if on_bf:
        src_ann = _ensure_annotations(source_card)
        src_ann[TRENCH_GORGER_BASE_PT_ANNOTATION] = {
            "source_ref": intent.source_ref,
            "layer": "7b",
            "base_power": exiled_count,
            "base_toughness": exiled_count,
            "exiled_count": exiled_count,
            "duration": "indefinite",
        }
        base_pt_set = True

    details = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "do_search": True,
        "exiled_refs": list(exiled_refs),
        "exiled_count": exiled_count,
        "shuffled": shuffled,
        "base_pt_set": base_pt_set,
        "base_power": exiled_count if base_pt_set else None,
        "base_toughness": exiled_count if base_pt_set else None,
        "source_on_battlefield": on_bf,
        "reason": "searched_exiled_and_set_base_pt" if on_bf else "searched_exiled_source_left_lki",
    }
    _ensure_stats_list(pstate, TRENCH_GORGER_STATS_KEY).append(dict(details))
    _log_event(
        host_or_query,
        intent.controller,
        TRENCH_GORGER_EVENT,
        f"{TRENCH_GORGER_NAME}: exiled {exiled_count} land(s) and shuffled library",
        details,
    )
    return True, details


def _source_on_battlefield(host_or_query: Any, source_ref: str) -> bool:
    card = _card_by_ref(host_or_query, source_ref)
    return (
        card is not None
        and str(getattr(card, "zone", "") or "").casefold() == "battlefield"
    )
