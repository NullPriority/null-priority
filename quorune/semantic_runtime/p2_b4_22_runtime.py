"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-142`` (``p2-b4-22``).

Cards covered:
1. Revival Experiment (``913ec957-5f4e-46b4-a819-9448837f72a3``)
   - ``For each permanent type, return up to one card of that type from your
     graveyard to the battlefield. You lose 3 life for each card returned this
     way. Exile Revival Experiment.``

2. Ruxa, Patient Professor (``d760f2f0-6653-47c4-bd7b-aab2f398ddf2``)
   - ``Whenever Ruxa enters or attacks, return target creature card with no
     abilities from your graveyard to your hand.``
   - ``Creatures you control with no abilities get +1/+1.``
   - ``For each creature you control with no abilities, you may have that
     creature assign its combat damage as though it weren't blocked.``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

REVIVAL_EXPERIMENT_ORACLE_ID = "913ec957-5f4e-46b4-a819-9448837f72a3"
REVIVAL_EXPERIMENT_NAME = "Revival Experiment"
REVIVAL_EXPERIMENT_CAPABILITY = (
    "spell.revival_experiment.return_one_per_permanent_type_lose_life_exile"
)
REVIVAL_EXPERIMENT_TEMPLATE_ID = "p2-b4-22-revival-experiment-resolve-v1"
REVIVAL_EXPERIMENT_OP = "p2_b4_22_revival_experiment"
REVIVAL_EXPERIMENT_HANDLER_ID = "choice.p2_b4_22.revival_experiment.v1"
REVIVAL_EXPERIMENT_EVENT = "p2.b4_22.revival_experiment.resolved"

RUXA_ORACLE_ID = "d760f2f0-6653-47c4-bd7b-aab2f398ddf2"
RUXA_NAME = "Ruxa, Patient Professor"
RUXA_RETURN_CAPABILITY = (
    "trigger.ruxa_patient_professor.etb_or_attack_return_vanilla_creature"
)
RUXA_RETURN_TEMPLATE_ID = "p2-b4-22-ruxa-etb-or-attack-return-v1"
RUXA_RETURN_OP = "p2_b4_22_ruxa_return_vanilla"
RUXA_RETURN_HANDLER_ID = "choice.p2_b4_22.ruxa_return_vanilla.v1"
RUXA_RETURN_EVENT = "p2.b4_22.ruxa_return_vanilla.resolved"

RUXA_ANTHEM_CAPABILITY = "static.ruxa_patient_professor.vanilla_creatures_plus_one"
RUXA_ANTHEM_TEMPLATE_ID = "p2-b4-22-ruxa-vanilla-anthem-v1"
RUXA_ANTHEM_OP = "p2_b4_22_ruxa_vanilla_anthem"

RUXA_AS_UNBLOCKED_CAPABILITY = (
    "static.ruxa_patient_professor.vanilla_creatures_assign_as_unblocked"
)
RUXA_AS_UNBLOCKED_TEMPLATE_ID = "p2-b4-22-ruxa-vanilla-as-unblocked-v1"
RUXA_AS_UNBLOCKED_OP = "p2_b4_22_ruxa_vanilla_as_unblocked"

PERMANENT_TYPE_ORDER: tuple[str, ...] = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
PERMANENT_TYPE_SET: frozenset[str] = frozenset(PERMANENT_TYPE_ORDER)

P2_B4_22_ORACLE_IDS: dict[str, str] = {
    REVIVAL_EXPERIMENT_NAME: REVIVAL_EXPERIMENT_ORACLE_ID,
    RUXA_NAME: RUXA_ORACLE_ID,
}

P2_B4_22_OPS: frozenset[str] = frozenset(
    {
        REVIVAL_EXPERIMENT_OP,
        RUXA_RETURN_OP,
    }
)

_REMINDER_RE = re.compile(r"\([^()]*\)")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        try:
            rec = getter(card)
            if rec is not None:
                return rec
        except Exception:
            pass
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        card_db = getattr(host_or_query, "db", None)
    if card_db is not None:
        for method_name in ("lookup", "get_by_name", "get"):
            fn = getattr(card_db, method_name, None)
            if callable(fn):
                try:
                    rec = fn(card.printed_name)
                    if rec is not None:
                        return rec
                except Exception:
                    continue
    return None


def _card_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                return data
        except Exception:
            pass
    return {}


def _card_type_line(host_or_query: Any, card: Any) -> str:
    data = _card_data(host_or_query, card)
    tl = data.get("type_line")
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    rec = _card_record(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def strip_reminder_text(text: str) -> str:
    """Strip parenthetical reminder text from oracle text."""
    if not text:
        return ""
    prev = None
    cur = text
    while cur != prev:
        prev = cur
        cur = _REMINDER_RE.sub("", cur)
    return cur.strip()


def card_permanent_types(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return the lowercased permanent card types of ``card`` (CR 110.4a)."""
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(t for t in types if t in PERMANENT_TYPE_SET)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def graveyard_cards_of_permanent_type(
    host_or_query: Any,
    player_seat: str,
    permanent_type: str,
    exclude_refs: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return sorted refs of cards of ``permanent_type`` in ``player_seat``'s graveyard."""
    ptype = permanent_type.strip().casefold()
    if ptype not in PERMANENT_TYPE_SET:
        return ()
    excluded = frozenset(exclude_refs)
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone != "graveyard" or card.owner != player_seat:
            continue
        if card.ref in excluded:
            continue
        if ptype in card_permanent_types(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def card_has_no_abilities(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has no abilities (CR 113.1).

    Reminder text in parentheses is stripped before checking oracle text.
    Explicit annotations ``lost_all_abilities`` / ``no_abilities`` and
    ``granted_abilities`` / ``keywords`` are respected when present.
    """
    ann = getattr(card, "annotations", None)
    ann_map = ann if isinstance(ann, Mapping) else {}

    # Granted abilities via annotations always disqualify a creature from being vanilla.
    granted = ann_map.get("granted_abilities")
    if isinstance(granted, (list, tuple, set, frozenset)) and any(
        isinstance(x, str) and x.strip() for x in granted
    ):
        return False

    # Explicit removal of all abilities makes the object vanilla (unless granted above).
    if ann_map.get("lost_all_abilities") is True or ann_map.get("no_abilities") is True:
        return True

    ann_keywords = ann_map.get("keywords")
    if isinstance(ann_keywords, (list, tuple, set, frozenset)) and any(
        isinstance(x, str) and x.strip() for x in ann_keywords
    ):
        return False

    data = _card_data(host_or_query, card)
    data_keywords = data.get("keywords")
    if isinstance(data_keywords, (list, tuple, set, frozenset)) and any(
        isinstance(x, str) and x.strip() for x in data_keywords
    ):
        return False
    if "oracle_text" in data and data["oracle_text"] is not None:
        cleaned = strip_reminder_text(str(data["oracle_text"]))
        return cleaned == ""

    if "oracle_text" in ann_map and ann_map["oracle_text"] is not None:
        cleaned = strip_reminder_text(str(ann_map["oracle_text"]))
        return cleaned == ""

    rec = _card_record(host_or_query, card)
    if rec is not None:
        rec_keywords = getattr(rec, "keywords", ()) or ()
        if any(isinstance(x, str) and x.strip() for x in rec_keywords):
            return False
        rec_text = getattr(rec, "oracle_text", "") or ""
        return strip_reminder_text(str(rec_text)) == ""

    # Token/synthetic objects without oracle text or keywords default to no abilities.
    return True


def graveyard_vanilla_creature_refs(
    host_or_query: Any,
    player_seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards with no abilities in ``player_seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone != "graveyard" or card.owner != player_seat:
            continue
        if not is_creature_card(host_or_query, card):
            continue
        if not card_has_no_abilities(host_or_query, card):
            continue
        refs.append(card.ref)
    return tuple(sorted(refs))


def active_ruxa_count(host_or_query: Any, controller: str) -> int:
    """Count active (battlefield, unphased) Ruxa, Patient Professor controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    count = 0
    for card in state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if card.controller != controller:
            continue
        if (
            getattr(card, "oracle_id", None) == RUXA_ORACLE_ID
            or getattr(card, "printed_name", None) == RUXA_NAME
        ):
            count += 1
    return count


def ruxa_pt_bonus_for_creature(host_or_query: Any, card: Any) -> tuple[int, int]:
    """Return Layer 7c ``(+N, +N)`` bonus granted by Ruxa to ``card``."""
    if card.zone != "battlefield" or getattr(card, "phased_out", False):
        return (0, 0)
    if not is_creature_card(host_or_query, card):
        return (0, 0)
    if not card_has_no_abilities(host_or_query, card):
        return (0, 0)
    n = active_ruxa_count(host_or_query, card.controller)
    return (n, n)


def ruxa_can_assign_as_unblocked(host_or_query: Any, card: Any) -> bool:
    """Return True if Ruxa allows ``card`` to assign combat damage as though unblocked.

    This is a static assignment rule and does NOT grant an ability to ``card``.
    """
    if card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    if not is_creature_card(host_or_query, card):
        return False
    if not card_has_no_abilities(host_or_query, card):
        return False
    return active_ruxa_count(host_or_query, card.controller) > 0


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    from ..model import Event

    state.events.append(
        Event(
            code=code,
            summary=summary,
            details=dict(details),
            turn_sequence=getattr(state, "turn_sequence", 0),
        )
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RevivalExperimentIntent:
    actor: str
    source_ref: str
    chosen_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RuxaReturnIntent:
    actor: str
    source_ref: str
    target_ref: str


P2_B4_22_INTENT_TYPES: tuple[type, ...] = (
    RevivalExperimentIntent,
    RuxaReturnIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_22_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_22_OPS:
        return None
    if raw_effect.get("p2_b4_22_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_22_version for {op}")

    actor = getattr(item, "controller", None) or raw_effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticNodeError(f"{op} requires a valid controller")

    source_ref = getattr(item, "ref", None) or ""
    source_card_ref = ""
    src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    if src_oid:
        state = _resolve_state(host)
        src_card = state.cards.get(src_oid)
        if src_card is not None:
            source_card_ref = src_card.ref

    bound: dict[str, Any] = {
        "op": op,
        "p2_b4_22_version": 1,
        "player": actor,
        "_actor": actor,
        "_source_ref": source_card_ref or source_ref,
        "_stack_ref": source_ref,
    }
    if op == RUXA_RETURN_OP:
        targets = getattr(item, "targets", ()) or ()
        if targets:
            bound["_target_ref"] = str(targets[0])
        elif isinstance(item.context, Mapping) and item.context.get("target_ref"):
            bound["_target_ref"] = str(item.context["target_ref"])
    return bound


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_revival_experiment(
    sink: Any,
    intent: RevivalExperimentIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    tx_owner = ZoneTransitionOwner(sink)

    to_move: list[Any] = []
    seen_oids: set[str] = set()
    for ref in intent.chosen_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if card.zone != "graveyard" or card.owner != intent.actor:
            continue
        if card.object_id in seen_oids:
            continue
        if not card_permanent_types(sink, card):
            continue
        seen_oids.add(card.object_id)
        to_move.append(card)

    returned_refs: list[str] = []
    if to_move:
        changes = [(c.object_id, "battlefield") for c in to_move]
        dest_controllers = {c.object_id: intent.actor for c in to_move}
        tx_kinds = {c.object_id: ZoneTransitionKind.ORDINARY for c in to_move}
        tx_owner.move_cards_simultaneously(
            changes,
            reason=REVIVAL_EXPERIMENT_NAME,
            transition_kinds=tx_kinds,
            destination_controllers=dest_controllers,
        )
        for old_card in to_move:
            live = _card_by_ref(sink, old_card.ref)
            if live is None:
                live = next(
                    (
                        c
                        for c in state.cards.values()
                        if c.zone == "battlefield"
                        and getattr(c, "logical_object_id", None)
                        == getattr(old_card, "logical_object_id", None)
                    ),
                    None,
                )
            if live is not None and live.zone == "battlefield":
                returned_refs.append(live.ref)

    life_loss = 3 * len(returned_refs)
    if life_loss > 0 and intent.actor in state.players:
        state.players[intent.actor].life -= life_loss

    exiled_self = False
    self_card = _card_by_ref(sink, intent.source_ref)
    if self_card is not None and self_card.zone != "exile":
        tx_owner.move_card(
            self_card.object_id,
            "exile",
            reason=REVIVAL_EXPERIMENT_NAME,
            transition_kind=ZoneTransitionKind.ORDINARY,
            exiling_controller=intent.actor,
        )
        exiled_self = True

    details = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "returned_refs": tuple(returned_refs),
        "returned_count": len(returned_refs),
        "life_loss": life_loss,
        "exiled_self": exiled_self,
    }
    _log_event(
        sink,
        intent.actor,
        REVIVAL_EXPERIMENT_EVENT,
        f"{REVIVAL_EXPERIMENT_NAME}: returned {len(returned_refs)} card(s), {intent.actor} lost {life_loss} life, exiled_self={exiled_self}",
        details,
    )
    return intent.actor, details


def _execute_ruxa_return(
    sink: Any,
    intent: RuxaReturnIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    card = _card_by_ref(sink, intent.target_ref)
    moved_ref = ""
    if (
        card is not None
        and card.zone == "graveyard"
        and card.owner == intent.actor
        and is_creature_card(sink, card)
        and card_has_no_abilities(sink, card)
    ):
        tx_owner = ZoneTransitionOwner(sink)
        tx_owner.move_card(
            card.object_id,
            "hand",
            reason=RUXA_NAME,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        moved_ref = card.ref

    details = {
        "outcome": "resolved" if moved_ref else "no_legal_target",
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "returned_ref": moved_ref,
    }
    _log_event(
        sink,
        intent.actor,
        RUXA_RETURN_EVENT,
        f"{RUXA_NAME}: returned {moved_ref or 'nothing'} from {intent.actor}'s graveyard to hand",
        details,
    )
    return intent.actor, details


def execute_p2_b4_22_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RevivalExperimentIntent):
        return _execute_revival_experiment(sink, intent)
    if isinstance(intent, RuxaReturnIntent):
        return _execute_ruxa_return(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_22 intent: {type(intent).__name__}")
