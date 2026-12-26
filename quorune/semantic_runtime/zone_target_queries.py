"""Zone, library, targetability, sequence, roll, and integer-parse queries for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

from .state_access import resolve_state as shared_resolve_state_87928090


def zone_seat_matching_refs(
    host_or_query: Any,
    seat: str,
    *,
    in_zone_fn: Callable[[Any], bool],
    seat_fn: Callable[[Any], str],
    predicate_fn: Callable[[Any, Any], bool],
    sort: bool = False,
) -> tuple[str, ...]:
    """Return unique refs of cards in a zone for ``seat`` matching ``predicate_fn``."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for card in cards.values():
        if not in_zone_fn(card):
            continue
        if seat_fn(card) != seat:
            continue
        if predicate_fn(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in seen:
                seen.add(ref)
                refs.append(ref)
    if sort:
        refs.sort()
    return tuple(refs)


def iter_card_refs_for_seat_sorted(
    host_or_query: Any,
    seat: str,
    *,
    iter_state_cards_fn: Callable[[Any], Any],
    predicate_fn: Callable[[Any, Any, str], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs from ``iter_state_cards_fn`` matching ``predicate_fn``."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in iter_state_cards_fn(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if predicate_fn(host_or_query, card, seat):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def sorted_oid_battlefield_target_refs(
    host_or_query: Any,
    actor: str,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    kind_fn: Callable[[Any, Any], bool],
    targetable_fn: Callable[[Any, Any, str], bool],
) -> tuple[str, ...]:
    """Return refs of targetable battlefield cards ordered by sorted object id."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not on_battlefield_fn(card):
            continue
        if not kind_fn(host_or_query, card):
            continue
        if not targetable_fn(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def is_targetable_by_keywords_and_protections(
    host_or_query: Any,
    card: Any,
    actor: str | None = None,
    *,
    keywords_fn: Callable[[Any, Any], Any],
    blocked_keywords: Collection[str],
    blocked_protection_tokens: Collection[str],
    controller_fn: Callable[[Any], Any] | None = None,
    check_hexproof: bool = True,
) -> bool:
    """Return whether ``card`` can be targeted respecting shroud, optional hexproof, and protections."""
    kws = keywords_fn(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = None
    if check_hexproof and controller_fn is not None:
        controller = controller_fn(card)
        if controller != actor and "hexproof" in kws:
            return False
    for blocked_kw in blocked_keywords:
        if blocked_kw in kws:
            return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if check_hexproof and controller_fn is not None and controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & set(blocked_protection_tokens):
                return False
    return True


def top_n_library_cards(
    host_or_query: Any,
    player: str,
    count: int,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``player``'s library, top-first."""
    if count <= 0:
        return ()
    state = shared_resolve_state_87928090(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return ()
    library = tuple(player_state.zones.get("library", ()))
    if not library:
        return ()
    top_oids = list(reversed(library[-count:]))
    return tuple(card for oid in top_oids if (card := state.cards.get(oid)) is not None)


def parse_int_or_none(value: Any) -> int | None:
    """Parse ``value`` as an ``int`` (excluding ``bool``), returning ``None`` on failure."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def next_state_seq(state: Any, attr: str) -> int:
    """Increment and return a per-state integer sequence stored under ``attr``."""
    seq = int(getattr(state, attr, 0) or 0) + 1
    try:
        setattr(state, attr, seq)
    except Exception:
        pass
    return seq


def resolve_target_ref_from_effect_or_item(
    effect: Mapping[str, Any],
    item: Any,
    *,
    top_keys: Sequence[str],
    target_map_keys: Sequence[str],
    search_ctx_target_maps: bool = False,
) -> str:
    """Resolve the first non-empty target ref string from ``effect`` or ``item.context``."""
    for key in top_keys:
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in target_map_keys:
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in top_keys:
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
            if search_ctx_target_maps and isinstance(first, Mapping):
                for key in target_map_keys:
                    val = first.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
    return ""


def plan_single_d20_roll(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
    key_prefix: str,
    resolve_state_fn: Callable[[Any], Any],
    turn_sequence_fn: Callable[[Any], int],
    game_seed_fn: Callable[[Any], Any],
    plan_die_roll_fn: Callable[..., Any],
) -> Any:
    """Deterministically plan a single d20 roll occurrence keyed by ``key_prefix``."""
    state = resolve_state_fn(host_or_query)
    turn_seq = turn_sequence_fn(state)
    seed = game_seed_fn(host_or_query)
    instruction_key = f"{key_prefix}:{source_ref}:{turn_seq}:{stack_ref}"
    return plan_die_roll_fn(
        20,
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
        rolls=1,
        ignore_lowest=0,
    )


def legal_battlefield_creatures_for_relation(
    host_or_query: Any,
    controller: str,
    *,
    match_controller: bool,
    resolve_state_fn: Callable[[Any], Any],
    is_battlefield_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of battlefield creatures controlled by or not by ``controller``."""
    state = resolve_state_fn(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if ((getattr(card, "controller", None) == controller) == match_controller)
        and getattr(card, "ref", None)
        and is_battlefield_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))
