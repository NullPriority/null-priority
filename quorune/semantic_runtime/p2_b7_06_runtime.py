"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-306`` (``p2-b7-06``).

Cards covered:
1. Aegar, the Freezing Flame (Legendary Creature — Giant Wizard)
   - ``Whenever a creature or planeswalker an opponent controls is dealt excess
     damage, if a Giant, Wizard, or spell you controlled dealt damage to it
     this turn, draw a card.``

2. Arcane Investigator (Creature — Elf Wizard)
   - ``Search the Room — {5}{U}: Roll a d20.``
     ``1—9 | Draw a card.``
     ``10—20 | Look at the top three cards of your library. Put one of them into
     your hand and the rest on the bottom of your library in any order.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import FixedDieRollOccurrence, plan_fixed_die_roll
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AEGAR_NAME = "Aegar, the Freezing Flame"
AEGAR_TEMPLATE_ID = "p2-b7-06-aegar-the-freezing-flame-v1"
AEGAR_OP = "p2_b7_06_aegar_the_freezing_flame"
AEGAR_HANDLER_ID = "choice.p2_b7_06.aegar_the_freezing_flame.v1"
AEGAR_CAPABILITY = "trigger.aegar_the_freezing_flame.excess_damage_draw"
AEGAR_EVENT = "p2.b7_06.aegar_the_freezing_flame.resolved"
AEGAR_STATS_KEY = "p2_b7_06_aegar_records"
AEGAR_DAMAGE_HISTORY_KEY = "p2_b7_06_aegar_damage_history"
_AEGAR_QUALIFYING_SUBTYPES: frozenset[str] = frozenset({"giant", "wizard"})
_AEGAR_VICTIM_TYPES: frozenset[str] = frozenset({"creature", "planeswalker"})

ARCANE_INVESTIGATOR_NAME = "Arcane Investigator"
ARCANE_INVESTIGATOR_TEMPLATE_ID = "p2-b7-06-arcane-investigator-v1"
ARCANE_INVESTIGATOR_OP = "p2_b7_06_arcane_investigator"
ARCANE_INVESTIGATOR_HANDLER_ID = "choice.p2_b7_06.arcane_investigator.v1"
ARCANE_INVESTIGATOR_CAPABILITY = (
    "activated.arcane_investigator.search_the_room_d20_draw_or_look_three"
)
ARCANE_INVESTIGATOR_EVENT = "p2.b7_06.arcane_investigator.resolved"
ARCANE_INVESTIGATOR_STATS_KEY = "p2_b7_06_arcane_investigator_records"
ARCANE_INVESTIGATOR_BRANCH_DRAW = "draw_1"
ARCANE_INVESTIGATOR_BRANCH_LOOK = "look_3_choose_1_hand_rest_bottom"

P2_B7_06_OPS: frozenset[str] = frozenset(
    {
        AEGAR_OP,
        ARCANE_INVESTIGATOR_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _game_seed(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    return int(seed) if isinstance(seed, int) and not isinstance(seed, bool) else 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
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
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
        subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added_types if str(t).strip())
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(
                str(s).strip().lower() for s in added_subtypes if str(s).strip()
            )
    return frozenset(types_found), frozenset(subtypes_found)


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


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
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def _draw_one_card(sink: Any, controller: str) -> bool:
    """Draw 1 card for ``controller``, returning True iff a card was drawn."""
    state = _resolve_state(sink)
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


# ---------------------------------------------------------------------------
# Aegar, the Freezing Flame helpers
# ---------------------------------------------------------------------------

def source_qualifies_for_aegar(
    host_or_query: Any,
    controller: str,
    source_card: Any | None,
    *,
    source_controller: str = "",
    is_spell: bool = False,
    source_subtypes: Sequence[str] = (),
) -> bool:
    """Return True iff the damage source is a Giant, Wizard, or spell controlled by ``controller``."""
    eff_controller = source_controller or str(getattr(source_card, "controller", "") or "")
    if not eff_controller or eff_controller != controller:
        return False
    if is_spell:
        return True
    if source_card is not None and getattr(source_card, "zone", None) == "stack":
        return True
    subtypes = {str(s).strip().lower() for s in source_subtypes if str(s).strip()}
    if source_card is not None:
        _, card_subtypes = _card_types_and_subtypes(host_or_query, source_card)
        subtypes.update(card_subtypes)
    return bool(subtypes & _AEGAR_QUALIFYING_SUBTYPES)


def record_damage_dealt_this_turn(
    host_or_query: Any,
    *,
    controller: str,
    victim_ref: str,
    damage_source_ref: str,
    damage_source_controller: str,
    amount: int,
    excess_amount: int = 0,
    is_spell: bool = False,
    source_subtypes: Sequence[str] = (),
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Record a damage event on ``PlayerState.stats`` for Aegar's intervening-if check."""
    state = _resolve_state(host_or_query)
    tseq = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    source_card = _card_by_ref(host_or_query, damage_source_ref) if damage_source_ref else None
    qualifying = source_qualifies_for_aegar(
        host_or_query,
        controller,
        source_card,
        source_controller=damage_source_controller,
        is_spell=is_spell,
        source_subtypes=source_subtypes,
    )
    entry = {
        "turn_sequence": tseq,
        "victim_ref": victim_ref,
        "source_ref": damage_source_ref,
        "source_controller": damage_source_controller,
        "amount": int(amount),
        "excess_amount": int(excess_amount),
        "is_spell": bool(is_spell),
        "qualifying": qualifying,
    }
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        _ensure_stats_list(pstate, AEGAR_DAMAGE_HISTORY_KEY).append(entry)
    return entry


def has_qualifying_damage_this_turn(
    host_or_query: Any,
    controller: str,
    victim_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff a Giant, Wizard, or spell controlled by ``controller`` dealt damage to ``victim_ref`` this turn."""
    if not victim_ref:
        return False
    state = _resolve_state(host_or_query)
    tseq = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    history = stats.get(AEGAR_DAMAGE_HISTORY_KEY)
    if not isinstance(history, list):
        return False
    return any(
        isinstance(rec, Mapping)
        and int(rec.get("turn_sequence", -1)) == tseq
        and str(rec.get("victim_ref", "")) == victim_ref
        and bool(rec.get("qualifying", False))
        for rec in history
    )


def aegar_should_trigger(
    host_or_query: Any,
    controller: str,
    victim_ref: str,
    *,
    victim_controller: str | None = None,
    victim_types: Sequence[str] = (),
    excess_amount: int = 0,
    damage_source_ref: str = "",
    damage_source_controller: str = "",
    damage_source_is_spell: bool = False,
    damage_source_subtypes: Sequence[str] = (),
    turn_sequence: int | None = None,
) -> bool:
    """Evaluate Aegar, the Freezing Flame's trigger condition and intervening-if (CR 603.4)."""
    if int(excess_amount) <= 0:
        return False
    victim_card = _card_by_ref(host_or_query, victim_ref) if victim_ref else None
    eff_victim_ctrl = (
        str(victim_controller)
        if victim_controller is not None
        else str(getattr(victim_card, "controller", "") or "")
    )
    if not eff_victim_ctrl or eff_victim_ctrl == controller:
        return False
    vtypes = {str(t).strip().lower() for t in victim_types if str(t).strip()}
    if victim_card is not None:
        card_types, _ = _card_types_and_subtypes(host_or_query, victim_card)
        vtypes.update(card_types)
    if not (vtypes & _AEGAR_VICTIM_TYPES):
        return False
    source_card = _card_by_ref(host_or_query, damage_source_ref) if damage_source_ref else None
    if source_qualifies_for_aegar(
        host_or_query,
        controller,
        source_card,
        source_controller=damage_source_controller,
        is_spell=damage_source_is_spell,
        source_subtypes=damage_source_subtypes,
    ):
        return True
    return has_qualifying_damage_this_turn(
        host_or_query,
        controller,
        victim_ref,
        turn_sequence=turn_sequence,
    )


# ---------------------------------------------------------------------------
# Arcane Investigator helpers
# ---------------------------------------------------------------------------

def arcane_investigator_roll(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
) -> FixedDieRollOccurrence:
    """Deterministically roll a single d20 for Arcane Investigator."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    seed = _game_seed(host_or_query)
    instruction_key = (
        f"p2_b7_06:arcane_investigator:{source_ref}:{turn_seq}:{stack_ref}"
    )
    return plan_fixed_die_roll(
        20,
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
        rolls=1,
        ignore_lowest=0,
    )


def arcane_investigator_branch(result: int) -> str:
    """Return the branch name for Arcane Investigator's d20 roll table."""
    if type(result) is not int or not (1 <= result <= 20):
        raise SemanticNodeError(
            f"{ARCANE_INVESTIGATOR_NAME} d20 roll must be an int in 1..20, got {result!r}"
        )
    if result <= 9:
        return ARCANE_INVESTIGATOR_BRANCH_DRAW
    return ARCANE_INVESTIGATOR_BRANCH_LOOK


def arcane_investigator_top_refs(
    host_or_query: Any,
    controller: str,
    count: int = 3,
) -> tuple[str, ...]:
    """Return up to ``count`` top library card refs in top-to-bottom order."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None or count <= 0:
        return ()
    library = pstate.zones.get("library") or ()
    cards = getattr(state, "cards", None) or {}
    top_oids = list(reversed(library[-count:]))
    return tuple(
        str(cards[oid].ref)
        for oid in top_oids
        if oid in cards and getattr(cards[oid], "ref", None)
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AegarExcessDamageDrawIntent:
    controller: str
    source_ref: str
    victim_ref: str = ""
    excess_amount: int = 0
    qualifying_damage: bool = True
    capability: str = AEGAR_CAPABILITY


@dataclass(frozen=True)
class ArcaneInvestigatorIntent:
    controller: str
    source_ref: str
    d20_roll: int
    chosen_hand_ref: str | None = None
    bottom_order: tuple[str, ...] = ()
    capability: str = ARCANE_INVESTIGATOR_CAPABILITY

    def __post_init__(self) -> None:
        if type(self.d20_roll) is not int or not (1 <= self.d20_roll <= 20):
            raise SemanticNodeError(
                f"{ARCANE_INVESTIGATOR_NAME} d20_roll must be an int in 1..20, got {self.d20_roll!r}"
            )


P2_B7_06_INTENT_TYPES = (
    AegarExcessDamageDrawIntent,
    ArcaneInvestigatorIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_aegar(
    sink: Any,
    intent: AegarExcessDamageDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    drew_card = False
    reason = ""
    if not intent.qualifying_damage:
        reason = "intervening_if_not_met"
    else:
        drew_card = _draw_one_card(sink, intent.controller)
        reason = "drew_card" if drew_card else "library_empty"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "victim_ref": intent.victim_ref,
        "excess_amount": int(intent.excess_amount),
        "qualifying_damage": bool(intent.qualifying_damage),
        "drew_card": drew_card,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, AEGAR_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AEGAR_EVENT,
        f"{AEGAR_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_arcane_investigator(
    sink: Any,
    intent: ArcaneInvestigatorIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    branch = arcane_investigator_branch(intent.d20_roll)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    cards = getattr(state, "cards", None) or {}

    drew_card = False
    looked_count = 0
    hand_count = 0
    bottomed_count = 0
    chosen_hand_oid: str | None = None
    bottom_oids: list[str] = []
    reason = ""

    if branch == ARCANE_INVESTIGATOR_BRANCH_DRAW:
        drew_card = _draw_one_card(sink, intent.controller)
        hand_count = 1 if drew_card else 0
        reason = "rolled_1_9_drew_card" if drew_card else "rolled_1_9_library_empty"
    else:
        if pstate is None:
            reason = "no_player_state"
        else:
            library = pstate.zones.setdefault("library", [])
            top_count = min(3, len(library))
            if top_count == 0:
                reason = "rolled_10_20_library_empty"
            else:
                top_oids = list(reversed(library[-top_count:]))
                looked_count = len(top_oids)
                oid_by_ref = {
                    str(cards[oid].ref): oid
                    for oid in top_oids
                    if oid in cards and getattr(cards[oid], "ref", None)
                }
                if intent.chosen_hand_ref and intent.chosen_hand_ref in oid_by_ref:
                    chosen_hand_oid = oid_by_ref[intent.chosen_hand_ref]
                else:
                    chosen_hand_oid = top_oids[0]

                remaining_oids = [oid for oid in top_oids if oid != chosen_hand_oid]
                remaining_set = set(remaining_oids)
                ordered_bottom: list[str] = []
                for ref in intent.bottom_order:
                    oid = oid_by_ref.get(ref)
                    if oid is not None and oid in remaining_set and oid not in ordered_bottom:
                        ordered_bottom.append(oid)
                for oid in remaining_oids:
                    if oid not in ordered_bottom:
                        ordered_bottom.append(oid)
                bottom_oids = ordered_bottom

                # Remove the looked-at cards from the top of the library.
                del library[-top_count:]

                # Put the chosen card into the controller's hand.
                hand = pstate.zones.setdefault("hand", [])
                hand.append(chosen_hand_oid)
                hand_card = cards.get(chosen_hand_oid)
                if hand_card is not None:
                    hand_card.zone = "hand"
                    hand_card.controller = intent.controller
                hand_count = 1

                # Put the remaining cards on the bottom in specified order:
                # bottom_oids[0] is on top of the bottomed group, bottom_oids[-1] is index 0.
                if bottom_oids:
                    library[0:0] = list(reversed(bottom_oids))
                bottomed_count = len(bottom_oids)
                reason = "rolled_10_20_looked_chose_hand_bottomed_rest"

    # Public event log omits hidden card identities/refs (CR 401.4).
    public_details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "d20_roll": intent.d20_roll,
        "branch": branch,
        "drew_card": drew_card,
        "looked_count": looked_count,
        "hand_count": hand_count,
        "bottomed_count": bottomed_count,
        "reason": reason,
    }
    controller_record = dict(public_details)
    if branch == ARCANE_INVESTIGATOR_BRANCH_LOOK:
        controller_record["chosen_hand_ref"] = (
            str(cards[chosen_hand_oid].ref)
            if chosen_hand_oid and chosen_hand_oid in cards
            else None
        )
        controller_record["bottom_order"] = [
            str(cards[oid].ref) for oid in bottom_oids if oid in cards
        ]
    if pstate is not None:
        _ensure_stats_list(pstate, ARCANE_INVESTIGATOR_STATS_KEY).append(controller_record)
    _log_event(
        sink,
        intent.controller,
        ARCANE_INVESTIGATOR_EVENT,
        f"{ARCANE_INVESTIGATOR_NAME}: rolled {intent.d20_roll} ({branch})",
        public_details,
    )
    return intent.controller, public_details


def execute_p2_b7_06_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AegarExcessDamageDrawIntent):
        return _execute_aegar(sink, intent)
    if isinstance(intent, ArcaneInvestigatorIntent):
        return _execute_arcane_investigator(sink, intent)
    raise TypeError(f"Unsupported p2_b7_06 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_06_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_06_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == AEGAR_OP:
            for key in (
                "victim_ref",
                "victim_controller",
                "victim_types",
                "excess_amount",
                "damage_source_ref",
                "damage_source_controller",
                "damage_source_is_spell",
                "damage_source_subtypes",
                "qualifying_damage",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == ARCANE_INVESTIGATOR_OP:
            if "d20_roll_override" not in bound and "d20_roll_override" in item_ctx:
                bound["d20_roll_override"] = item_ctx["d20_roll_override"]

    return bound
