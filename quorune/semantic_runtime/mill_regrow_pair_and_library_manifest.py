"""Semantic runtime handlers for:
- Sudden Reclamation ({3}{G}, Instant): mill four cards, then return a creature
  card and a land card from your graveyard to your hand (non-targeting; CR 701.17,
  CR 608.2c).
- Write into Being ({2}{U}, Sorcery): look at the top two cards of your library,
  manifest one of those cards, then put the other on the top or bottom of your
  library (hidden info preserved; CR 701.40, CR 708.2, CR 708.2a, CR 401.2-401.3).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SUDDEN_RECLAMATION_NAME = "Sudden Reclamation"
SUDDEN_RECLAMATION_ORACLE_ID = "c34dec60-031a-4cd3-b2e5-db7a02a34d96"
SUDDEN_RECLAMATION_TEMPLATE_ID = "sudden-reclamation-mill-regrow-v1"
SUDDEN_RECLAMATION_OP = "sudden_reclamation_mill_and_regrow"
SUDDEN_RECLAMATION_HANDLER_ID = "choice.mill_regrow.sudden_reclamation.v1"
SUDDEN_RECLAMATION_CAPABILITY = "spell.mill_then_regrow_creature_and_land"
SUDDEN_RECLAMATION_EVENT = "mill_regrow.sudden_reclamation.resolved"
SUDDEN_RECLAMATION_MILL_EVENT = "mill_regrow.sudden_reclamation.milled"
SUDDEN_RECLAMATION_STATS_KEY = "sudden_reclamation_records"
SUDDEN_RECLAMATION_MILL_COUNT = 4

WRITE_INTO_BEING_NAME = "Write into Being"
WRITE_INTO_BEING_ORACLE_ID = "4fc69345-4c1f-4113-8e1c-15b8e2e597fc"
WRITE_INTO_BEING_TEMPLATE_ID = "write-into-being-look-manifest-order-v1"
WRITE_INTO_BEING_OP = "write_into_being_look_manifest_order"
WRITE_INTO_BEING_HANDLER_ID = "choice.library_manifest.write_into_being.v1"
WRITE_INTO_BEING_CAPABILITY = "spell.look_top_two_manifest_one_other_top_or_bottom"
WRITE_INTO_BEING_EVENT = "library_manifest.write_into_being.resolved"
WRITE_INTO_BEING_STATS_KEY = "write_into_being_records"
WRITE_INTO_BEING_MANIFEST_KEY = "manifested_permanents"
WRITE_INTO_BEING_FACE_DOWN_ORDER_KEY = "face_down_order_counter"
WRITE_INTO_BEING_LOOK_COUNT = 2

MILL_REGROW_AND_MANIFEST_OPS: frozenset[str] = frozenset(
    {
        SUDDEN_RECLAMATION_OP,
        WRITE_INTO_BEING_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SuddenReclamationMillIntent:
    """First step of Sudden Reclamation: mill up to four cards from controller's
    library into their graveyard (CR 701.17a, 701.17b).
    """

    controller: str
    source_ref: str
    count: int = SUDDEN_RECLAMATION_MILL_COUNT


@dataclass(frozen=True)
class SuddenReclamationRegrowIntent:
    """Second step of Sudden Reclamation: return the chosen creature card and
    chosen land card (if any exist) from controller's graveyard to their hand.
    Non-targeting; choices are made on resolution (CR 608.2c).
    """

    controller: str
    source_ref: str
    creature_ref: str = ""
    land_ref: str = ""
    milled_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class WriteIntoBeingManifestIntent:
    """Resolution intent for Write into Being: manifest one of the looked-at top
    two library cards face down as a 2/2 colorless creature (CR 701.40, 708.2),
    and place the other card (if any) on the top or bottom of the library.
    """

    controller: str
    source_ref: str
    manifest_ref: str = ""
    other_ref: str = ""
    other_placement: str = ""
    looked_count: int = 0


MILL_REGROW_AND_MANIFEST_INTENT_TYPES: tuple[type[Any], ...] = (
    SuddenReclamationMillIntent,
    SuddenReclamationRegrowIntent,
    WriteIntoBeingManifestIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    return players.get(seat)


def _card_by_oid_or_ref(state: Any, token: str) -> Any | None:
    if not token:
        return None
    cards = getattr(state, "cards", None) or {}
    if token in cards:
        return cards[token]
    for card in cards.values():
        if str(getattr(card, "ref", "") or "") == token:
            return card
        if str(getattr(card, "object_id", "") or "") == token:
            return card
    return None


def _card_id_token(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _card_ref_token(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _zone_list(pstate: Any, zone_name: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    raw = zones.get(zone_name)
    if isinstance(raw, list):
        return raw
    return []


def _append_to_zone(pstate: Any, zone_name: str, oid: str, *, at_bottom: bool = False) -> None:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    bucket = zones.setdefault(zone_name, [])
    if oid in bucket:
        bucket.remove(oid)
    if at_bottom:
        bucket.insert(0, oid)
    else:
        bucket.append(oid)


def card_types_for(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(t.lower() for t in types)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    return "creature" in card_types_for(host_or_query, card)


def is_land_card(host_or_query: Any, card: Any) -> bool:
    return "land" in card_types_for(host_or_query, card)


def graveyard_creature_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of all creature cards currently in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    pstate = _player_state(state, seat)
    if pstate is None:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    for oid in _zone_list(pstate, "graveyard"):
        card = _card_by_oid_or_ref(state, str(oid))
        if card is None:
            continue
        if not is_creature_card(host_or_query, card):
            continue
        ref = _card_ref_token(card)
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(refs)


def graveyard_land_refs(
    host_or_query: Any,
    seat: str,
    *,
    exclude_refs: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """Return refs of all land cards currently in ``seat``'s graveyard,
    excluding any refs in ``exclude_refs`` (e.g. a land creature already chosen
    as the creature card to return).
    """
    state = _resolve_state(host_or_query)
    pstate = _player_state(state, seat)
    if pstate is None:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    for oid in _zone_list(pstate, "graveyard"):
        card = _card_by_oid_or_ref(state, str(oid))
        if card is None:
            continue
        ref = _card_ref_token(card)
        if not ref or ref in seen or ref in exclude_refs:
            continue
        if is_land_card(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    return tuple(refs)


def top_library_refs(
    host_or_query: Any,
    seat: str,
    count: int = WRITE_INTO_BEING_LOOK_COUNT,
) -> tuple[str, ...]:
    """Return refs for up to ``count`` cards from the top of ``seat``'s library
    (index ``-1`` is the top of the library). Order returned is top-first.
    """
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    pstate = _player_state(state, seat)
    if pstate is None:
        return ()
    lib = _zone_list(pstate, "library")
    if not lib:
        return ()
    refs: list[str] = []
    for oid in reversed(lib[-count:]):
        card = _card_by_oid_or_ref(state, str(oid))
        if card is None:
            continue
        ref = _card_ref_token(card)
        if ref:
            refs.append(ref)
    return tuple(refs)


def _move_card_to_zone(
    state: Any,
    card: Any,
    destination_seat: str,
    zone_name: str,
    *,
    at_bottom: bool = False,
) -> None:
    oid = _card_id_token(card)
    if not oid:
        return
    _remove_from_all_zones(state, oid)
    owner = _card_owner(card) or destination_seat
    target_pstate = _player_state(state, owner)
    if target_pstate is not None:
        _append_to_zone(target_pstate, zone_name, oid, at_bottom=at_bottom)
    card.zone = zone_name


def _ensure_dict(state: Any, attr_name: str) -> dict[str, Any]:
    existing = getattr(state, attr_name, None)
    if isinstance(existing, dict):
        return existing
    mapping: dict[str, Any] = {}
    setattr(state, attr_name, mapping)
    return mapping


def _next_face_down_order(state: Any) -> int:
    current = int(getattr(state, WRITE_INTO_BEING_FACE_DOWN_ORDER_KEY, 0) or 0) + 1
    setattr(state, WRITE_INTO_BEING_FACE_DOWN_ORDER_KEY, current)
    return current


def manifested_characteristic_snapshot(card_ref: str, controller: str, order: int) -> dict[str, Any]:
    """Return the CR 708.2 / CR 701.40 face-down characteristics for a manifested
    permanent: 2/2 colorless creature with no name, mana cost, creature types,
    or abilities, and mana value 0.
    """
    return {
        "ref": card_ref,
        "controller": controller,
        "face_down_reason": "manifest",
        "face_down_order": order,
        "name": "",
        "mana_cost": "",
        "mana_value": 0,
        "colors": (),
        "types": ("creature",),
        "subtypes": (),
        "supertypes": (),
        "abilities": (),
        "power": 2,
        "toughness": 2,
    }


# ---------------------------------------------------------------------------
# Runtime executors
# ---------------------------------------------------------------------------


def execute_sudden_reclamation_mill(
    sink: Any,
    intent: SuddenReclamationMillIntent,
) -> dict[str, Any]:
    """Execute the mill step of Sudden Reclamation (CR 701.17a, 701.17b).

    Milling fewer than four cards when the library has fewer than four cards
    mills all remaining cards without causing a loss.
    """
    if not isinstance(intent, SuddenReclamationMillIntent):
        raise SemanticNodeError(
            f"{SUDDEN_RECLAMATION_NAME}: expected SuddenReclamationMillIntent"
        )
    state = _resolve_state(sink)
    pstate = _player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"{SUDDEN_RECLAMATION_NAME}: unknown controller {intent.controller!r}"
        )

    lib = _zone_list(pstate, "library")
    to_mill = min(max(0, int(intent.count)), len(lib))
    milled_refs: list[str] = []
    for _ in range(to_mill):
        if not lib:
            break
        top_oid = str(lib[-1])
        card = _card_by_oid_or_ref(state, top_oid)
        if card is None:
            lib.pop()
            continue
        _move_card_to_zone(state, card, intent.controller, "graveyard")
        milled_refs.append(_card_ref_token(card))

    record = {
        "card_name": SUDDEN_RECLAMATION_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "requested_mill": max(0, int(intent.count)),
        "milled_refs": tuple(milled_refs),
        "milled_count": len(milled_refs),
    }
    _log_event(
        sink,
        intent.controller,
        SUDDEN_RECLAMATION_MILL_EVENT,
        f"{SUDDEN_RECLAMATION_NAME} milled {len(milled_refs)} card(s)",
        record,
    )
    return record


def execute_sudden_reclamation_regrow(
    sink: Any,
    intent: SuddenReclamationRegrowIntent,
) -> dict[str, Any]:
    """Execute the regrowth step of Sudden Reclamation (CR 608.2c).

    Non-targeting: validates that each chosen ref is currently in controller's
    graveyard with the required card type (creature / land), rejects returning
    the same card twice, and gracefully handles missing creature or land cards
    (Ruling 1).
    """
    if not isinstance(intent, SuddenReclamationRegrowIntent):
        raise SemanticNodeError(
            f"{SUDDEN_RECLAMATION_NAME}: expected SuddenReclamationRegrowIntent"
        )
    state = _resolve_state(sink)
    pstate = _player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"{SUDDEN_RECLAMATION_NAME}: unknown controller {intent.controller!r}"
        )

    if intent.creature_ref and intent.land_ref and intent.creature_ref == intent.land_ref:
        raise SemanticNodeError(
            f"{SUDDEN_RECLAMATION_NAME}: cannot return the same card as both creature and land"
        )

    returned_creature_ref = ""
    returned_land_ref = ""
    returned_refs: list[str] = []

    if intent.creature_ref:
        legal_creatures = graveyard_creature_refs(sink, intent.controller)
        if intent.creature_ref not in legal_creatures:
            raise SemanticNodeError(
                f"{SUDDEN_RECLAMATION_NAME}: illegal creature card ref {intent.creature_ref!r}"
            )
        card = _card_by_ref(state, intent.creature_ref)
        if card is not None:
            _move_card_to_zone(state, card, intent.controller, "hand")
            returned_creature_ref = intent.creature_ref
            returned_refs.append(intent.creature_ref)

    if intent.land_ref:
        exclude = frozenset({returned_creature_ref}) if returned_creature_ref else frozenset()
        legal_lands = graveyard_land_refs(sink, intent.controller, exclude_refs=exclude)
        if intent.land_ref not in legal_lands:
            raise SemanticNodeError(
                f"{SUDDEN_RECLAMATION_NAME}: illegal land card ref {intent.land_ref!r}"
            )
        card = _card_by_ref(state, intent.land_ref)
        if card is not None:
            _move_card_to_zone(state, card, intent.controller, "hand")
            returned_land_ref = intent.land_ref
            returned_refs.append(intent.land_ref)

    record = {
        "card_name": SUDDEN_RECLAMATION_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "milled_refs": tuple(intent.milled_refs),
        "returned_creature_ref": returned_creature_ref,
        "returned_land_ref": returned_land_ref,
        "returned_refs": tuple(returned_refs),
    }
    _ensure_stats_list(state, SUDDEN_RECLAMATION_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        SUDDEN_RECLAMATION_EVENT,
        f"{SUDDEN_RECLAMATION_NAME} returned {len(returned_refs)} card(s) to hand",
        record,
    )
    return record


def execute_write_into_being(
    sink: Any,
    intent: WriteIntoBeingManifestIntent,
) -> dict[str, Any]:
    """Execute Write into Being (CR 701.40, CR 708.2, CR 708.2a, CR 401.2-401.3).

    Manifests the chosen card face down as a 2/2 colorless creature with no
    name, mana cost, creature types, or abilities (tracking manifest origin and
    entry order per Ruling 4). Places the other card (if present) on the top or
    bottom of the controller's library. Public event summary intentionally omits
    card identities and which library slot was manifested (Ruling 1).
    """
    if not isinstance(intent, WriteIntoBeingManifestIntent):
        raise SemanticNodeError(
            f"{WRITE_INTO_BEING_NAME}: expected WriteIntoBeingManifestIntent"
        )
    state = _resolve_state(sink)
    pstate = _player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"{WRITE_INTO_BEING_NAME}: unknown controller {intent.controller!r}"
        )

    if intent.other_ref and intent.other_placement not in ("top", "bottom"):
        raise SemanticNodeError(
            f"{WRITE_INTO_BEING_NAME}: other_placement must be 'top' or 'bottom'"
        )
    if intent.manifest_ref and intent.other_ref and intent.manifest_ref == intent.other_ref:
        raise SemanticNodeError(
            f"{WRITE_INTO_BEING_NAME}: manifest_ref and other_ref must be distinct"
        )

    manifested_ref = ""
    face_down_order: int | None = None
    if intent.manifest_ref:
        card = _card_by_ref(state, intent.manifest_ref)
        if card is None:
            raise SemanticNodeError(
                f"{WRITE_INTO_BEING_NAME}: unknown manifest card ref {intent.manifest_ref!r}"
            )
        top_refs = top_library_refs(sink, intent.controller, WRITE_INTO_BEING_LOOK_COUNT)
        if intent.manifest_ref not in top_refs:
            raise SemanticNodeError(
                f"{WRITE_INTO_BEING_NAME}: card {intent.manifest_ref!r} is not among top two library cards"
            )
        if intent.other_ref and intent.other_ref not in top_refs:
            raise SemanticNodeError(
                f"{WRITE_INTO_BEING_NAME}: other card {intent.other_ref!r} is not among top two library cards"
            )

        _move_card_to_zone(state, card, intent.controller, "battlefield")
        card.controller = intent.controller
        card.face_down = True
        card.tapped = False
        face_down_order = _next_face_down_order(state)
        manifested_ref = intent.manifest_ref
        manifest_map = _ensure_dict(state, WRITE_INTO_BEING_MANIFEST_KEY)
        manifest_map[manifested_ref] = manifested_characteristic_snapshot(
            manifested_ref, intent.controller, face_down_order
        )

    placed_other = False
    if intent.other_ref:
        other_card = _card_by_ref(state, intent.other_ref)
        if other_card is None:
            raise SemanticNodeError(
                f"{WRITE_INTO_BEING_NAME}: unknown other card ref {intent.other_ref!r}"
            )
        _move_card_to_zone(
            state,
            other_card,
            intent.controller,
            "library",
            at_bottom=(intent.other_placement == "bottom"),
        )
        placed_other = True

    public_record = {
        "card_name": WRITE_INTO_BEING_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "looked_count": int(intent.looked_count),
        "manifested": bool(manifested_ref),
        "face_down_order": face_down_order,
        "other_placement": intent.other_placement if placed_other else "",
    }
    _ensure_stats_list(state, WRITE_INTO_BEING_STATS_KEY).append(public_record)
    _log_event(
        sink,
        intent.controller,
        WRITE_INTO_BEING_EVENT,
        f"{WRITE_INTO_BEING_NAME} manifested a face-down 2/2 creature",
        public_record,
    )
    return public_record


def execute_mill_regrow_or_manifest_intent(sink: Any, intent: Any) -> dict[str, Any]:
    """Dispatch helper for all intents in this module."""
    if isinstance(intent, SuddenReclamationMillIntent):
        return execute_sudden_reclamation_mill(sink, intent)
    if isinstance(intent, SuddenReclamationRegrowIntent):
        return execute_sudden_reclamation_regrow(sink, intent)
    if isinstance(intent, WriteIntoBeingManifestIntent):
        return execute_write_into_being(sink, intent)
    raise SemanticNodeError(f"Unsupported mill/regrow/manifest intent: {type(intent).__name__}")
