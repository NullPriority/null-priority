"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-235`` (``p2-b5-55``).

Cards covered:
1. Lo and Li, Twin Tutors (``ad643992-eb9f-4a4a-9b74-a5aee2337f30``)
   - ``When Lo and Li enter, search your library for a Lesson or Noble card,
     reveal it, put it into your hand, then shuffle.``
   - ``Noble creatures you control and Lesson spells you control have
     lifelink.``

2. Pipsqueak, Rebel Strongarm (``08a5445b-e9e6-44c3-9bc4-aff1b91c18a7``)
   - ``Pipsqueak can't attack alone unless he has a +1/+1 counter on him.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LO_AND_LI_ORACLE_ID = "ad643992-eb9f-4a4a-9b74-a5aee2337f30"
LO_AND_LI_NAME = "Lo and Li, Twin Tutors"
LO_AND_LI_ETB_TEMPLATE_ID = "p2-b5-55-lo-and-li-etb-search-v1"
LO_AND_LI_STATIC_TEMPLATE_ID = "p2-b5-55-lo-and-li-lifelink-static-v1"
LO_AND_LI_SEARCH_OP = "p2_b5_55_lo_and_li_search"
LO_AND_LI_LIFELINK_STATIC_OP = "p2_b5_55_lo_and_li_lifelink_static"
LO_AND_LI_SEARCH_HANDLER_ID = "choice.p2_b5_55.lo_and_li_search.v1"
LO_AND_LI_LIFELINK_HANDLER_ID = "choice.p2_b5_55.lo_and_li_lifelink_static.v1"
LO_AND_LI_SEARCH_CAPABILITY = "trigger.etb.lo_and_li_search_lesson_or_noble"
LO_AND_LI_STATIC_CAPABILITY = "static.lo_and_li_noble_creatures_and_lesson_spells_lifelink"
LO_AND_LI_SEARCH_EVENT = "p2.b5_55.lo_and_li.search_resolved"
LO_AND_LI_REVEAL_EVENT = "p2.b5_55.lo_and_li.card_revealed"
LO_AND_LI_SHUFFLE_EVENT = "p2.b5_55.lo_and_li.library_shuffled"
LO_AND_LI_STATIC_EVENT = "p2.b5_55.lo_and_li.lifelink_static_checked"

PIPSQUEAK_ORACLE_ID = "08a5445b-e9e6-44c3-9bc4-aff1b91c18a7"
PIPSQUEAK_NAME = "Pipsqueak, Rebel Strongarm"
PIPSQUEAK_TEMPLATE_ID = "p2-b5-55-pipsqueak-cant-attack-alone-v1"
PIPSQUEAK_OP = "p2_b5_55_pipsqueak_attack_restriction"
PIPSQUEAK_HANDLER_ID = "choice.p2_b5_55.pipsqueak_attack_restriction.v1"
PIPSQUEAK_CAPABILITY = "static.pipsqueak_cant_attack_alone_without_plus_one_counter"
PIPSQUEAK_EVENT = "p2.b5_55.pipsqueak.attack_restriction_checked"

P2_B5_55_ORACLE_IDS: dict[str, str] = {
    LO_AND_LI_NAME: LO_AND_LI_ORACLE_ID,
    PIPSQUEAK_NAME: PIPSQUEAK_ORACLE_ID,
}

P2_B5_55_OPS: frozenset[str] = frozenset(
    {
        LO_AND_LI_SEARCH_OP,
        LO_AND_LI_LIFELINK_STATIC_OP,
        PIPSQUEAK_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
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


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")


def _card_name(card: Any) -> str:
    return str(getattr(card, "printed_name", None) or getattr(card, "name", "") or "")


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    name = _card_name(card)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _card_subtypes_lower(host_or_query: Any, card: Any) -> set[str]:
    subtypes: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        _types, parsed_subtypes, _supertypes = type_parts(tl)
        subtypes.update(s.lower() for s in parsed_subtypes)
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        extra = annotations.get("subtypes")
        if isinstance(extra, (list, tuple, set, frozenset)):
            subtypes.update(str(s).lower() for s in extra)
        if annotations.get("is_changeling") is True or annotations.get("all_creature_types") is True:
            subtypes.add("noble")
    return subtypes


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_creature") is True:
            return True
    return False


def _is_lo_and_li_card(card: Any) -> bool:
    if card is None:
        return False
    oid = getattr(card, "oracle_id", None)
    if oid == LO_AND_LI_ORACLE_ID:
        return True
    return _card_name(card) == LO_AND_LI_NAME


def _is_pipsqueak_card(card: Any) -> bool:
    if card is None:
        return False
    oid = getattr(card, "oracle_id", None)
    if oid == PIPSQUEAK_ORACLE_ID:
        return True
    return _card_name(card) == PIPSQUEAK_NAME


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
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    controller: str,
    tapped: bool = False,
) -> bool:
    """Move ``card`` to ``dest_zone`` (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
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
    old_ctrl = _card_controller(card)
    card_owner = _card_owner(card)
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


def _shuffle_player_library(sink: Any, seat: str) -> None:
    if hasattr(sink, "shuffle_library"):
        try:
            sink.shuffle_library(seat)
            return
        except Exception:
            pass
    state = _resolve_state(sink)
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
            seed = _current_turn_sequence(state)
        random.Random(seed).shuffle(lib)


# ---------------------------------------------------------------------------
# Lo and Li, Twin Tutors — query helpers
# ---------------------------------------------------------------------------

def card_is_lesson_or_noble(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has subtype ``Lesson`` or ``Noble``."""
    if card is None:
        return False
    subtypes = _card_subtypes_lower(host_or_query, card)
    return "lesson" in subtypes or "noble" in subtypes


def legal_lesson_or_noble_in_library(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of Lesson or Noble cards in ``seat``'s library."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    lib_ids: set[str] = set()
    if pstate is not None:
        zones = getattr(pstate, "zones", None) or {}
        if isinstance(zones, Mapping):
            for entry in zones.get("library") or ():
                lib_ids.add(str(entry))

    refs: list[str] = []
    for card in cards.values():
        zone = str(getattr(card, "zone", "") or "").lower()
        owner = _card_owner(card)
        oid = str(getattr(card, "object_id", "") or "")
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        in_lib = (oid in lib_ids or ref in lib_ids) if lib_ids else (zone == "library" and owner == seat)
        if not in_lib:
            continue
        if card_is_lesson_or_noble(host_or_query, card):
            refs.append(ref)
    return tuple(sorted(set(refs)))


def _active_lo_and_li_controllers(host_or_query: Any) -> frozenset[str]:
    """Return seats controlling a Lo and Li, Twin Tutors on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    controllers: set[str] = set()
    for card in cards.values():
        if str(getattr(card, "zone", "") or "").lower() != "battlefield":
            continue
        if _is_lo_and_li_card(card):
            ctrl = _card_controller(card)
            if ctrl:
                controllers.add(ctrl)
    return frozenset(controllers)


def is_noble_creature(
    host_or_query: Any,
    card: Any,
    *,
    seat: str | None = None,
) -> bool:
    """Return True if ``card`` is a Noble creature on the battlefield."""
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return False
    if seat is not None and _card_controller(card) != seat:
        return False
    if not _card_is_creature(host_or_query, card):
        return False
    return "noble" in _card_subtypes_lower(host_or_query, card)


def is_lesson_spell(
    host_or_query: Any,
    stack_item_or_card: Any,
    *,
    seat: str | None = None,
) -> bool:
    """Return True if ``stack_item_or_card`` is a Lesson spell on the stack."""
    if stack_item_or_card is None:
        return False
    kind = getattr(stack_item_or_card, "kind", None)
    if kind is not None and str(kind).lower() != "spell":
        return False
    ctrl = str(getattr(stack_item_or_card, "controller", "") or "")
    if seat is not None and ctrl != seat:
        return False

    # If it's a StackItem, resolve its underlying card when available.
    card = stack_item_or_card
    card_oid = getattr(stack_item_or_card, "card_object_id", None) or getattr(
        stack_item_or_card, "source_object_id", None
    )
    if card_oid is not None:
        resolved = _card_by_object_id_or_ref(host_or_query, str(card_oid))
        if resolved is not None:
            card = resolved
    elif getattr(stack_item_or_card, "zone", None) is not None:
        if str(getattr(stack_item_or_card, "zone", "") or "").lower() != "stack":
            return False

    return "lesson" in _card_subtypes_lower(host_or_query, card)


def lo_and_li_grants_lifelink_to_permanent(
    host_or_query: Any,
    card: Any,
) -> bool:
    """Return True if a battlefield Lo and Li grants lifelink to ``card``."""
    controllers = _active_lo_and_li_controllers(host_or_query)
    if not controllers:
        return False
    ctrl = _card_controller(card)
    if ctrl not in controllers:
        return False
    return is_noble_creature(host_or_query, card, seat=ctrl)


def lo_and_li_grants_lifelink_to_stack_item(
    host_or_query: Any,
    item: Any,
) -> bool:
    """Return True if a battlefield Lo and Li grants lifelink to ``item``."""
    controllers = _active_lo_and_li_controllers(host_or_query)
    if not controllers:
        return False
    ctrl = str(getattr(item, "controller", "") or "")
    if ctrl not in controllers:
        return False
    return is_lesson_spell(host_or_query, item, seat=ctrl)


def effective_granted_keywords_p2_b5_55(
    host_or_query: Any,
    obj: Any,
) -> frozenset[str]:
    """Return keywords granted by ``p2-b5-55`` statics to ``obj``."""
    if lo_and_li_grants_lifelink_to_permanent(host_or_query, obj):
        return frozenset({"lifelink"})
    if lo_and_li_grants_lifelink_to_stack_item(host_or_query, obj):
        return frozenset({"lifelink"})
    return frozenset()


def lifelink_grant_snapshot(host_or_query: Any, seat: str) -> dict[str, tuple[str, ...]]:
    """Return refs of Noble creatures and Lesson spells currently granted lifelink."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    stack = getattr(state, "stack", None) or ()
    noble_refs: list[str] = []
    lesson_refs: list[str] = []
    if seat in _active_lo_and_li_controllers(host_or_query):
        for card in cards.values():
            if is_noble_creature(host_or_query, card, seat=seat):
                ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
                if ref:
                    noble_refs.append(ref)
        for item in stack:
            if is_lesson_spell(host_or_query, item, seat=seat):
                ref = str(getattr(item, "ref", "") or getattr(item, "stack_id", "") or "")
                if ref:
                    lesson_refs.append(ref)
    return {
        "noble_creatures": tuple(sorted(set(noble_refs))),
        "lesson_spells": tuple(sorted(set(lesson_refs))),
    }


# ---------------------------------------------------------------------------
# Pipsqueak, Rebel Strongarm — query & validation helpers
# ---------------------------------------------------------------------------

def plus_one_counter_count(card: Any) -> int:
    """Return the number of ``+1/+1`` counters on ``card``."""
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    val = counters.get("+1/+1", 0)
    if isinstance(val, int) and not isinstance(val, bool) and val > 0:
        return val
    return 0


def pipsqueak_restriction_applies(host_or_query: Any, card: Any) -> bool:
    """Return True if Pipsqueak's 'can't attack alone' restriction is active."""
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return False
    if not _is_pipsqueak_card(card):
        return False
    return plus_one_counter_count(card) == 0


def pipsqueak_can_attack_alone(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` (Pipsqueak) is permitted to attack alone."""
    return not pipsqueak_restriction_applies(host_or_query, card)


def validate_attack_declaration_for_pipsqueak(
    host_or_query: Any,
    attacker_ids: Sequence[str],
    *,
    controller: str | None = None,
) -> tuple[bool, str | None]:
    """Validate a declare-attackers set against Pipsqueak's restriction.

    CR 506.5 / 508.1c: A creature attacks alone if it is the only creature
    declared as an attacker. Pipsqueak can't attack alone unless he has a
    ``+1/+1`` counter on him.
    """
    unique_ids = tuple(dict.fromkeys(str(a) for a in attacker_ids if a))
    if len(unique_ids) != 1:
        return True, None
    sole_id = unique_ids[0]
    card = _card_by_object_id_or_ref(host_or_query, sole_id)
    if card is None:
        return True, None
    if controller is not None and _card_controller(card) != controller:
        return True, None
    if pipsqueak_restriction_applies(host_or_query, card):
        return (
            False,
            f"{PIPSQUEAK_NAME} can't attack alone unless he has a +1/+1 counter on him.",
        )
    return True, None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LoAndLiSearchIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    turn_sequence: int
    shuffle: bool = True


@dataclass(frozen=True, slots=True)
class LoAndLiLifelinkStaticIntent:
    actor: str
    source_ref: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class PipsqueakAttackRestrictionIntent:
    actor: str
    source_ref: str
    turn_sequence: int
    attacker_ids: tuple[str, ...] = ()


P2_B5_55_INTENT_TYPES = (
    LoAndLiSearchIntent,
    LoAndLiLifelinkStaticIntent,
    PipsqueakAttackRestrictionIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_55_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_55_OPS:
        return None
    if raw_effect.get("p2_b5_55_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_55_version for op={op}")
    controller = str(
        getattr(item, "controller", None)
        or raw_effect.get("player")
        or ""
    )
    source_ref = ""
    src_id = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    if src_id:
        card = _card_by_object_id_or_ref(host, str(src_id))
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
    if not source_ref:
        source_ref = str(raw_effect.get("_source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["_actor"] = controller
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_lo_and_li_search(
    sink: Any,
    intent: LoAndLiSearchIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    found_ref: str | None = None
    found_name: str | None = None
    revealed = False
    moved_to_hand = False

    if intent.card_ref:
        card = _card_by_object_id_or_ref(sink, intent.card_ref)
        if card is not None and card_is_lesson_or_noble(sink, card):
            owner = _card_owner(card)
            zone = str(getattr(card, "zone", "") or "").lower()
            if owner == actor and zone == "library":
                found_ref = str(getattr(card, "ref", "") or intent.card_ref)
                found_name = _card_name(card)
                revealed = True
                _log_event(
                    sink,
                    actor,
                    LO_AND_LI_REVEAL_EVENT,
                    f"{LO_AND_LI_NAME}: {actor} revealed {found_name}",
                    {
                        "source_ref": intent.source_ref,
                        "card_ref": found_ref,
                        "card_name": found_name,
                        "turn_sequence": intent.turn_sequence,
                    },
                )
                moved_to_hand = _move_card_to_zone(
                    sink,
                    card,
                    "hand",
                    controller=owner,
                    tapped=False,
                )

    shuffled = False
    if intent.shuffle:
        _shuffle_player_library(sink, actor)
        shuffled = True
        _log_event(
            sink,
            actor,
            LO_AND_LI_SHUFFLE_EVENT,
            f"{LO_AND_LI_NAME}: {actor} shuffled their library",
            {
                "source_ref": intent.source_ref,
                "player": actor,
                "turn_sequence": intent.turn_sequence,
            },
        )

    details = {
        "source_ref": intent.source_ref,
        "found_ref": found_ref,
        "found_name": found_name,
        "revealed": revealed,
        "moved_to_hand": moved_to_hand,
        "shuffled": shuffled,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        LO_AND_LI_SEARCH_EVENT,
        f"{LO_AND_LI_NAME}: search resolved ({'found ' + found_name if found_name else 'fail to find'})",
        details,
    )
    return actor, details


def _execute_lo_and_li_lifelink_static(
    sink: Any,
    intent: LoAndLiLifelinkStaticIntent,
) -> tuple[str, dict[str, Any]]:
    snapshot = lifelink_grant_snapshot(sink, intent.actor)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "noble_creatures": list(snapshot["noble_creatures"]),
        "lesson_spells": list(snapshot["lesson_spells"]),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        LO_AND_LI_STATIC_EVENT,
        f"{LO_AND_LI_NAME}: lifelink static checked",
        details,
    )
    return intent.actor, details


def _execute_pipsqueak_attack_restriction(
    sink: Any,
    intent: PipsqueakAttackRestrictionIntent,
) -> tuple[str, dict[str, Any]]:
    card = _card_by_object_id_or_ref(sink, intent.source_ref)
    counters = plus_one_counter_count(card)
    can_attack_alone = pipsqueak_can_attack_alone(sink, card)
    allowed = True
    reason: str | None = None
    if intent.attacker_ids:
        allowed, reason = validate_attack_declaration_for_pipsqueak(
            sink,
            intent.attacker_ids,
            controller=intent.actor or None,
        )
    details = {
        "source_ref": intent.source_ref,
        "plus_one_counters": counters,
        "can_attack_alone": can_attack_alone,
        "attacker_ids": list(intent.attacker_ids),
        "allowed": allowed,
        "reason": reason,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        PIPSQUEAK_EVENT,
        f"{PIPSQUEAK_NAME}: attack restriction checked (can_attack_alone={can_attack_alone})",
        details,
    )
    return intent.actor, details


def execute_p2_b5_55_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LoAndLiSearchIntent):
        return _execute_lo_and_li_search(sink, intent)
    if isinstance(intent, LoAndLiLifelinkStaticIntent):
        return _execute_lo_and_li_lifelink_static(sink, intent)
    if isinstance(intent, PipsqueakAttackRestrictionIntent):
        return _execute_pipsqueak_attack_restriction(sink, intent)
    raise TypeError(f"Unsupported p2_b5_55 intent type: {type(intent).__name__}")
