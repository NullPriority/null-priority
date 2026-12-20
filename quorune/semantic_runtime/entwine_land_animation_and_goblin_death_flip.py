"""Semantic runtime handlers for Rude Awakening (modal entwine spell that
untaps and/or animates controlled lands into 2/2 creatures that are still lands
until end of turn) and Skirk Drill Sergeant (self-or-other-Goblin dies trigger
with optional {2}{R} payment to reveal the top card of the library and put a
Goblin permanent card onto the battlefield or any other card into the graveyard).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RUDE_AWAKENING_NAME = "Rude Awakening"
RUDE_AWAKENING_ORACLE_ID = "685a7f67-6809-4386-990f-c52d1846a584"
RUDE_AWAKENING_TEMPLATE_ID = "rude-awakening-entwine-modal-v1"
RUDE_AWAKENING_OP = "rude_awakening_entwine_lands"
RUDE_AWAKENING_HANDLER_ID = "choice.entwine_land_animation.rude_awakening.v1"
RUDE_AWAKENING_CAPABILITY = "spell.entwine_untap_or_animate_lands"
RUDE_AWAKENING_EVENT = "entwine_land_animation.rude_awakening.resolved"
RUDE_AWAKENING_STATS_KEY = "rude_awakening_records"
RUDE_AWAKENING_ANIMATION_KEY = "rude_awakening_animated_eot"
RUDE_AWAKENING_ENTWINE_COST = "{2}{G}"
RUDE_AWAKENING_MODES: tuple[str, ...] = ("untap", "animate")
RUDE_AWAKENING_MODE_BOTH = "both"

SKIRK_DRILL_SERGEANT_NAME = "Skirk Drill Sergeant"
SKIRK_DRILL_SERGEANT_ORACLE_ID = "eb0d97a3-6494-4011-9f60-1b12b165a995"
SKIRK_DRILL_SERGEANT_TEMPLATE_ID = "skirk-drill-sergeant-goblin-death-flip-v1"
SKIRK_DRILL_SERGEANT_OP = "skirk_drill_sergeant_goblin_death_flip"
SKIRK_DRILL_SERGEANT_HANDLER_ID = (
    "choice.goblin_death_flip.skirk_drill_sergeant.v1"
)
SKIRK_DRILL_SERGEANT_CAPABILITY = (
    "trigger.goblin_dies_pay_reveal_top_battlefield_or_graveyard"
)
SKIRK_DRILL_SERGEANT_EVENT = "goblin_death_flip.skirk_drill_sergeant.resolved"
SKIRK_DRILL_SERGEANT_STATS_KEY = "skirk_drill_sergeant_records"
SKIRK_DRILL_SERGEANT_MANA_COST = "{2}{R}"

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
_COLOR_KEYS: tuple[str, ...] = ("W", "U", "B", "R", "G", "C")

ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_OPS: frozenset[str] = frozenset(
    {
        RUDE_AWAKENING_OP,
        SKIRK_DRILL_SERGEANT_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RudeAwakeningIntent:
    """Intent for Rude Awakening: untap all lands you control, animate all
    lands you control into 2/2 creatures that are still lands until end of turn,
    or both when entwined for {2}{G}.
    """

    controller: str
    source_ref: str
    mode: str = "untap"
    entwined: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class SkirkDrillSergeantIntent:
    """Intent for Skirk Drill Sergeant: whenever this creature or another
    Goblin dies, optionally pay {2}{R} to reveal the top card of your library.
    If it is a Goblin permanent card, put it onto the battlefield; otherwise,
    put it into your graveyard.
    """

    controller: str
    source_ref: str
    pay_cost: bool = False
    mana_already_paid: bool = False
    dying_ref: str = ""


ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_INTENT_TYPES: tuple[type[Any], ...] = (
    RudeAwakeningIntent,
    SkirkDrillSergeantIntent,
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _current_turn_sequence(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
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
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(str(s).casefold() for s in (ann.get("supertypes") or ()) if s)
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def _has_goblin_subtype(
    host_or_query: Any,
    card: Any,
    snapshot: Mapping[str, Any] | None = None,
) -> bool:
    if isinstance(snapshot, Mapping):
        if bool(snapshot.get("all_creature_types")) or bool(snapshot.get("changeling")):
            return True
        snap_subtypes = snapshot.get("subtypes") or ()
        if any(str(s).casefold() == "goblin" for s in snap_subtypes):
            return True
        snap_tl = str(snapshot.get("type_line") or "")
        if snap_tl:
            _t, subs, _sup = type_parts(snap_tl)
            if any(str(s).casefold() == "goblin" for s in subs):
                return True
    if card is None:
        return False
    _types, subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if "goblin" in subtypes:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("all_creature_types")) or bool(ann.get("changeling")):
            return True
        extra_subtypes = ann.get("subtypes") or ()
        if any(str(s).casefold() == "goblin" for s in extra_subtypes):
            return True
    return False


def is_controlled_land_on_battlefield(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a land on the battlefield controlled by
    ``controller``.
    """
    if card is None or not controller:
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _card_controller(card) != controller:
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


def controlled_land_refs_for(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return deterministic refs of all lands currently controlled by
    ``controller`` on the battlefield.
    """
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if is_controlled_land_on_battlefield(host_or_query, card, controller):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(refs))


def is_land_animated_by_rude_awakening(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``card`` is currently animated as a 2/2 land creature
    by a Rude Awakening resolution that occurred this turn.

    Honors Ruling 2013-06-07 (CR 611.2c): lands that enter the battlefield or
    otherwise come under the controller's control after resolution are not in
    the locked-in animation set.
    """
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    record = ann.get(RUDE_AWAKENING_ANIMATION_KEY)
    if not isinstance(record, Mapping):
        return False
    cur_turn = _current_turn_sequence(host_or_query, turn_sequence)
    return int(record.get("turn_sequence") or 0) == cur_turn


def animated_land_characteristics(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return effective characteristics overlay for a land animated by Rude
    Awakening this turn (2/2 Creature that is still a Land), or None.
    """
    if not is_land_animated_by_rude_awakening(
        host_or_query, card, turn_sequence=turn_sequence
    ):
        return None
    base_types, base_subtypes, base_supertypes = _card_type_parts(host_or_query, card)
    return {
        "power": 2,
        "toughness": 2,
        "types": tuple(sorted(base_types | {"creature", "land"})),
        "subtypes": tuple(sorted(base_subtypes)),
        "supertypes": tuple(sorted(base_supertypes)),
        "still_land": True,
    }


def can_animated_land_attack_or_tap(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff an animated land can attack or activate {T} abilities.

    Honors Ruling 2008-08-01 (CR 302.6): a noncreature permanent that turns
    into a creature can attack, and its {T} abilities can be activated, only if
    its controller has continuously controlled it since the beginning of their
    most recent turn. It does not matter how long it has been a creature.
    """
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(card, "summoning_sick", False)):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("summoning_sick")) or bool(ann.get("entered_this_turn")):
            return False
        if "controlled_since_turn_start" in ann:
            return bool(ann.get("controlled_since_turn_start"))
        entered_turn = ann.get("entered_turn")
        cur_turn = _current_turn_sequence(host_or_query, turn_sequence)
        if isinstance(entered_turn, int) and not isinstance(entered_turn, bool):
            return entered_turn < cur_turn
    return True


def is_goblin_permanent_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` is a Goblin permanent card (CR 110.4a).

    A Kindred Instant/Sorcery — Goblin is NOT a permanent card and returns False.
    """
    if card is None:
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if not (types & _PERMANENT_TYPES):
        return False
    return _has_goblin_subtype(host_or_query, card)


def goblin_death_triggers_drill_sergeant(
    host_or_query: Any,
    *,
    source_ref: str,
    dying_ref: str,
    dying_snapshot: Mapping[str, Any] | None = None,
) -> bool:
    """Return True iff ``dying_ref`` dying triggers Skirk Drill Sergeant
    (CR 603.10a): either Skirk Drill Sergeant itself or another Goblin dies.
    """
    if not dying_ref:
        return False
    if source_ref and dying_ref == source_ref:
        return True
    dying_card = _card_by_ref(host_or_query, dying_ref)
    return _has_goblin_subtype(host_or_query, dying_card, snapshot=dying_snapshot)


def _get_mana_pool(host_or_query: Any, seat: str) -> dict[str, int] | None:
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return None
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        return pool
    return None


def can_pay_two_red(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat``'s mana pool can pay {2}{R}, or True when no
    dict mana pool is tracked on PlayerState (callers may still pass
    ``mana_already_paid=True``).
    """
    pool = _get_mana_pool(host_or_query, seat)
    if pool is None:
        return True
    red = int(pool.get("R", 0) or 0)
    if red < 1:
        return False
    total = sum(int(pool.get(c, 0) or 0) for c in _COLOR_KEYS)
    # Include any extra keys not in _COLOR_KEYS (e.g. generic/colorless).
    for k, v in pool.items():
        if k not in _COLOR_KEYS and isinstance(v, int) and not isinstance(v, bool):
            total += v
    return total >= 3


def _spend_two_red(host_or_query: Any, seat: str) -> bool:
    """Consume {R} plus 2 generic mana from ``seat``'s mana pool.

    Spends {C} first for generic, then excess non-red colors, then excess {R}.
    Returns False without mutating the pool if {2}{R} cannot be paid.
    """
    pool = _get_mana_pool(host_or_query, seat)
    if pool is None:
        return True
    if not can_pay_two_red(host_or_query, seat):
        return False
    pool["R"] = int(pool.get("R", 0) or 0) - 1
    generic_needed = 2
    spend_order = ("C", "W", "U", "B", "G", "R")
    for color in spend_order:
        if generic_needed <= 0:
            break
        avail = int(pool.get(color, 0) or 0)
        if avail > 0:
            take = min(avail, generic_needed)
            pool[color] = avail - take
            generic_needed -= take
    for color, val in list(pool.items()):
        if generic_needed <= 0:
            break
        if color not in spend_order and isinstance(val, int) and not isinstance(val, bool) and val > 0:
            take = min(val, generic_needed)
            pool[color] = val - take
            generic_needed -= take
    return generic_needed == 0


def _top_library_card(host_or_query: Any, owner: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not owner:
        return None
    pstate = (getattr(state, "players", None) or {}).get(owner)
    if pstate is not None:
        lib = getattr(pstate, "library", None)
        if isinstance(lib, (list, tuple)) and lib:
            top = lib[0]
            if isinstance(top, str):
                return _card_by_ref(host_or_query, top)
            return top
    # Fallback: find card instances in zone == "library" owned by owner.
    lib_cards = [
        c
        for c in _iter_state_cards(host_or_query)
        if str(getattr(c, "zone", "") or "") == "library"
        and _card_owner(c) == owner
    ]
    if not lib_cards:
        return None

    def _lib_key(c: Any) -> tuple[int, str]:
        idx = getattr(c, "zone_index", None)
        if idx is None:
            ann = getattr(c, "annotations", None)
            if isinstance(ann, Mapping):
                idx = ann.get("library_index")
        return (int(idx) if isinstance(idx, int) else 0, str(getattr(c, "ref", "") or ""))

    lib_cards.sort(key=_lib_key)
    return lib_cards[0]


def _remove_from_library_list(host_or_query: Any, owner: str, card_ref: str) -> None:
    state = _resolve_state(host_or_query)
    if state is None:
        return
    pstate = (getattr(state, "players", None) or {}).get(owner)
    if pstate is None:
        return
    lib = getattr(pstate, "library", None)
    if isinstance(lib, list) and card_ref in lib:
        lib.remove(card_ref)


def _append_to_zone_list(host_or_query: Any, seat: str, zone_attr: str, card_ref: str) -> None:
    state = _resolve_state(host_or_query)
    if state is None:
        return
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return
    lst = getattr(pstate, zone_attr, None)
    if isinstance(lst, list) and card_ref not in lst:
        lst.append(card_ref)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def execute_entwine_land_animation_and_goblin_death_flip_intent(
    host_or_query: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, RudeAwakeningIntent):
        return _execute_rude_awakening(host_or_query, intent)
    if isinstance(intent, SkirkDrillSergeantIntent):
        return _execute_skirk_drill_sergeant(host_or_query, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for entwine_land_animation_and_goblin_death_flip: "
        f"{type(intent).__name__}"
    )


def _execute_rude_awakening(
    host_or_query: Any,
    intent: RudeAwakeningIntent,
) -> dict[str, Any]:
    controller = str(intent.controller or "")
    if not controller:
        raise SemanticNodeError(f"{RUDE_AWAKENING_NAME}: missing controller")
    mode = str(intent.mode or "").strip().casefold()
    entwined = bool(intent.entwined)
    if entwined:
        mode = RUDE_AWAKENING_MODE_BOTH
    if mode == RUDE_AWAKENING_MODE_BOTH and not entwined:
        raise SemanticNodeError(
            f"{RUDE_AWAKENING_NAME}: mode 'both' requires entwine cost {RUDE_AWAKENING_ENTWINE_COST}"
        )
    if mode not in (*RUDE_AWAKENING_MODES, RUDE_AWAKENING_MODE_BOTH):
        raise SemanticNodeError(
            f"{RUDE_AWAKENING_NAME}: invalid mode {intent.mode!r}"
        )

    turn_seq = _current_turn_sequence(host_or_query, intent.turn_sequence)
    do_untap = mode in ("untap", RUDE_AWAKENING_MODE_BOTH)
    do_animate = mode in ("animate", RUDE_AWAKENING_MODE_BOTH)

    land_refs = controlled_land_refs_for(host_or_query, controller)
    untapped_refs: list[str] = []
    animated_refs: list[str] = []

    # Execute in printed text order (CR 608.2c): untap first, then animate.
    if do_untap:
        for ref in land_refs:
            card = _card_by_ref(host_or_query, ref)
            if card is None:
                continue
            if bool(getattr(card, "tapped", False)):
                card.tapped = False
                untapped_refs.append(ref)

    if do_animate:
        for ref in land_refs:
            card = _card_by_ref(host_or_query, ref)
            if card is None:
                continue
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann or {})
                card.annotations = ann
            ann[RUDE_AWAKENING_ANIMATION_KEY] = {
                "turn_sequence": turn_seq,
                "source_ref": intent.source_ref,
                "controller": controller,
                "power": 2,
                "toughness": 2,
                "still_land": True,
            }
            animated_refs.append(ref)

    record = {
        "controller": controller,
        "source_ref": intent.source_ref,
        "mode": mode,
        "entwined": entwined,
        "turn_sequence": turn_seq,
        "locked_land_refs": land_refs,
        "untapped_refs": tuple(untapped_refs),
        "animated_refs": tuple(animated_refs),
    }
    state = _resolve_state(host_or_query)
    if state is not None:
        pstate = (getattr(state, "players", None) or {}).get(controller)
        if pstate is not None:
            _ensure_stats_list(pstate, RUDE_AWAKENING_STATS_KEY).append(record)

    summary = (
        f"{RUDE_AWAKENING_NAME} resolved (mode={mode}, entwined={entwined}): "
        f"untapped {len(untapped_refs)}, animated {len(animated_refs)} land(s)."
    )
    _log_event(host_or_query, controller, RUDE_AWAKENING_EVENT, summary, record)
    return record


def _execute_skirk_drill_sergeant(
    host_or_query: Any,
    intent: SkirkDrillSergeantIntent,
) -> dict[str, Any]:
    controller = str(intent.controller or "")
    if not controller:
        raise SemanticNodeError(f"{SKIRK_DRILL_SERGEANT_NAME}: missing controller")

    pay_cost = bool(intent.pay_cost)
    if not pay_cost:
        record = {
            "controller": controller,
            "source_ref": intent.source_ref,
            "dying_ref": intent.dying_ref,
            "paid_cost": False,
            "revealed_ref": "",
            "revealed_name": "",
            "is_goblin_permanent": False,
            "destination": "library_untouched",
        }
        state = _resolve_state(host_or_query)
        if state is not None:
            pstate = (getattr(state, "players", None) or {}).get(controller)
            if pstate is not None:
                _ensure_stats_list(pstate, SKIRK_DRILL_SERGEANT_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            SKIRK_DRILL_SERGEANT_EVENT,
            f"{SKIRK_DRILL_SERGEANT_NAME}: declined to pay {SKIRK_DRILL_SERGEANT_MANA_COST}.",
            record,
        )
        return record

    if not intent.mana_already_paid:
        if not _spend_two_red(host_or_query, controller):
            raise SemanticNodeError(
                f"{SKIRK_DRILL_SERGEANT_NAME}: insufficient mana to pay {SKIRK_DRILL_SERGEANT_MANA_COST}"
            )

    top_card = _top_library_card(host_or_query, controller)
    if top_card is None:
        record = {
            "controller": controller,
            "source_ref": intent.source_ref,
            "dying_ref": intent.dying_ref,
            "paid_cost": True,
            "revealed_ref": "",
            "revealed_name": "",
            "is_goblin_permanent": False,
            "destination": "empty_library",
        }
        state = _resolve_state(host_or_query)
        if state is not None:
            pstate = (getattr(state, "players", None) or {}).get(controller)
            if pstate is not None:
                _ensure_stats_list(pstate, SKIRK_DRILL_SERGEANT_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            SKIRK_DRILL_SERGEANT_EVENT,
            f"{SKIRK_DRILL_SERGEANT_NAME}: paid {SKIRK_DRILL_SERGEANT_MANA_COST}, library empty.",
            record,
        )
        return record

    top_ref = str(getattr(top_card, "ref", "") or "")
    top_owner = _card_owner(top_card) or controller
    top_name = str(
        getattr(top_card, "printed_name", "") or getattr(top_card, "name", "") or ""
    )
    if not top_name:
        rec = _card_record_for(host_or_query, top_card)
        top_name = str(getattr(rec, "name", "") or "") if rec is not None else ""

    _remove_from_library_list(host_or_query, top_owner, top_ref)

    is_goblin_perm = is_goblin_permanent_card(host_or_query, top_card)
    if is_goblin_perm:
        destination = "battlefield"
        top_card.zone = "battlefield"
        top_card.controller = controller
        top_card.tapped = False
        types, _subtypes, _supertypes = _card_type_parts(host_or_query, top_card)
        if "creature" in types and hasattr(top_card, "summoning_sick"):
            top_card.summoning_sick = True
        _append_to_zone_list(host_or_query, controller, "battlefield", top_ref)
    else:
        destination = "graveyard"
        top_card.zone = "graveyard"
        _append_to_zone_list(host_or_query, top_owner, "graveyard", top_ref)

    record = {
        "controller": controller,
        "source_ref": intent.source_ref,
        "dying_ref": intent.dying_ref,
        "paid_cost": True,
        "revealed_ref": top_ref,
        "revealed_name": top_name,
        "is_goblin_permanent": is_goblin_perm,
        "destination": destination,
    }
    state = _resolve_state(host_or_query)
    if state is not None:
        pstate = (getattr(state, "players", None) or {}).get(controller)
        if pstate is not None:
            _ensure_stats_list(pstate, SKIRK_DRILL_SERGEANT_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        SKIRK_DRILL_SERGEANT_EVENT,
        (
            f"{SKIRK_DRILL_SERGEANT_NAME}: revealed {top_name or top_ref} -> {destination}."
        ),
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Effect binding helper
# ---------------------------------------------------------------------------


def bind_entwine_land_animation_and_goblin_death_flip_effect(
    host_or_query: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    item_ctx = getattr(item, "context", None)
    if op == RUDE_AWAKENING_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("mode", "entwined", "turn_sequence"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op == SKIRK_DRILL_SERGEANT_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("pay_cost", "mana_already_paid", "dying_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_INTENT_TYPES",
    "ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_OPS",
    "RUDE_AWAKENING_ANIMATION_KEY",
    "RUDE_AWAKENING_CAPABILITY",
    "RUDE_AWAKENING_ENTWINE_COST",
    "RUDE_AWAKENING_EVENT",
    "RUDE_AWAKENING_HANDLER_ID",
    "RUDE_AWAKENING_MODES",
    "RUDE_AWAKENING_MODE_BOTH",
    "RUDE_AWAKENING_NAME",
    "RUDE_AWAKENING_OP",
    "RUDE_AWAKENING_ORACLE_ID",
    "RUDE_AWAKENING_STATS_KEY",
    "RUDE_AWAKENING_TEMPLATE_ID",
    "RudeAwakeningIntent",
    "SKIRK_DRILL_SERGEANT_CAPABILITY",
    "SKIRK_DRILL_SERGEANT_EVENT",
    "SKIRK_DRILL_SERGEANT_HANDLER_ID",
    "SKIRK_DRILL_SERGEANT_MANA_COST",
    "SKIRK_DRILL_SERGEANT_NAME",
    "SKIRK_DRILL_SERGEANT_OP",
    "SKIRK_DRILL_SERGEANT_ORACLE_ID",
    "SKIRK_DRILL_SERGEANT_STATS_KEY",
    "SKIRK_DRILL_SERGEANT_TEMPLATE_ID",
    "SkirkDrillSergeantIntent",
    "animated_land_characteristics",
    "bind_entwine_land_animation_and_goblin_death_flip_effect",
    "can_animated_land_attack_or_tap",
    "can_pay_two_red",
    "controlled_land_refs_for",
    "execute_entwine_land_animation_and_goblin_death_flip_intent",
    "goblin_death_triggers_drill_sergeant",
    "is_controlled_land_on_battlefield",
    "is_goblin_permanent_card",
    "is_land_animated_by_rude_awakening",
)
