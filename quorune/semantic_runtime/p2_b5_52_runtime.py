"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-232`` (``p2-b5-52``).

Cards covered:
1. The Blue Spirit (``497e9c7c-a16d-43e5-a7ec-04153aa2566a``)
   - ``You may cast the first creature spell you cast each turn as though it had flash.``
   - ``Whenever a nontoken creature you control enters during combat, draw a card.``

2. Animal Attendant (``787e6cc6-d97a-4229-97d1-ec2377d138d3``)
   - ``{T}: Add one mana of any color. If that mana is spent to cast a non-Human
     creature spell, that creature enters with an additional +1/+1 counter on it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_BLUE_SPIRIT_ORACLE_ID = "497e9c7c-a16d-43e5-a7ec-04153aa2566a"
THE_BLUE_SPIRIT_NAME = "The Blue Spirit"
THE_BLUE_SPIRIT_FLASH_CAPABILITY = "static.cast_first_creature_spell_as_though_flash"
THE_BLUE_SPIRIT_DRAW_CAPABILITY = "trigger.etb.nontoken_creature_during_combat_draw"
THE_BLUE_SPIRIT_FLASH_TEMPLATE_ID = "p2-b5-52-the-blue-spirit-flash-v1"
THE_BLUE_SPIRIT_DRAW_TEMPLATE_ID = "p2-b5-52-the-blue-spirit-draw-v1"
THE_BLUE_SPIRIT_FLASH_OP = "p2_b5_52_the_blue_spirit_flash"
THE_BLUE_SPIRIT_DRAW_OP = "p2_b5_52_the_blue_spirit_draw"
THE_BLUE_SPIRIT_FLASH_HANDLER_ID = "choice.p2_b5_52.the_blue_spirit_flash.v1"
THE_BLUE_SPIRIT_DRAW_HANDLER_ID = "choice.p2_b5_52.the_blue_spirit_draw.v1"
THE_BLUE_SPIRIT_FLASH_EVENT = "p2.b5_52.the_blue_spirit.flash"
THE_BLUE_SPIRIT_DRAW_EVENT = "p2.b5_52.the_blue_spirit.draw"
THE_BLUE_SPIRIT_CREATURE_CASTS_KEY = "p2_b5_52_creature_spells_cast_by_turn"
THE_BLUE_SPIRIT_FLASH_PERMISSION_KEY = "p2_b5_52_first_creature_flash_active"

ANIMAL_ATTENDANT_ORACLE_ID = "787e6cc6-d97a-4229-97d1-ec2377d138d3"
ANIMAL_ATTENDANT_NAME = "Animal Attendant"
ANIMAL_ATTENDANT_CAPABILITY = "activated.mana.any_color_non_human_creature_plus_one_counter"
ANIMAL_ATTENDANT_TEMPLATE_ID = "p2-b5-52-animal-attendant-v1"
ANIMAL_ATTENDANT_OP = "p2_b5_52_animal_attendant"
ANIMAL_ATTENDANT_SPEND_OP = "p2_b5_52_animal_attendant_spend"
ANIMAL_ATTENDANT_HANDLER_ID = "choice.p2_b5_52.animal_attendant.v1"
ANIMAL_ATTENDANT_SPEND_HANDLER_ID = "choice.p2_b5_52.animal_attendant_spend.v1"
ANIMAL_ATTENDANT_MANA_EVENT = "p2.b5_52.animal_attendant.mana_added"
ANIMAL_ATTENDANT_SPEND_EVENT = "p2.b5_52.animal_attendant.counter_applied"
ANIMAL_ATTENDANT_RIDERS_KEY = "p2_b5_52_animal_attendant_riders"

MANA_COLOR_OPTIONS: tuple[str, ...] = ("W", "U", "B", "R", "G")

_COMBAT_STEPS: frozenset[str] = frozenset(
    {
        "beginning_of_combat",
        "declare_attackers",
        "declare_blockers",
        "first_strike_damage",
        "combat_damage",
        "end_of_combat",
    }
)

P2_B5_52_ORACLE_IDS: dict[str, str] = {
    THE_BLUE_SPIRIT_NAME: THE_BLUE_SPIRIT_ORACLE_ID,
    ANIMAL_ATTENDANT_NAME: ANIMAL_ATTENDANT_ORACLE_ID,
}

P2_B5_52_OPS: frozenset[str] = frozenset(
    {
        THE_BLUE_SPIRIT_FLASH_OP,
        THE_BLUE_SPIRIT_DRAW_OP,
        ANIMAL_ATTENDANT_OP,
        ANIMAL_ATTENDANT_SPEND_OP,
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


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_human(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "human" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "human" for s in subtypes):
                return True
    return False


def _is_token(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_token") is True or annotations.get("token") is True:
            return True
    return False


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


def _get_player_stats(state: Any, seat: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    return stats


def _draw_one_card(sink: Any, actor: str) -> tuple[bool, str]:
    """Draw the top card of ``actor``'s library into their hand (CR 121.1)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False, ""
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return False, ""
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return False, ""

    top_id = str(library[-1])
    card = _card_by_object_id_or_ref(state, top_id)
    if card is None:
        return False, ""

    object_id = str(getattr(card, "object_id", top_id))
    card_ref = str(getattr(card, "ref", object_id))

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "hand", controller=actor)
        return True, card_ref
    except Exception:
        pass

    library.pop()
    hand = zones.setdefault("hand", [])
    if isinstance(hand, list) and object_id not in hand:
        hand.append(object_id)
    card.zone = "hand"
    card.controller = actor
    return True, card_ref


def _add_mana_to_pool(state: Any, actor: str, color: str) -> None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        pool[color] = int(pool.get(color, 0)) + 1
        return
    if pool is not None and hasattr(pool, "add"):
        try:
            pool.add(color, 1)
            return
        except Exception:
            pass
    stats = _get_player_stats(state, actor)
    if stats is not None:
        mana_map = stats.setdefault("mana_pool_fallback", {})
        if isinstance(mana_map, dict):
            mana_map[color] = int(mana_map.get(color, 0)) + 1


def _add_plus_one_counter(card: Any, amount: int = 1) -> None:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + amount
    else:
        card.counters = {"+1/+1": amount}


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def is_combat_phase(host_or_query: Any) -> bool:
    """Return True if the game is currently in the combat phase (CR 506.1)."""
    state = _resolve_state(host_or_query)
    phase = str(getattr(state, "phase", "") or "").strip().lower()
    if phase == "combat":
        return True
    step = str(getattr(state, "step", "") or "").strip().lower()
    return step in _COMBAT_STEPS


def is_nontoken_creature(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a nontoken creature."""
    return _is_creature(host_or_query, card) and not _is_token(card)


def is_non_human_creature(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a creature without the Human subtype."""
    return _is_creature(host_or_query, card) and not _is_human(host_or_query, card)


def controls_the_blue_spirit(host_or_query: Any, actor: str) -> bool:
    """Return True if ``actor`` controls The Blue Spirit on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if str(getattr(card, "oracle_id", "") or "") == THE_BLUE_SPIRIT_ORACLE_ID:
            return True
        if str(getattr(card, "printed_name", "") or "") == THE_BLUE_SPIRIT_NAME:
            return True
    return False


def creature_spells_cast_this_turn(
    host_or_query: Any,
    actor: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return how many creature spells ``actor`` has cast on ``turn_sequence``."""
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        by_turn = stats.get(THE_BLUE_SPIRIT_CREATURE_CASTS_KEY)
        if isinstance(by_turn, Mapping):
            val = by_turn.get(str(seq), by_turn.get(seq, 0))
            if isinstance(val, int) and not isinstance(val, bool):
                return val
    return 0


def record_creature_spell_cast(
    sink: Any,
    actor: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Increment and return the count of creature spells ``actor`` cast this turn."""
    state = _resolve_state(sink)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    stats = _get_player_stats(state, actor)
    if stats is None:
        return 0
    by_turn = stats.setdefault(THE_BLUE_SPIRIT_CREATURE_CASTS_KEY, {})
    if not isinstance(by_turn, dict):
        by_turn = {}
        stats[THE_BLUE_SPIRIT_CREATURE_CASTS_KEY] = by_turn
    key = str(seq)
    count = int(by_turn.get(key, 0)) + 1
    by_turn[key] = count
    return count


def can_cast_creature_as_though_flash(
    host_or_query: Any,
    actor: str,
    *,
    creature_spells_cast: int | None = None,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if The Blue Spirit grants flash for ``actor``'s next creature spell."""
    if not controls_the_blue_spirit(host_or_query, actor):
        return False
    count = (
        creature_spells_cast_this_turn(host_or_query, actor, turn_sequence=turn_sequence)
        if creature_spells_cast is None
        else creature_spells_cast
    )
    return count == 0


def pending_animal_attendant_riders(
    host_or_query: Any,
    actor: str,
) -> tuple[dict[str, Any], ...]:
    """Return pending Animal Attendant mana riders stored on ``actor``'s stats."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return ()
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        riders = stats.get(ANIMAL_ATTENDANT_RIDERS_KEY)
        if isinstance(riders, list):
            return tuple(dict(r) for r in riders if isinstance(r, Mapping))
    return ()


def apply_animal_attendant_rider(
    sink: Any,
    actor: str,
    card: Any,
) -> bool:
    """Consume one Animal Attendant rider and put a +1/+1 counter on ``card`` if non-Human creature."""
    if not is_non_human_creature(sink, card):
        return False
    state = _resolve_state(sink)
    stats = _get_player_stats(state, actor)
    if stats is None:
        return False
    riders = stats.get(ANIMAL_ATTENDANT_RIDERS_KEY)
    if not isinstance(riders, list) or not riders:
        return False
    rider = riders.pop(0)
    amount = int(rider.get("counters", 1) or 1) if isinstance(rider, Mapping) else 1
    _add_plus_one_counter(card, amount)
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheBlueSpiritFlashIntent:
    actor: str
    source_ref: str
    granted: bool
    creature_spells_cast: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TheBlueSpiritDrawIntent:
    actor: str
    source_ref: str
    entering_ref: str
    is_combat: bool
    is_nontoken: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AnimalAttendantManaIntent:
    actor: str
    source_ref: str
    color: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AnimalAttendantSpendIntent:
    actor: str
    source_ref: str
    target_ref: str
    turn_sequence: int


P2_B5_52_INTENT_TYPES = (
    TheBlueSpiritFlashIntent,
    TheBlueSpiritDrawIntent,
    AnimalAttendantManaIntent,
    AnimalAttendantSpendIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_52_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_52_OPS:
        return None
    if raw_effect.get("p2_b5_52_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_52_version for {op}")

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
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == THE_BLUE_SPIRIT_FLASH_OP:
            if "creature_spells_cast" not in bound and "creature_spells_cast" in item_ctx:
                bound["creature_spells_cast"] = int(item_ctx["creature_spells_cast"])
        elif op == THE_BLUE_SPIRIT_DRAW_OP:
            for key in ("entering_ref", "is_combat", "is_nontoken"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == ANIMAL_ATTENDANT_OP:
            if "color" not in bound and "color" in item_ctx:
                bound["color"] = str(item_ctx["color"])
        elif op == ANIMAL_ATTENDANT_SPEND_OP:
            if "target_ref" not in bound and "target_ref" in item_ctx:
                bound["target_ref"] = str(item_ctx["target_ref"])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_the_blue_spirit_flash(
    sink: Any,
    intent: TheBlueSpiritFlashIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    stats = _get_player_stats(state, actor)
    if stats is not None:
        stats[THE_BLUE_SPIRIT_FLASH_PERMISSION_KEY] = intent.granted

    details = {
        "source_ref": intent.source_ref,
        "granted": intent.granted,
        "creature_spells_cast": intent.creature_spells_cast,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{THE_BLUE_SPIRIT_NAME}: first creature spell flash permission "
        f"{'active' if intent.granted else 'inactive'} (cast={intent.creature_spells_cast})"
    )
    _log_event(sink, actor, THE_BLUE_SPIRIT_FLASH_EVENT, summary, details)
    return actor, details


def _execute_the_blue_spirit_draw(
    sink: Any,
    intent: TheBlueSpiritDrawIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    should_draw = bool(intent.is_combat and intent.is_nontoken)
    drew = False
    drawn_ref = ""

    if intent.entering_ref:
        card = _card_by_object_id_or_ref(sink, intent.entering_ref)
        if card is not None:
            should_draw = (
                intent.is_combat
                and _card_controller(card) == actor
                and is_nontoken_creature(sink, card)
            )

    if should_draw:
        drew, drawn_ref = _draw_one_card(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "entering_ref": intent.entering_ref,
        "is_combat": intent.is_combat,
        "is_nontoken": intent.is_nontoken,
        "drew": drew,
        "drawn_ref": drawn_ref,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{THE_BLUE_SPIRIT_NAME}: drew {drawn_ref}"
        if drew
        else f"{THE_BLUE_SPIRIT_NAME}: no card drawn (combat={intent.is_combat}, nontoken={intent.is_nontoken})"
    )
    _log_event(sink, actor, THE_BLUE_SPIRIT_DRAW_EVENT, summary, details)
    return actor, details


def _execute_animal_attendant_mana(
    sink: Any,
    intent: AnimalAttendantManaIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    color = intent.color.strip().upper()
    tapped = False

    if intent.source_ref:
        source_card = _card_by_object_id_or_ref(state, intent.source_ref)
        if source_card is not None and _on_battlefield(source_card) and _card_controller(source_card) == actor:
            if not getattr(source_card, "tapped", False):
                source_card.tapped = True
                tapped = True

    _add_mana_to_pool(state, actor, color)

    stats = _get_player_stats(state, actor)
    if stats is not None:
        riders = stats.setdefault(ANIMAL_ATTENDANT_RIDERS_KEY, [])
        if isinstance(riders, list):
            riders.append(
                {
                    "source_ref": intent.source_ref,
                    "color": color,
                    "counters": 1,
                    "restriction": "non_human_creature",
                    "turn_sequence": intent.turn_sequence,
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "color": color,
        "tapped": tapped,
        "rider_recorded": True,
        "turn_sequence": intent.turn_sequence,
    }
    summary = f"{ANIMAL_ATTENDANT_NAME}: added {{{color}}} with non-Human +1/+1 counter rider"
    _log_event(sink, actor, ANIMAL_ATTENDANT_MANA_EVENT, summary, details)
    return actor, details


def _execute_animal_attendant_spend(
    sink: Any,
    intent: AnimalAttendantSpendIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    counter_added = False
    target_ref = intent.target_ref

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None:
            target_ref = str(getattr(card, "ref", target_ref))
            counter_added = apply_animal_attendant_rider(sink, actor, card)

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{ANIMAL_ATTENDANT_NAME}: put a +1/+1 counter on {target_ref}"
        if counter_added
        else f"{ANIMAL_ATTENDANT_NAME}: no counter applied to {target_ref}"
    )
    _log_event(sink, actor, ANIMAL_ATTENDANT_SPEND_EVENT, summary, details)
    return actor, details


def execute_p2_b5_52_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TheBlueSpiritFlashIntent):
        return _execute_the_blue_spirit_flash(sink, intent)
    if isinstance(intent, TheBlueSpiritDrawIntent):
        return _execute_the_blue_spirit_draw(sink, intent)
    if isinstance(intent, AnimalAttendantManaIntent):
        return _execute_animal_attendant_mana(sink, intent)
    if isinstance(intent, AnimalAttendantSpendIntent):
        return _execute_animal_attendant_spend(sink, intent)
    raise TypeError(f"Unsupported p2_b5_52 intent type: {type(intent).__name__}")
