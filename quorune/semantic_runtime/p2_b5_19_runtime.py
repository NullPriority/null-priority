"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-199`` (``p2-b5-19``).

Cards covered:
1. Atlantis Attacks (``b5c8e24a-f4d7-42dc-8117-905ad0bad888``)
   - ``Teamwork 4`` (reuses ``TeamworkDeclaration`` from
     ``quorune.rules.casting.additional_tap_costs``)
   - ``Choose one. If this spell was cast using teamwork, choose both instead.``
     * ``Target player creates a 6/5 blue Leviathan creature token with hexproof.``
     * ``Return one or two target nonland permanents to their owners' hands.``

2. Aunt May (``bdb769b5-c861-4ec1-ad6b-e2a56ca05fd1``)
   - ``Whenever another creature you control enters, you gain 1 life. If it's a
     Spider, put a +1/+1 counter on it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ATLANTIS_ATTACKS_ORACLE_ID = "b5c8e24a-f4d7-42dc-8117-905ad0bad888"
ATLANTIS_ATTACKS_NAME = "Atlantis Attacks"
ATLANTIS_ATTACKS_TEAMWORK_CAPABILITY = "keyword.teamwork.additional_tap_cost_total_power"
ATLANTIS_ATTACKS_CAPABILITY = "spell.atlantis_attacks.teamwork_modal_leviathan_or_bounce"
ATLANTIS_ATTACKS_TEAMWORK_TEMPLATE_ID = "p2-b5-19-atlantis-attacks-teamwork-v1"
ATLANTIS_ATTACKS_TEMPLATE_ID = "p2-b5-19-atlantis-attacks-modal-v1"
ATLANTIS_ATTACKS_TEAMWORK_OP = "p2_b5_19_atlantis_attacks_teamwork"
ATLANTIS_ATTACKS_OP = "p2_b5_19_atlantis_attacks"
ATLANTIS_ATTACKS_TEAMWORK_HANDLER_ID = "choice.p2_b5_19.atlantis_attacks_teamwork.v1"
ATLANTIS_ATTACKS_HANDLER_ID = "choice.p2_b5_19.atlantis_attacks.v1"
ATLANTIS_ATTACKS_TEAMWORK_EVENT = "p2.b5_19.atlantis_attacks.teamwork_paid"
ATLANTIS_ATTACKS_EVENT = "p2.b5_19.atlantis_attacks.resolved"
ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD = 4
MODE_TOKEN = "token"
MODE_BOUNCE = "bounce"
ATLANTIS_ATTACKS_MODES: tuple[str, str] = (MODE_TOKEN, MODE_BOUNCE)

AUNT_MAY_ORACLE_ID = "bdb769b5-c861-4ec1-ad6b-e2a56ca05fd1"
AUNT_MAY_NAME = "Aunt May"
AUNT_MAY_CAPABILITY = "trigger.etb.aunt_may_gain_life_spider_counter"
AUNT_MAY_TEMPLATE_ID = "p2-b5-19-aunt-may-etb-v1"
AUNT_MAY_OP = "p2_b5_19_aunt_may_etb"
AUNT_MAY_HANDLER_ID = "choice.p2_b5_19.aunt_may_etb.v1"
AUNT_MAY_EVENT = "p2.b5_19.aunt_may.etb_resolved"
PLUS_ONE_COUNTER_KEY = "+1/+1"

P2_B5_19_ORACLE_IDS: dict[str, str] = {
    ATLANTIS_ATTACKS_NAME: ATLANTIS_ATTACKS_ORACLE_ID,
    AUNT_MAY_NAME: AUNT_MAY_ORACLE_ID,
}

P2_B5_19_OPS: frozenset[str] = frozenset(
    {
        ATLANTIS_ATTACKS_TEAMWORK_OP,
        ATLANTIS_ATTACKS_OP,
        AUNT_MAY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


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


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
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


def _card_type_line(host_or_query: Any, card: Any) -> str:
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
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def _is_spider_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "spider" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "spider" for st in subtypes):
                return True
        if annotations.get("is_spider") is True:
            return True
    return False


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    new_counters: dict[str, int] = {}
    if isinstance(counters, Mapping):
        for k, v in counters.items():
            new_counters[str(k)] = int(v)
    setattr(card, "counters", new_counters)
    return new_counters


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _remove_from_zone_list(zone_list: list[Any], card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    zone_list[:] = [x for x in zone_list if x != oid and x != ref]


def _move_card_to_hand(sink: Any, card: Any) -> bool:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(oid, "hand")
        return True
    except Exception:
        pass
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = _card_owner(card)
    old_ctrl = _card_controller(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            _remove_from_zone_list(zones[old_zone], card)
    owner_pstate = players.get(old_owner)
    if owner_pstate is not None:
        zones = getattr(owner_pstate, "zones", None)
        if isinstance(zones, dict):
            hand_list = zones.get("hand")
            if isinstance(hand_list, list):
                _remove_from_zone_list(hand_list, card)
                hand_list.append(oid)
    card.zone = "hand"
    card.controller = old_owner
    card.tapped = False
    return True


def _next_token_ids(state: Any) -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = len(cards) + 1
    while f"tok_b5_19_{idx}" in cards:
        idx += 1
    return f"tok_b5_19_{idx}", f"token:b5_19:{idx}"


def _create_leviathan_token(
    sink: Any,
    controller: str,
    source_ref: str,
) -> dict[str, Any]:
    """Create a 6/5 blue Leviathan creature token with hexproof."""
    state = _resolve_state(sink)
    from ..model import CardInstance

    oid, ref = _next_token_ids(state)
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
        printed_name="Leviathan",
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "type_line": "Token Creature — Leviathan",
            "colors": ["U"],
            "subtypes": ["Leviathan"],
            "keywords": ["hexproof"],
            "power": 6,
            "toughness": 5,
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    state.cards[oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.setdefault("battlefield", [])
            if oid not in bf:
                bf.append(oid)
    return {
        "object_id": oid,
        "ref": ref,
        "name": "Leviathan",
        "power": 6,
        "toughness": 5,
        "colors": ["U"],
        "subtypes": ["Leviathan"],
        "keywords": ["hexproof"],
        "controller": controller,
    }


def _build_teamwork_declaration(
    declared: bool,
    identities: tuple[Any, ...] | list[Any],
    *,
    threshold: int = ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD,
) -> Any:
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    parsed: list[FixedTapCostCandidate] = []
    for item in identities:
        if isinstance(item, FixedTapCostCandidate):
            parsed.append(item)
        elif isinstance(item, Mapping):
            parsed.append(
                FixedTapCostCandidate(
                    object_id=str(item["object_id"]),
                    object_ref=str(item["object_ref"]),
                    logical_object_id=str(item["logical_object_id"]),
                )
            )
        else:
            raise SemanticNodeError(f"Invalid teamwork candidate identity: {item!r}")
    return TeamworkDeclaration(
        threshold=threshold,
        declared=bool(declared),
        identities=tuple(parsed),
    )


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_for_atlantis_attacks(host_or_query: Any) -> tuple[str, ...]:
    """Return active player seats in game order."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    seats: list[str] = []
    for seat in turn_order:
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            seats.append(str(seat))
    return tuple(seats)


def legal_nonland_permanents_for_atlantis_attacks(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all nonland permanents currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if not _is_land_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_teamwork_creature_identities(
    host_or_query: Any,
    seat: str,
    *,
    exclude_object_id: str | None = None,
) -> tuple[Any, ...]:
    """Return untapped creatures controlled by ``seat`` eligible for Teamwork."""
    from ..rules.activation_costs import FixedTapCostCandidate

    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[FixedTapCostCandidate] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if getattr(card, "tapped", False):
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if exclude_object_id and oid == exclude_object_id:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        logical_id = str(getattr(card, "logical_object_id", "") or oid)
        ref = str(getattr(card, "ref", "") or "")
        result.append(FixedTapCostCandidate(oid, ref, logical_id))
    result.sort(key=lambda c: c.object_ref)
    return tuple(result)


def validate_atlantis_attacks_teamwork(
    host: Any,
    seat: str,
    source: Any,
    *,
    declared: bool,
    identities: tuple[Any, ...] | list[Any],
) -> tuple[Any, tuple[Any, ...]]:
    """Validate an Atlantis Attacks Teamwork 4 announcement via TeamworkDeclaration."""
    declaration = _build_teamwork_declaration(
        declared,
        identities,
        threshold=ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD,
    )
    selected = declaration.payment(host, seat, source)
    return declaration, selected


def should_trigger_aunt_may(
    host_or_query: Any,
    source_card: Any,
    entering_card: Any,
) -> bool:
    """True iff ``entering_card`` is another creature controlled by Aunt May's controller."""
    if source_card is None or entering_card is None:
        return False
    if not _on_battlefield(source_card):
        return False
    src_oid = str(getattr(source_card, "object_id", "") or "")
    ent_oid = str(getattr(entering_card, "object_id", "") or "")
    if src_oid and ent_oid and src_oid == ent_oid:
        return False
    src_ref = str(getattr(source_card, "ref", "") or "")
    ent_ref = str(getattr(entering_card, "ref", "") or "")
    if src_ref and ent_ref and src_ref == ent_ref:
        return False
    if _card_controller(entering_card) != _card_controller(source_card):
        return False
    return _is_creature_card(host_or_query, entering_card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AtlantisAttacksTeamworkIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    declared: bool
    identities: tuple[tuple[str, str, str], ...]
    threshold: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AtlantisAttacksIntent:
    actor: str
    source_ref: str
    used_teamwork: bool
    modes: tuple[str, ...]
    token_target_player: str | None
    bounce_target_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AuntMayEtbIntent:
    actor: str
    source_ref: str
    entering_ref: str | None
    entering_object_id: str | None
    turn_sequence: int


P2_B5_19_INTENT_TYPES = (
    AtlantisAttacksTeamworkIntent,
    AtlantisAttacksIntent,
    AuntMayEtbIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_19_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_19_OPS:
        return None
    if raw_effect.get("p2_b5_19_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_19_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == ATLANTIS_ATTACKS_TEAMWORK_OP:
            for key in ("declared", "identities", "threshold"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]
        elif op == ATLANTIS_ATTACKS_OP:
            for key in (
                "used_teamwork",
                "modes",
                "token_target_player",
                "bounce_target_refs",
            ):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]
        elif op == AUNT_MAY_OP:
            for key in ("entering_ref", "entering_object_id"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_atlantis_attacks_teamwork(
    sink: Any,
    intent: AtlantisAttacksTeamworkIntent,
) -> tuple[str, dict[str, Any]]:
    from ..rules.activation_costs import FixedTapCostCandidate

    actor = intent.actor
    identities = [
        FixedTapCostCandidate(oid, ref, lid)
        for oid, ref, lid in intent.identities
    ]
    declaration = _build_teamwork_declaration(
        intent.declared,
        identities,
        threshold=intent.threshold,
    )
    tapped_refs: list[str] = []
    if declaration.declared:
        source = (
            _card_by_object_id_or_ref(sink, intent.source_object_id)
            if intent.source_object_id
            else _card_by_ref(sink, intent.source_ref)
        )
        if source is None:
            raise SemanticNodeError(
                f"Source card not found for {ATLANTIS_ATTACKS_NAME} teamwork payment"
            )
        selected = declaration.payment(sink, actor, source)
        for card in selected:
            card.tapped = True
            tapped_refs.append(str(getattr(card, "ref", "") or ""))

    details = {
        "source_ref": intent.source_ref,
        "declared": declaration.declared,
        "threshold": declaration.threshold,
        "tapped_refs": tapped_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        ATLANTIS_ATTACKS_TEAMWORK_EVENT,
        (
            f"{ATLANTIS_ATTACKS_NAME}: teamwork declared={declaration.declared} "
            f"(tapped={len(tapped_refs)})"
        ),
        details,
    )
    return actor, details


def _execute_atlantis_attacks(
    sink: Any,
    intent: AtlantisAttacksIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    used_teamwork = bool(intent.used_teamwork)
    modes = tuple(intent.modes)
    if used_teamwork:
        modes = ATLANTIS_ATTACKS_MODES
    elif len(modes) != 1 or modes[0] not in ATLANTIS_ATTACKS_MODES:
        raise SemanticNodeError(
            f"Invalid modes for {ATLANTIS_ATTACKS_NAME} (used_teamwork={used_teamwork}): {modes!r}"
        )

    created_token: dict[str, Any] | None = None
    bounced_refs: list[str] = []
    illegal_bounce_refs: list[str] = []

    # CR 700.2c: execute chosen modes in printed order.
    if MODE_TOKEN in modes:
        players = getattr(state, "players", None) or {}
        target_player = intent.token_target_player or actor
        if target_player in players and getattr(players[target_player], "in_game", True):
            created_token = _create_leviathan_token(
                sink, target_player, intent.source_ref
            )

    if MODE_BOUNCE in modes:
        for ref in intent.bounce_target_refs[:2]:
            card = _card_by_ref(sink, ref)
            if card is None or not _on_battlefield(card) or _is_land_card(sink, card):
                illegal_bounce_refs.append(ref)
                continue
            if _move_card_to_hand(sink, card):
                bounced_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "used_teamwork": used_teamwork,
        "modes": list(modes),
        "token_target_player": intent.token_target_player,
        "created_token": created_token,
        "bounce_target_refs": list(intent.bounce_target_refs),
        "bounced_refs": bounced_refs,
        "turn_sequence": intent.turn_sequence,
    }
    if illegal_bounce_refs:
        details["illegal_bounce_refs"] = illegal_bounce_refs

    _log_event(
        sink,
        actor,
        ATLANTIS_ATTACKS_EVENT,
        (
            f"{ATLANTIS_ATTACKS_NAME}: resolved modes={list(modes)} "
            f"(teamwork={used_teamwork}, token={created_token is not None}, "
            f"bounced={len(bounced_refs)})"
        ),
        details,
    )
    return actor, details


def _execute_aunt_may_etb(
    sink: Any,
    intent: AuntMayEtbIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)

    life_gained = 0
    if pstate is not None:
        pstate.life = int(getattr(pstate, "life", 0) or 0) + 1
        life_gained = 1

    entering = None
    if intent.entering_object_id:
        entering = _card_by_object_id_or_ref(state, intent.entering_object_id)
    if entering is None and intent.entering_ref:
        entering = _card_by_ref(state, intent.entering_ref)

    is_spider = False
    counter_added = False
    if entering is not None and _on_battlefield(entering):
        is_spider = _is_spider_card(sink, entering)
        if is_spider:
            counters = _ensure_counters_dict(entering)
            counters[PLUS_ONE_COUNTER_KEY] = (
                int(counters.get(PLUS_ONE_COUNTER_KEY, 0) or 0) + 1
            )
            counter_added = True

    details = {
        "source_ref": intent.source_ref,
        "entering_ref": intent.entering_ref,
        "entering_object_id": intent.entering_object_id,
        "life_gained": life_gained,
        "is_spider": is_spider,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        AUNT_MAY_EVENT,
        (
            f"{AUNT_MAY_NAME}: gained {life_gained} life; "
            f"spider={is_spider}, counter_added={counter_added}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_19_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AtlantisAttacksTeamworkIntent):
        return _execute_atlantis_attacks_teamwork(sink, intent)
    if isinstance(intent, AtlantisAttacksIntent):
        return _execute_atlantis_attacks(sink, intent)
    if isinstance(intent, AuntMayEtbIntent):
        return _execute_aunt_may_etb(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_19 intent: {type(intent).__name__}")
