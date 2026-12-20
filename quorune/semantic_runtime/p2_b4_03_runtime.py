"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-123`` (``p2-b4-03``).

Cards covered:
1. Haunting Imitation (``c96ed5b2-6286-4f54-becb-c07f54335e63``, SLD/DSC/etc.)
   - ``Each player reveals the top card of their library. For each creature
     card revealed this way, create a token that's a copy of that card, except
     it's 1/1, it's a Spirit in addition to its other types, and it has flying.
     If no creature cards were revealed this way, return Haunting Imitation to
     its owner's hand.``

2. Imposing Grandeur (``c9ef02d6-717d-4f2a-aa10-0af717d6360f``, VOC)
   - ``Each player may discard their hand and draw cards equal to the greatest
     mana value of a commander they own on the battlefield or in the command
     zone.``
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

HAUNTING_IMITATION_ORACLE_ID = "c96ed5b2-6286-4f54-becb-c07f54335e63"
HAUNTING_IMITATION_NAME = "Haunting Imitation"
HAUNTING_IMITATION_CAPABILITY = "spell.haunting_imitation.reveal_copy_spirit_or_return"
HAUNTING_IMITATION_TEMPLATE_ID = "p2-b4-03-haunting-imitation-v1"
HAUNTING_IMITATION_OP = "p2_b4_03_haunting_imitation"
HAUNTING_IMITATION_HANDLER_ID = "choice.p2_b4_03.haunting_imitation.v1"
HAUNTING_IMITATION_REVEAL_EVENT = "p2.b4_03.haunting_imitation.revealed"
HAUNTING_IMITATION_EVENT = "p2.b4_03.haunting_imitation.resolved"

IMPOSING_GRANDEUR_ORACLE_ID = "c9ef02d6-717d-4f2a-aa10-0af717d6360f"
IMPOSING_GRANDEUR_NAME = "Imposing Grandeur"
IMPOSING_GRANDEUR_CAPABILITY = "spell.imposing_grandeur.each_player_may_wheel_by_commander_mv"
IMPOSING_GRANDEUR_TEMPLATE_ID = "p2-b4-03-imposing-grandeur-v1"
IMPOSING_GRANDEUR_OP = "p2_b4_03_imposing_grandeur"
IMPOSING_GRANDEUR_HANDLER_ID = "choice.p2_b4_03.imposing_grandeur.v1"
IMPOSING_GRANDEUR_EVENT = "p2.b4_03.imposing_grandeur.resolved"

P2_B4_03_ORACLE_IDS: dict[str, str] = {
    HAUNTING_IMITATION_NAME: HAUNTING_IMITATION_ORACLE_ID,
    IMPOSING_GRANDEUR_NAME: IMPOSING_GRANDEUR_ORACLE_ID,
}

P2_B4_03_OPS: frozenset[str] = frozenset(
    {
        HAUNTING_IMITATION_OP,
        IMPOSING_GRANDEUR_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _active_seats_in_apnap_order(host_or_query: Any, start_seat: str | None = None) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    raw_order = tuple(getattr(state, "turn_order", None) or state.players.keys())
    if not raw_order:
        return ()
    anchor = start_seat
    if not anchor or anchor not in raw_order:
        anchor = getattr(state, "active_player", None)
    if not anchor or anchor not in raw_order:
        anchor = raw_order[0]
    ordered = apnap_order(raw_order, anchor)
    active_seats_fn = getattr(state, "active_seats", None)
    if callable(active_seats_fn):
        active_set = set(active_seats_fn())
    else:
        active_set = {
            seat for seat, ps in state.players.items()
            if getattr(ps, "in_game", True)
        }
    return tuple(seat for seat in ordered if seat in active_set)


def _top_library_card(host_or_query: Any, player: str) -> Any | None:
    """Return the top card of ``player``'s library (``library[-1]``), or ``None``."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return None
    library = player_state.zones.get("library", ())
    if not library:
        return None
    return state.cards.get(library[-1])


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in {t.lower() for t in types}


def card_mana_value(host_or_query: Any, card: Any) -> int:
    """Return the nonnegative integer mana value of ``card``."""
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping) and data.get("mana_value") is not None:
            return max(0, int(data["mana_value"]))
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("mana_value") is not None:
        return max(0, int(ann["mana_value"]))
    direct = getattr(card, "mana_value", None)
    if direct is not None:
        return max(0, int(direct))
    db = getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "mana_value", None) is not None:
                return max(0, int(rec.mana_value))
        except Exception:
            pass
    return 0


def greatest_owned_commander_mv(host_or_query: Any, player: str) -> int:
    """Return the greatest mana value of a commander owned by ``player``
    currently on the battlefield or in the command zone (0 if none).
    """
    state = _resolve_state(host_or_query)
    best = 0
    for card in state.cards.values():
        if (
            getattr(card, "owner", None) == player
            and getattr(card, "is_commander", False)
            and getattr(card, "zone", None) in ("battlefield", "command")
            and not getattr(card, "phased_out", False)
        ):
            mv = card_mana_value(host_or_query, card)
            if mv > best:
                best = mv
    return best


def _append_unique_ci(items: list[str], value: str) -> None:
    needle = value.casefold()
    if all(existing.casefold() != needle for existing in items):
        items.append(value)


def _split_type_line_display(type_line: str) -> tuple[list[str], list[str], list[str]]:
    """Split a display type line into (supertypes, card_types, subtypes) preserving case."""
    supertypes_known = {"basic", "legendary", "ongoing", "snow", "world"}
    if "—" in type_line:
        left, right = type_line.split("—", 1)
        subtypes = [tok for tok in right.strip().split() if tok]
    else:
        left = type_line
        subtypes = []
    supertypes: list[str] = []
    card_types: list[str] = []
    for tok in left.strip().split():
        if tok.casefold() in supertypes_known:
            supertypes.append(tok)
        else:
            card_types.append(tok)
    return supertypes, card_types, subtypes


def _apply_haunting_imitation_exceptions(copyable: Mapping[str, Any]) -> dict[str, Any]:
    """Apply Haunting Imitation's CR 707.9 copy exceptions:
    1/1, Spirit in addition to its other types, and has flying.
    """
    updated = copy.deepcopy(dict(copyable))
    tl_supers, tl_types, tl_subs = _split_type_line_display(str(updated.get("type_line") or ""))

    supertypes: list[str] = []
    for raw in (*tl_supers, *(updated.get("supertypes") or ())):
        _append_unique_ci(supertypes, str(raw))

    card_types: list[str] = []
    for raw in (*tl_types, *(updated.get("card_types") or ())):
        _append_unique_ci(card_types, str(raw))
    _append_unique_ci(card_types, "Creature")

    subtypes: list[str] = []
    for raw in (*tl_subs, *(updated.get("subtypes") or ())):
        _append_unique_ci(subtypes, str(raw))
    _append_unique_ci(subtypes, "Spirit")

    left = " ".join((*supertypes, *card_types))
    updated["type_line"] = f"{left} — {' '.join(subtypes)}" if subtypes else left
    if "supertypes" in updated:
        updated["supertypes"] = list(supertypes)
    if "card_types" in updated:
        updated["card_types"] = list(card_types)
    if "subtypes" in updated:
        updated["subtypes"] = list(subtypes)

    updated["power"] = "1"
    updated["toughness"] = "1"

    keywords: list[str] = [str(k) for k in (updated.get("keywords") or ())]
    _append_unique_ci(keywords, "Flying")
    updated["keywords"] = keywords

    return updated


# ---------------------------------------------------------------------------
# 1. Haunting Imitation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntingImitationIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("HauntingImitationIntent requires nonempty string fields")


def execute_haunting_imitation_intent(sink: Any, intent: HauntingImitationIntent) -> tuple[str, ...]:
    """Resolve Haunting Imitation:
    - Each player reveals the top card of their library (in APNAP order).
    - For each creature card revealed this way, create a 1/1 Spirit token copy
      with flying under the spell controller's control.
    - If no creature cards were revealed this way, return Haunting Imitation to
      its owner's hand.
    """
    from ..token_creation import create_tokens, token_copy_snapshot

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Haunting Imitation requires its current resolving stack item")

    active_player = getattr(sink.state, "active_player", None) or intent.actor
    seats = _active_seats_in_apnap_order(sink, active_player)

    revealed_entries: list[dict[str, Any]] = []
    revealed_creatures: list[tuple[str, Any]] = []

    for seat in seats:
        top_card = _top_library_card(sink, seat)
        if top_card is None:
            continue
        is_creature = _is_creature_card(sink, top_card)
        revealed_entries.append(
            {
                "player": seat,
                "card_ref": top_card.ref,
                "card_name": top_card.printed_name,
                "is_creature": is_creature,
            }
        )
        sink._log(
            seat,
            HAUNTING_IMITATION_REVEAL_EVENT,
            f"{HAUNTING_IMITATION_NAME}: {seat} revealed {top_card.printed_name} from the top of their library.",
            {
                "player": seat,
                "card_ref": top_card.ref,
                "card_name": top_card.printed_name,
                "is_creature": is_creature,
            },
        )
        if is_creature:
            revealed_creatures.append((seat, top_card))

    created_refs: list[str] = []
    returned_to_hand = False

    if revealed_creatures:
        for _owner_seat, card in revealed_creatures:
            snapshot = token_copy_snapshot(sink, card)
            chars = _apply_haunting_imitation_exceptions(snapshot["characteristics"])
            modified_snapshot = {
                "oracle_id": snapshot["oracle_id"],
                "printed_name": snapshot["printed_name"],
                "annotations": {
                    **copy.deepcopy(dict(snapshot["annotations"])),
                    "copy_overrides": copy.deepcopy(chars),
                },
                "characteristics": chars,
            }
            refs = create_tokens(
                sink,
                intent.actor,
                name="",
                quantity=1,
                copy_of=card.ref,
                copy_source_zone="battlefield",
                copy_snapshot=modified_snapshot,
                reason=intent.reason,
            )
            created_refs.extend(refs)
    else:
        spell_card = sink.state.cards.get(item.card_object_id) if item.card_object_id else None
        if (
            spell_card is not None
            and spell_card.zone == "stack"
            and not getattr(spell_card, "is_spell_copy", False)
        ):
            sink.move_card(
                spell_card.object_id,
                "hand",
                controller=spell_card.owner,
                reason=f"{HAUNTING_IMITATION_NAME}: no creature cards revealed; return to owner's hand",
            )
            returned_to_hand = True

    sink._log(
        intent.actor,
        HAUNTING_IMITATION_EVENT,
        (
            f"{HAUNTING_IMITATION_NAME}: created {len(created_refs)} Spirit token copy(s)."
            if created_refs
            else (
                f"{HAUNTING_IMITATION_NAME}: no creature cards revealed; returned to owner's hand."
                if returned_to_hand
                else f"{HAUNTING_IMITATION_NAME}: no creature cards revealed."
            )
        ),
        {
            "controller": intent.actor,
            "revealed": revealed_entries,
            "created_token_refs": list(created_refs),
            "returned_to_hand": returned_to_hand,
        },
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# 2. Imposing Grandeur
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImposingGrandeurIntent:
    actor: str
    stack_ref: str
    choosing_players: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("ImposingGrandeurIntent requires nonempty string fields")
        if any(type(p) is not str or not p for p in self.choosing_players):
            raise SemanticNodeError("ImposingGrandeurIntent choosing_players must be nonempty seat names")


def execute_imposing_grandeur_intent(sink: Any, intent: ImposingGrandeurIntent) -> tuple[str, ...]:
    """Resolve Imposing Grandeur:
    - Each player in ``intent.choosing_players`` discards their hand.
    - Then each player in ``intent.choosing_players`` draws cards equal to the
      greatest mana value of a commander they own on the battlefield or in the
      command zone.
    """
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Imposing Grandeur requires its current resolving stack item")

    discarded_counts: dict[str, int] = {}
    drawn_counts: dict[str, int] = {}

    # Step 1: all choosing players discard their hands (CR 608.2 / ruling).
    for seat in intent.choosing_players:
        ps = sink.state.players.get(seat)
        if ps is None:
            continue
        hand_ids = list(ps.zones.get("hand", ()))
        count = 0
        for oid in hand_ids:
            card = sink.state.cards.get(oid)
            if card is not None and card.zone == "hand":
                sink.move_card(
                    oid,
                    "graveyard",
                    controller=card.owner,
                    reason=f"{IMPOSING_GRANDEUR_NAME}: {seat} discards their hand",
                )
                count += 1
        discarded_counts[seat] = count

    # Step 2: all choosing players draw cards equal to greatest owned commander MV.
    for seat in intent.choosing_players:
        ps = sink.state.players.get(seat)
        if ps is None or not getattr(ps, "in_game", True):
            continue
        draw_count = greatest_owned_commander_mv(sink, seat)
        if draw_count > 0:
            sink.draw(seat, draw_count, reason=intent.reason)
        drawn_counts[seat] = draw_count

    sink._log(
        intent.actor,
        IMPOSING_GRANDEUR_EVENT,
        f"{IMPOSING_GRANDEUR_NAME}: {len(intent.choosing_players)} player(s) discarded and drew.",
        {
            "controller": intent.actor,
            "choosing_players": list(intent.choosing_players),
            "discarded_counts": discarded_counts,
            "drawn_counts": drawn_counts,
        },
    )
    return ()


# ---------------------------------------------------------------------------
# Intent registry & execution dispatch
# ---------------------------------------------------------------------------

P2_B4_03_INTENT_TYPES: tuple[type, ...] = (
    HauntingImitationIntent,
    ImposingGrandeurIntent,
)


def execute_p2_b4_03_intent(sink: Any, intent: Any) -> tuple[str, ...]:
    if isinstance(intent, HauntingImitationIntent):
        return execute_haunting_imitation_intent(sink, intent)
    if isinstance(intent, ImposingGrandeurIntent):
        return execute_imposing_grandeur_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b4-03 intent type: {type(intent).__name__}")


def bind_p2_b4_03_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_03_OPS:
        return None
    if raw_effect.get("p2_b4_03_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_03_version for op {op!r}")

    bound = dict(raw_effect)
    bound["_actor"] = item.controller
    bound["_stack_ref"] = item.ref
    source_ref = getattr(item, "source_ref", None)
    if source_ref:
        bound["_source_ref"] = source_ref
    return bound


__all__ = [
    "HAUNTING_IMITATION_CAPABILITY",
    "HAUNTING_IMITATION_EVENT",
    "HAUNTING_IMITATION_HANDLER_ID",
    "HAUNTING_IMITATION_NAME",
    "HAUNTING_IMITATION_OP",
    "HAUNTING_IMITATION_ORACLE_ID",
    "HAUNTING_IMITATION_REVEAL_EVENT",
    "HAUNTING_IMITATION_TEMPLATE_ID",
    "IMPOSING_GRANDEUR_CAPABILITY",
    "IMPOSING_GRANDEUR_EVENT",
    "IMPOSING_GRANDEUR_HANDLER_ID",
    "IMPOSING_GRANDEUR_NAME",
    "IMPOSING_GRANDEUR_OP",
    "IMPOSING_GRANDEUR_ORACLE_ID",
    "IMPOSING_GRANDEUR_TEMPLATE_ID",
    "P2_B4_03_INTENT_TYPES",
    "P2_B4_03_OPS",
    "P2_B4_03_ORACLE_IDS",
    "HauntingImitationIntent",
    "ImposingGrandeurIntent",
    "bind_p2_b4_03_effect",
    "card_mana_value",
    "execute_haunting_imitation_intent",
    "execute_imposing_grandeur_intent",
    "execute_p2_b4_03_intent",
    "greatest_owned_commander_mv",
]
