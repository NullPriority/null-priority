"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-319`` (``p2-b7-19``).

Cards covered:
1. Experimental Overload (Sorcery, {2}{U}{R})
   - ``Create an X/X blue and red Weird creature token, where X is the number
     of instant and sorcery cards in your graveyard. Then you may return an
     instant or sorcery card from your graveyard to your hand. Exile
     Experimental Overload.``

2. Pollywog Symbiote (Creature — Frog, {1}{U}, 1/3)
   - ``Each creature spell you cast costs {1} less to cast if it has mutate.``
   - ``Whenever you cast a creature spell, if it has mutate, draw a card, then
     discard a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

EXPERIMENTAL_OVERLOAD_NAME = "Experimental Overload"
EXPERIMENTAL_OVERLOAD_TEMPLATE_ID = "p2-b7-19-experimental-overload-v1"
EXPERIMENTAL_OVERLOAD_OP = "p2_b7_19_experimental_overload"
EXPERIMENTAL_OVERLOAD_HANDLER_ID = "choice.p2_b7_19.experimental_overload.v1"
EXPERIMENTAL_OVERLOAD_CAPABILITY = "spell.experimental_overload.weird_token_return_exile"
EXPERIMENTAL_OVERLOAD_EVENT = "p2.b7_19.experimental_overload.resolved"
EXPERIMENTAL_OVERLOAD_STATS_KEY = "p2_b7_19_experimental_overload_records"
EXPERIMENTAL_OVERLOAD_TOKEN_SEQ_KEY = "p2_b7_19_weird_token_seq"
_INSTANT_OR_SORCERY: frozenset[str] = frozenset({"instant", "sorcery"})

POLLYWOG_SYMBIOTE_NAME = "Pollywog Symbiote"
POLLYWOG_SYMBIOTE_COST_TEMPLATE_ID = "p2-b7-19-pollywog-symbiote-cost-reduction-v1"
POLLYWOG_SYMBIOTE_COST_OP = "p2_b7_19_pollywog_symbiote_cost_reduction"
POLLYWOG_SYMBIOTE_COST_HANDLER_ID = "choice.p2_b7_19.pollywog_symbiote_cost.v1"
POLLYWOG_SYMBIOTE_COST_CAPABILITY = (
    "static.pollywog_symbiote.mutate_creature_cost_reduction"
)
POLLYWOG_SYMBIOTE_COST_EVENT = "p2.b7_19.pollywog_symbiote.cost_reduction"
POLLYWOG_SYMBIOTE_COST_STATS_KEY = "p2_b7_19_pollywog_symbiote_cost_records"

POLLYWOG_SYMBIOTE_LOOT_TEMPLATE_ID = "p2-b7-19-pollywog-symbiote-loot-v1"
POLLYWOG_SYMBIOTE_LOOT_OP = "p2_b7_19_pollywog_symbiote_loot"
POLLYWOG_SYMBIOTE_LOOT_HANDLER_ID = "choice.p2_b7_19.pollywog_symbiote_loot.v1"
POLLYWOG_SYMBIOTE_DISCARD_OP = "p2_b7_19_pollywog_symbiote_discard"
POLLYWOG_SYMBIOTE_DISCARD_HANDLER_ID = "choice.p2_b7_19.pollywog_symbiote_discard.v1"
POLLYWOG_SYMBIOTE_LOOT_CAPABILITY = (
    "trigger.pollywog_symbiote.mutate_creature_cast_loot"
)
POLLYWOG_SYMBIOTE_DRAW_EVENT = "p2.b7_19.pollywog_symbiote.drew"
POLLYWOG_SYMBIOTE_DISCARD_EVENT = "p2.b7_19.pollywog_symbiote.discarded"
POLLYWOG_SYMBIOTE_LOOT_STATS_KEY = "p2_b7_19_pollywog_symbiote_loot_records"

P2_B7_19_OPS: frozenset[str] = frozenset(
    {
        EXPERIMENTAL_OVERLOAD_OP,
        POLLYWOG_SYMBIOTE_COST_OP,
        POLLYWOG_SYMBIOTE_LOOT_OP,
        POLLYWOG_SYMBIOTE_DISCARD_OP,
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


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id(host_or_query: Any, object_id: str) -> Any | None:
    if not object_id:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(object_id)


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
            types_found.update(
                str(t).strip().lower() for t in added_types if str(t).strip()
            )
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


def _discard_one_card(sink: Any, controller: str, card_oid: str) -> bool:
    """Move ``card_oid`` from ``controller``'s hand to graveyard."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    hand = pstate.zones.get("hand") or []
    if card_oid not in hand:
        return False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(card_oid, "graveyard")
    else:
        hand.remove(card_oid)
        graveyard = pstate.zones.setdefault("graveyard", [])
        graveyard.append(card_oid)
        card = (getattr(state, "cards", None) or {}).get(card_oid)
        if card is not None:
            card.zone = "graveyard"
            card.controller = getattr(card, "owner", controller)
    return True


def _move_card_to_hand(sink: Any, controller: str, card_oid: str) -> bool:
    """Move ``card_oid`` from graveyard to ``controller``'s hand."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    graveyard = pstate.zones.get("graveyard") or []
    if card_oid not in graveyard:
        return False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(card_oid, "hand")
    else:
        graveyard.remove(card_oid)
        hand = pstate.zones.setdefault("hand", [])
        hand.append(card_oid)
        card = (getattr(state, "cards", None) or {}).get(card_oid)
        if card is not None:
            card.zone = "hand"
            card.controller = controller
    return True


def _move_card_to_exile(sink: Any, controller: str, card_oid: str) -> bool:
    """Exile ``card_oid`` under ``controller``'s exiling action."""
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(card_oid)
    if card is None:
        return False
    if card.zone == "exile":
        return True
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            card_oid,
            "exile",
            exiling_controller=controller,
        )
        return True
    # Unit-test fake fallback: remove from owner/controller zone and place in exile.
    owner_seat = getattr(card, "owner", controller)
    old_zone = getattr(card, "zone", "")
    players = getattr(state, "players", None) or {}
    for seat in (owner_seat, getattr(card, "controller", controller), controller):
        pstate = players.get(seat)
        if pstate is not None and old_zone:
            zlist = pstate.zones.get(old_zone)
            if isinstance(zlist, list) and card_oid in zlist:
                zlist.remove(card_oid)
    owner_pstate = players.get(owner_seat) or players.get(controller)
    if owner_pstate is not None:
        exile = owner_pstate.zones.setdefault("exile", [])
        if card_oid not in exile:
            exile.append(card_oid)
    card.zone = "exile"
    card.controller = owner_seat
    return True


def legal_hand_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of cards currently in ``controller``'s hand."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    hand = pstate.zones.get("hand") or ()
    return tuple(
        str(cards[oid].ref)
        for oid in hand
        if oid in cards and getattr(cards[oid], "ref", None)
    )


# ---------------------------------------------------------------------------
# Experimental Overload helpers
# ---------------------------------------------------------------------------

def is_instant_or_sorcery(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` has type Instant or Sorcery."""
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return bool(types & _INSTANT_OR_SORCERY)


def graveyard_instant_sorcery_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of instant and sorcery cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    graveyard = pstate.zones.get("graveyard") or ()
    refs: list[str] = []
    for oid in graveyard:
        card = cards.get(oid)
        if card is not None and is_instant_or_sorcery(host_or_query, card):
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(refs)


def experimental_overload_x_value(
    host_or_query: Any,
    controller: str,
) -> int:
    """Return X = number of instant and sorcery cards in ``controller``'s graveyard."""
    return len(graveyard_instant_sorcery_refs(host_or_query, controller))


def _create_weird_token(
    sink: Any,
    controller: str,
    x_value: int,
) -> str | None:
    """Create an X/X blue and red Weird creature token under ``controller``."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    seq = int(stats.get(EXPERIMENTAL_OVERLOAD_TOKEN_SEQ_KEY, 0)) + 1
    stats[EXPERIMENTAL_OVERLOAD_TOKEN_SEQ_KEY] = seq
    cards = getattr(state, "cards", None)
    if cards is None:
        return None
    token_oid = f"tok:weird:{controller}:{seq}"
    while token_oid in cards:
        seq += 1
        token_oid = f"tok:weird:{controller}:{seq}"
    stats[EXPERIMENTAL_OVERLOAD_TOKEN_SEQ_KEY] = seq
    token_ref = f"token:{token_oid}"
    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=f"token-weird-{x_value}-{x_value}",
        printed_name="Weird",
        marked_damage=0,
        annotations={
            "type_line": "Creature \u2014 Weird",
            "colors": ("U", "R"),
            "power": x_value,
            "toughness": x_value,
            "base_power": x_value,
            "base_toughness": x_value,
            "created_by": EXPERIMENTAL_OVERLOAD_NAME,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=_current_turn_sequence(state),
    )
    cards[token_oid] = token
    bf = pstate.zones.setdefault("battlefield", [])
    bf.append(token_oid)
    return token_ref


# ---------------------------------------------------------------------------
# Pollywog Symbiote helpers
# ---------------------------------------------------------------------------

def card_has_mutate(
    host_or_query: Any,
    card: Any,
    *,
    has_mutate: bool | None = None,
) -> bool:
    """Return True iff ``card`` has the mutate keyword (CR 702.140a)."""
    if has_mutate is not None:
        return bool(has_mutate)
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if "has_mutate" in ann:
            return bool(ann["has_mutate"])
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "mutate" for k in kws):
                return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "mutate" for k in rec_kws):
                return True
        oracle_text = str(getattr(rec, "oracle_text", "") or "").lower()
        if "\nmutate " in f"\n{oracle_text}":
            return True
    return False


def is_mutate_creature_spell(
    host_or_query: Any,
    card: Any,
    *,
    spell_types: Sequence[str] = (),
    has_mutate: bool | None = None,
) -> bool:
    """Return True iff ``card`` is a creature spell with mutate."""
    types_found = {str(t).strip().lower() for t in spell_types if str(t).strip()}
    if card is not None:
        card_types, _ = _card_types_and_subtypes(host_or_query, card)
        types_found.update(card_types)
    if "creature" not in types_found:
        return False
    return card_has_mutate(host_or_query, card, has_mutate=has_mutate)


def pollywog_symbiote_count(host_or_query: Any, controller: str) -> int:
    """Return the number of Pollywog Symbiotes controlled by ``controller`` on the battlefield."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return 0
    cards = getattr(state, "cards", None) or {}
    bf = pstate.zones.get("battlefield") or ()
    return sum(
        1
        for oid in bf
        if oid in cards
        and getattr(cards[oid], "controller", None) == controller
        and (getattr(cards[oid], "printed_name", None) or "") == POLLYWOG_SYMBIOTE_NAME
    )


def pollywog_symbiote_cost_reduction(
    host_or_query: Any,
    controller: str,
    spell_card: Any,
    *,
    spell_types: Sequence[str] = (),
    has_mutate: bool | None = None,
    per_source: bool = False,
) -> int:
    """Return generic mana reduction ``{1}`` per Pollywog Symbiote for mutate creature spells."""
    if not is_mutate_creature_spell(
        host_or_query,
        spell_card,
        spell_types=spell_types,
        has_mutate=has_mutate,
    ):
        return 0
    if per_source:
        return 1
    return pollywog_symbiote_count(host_or_query, controller)


def pollywog_symbiote_should_trigger(
    host_or_query: Any,
    controller: str,
    spell_card: Any,
    *,
    spell_controller: str | None = None,
    spell_types: Sequence[str] = (),
    has_mutate: bool | None = None,
) -> bool:
    """Evaluate Pollywog Symbiote's trigger condition and intervening-if (CR 603.4)."""
    eff_ctrl = (
        str(spell_controller)
        if spell_controller is not None
        else str(getattr(spell_card, "controller", "") or "")
    )
    if not eff_ctrl or eff_ctrl != controller:
        return False
    return is_mutate_creature_spell(
        host_or_query,
        spell_card,
        spell_types=spell_types,
        has_mutate=has_mutate,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ExperimentalOverloadIntent:
    controller: str
    source_ref: str
    return_card_ref: str | None = None
    source_object_id: str = ""
    capability: str = EXPERIMENTAL_OVERLOAD_CAPABILITY


@dataclass(frozen=True)
class PollywogSymbioteCostReductionIntent:
    controller: str
    source_ref: str
    spell_ref: str = ""
    reduction: int = 1
    qualifying_spell: bool = True
    capability: str = POLLYWOG_SYMBIOTE_COST_CAPABILITY


@dataclass(frozen=True)
class PollywogSymbioteDrawIntent:
    controller: str
    source_ref: str
    spell_ref: str = ""
    qualifying_spell: bool = True
    capability: str = POLLYWOG_SYMBIOTE_LOOT_CAPABILITY


@dataclass(frozen=True)
class PollywogSymbioteDiscardIntent:
    controller: str
    source_ref: str
    discard_ref: str
    capability: str = POLLYWOG_SYMBIOTE_LOOT_CAPABILITY


P2_B7_19_INTENT_TYPES = (
    ExperimentalOverloadIntent,
    PollywogSymbioteCostReductionIntent,
    PollywogSymbioteDrawIntent,
    PollywogSymbioteDiscardIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_experimental_overload(
    sink: Any,
    intent: ExperimentalOverloadIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    x_value = experimental_overload_x_value(sink, intent.controller)
    token_ref = _create_weird_token(sink, intent.controller, x_value)

    returned_ref: str | None = None
    if intent.return_card_ref:
        target_card = _card_by_ref(sink, intent.return_card_ref)
        if (
            target_card is not None
            and getattr(target_card, "zone", None) == "graveyard"
            and is_instant_or_sorcery(sink, target_card)
        ):
            if _move_card_to_hand(sink, intent.controller, target_card.object_id):
                returned_ref = intent.return_card_ref

    exiled = False
    source_card = None
    if intent.source_object_id:
        source_card = _card_by_object_id(sink, intent.source_object_id)
    if source_card is None and intent.source_ref:
        source_card = _card_by_ref(sink, intent.source_ref)
    if source_card is not None:
        exiled = _move_card_to_exile(sink, intent.controller, source_card.object_id)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "x_value": x_value,
        "token_ref": token_ref,
        "token_power": x_value,
        "token_toughness": x_value,
        "returned_ref": returned_ref,
        "exiled_source": exiled,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, EXPERIMENTAL_OVERLOAD_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        EXPERIMENTAL_OVERLOAD_EVENT,
        f"{EXPERIMENTAL_OVERLOAD_NAME}: created {x_value}/{x_value} Weird token",
        details,
    )
    return intent.controller, details


def _execute_pollywog_cost_reduction(
    sink: Any,
    intent: PollywogSymbioteCostReductionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    applied = int(intent.reduction) if intent.qualifying_spell else 0
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "qualifying_spell": bool(intent.qualifying_spell),
        "reduction": applied,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, POLLYWOG_SYMBIOTE_COST_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        POLLYWOG_SYMBIOTE_COST_EVENT,
        f"{POLLYWOG_SYMBIOTE_NAME}: cost reduced by {{{applied}}}",
        details,
    )
    return intent.controller, details


def _execute_pollywog_draw(
    sink: Any,
    intent: PollywogSymbioteDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    drew_card = False
    if not intent.qualifying_spell:
        reason = "intervening_if_not_met"
    else:
        drew_card = _draw_one_card(sink, intent.controller)
        reason = "drew_card" if drew_card else "library_empty"
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "qualifying_spell": bool(intent.qualifying_spell),
        "drew_card": drew_card,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, POLLYWOG_SYMBIOTE_LOOT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        POLLYWOG_SYMBIOTE_DRAW_EVENT,
        f"{POLLYWOG_SYMBIOTE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_pollywog_discard(
    sink: Any,
    intent: PollywogSymbioteDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.discard_ref)
    discarded = False
    if card is not None and getattr(card, "zone", None) == "hand":
        discarded = _discard_one_card(sink, intent.controller, card.object_id)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "discard_ref": intent.discard_ref,
        "discarded": discarded,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, POLLYWOG_SYMBIOTE_LOOT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        POLLYWOG_SYMBIOTE_DISCARD_EVENT,
        f"{POLLYWOG_SYMBIOTE_NAME}: discarded={discarded}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_19_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ExperimentalOverloadIntent):
        return _execute_experimental_overload(sink, intent)
    if isinstance(intent, PollywogSymbioteCostReductionIntent):
        return _execute_pollywog_cost_reduction(sink, intent)
    if isinstance(intent, PollywogSymbioteDrawIntent):
        return _execute_pollywog_draw(sink, intent)
    if isinstance(intent, PollywogSymbioteDiscardIntent):
        return _execute_pollywog_discard(sink, intent)
    raise TypeError(f"Unsupported p2_b7_19 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_19_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_19_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == EXPERIMENTAL_OVERLOAD_OP:
        source_oid = str(
            bound.get("source_object_id")
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_object_id", "")
            or ""
        )
        if source_oid:
            bound["source_object_id"] = source_oid
    elif isinstance(item_ctx, Mapping) and op in (
        POLLYWOG_SYMBIOTE_COST_OP,
        POLLYWOG_SYMBIOTE_LOOT_OP,
    ):
        for key in (
            "spell_ref",
            "spell_controller",
            "spell_types",
            "has_mutate",
            "qualifying_spell",
        ):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]

    return bound
