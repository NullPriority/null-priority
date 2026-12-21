"""Runtime semantics for For the Ancestors (CMM Sliver Swarm).

Oracle text (``4caa3c55-41b3-48a3-b6a8-4d23aff7d00d``, ``{2}{G}``, Instant):
    Choose a creature type. Look at the top six cards of your library.
    You may reveal any number of cards of the chosen type from among them
    and put the revealed cards into your hand. Put the rest on the bottom
    of your library in a random order.
    Flashback {3}{G} (You may cast this card from your graveyard for its
    flashback cost. Then exile it.)

Rules notes:
- Creature type is chosen on resolution (CR 205.3m, CR 608.2).
- Looking at the top six cards is private to the resolving controller
  (CR 701.20 / hidden-information invariants); opponents do not learn
  unrevealed card identities.
- Any card of the chosen creature type may be revealed, including Creature,
  Kindred, and Tribal cards with that subtype and cards with Changeling
  (CR 205.3m, CR 702.73a).
- The rest are put on the bottom of the controller's library in a
  deterministic seeded random order (index 0 is the bottom, index -1 is
  the top).
- Flashback {3}{G} is already lowered exactly as a sibling keyword node
  (``ordinary-fixed-mana-flashback-v1``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import random
from typing import Any

from ..characteristic_evaluation import type_parts
from ..creature_subtypes import canonical_creature_subtype
from ..entity_models import Event
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_type_line_e0a3a392 as _card_type_line,
)

FOR_THE_ANCESTORS_NAME = "For the Ancestors"
FOR_THE_ANCESTORS_ORACLE_ID = "4caa3c55-41b3-48a3-b6a8-4d23aff7d00d"
FOR_THE_ANCESTORS_TEMPLATE_ID = "for-the-ancestors-choose-type-look-six-v1"
FOR_THE_ANCESTORS_OP = "for_the_ancestors_choose_and_look"
FOR_THE_ANCESTORS_HANDLER_ID = "choice.for_the_ancestors.choose_type_and_reveal.v1"
FOR_THE_ANCESTORS_CAPABILITY = (
    "spell.for_the_ancestors.choose_type_look_six_reveal_random_bottom"
)
FOR_THE_ANCESTORS_EVENT = "spell.for_the_ancestors.resolved"
FOR_THE_ANCESTORS_STATS_KEY = "for_the_ancestors_records"
FOR_THE_ANCESTORS_LOOK_COUNT = 6

FOR_THE_ANCESTORS_OPS: frozenset[str] = frozenset({FOR_THE_ANCESTORS_OP})

_CREATURE_SUBTYPE_CARRIERS: frozenset[str] = frozenset({"creature", "kindred", "tribal"})


def _effective_data(host: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            return data
    return {}


def _card_has_changeling(host: Any, card: Any) -> bool:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("changeling") is True:
        return True
    effective = _effective_data(host, card)
    keywords = effective.get("keywords")
    if keywords is None:
        keywords = getattr(card, "keywords", ())
    if isinstance(keywords, Sequence) and not isinstance(keywords, (str, bytes)):
        if any(str(k).casefold() == "changeling" for k in keywords):
            return True
    oracle = str(
        effective.get("oracle_text")
        or getattr(card, "oracle_text", "")
        or ""
    ).casefold()
    for line in oracle.splitlines():
        stripped = line.strip()
        if stripped == "changeling" or stripped.startswith("changeling ("):
            return True
    return False


def _card_type_line_str(host: Any, card: Any) -> str:
    tl = _card_type_line(host, card)
    if tl:
        return tl
    return str(getattr(card, "type_line", "") or "")


def card_matches_chosen_creature_type(host: Any, card: Any, chosen_type: str) -> bool:
    """Return True iff ``card`` has ``chosen_type`` as a creature type.

    Handles Creature, Kindred, and Tribal cards carrying the subtype as well
    as cards with Changeling (CR 205.3m, CR 702.73a).
    """
    canonical = canonical_creature_subtype(chosen_type)
    if canonical is None or card is None:
        return False
    if _card_has_changeling(host, card):
        return True
    tl = _card_type_line_str(host, card)
    if not tl:
        return False
    card_types, subtypes, _supertypes = type_parts(tl)
    lowered_types = {str(t).casefold() for t in card_types}
    # Legacy "Tribal" prints (renamed "Kindred" in CR 205.3m) may be omitted by type_parts.
    left_of_dash = tl.split("—", 1)[0].split(" - ", 1)[0].casefold().split()
    lowered_types.update(tok for tok in left_of_dash if tok in _CREATURE_SUBTYPE_CARRIERS)
    if lowered_types.isdisjoint(_CREATURE_SUBTYPE_CARRIERS):
        return False
    canonical_subtypes = {
        sub for raw in subtypes if (sub := canonical_creature_subtype(str(raw))) is not None
    }
    return canonical in canonical_subtypes


def _all_seats(host: Any, state: Any) -> list[str]:
    seats = getattr(host, "seats", None)
    if seats:
        return [str(s) for s in seats]
    players = getattr(state, "players", None) or {}
    return [str(s) for s in players.keys()]


def _active_seats(host: Any, state: Any) -> set[str]:
    active = getattr(host, "active_seats", None)
    if active is not None:
        return {str(s) for s in active}
    players = getattr(state, "players", None) or {}
    return {
        str(seat)
        for seat, pstate in players.items()
        if getattr(pstate, "in_game", True)
    }


def _card_key(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _lookup_library_card(state: Any, token: str) -> Any | None:
    cards = getattr(state, "cards", None) or {}
    direct = cards.get(token)
    if direct is not None:
        return direct
    for candidate in cards.values():
        if _card_ref(candidate) == token or _card_key(candidate) == token:
            return candidate
    return None


def _player_zones(player_state: Any) -> dict[str, list[str]]:
    zones = getattr(player_state, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        player_state.zones = zones
    zones.setdefault("library", [])
    zones.setdefault("hand", [])
    return zones


def look_at_top_cards(
    state: Any,
    host: Any,
    controller: str,
    count: int = FOR_THE_ANCESTORS_LOOK_COUNT,
) -> list[Any]:
    """Privately look at up to ``count`` cards from the top of ``controller``'s library.

    Library lists store the top card at index ``-1`` and bottom card at index ``0``.
    Returned list is ordered top-first. Only ``controller`` is added to ``known_to``;
    opponents are never granted visibility.
    """
    if count <= 0:
        return []
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return []
    zones = _player_zones(pstate)
    library = zones["library"]
    looked: list[Any] = []
    for idx in range(len(library) - 1, max(-1, len(library) - 1 - count), -1):
        card = _lookup_library_card(state, str(library[idx]))
        if card is None:
            continue
        known = list(getattr(card, "known_to", None) or ())
        if controller not in known:
            known.append(controller)
        card.known_to = known
        looked.append(card)
    return looked


def deterministic_bottom_order(
    state: Any,
    *,
    source_ref: str,
    controller: str,
    instruction_pointer: int,
    refs: Sequence[str],
) -> list[str]:
    """Return ``refs`` shuffled deterministically using game seed + source coordinates."""
    ordered = sorted(str(r) for r in refs)
    if len(ordered) <= 1:
        return ordered
    seed = getattr(state, "seed", 0)
    rng = random.Random(
        f"{seed}|{source_ref}|{instruction_pointer}|for-the-ancestors-bottom|{controller}"
    )
    rng.shuffle(ordered)
    return ordered


@dataclass(frozen=True, slots=True)
class ForTheAncestorsIntent:
    """Resolved instruction for For the Ancestors."""

    controller: str
    source_ref: str
    chosen_type: str
    reveal_refs: tuple[str, ...] = ()
    look_count: int = FOR_THE_ANCESTORS_LOOK_COUNT
    instruction_pointer: int = 0


def _empty_receipt(
    *,
    controller: str,
    source_ref: str,
    chosen_type: str,
) -> dict[str, Any]:
    return {
        "controller": controller,
        "source_ref": source_ref,
        "chosen_type": chosen_type,
        "looked_count": 0,
        "revealed_refs": [],
        "bottom_refs": [],
    }


def _mark_publicly_revealed(card: Any, all_seats: list[str]) -> None:
    card.revealed_to = list(all_seats)
    card.known_to = list(all_seats)


def _clear_visibility_on_random_bottom(card: Any) -> None:
    card.revealed_to = []
    card.known_to = []


def execute_for_the_ancestors_intent(sink: Any, intent: ForTheAncestorsIntent) -> dict[str, Any]:
    """Execute For the Ancestors: look top N privately, reveal chosen subset to hand, random bottom rest."""
    canonical_type = canonical_creature_subtype(intent.chosen_type)
    if canonical_type is None:
        raise SemanticNodeError(
            f"Invalid creature type {intent.chosen_type!r} for {FOR_THE_ANCESTORS_NAME}"
        )
    if type(intent.look_count) is not int or intent.look_count < 0:
        raise SemanticNodeError(
            f"Invalid look_count {intent.look_count!r} for {FOR_THE_ANCESTORS_NAME}"
        )

    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{FOR_THE_ANCESTORS_NAME} requires an authoritative game state")

    controller = intent.controller
    if controller not in _active_seats(sink, state):
        return _empty_receipt(
            controller=controller,
            source_ref=intent.source_ref,
            chosen_type=canonical_type,
        )

    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return _empty_receipt(
            controller=controller,
            source_ref=intent.source_ref,
            chosen_type=canonical_type,
        )

    zones = _player_zones(pstate)
    looked_cards = look_at_top_cards(state, sink, controller, count=intent.look_count)
    looked_by_ref = {_card_ref(c): c for c in looked_cards}

    # Validate chosen reveal subset: must be unique, in looked-at cards, and match chosen creature type.
    seen_reveal: set[str] = set()
    reveal_cards: list[Any] = []
    for raw_ref in intent.reveal_refs:
        ref = str(raw_ref)
        if ref in seen_reveal:
            raise SemanticNodeError(
                f"Duplicate card ref {ref!r} in reveal selection for {FOR_THE_ANCESTORS_NAME}"
            )
        card = looked_by_ref.get(ref)
        if card is None:
            raise SemanticNodeError(
                f"Card {ref!r} is not among the looked-at cards for {FOR_THE_ANCESTORS_NAME}"
            )
        if not card_matches_chosen_creature_type(sink, card, canonical_type):
            raise SemanticNodeError(
                f"Card {ref!r} is not of the chosen creature type {canonical_type!r}"
            )
        seen_reveal.add(ref)
        reveal_cards.append(card)

    all_seats = _all_seats(sink, state)
    library = zones["library"]
    hand = zones["hand"]
    moved_tokens: set[str] = set()

    # Reveal chosen cards to all players and put them into controller's hand.
    revealed_refs: list[str] = []
    for card in reveal_cards:
        _mark_publicly_revealed(card, all_seats)
        card_id = _card_key(card)
        card_ref = _card_ref(card)
        moved_tokens.add(card_id)
        moved_tokens.add(card_ref)
        card.zone = "hand"
        hand.append(card_id)
        revealed_refs.append(card_ref)

    # Bottom the remaining looked-at cards in a deterministic seeded random order.
    bottom_cards = [c for c in looked_cards if _card_ref(c) not in seen_reveal]
    bottom_by_ref = {_card_ref(c): c for c in bottom_cards}
    ordered_bottom_refs = deterministic_bottom_order(
        state,
        source_ref=intent.source_ref,
        controller=controller,
        instruction_pointer=intent.instruction_pointer,
        refs=list(bottom_by_ref.keys()),
    )

    bottom_tokens: set[str] = set()
    bottom_ids: list[str] = []
    for ref in ordered_bottom_refs:
        card = bottom_by_ref[ref]
        card_id = _card_key(card)
        bottom_tokens.add(card_id)
        bottom_tokens.add(ref)
        bottom_ids.append(card_id)
        _clear_visibility_on_random_bottom(card)

    removed = moved_tokens | bottom_tokens
    if removed:
        remaining_lib = [oid for oid in library if str(oid) not in removed]
        # Index 0 is the bottom of the library; index -1 remains the top.
        zones["library"] = bottom_ids + remaining_lib

    receipt: dict[str, Any] = {
        "controller": controller,
        "source_ref": intent.source_ref,
        "chosen_type": canonical_type,
        "looked_count": len(looked_cards),
        "revealed_refs": revealed_refs,
        "bottom_count": len(ordered_bottom_refs),
    }
    _ensure_stats_list(pstate, FOR_THE_ANCESTORS_STATS_KEY).append(dict(receipt))
    # Public event intentionally omits unrevealed card identities to preserve hidden info.
    public_msg = (
        f"{controller} chose {canonical_type} for {FOR_THE_ANCESTORS_NAME}, "
        f"looked at {len(looked_cards)} card(s), revealed {len(revealed_refs)} to hand, "
        f"and put {len(ordered_bottom_refs)} on the bottom in a random order."
    )
    _log_event(sink, controller, FOR_THE_ANCESTORS_EVENT, public_msg, receipt)
    return {
        **receipt,
        "bottom_refs": ordered_bottom_refs,
        "event_kind": Event.__name__,
    }


FOR_THE_ANCESTORS_INTENT_TYPES: tuple[type[Any], ...] = (ForTheAncestorsIntent,)


def execute_for_the_ancestors_intent_dispatch(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, ForTheAncestorsIntent):
        return execute_for_the_ancestors_intent(sink, intent)
    raise SemanticNodeError(
        f"Unsupported for_the_ancestors intent: {type(intent).__name__}"
    )


def bind_for_the_ancestors_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> tuple[ForTheAncestorsIntent, ...] | None:
    """Bind a compiled ``for_the_ancestors_choose_and_look`` effect into an intent."""
    op = str(raw_effect.get("op") or "")
    if op not in FOR_THE_ANCESTORS_OPS:
        return None
    del host
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    ctx = getattr(item, "context", None) if isinstance(getattr(item, "context", None), Mapping) else {}
    chosen_type = str(raw_effect.get("chosen_type") or ctx.get("chosen_type") or "")
    if not chosen_type:
        return ()
    raw_reveal = raw_effect.get("reveal_refs")
    if raw_reveal is None:
        raw_reveal = ctx.get("reveal_refs") or ()
    reveal_refs = tuple(str(r) for r in raw_reveal)
    look_count = int(raw_effect.get("look_count", FOR_THE_ANCESTORS_LOOK_COUNT))
    instruction_pointer = int(raw_effect.get("instruction_pointer", 0))
    return (
        ForTheAncestorsIntent(
            controller=controller,
            source_ref=source_ref,
            chosen_type=chosen_type,
            reveal_refs=reveal_refs,
            look_count=look_count,
            instruction_pointer=instruction_pointer,
        ),
    )
