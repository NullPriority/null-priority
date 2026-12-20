"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-148`` (``p2-b4-28``).

Cards covered:
1. Ever After (``86be501c-6f05-4ce0-adb0-7adb135bfb93``, SOI/etc.)
   - ``Return up to two target creature cards from your graveyard to the
     battlefield. Each of those creatures is a black Zombie in addition to its
     other colors and types. Put Ever After on the bottom of its owner's
     library.``

2. Nascent Metamorph (``68f34b1c-e06b-4859-b7c0-62148341e38c``, C20/etc.)
   - ``Whenever this creature attacks or blocks, target opponent reveals cards
     from the top of their library until they reveal a creature card. This
     creature becomes a copy of that card until end of turn. Then that player
     puts all cards revealed this way on the bottom of their library in a
     random order.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

EVER_AFTER_ORACLE_ID = "86be501c-6f05-4ce0-adb0-7adb135bfb93"
EVER_AFTER_NAME = "Ever After"
EVER_AFTER_CAPABILITY = "spell.ever_after.return_two_black_zombies_self_bottom"
EVER_AFTER_TEMPLATE_ID = "p2-b4-28-ever-after-v1"
EVER_AFTER_OP = "p2_b4_28_ever_after"
EVER_AFTER_HANDLER_ID = "choice.p2_b4_28.ever_after.v1"
EVER_AFTER_EVENT = "p2.b4_28.ever_after.resolved"
EVER_AFTER_STATS_KEY = "p2_b4_28_ever_after_riders"
EVER_AFTER_ANNOTATION = "p2_b4_28_ever_after"

NASCENT_METAMORPH_ORACLE_ID = "68f34b1c-e06b-4859-b7c0-62148341e38c"
NASCENT_METAMORPH_NAME = "Nascent Metamorph"
NASCENT_METAMORPH_CAPABILITY = (
    "trigger.nascent_metamorph.attack_or_block_reveal_copy_eot"
)
NASCENT_METAMORPH_TEMPLATE_ID = "p2-b4-28-nascent-metamorph-v1"
NASCENT_METAMORPH_OP = "p2_b4_28_nascent_metamorph"
NASCENT_METAMORPH_HANDLER_ID = "choice.p2_b4_28.nascent_metamorph.v1"
NASCENT_METAMORPH_EVENT = "p2.b4_28.nascent_metamorph.resolved"
NASCENT_METAMORPH_STATS_KEY = "p2_b4_28_nascent_metamorph_riders"
NASCENT_METAMORPH_ANNOTATION = "p2_b4_28_nascent_metamorph"

P2_B4_28_ORACLE_IDS: dict[str, str] = {
    EVER_AFTER_NAME: EVER_AFTER_ORACLE_ID,
    NASCENT_METAMORPH_NAME: NASCENT_METAMORPH_ORACLE_ID,
}

P2_B4_28_OPS: frozenset[str] = frozenset(
    {
        EVER_AFTER_OP,
        NASCENT_METAMORPH_OP,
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
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    card = state.cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            return data
    db = getattr(host_or_query, "card_db", None) or getattr(host_or_query, "db", None)
    if db is not None:
        oracle_id = getattr(card, "oracle_id", None)
        if oracle_id and hasattr(db, "get"):
            try:
                rec = db.get(oracle_id)
                if rec is not None:
                    return {
                        "name": getattr(rec, "name", ""),
                        "oracle_id": getattr(rec, "oracle_id", oracle_id),
                        "type_line": getattr(rec, "type_line", ""),
                        "mana_cost": getattr(rec, "mana_cost", ""),
                        "oracle_text": getattr(rec, "oracle_text", ""),
                        "power": getattr(rec, "power", None),
                        "toughness": getattr(rec, "toughness", None),
                        "colors": tuple(getattr(rec, "colors", ()) or ()),
                    }
            except Exception:
                pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        return ann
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
    return ""


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    data = _card_data(host_or_query, card)
    raw = data.get("colors")
    if isinstance(raw, (list, tuple, set, frozenset)):
        return tuple(str(c) for c in raw if c)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw = ann.get("colors")
        if isinstance(raw, (list, tuple, set, frozenset)):
            return tuple(str(c) for c in raw if c)
    return ()


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _on_battlefield(card: Any) -> bool:
    return getattr(card, "zone", None) == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..events import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = list(entries or ())
        stats[key] = entries
    return entries


def _remove_from_all_zones(state: Any, player_id: str, card: Any) -> None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None) or {}
    obj_id = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    for zlist in zones.values():
        if isinstance(zlist, list):
            for tok in (obj_id, ref):
                while tok and tok in zlist:
                    zlist.remove(tok)


def _move_card_to_battlefield(sink: Any, card: Any, controller: str) -> Any:
    """Move ``card`` from graveyard to battlefield under ``controller``."""
    state = _resolve_state(sink)
    old_ref = str(getattr(card, "ref", "") or "")
    old_obj_id = str(getattr(card, "object_id", "") or "")
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        moved = move_fn(card.object_id, "battlefield", controller=controller)
        if moved is not None and hasattr(moved, "object_id"):
            return moved
        found = _card_by_ref(sink, old_ref) or _card_by_object_id_or_ref(sink, old_obj_id)
        if found is not None:
            return found
        return card
    owner = _card_owner(card)
    _remove_from_all_zones(state, owner, card)
    _remove_from_all_zones(state, controller, card)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if card.object_id not in bf:
            bf.append(card.object_id)
    card.zone = "battlefield"
    card.controller = controller
    return card


def _move_card_to_bottom_of_library(sink: Any, card: Any) -> bool:
    """Put ``card`` on the bottom (index -1) of its owner's library."""
    state = _resolve_state(sink)
    owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    owner_state = players.get(owner)
    if owner_state is None:
        return False
    old_ref = str(getattr(card, "ref", "") or "")
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "library", controller=owner)
        moved = _card_by_ref(sink, old_ref) or card
    else:
        _remove_from_all_zones(state, _card_controller(card), card)
        _remove_from_all_zones(state, owner, card)
        card.zone = "library"
        card.controller = owner
        moved = card
    lib = owner_state.zones.setdefault("library", [])
    obj_id = str(getattr(moved, "object_id", "") or "")
    ref = str(getattr(moved, "ref", "") or "")
    # Ensure exact bottom placement (top is index 0, bottom is index -1).
    for tok in (obj_id, ref):
        while tok and tok in lib:
            lib.remove(tok)
    if obj_id:
        lib.append(obj_id)
    elif ref:
        lib.append(ref)
    return True


def _deterministic_seed(state: Any, source_ref: str, target_opponent: str, reveal_count: int) -> int:
    cfg = getattr(state, "config", None)
    base_seed = getattr(cfg, "seed", 0)
    if not isinstance(base_seed, int):
        base_seed = 0
    turn_seq = _current_turn_sequence(state)
    events = getattr(state, "events", None)
    event_len = len(events) if isinstance(events, list) else 0
    # Deterministic integer hash independent of Python's PYTHONHASHSEED.
    acc = (base_seed * 1_000_003 + turn_seq * 97 + event_len * 31 + reveal_count * 17) & 0xFFFFFFFF
    for ch in f"{source_ref}|{target_opponent}":
        acc = ((acc * 131) + ord(ch)) & 0xFFFFFFFF
    return acc


# ---------------------------------------------------------------------------
# Queries: Ever After
# ---------------------------------------------------------------------------

def legal_ever_after_targets(host_or_query: Any, actor: str) -> tuple[Any, ...]:
    """Return creature cards currently in ``actor``'s graveyard."""
    state = _resolve_state(host_or_query)
    targets = [
        card
        for card in state.cards.values()
        if getattr(card, "zone", None) == "graveyard"
        and _card_owner(card) == actor
        and _is_creature(host_or_query, card)
    ]
    targets.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(targets)


def ever_after_riders_for_permanent(
    host_or_query: Any,
    card_ref: str,
) -> tuple[dict[str, Any], ...]:
    """Return active Ever After riders for the exact permanent matching
    ``card_ref`` (CR 400.7: matches both ``card_ref`` and ``object_id`` while
    on the battlefield).
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return ()
    obj_id = str(getattr(card, "object_id", "") or "")
    state = _resolve_state(host_or_query)
    active: list[dict[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(EVER_AFTER_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("card_ref") != card.ref:
                continue
            if entry.get("object_id") != obj_id:
                continue
            active.append(dict(entry))
    return tuple(active)


def ever_after_effective_colors(host_or_query: Any, card_ref: str) -> tuple[str, ...]:
    """Return effective colors for ``card_ref`` including Ever After's Layer 5
    black color addition.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return ()
    colors = list(_card_colors(host_or_query, card))
    riders = ever_after_riders_for_permanent(host_or_query, card_ref)
    for rider in riders:
        for c in rider.get("add_colors") or ():
            cs = str(c)
            if cs and cs not in colors:
                colors.append(cs)
    return tuple(colors)


def ever_after_effective_subtypes(host_or_query: Any, card_ref: str) -> tuple[str, ...]:
    """Return effective subtypes for ``card_ref`` including Ever After's Layer 4
    Zombie subtype addition.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return ()
    tl = _card_type_line(host_or_query, card)
    _types, subtypes, _supertypes = type_parts(tl) if tl else ((), (), ())
    out = list(subtypes)
    riders = ever_after_riders_for_permanent(host_or_query, card_ref)
    for rider in riders:
        for st in rider.get("add_subtypes") or ():
            st_lower = str(st).strip().lower()
            if st_lower and st_lower not in out:
                out.append(st_lower)
    return tuple(out)


# ---------------------------------------------------------------------------
# Queries: Nascent Metamorph
# ---------------------------------------------------------------------------

def legal_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return in-game opponent seats for ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    opps = [
        str(seat)
        for seat, pstate in players.items()
        if str(seat) != actor and bool(getattr(pstate, "in_game", True))
    ]
    opps.sort()
    return tuple(opps)


def nascent_metamorph_copy_rider(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return the most recent active Nascent Metamorph copy rider on
    ``card_ref`` (CR 400.7: matches both ``source_ref`` and ``object_id`` while
    on the battlefield for the given or current turn sequence).
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return None
    obj_id = str(getattr(card, "object_id", "") or "")
    state = _resolve_state(host_or_query)
    t_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    latest: dict[str, Any] | None = None
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(NASCENT_METAMORPH_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("source_ref") != card.ref:
                continue
            if entry.get("object_id") != obj_id:
                continue
            if entry.get("turn_sequence") != t_seq:
                continue
            latest = dict(entry)
    return latest


def clear_expired_nascent_metamorph_riders(
    state: Any,
    *,
    current_turn_sequence: int,
) -> int:
    """Remove Nascent Metamorph copy riders from earlier turns across all players."""
    removed = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(NASCENT_METAMORPH_STATS_KEY)
        if not isinstance(entries, list):
            continue
        kept = [
            e
            for e in entries
            if isinstance(e, Mapping) and e.get("turn_sequence") == current_turn_sequence
        ]
        removed += len(entries) - len(kept)
        stats[NASCENT_METAMORPH_STATS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EverAfterIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class NascentMetamorphIntent:
    actor: str
    source_ref: str
    target_opponent: str
    turn_sequence: int


P2_B4_28_INTENT_TYPES: tuple[type, ...] = (
    EverAfterIntent,
    NascentMetamorphIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_28_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_28_OPS:
        return None
    if raw_effect.get("p2_b4_28_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_28_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref

    ctx = getattr(item, "context", None) or {}
    if op == EVER_AFTER_OP:
        if "target_refs" not in bound and "target_refs" in ctx:
            bound["target_refs"] = tuple(str(r) for r in ctx["target_refs"])
    elif op == NASCENT_METAMORPH_OP:
        if "target_opponent" not in bound and "target_opponent" in ctx:
            bound["target_opponent"] = str(ctx["target_opponent"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_ever_after(
    sink: Any,
    intent: EverAfterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    returned_cards: list[Any] = []
    seen_refs: set[str] = set()

    for ref in intent.target_refs[:2]:
        if not ref or ref in seen_refs:
            continue
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "graveyard":
            continue
        if _card_owner(card) != intent.actor:
            continue
        if not _is_creature(sink, card):
            continue
        seen_refs.add(ref)
        moved = _move_card_to_battlefield(sink, card, intent.actor)
        returned_cards.append(moved)

    returned_refs = tuple(str(c.ref) for c in returned_cards)

    # Apply Layer 4 (Zombie subtype) and Layer 5 (black color) continuous effects
    # on full hosts when available.
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if returned_cards and source_card is not None:
        try:
            from ..continuous_effect_state import create_resolution_continuous_effect

            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=returned_cards,
                layer=Layer.TYPE,
                sublayer="4",
                operations=(
                    ContinuousOperation(op="add_subtype", value="Zombie"),
                ),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=returned_cards,
                layer=Layer.COLOR,
                sublayer="5",
                operations=(
                    ContinuousOperation(op="add_color", value="B"),
                ),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
        except Exception:
            # CR 400.7-aware riders below remain authoritative even on minimal hosts.
            pass

    annotations = _ensure_annotations_list(state)
    players = getattr(state, "players", None) or {}
    actor_state = players.get(intent.actor)
    for card in returned_cards:
        rider = {
            "source_ref": intent.source_ref,
            "card_ref": str(card.ref),
            "object_id": str(getattr(card, "object_id", "") or ""),
            "controller": _card_controller(card) or intent.actor,
            "granted_by": intent.actor,
            "add_colors": ["B"],
            "add_subtypes": ["Zombie"],
            "in_addition_to_other_colors_and_types": True,
            "turn_sequence": intent.turn_sequence,
        }
        if actor_state is not None:
            entries = _ensure_stats_list(actor_state, EVER_AFTER_STATS_KEY)
            entries.append(rider)
        annotations.append({"kind": EVER_AFTER_ANNOTATION, **rider})

    # Put Ever After on the bottom of its owner's library.
    put_on_bottom = False
    if source_card is not None:
        put_on_bottom = _move_card_to_bottom_of_library(sink, source_card)

    details = {
        "source_ref": intent.source_ref,
        "target_refs": intent.target_refs,
        "returned_refs": returned_refs,
        "put_on_bottom": put_on_bottom,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        EVER_AFTER_EVENT,
        f"{EVER_AFTER_NAME}: returned {len(returned_refs)} creature(s) as black Zombies; put on bottom={put_on_bottom}",
        details,
    )
    return intent.actor, details


def _execute_nascent_metamorph(
    sink: Any,
    intent: NascentMetamorphIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    opp_state = players.get(intent.target_opponent)
    revealed_cards: list[Any] = []
    copied_card: Any | None = None

    if opp_state is not None and bool(getattr(opp_state, "in_game", True)):
        lib = opp_state.zones.setdefault("library", [])
        revealed_tokens: list[str] = []
        # Reveal from the top (index 0) until a creature card is revealed.
        while lib:
            top_tok = lib.pop(0)
            revealed_tokens.append(top_tok)
            card = _card_by_object_id_or_ref(sink, str(top_tok))
            if card is None:
                continue
            revealed_cards.append(card)
            if _is_creature(sink, card):
                copied_card = card
                break

        # Put all revealed cards on the bottom of that player's library in a random order.
        if revealed_tokens:
            seed = _deterministic_seed(
                state,
                intent.source_ref,
                intent.target_opponent,
                len(revealed_tokens),
            )
            rng = random.Random(seed)
            shuffled = list(revealed_tokens)
            rng.shuffle(shuffled)
            lib.extend(shuffled)

    revealed_refs = tuple(str(c.ref) for c in revealed_cards)
    copied_ref = str(copied_card.ref) if copied_card is not None else ""
    copied_data = _card_data(sink, copied_card) if copied_card is not None else {}

    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if (
        copied_card is not None
        and source_card is not None
        and _on_battlefield(source_card)
    ):
        # Attempt Layer 1 copy effect on full hosts when available.
        try:
            from ..continuous_effect_state import create_resolution_continuous_effect

            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=(source_card,),
                layer=Layer.COPY,
                sublayer="1a",
                operations=(
                    ContinuousOperation(
                        op="copy_characteristics",
                        value=copied_ref,
                    ),
                ),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
        except Exception:
            pass

        rider = {
            "source_ref": str(source_card.ref),
            "object_id": str(getattr(source_card, "object_id", "") or ""),
            "controller": _card_controller(source_card) or intent.actor,
            "target_opponent": intent.target_opponent,
            "copied_ref": copied_ref,
            "copied_name": str(
                copied_data.get("name")
                or getattr(copied_card, "printed_name", "")
                or ""
            ),
            "copied_oracle_id": str(
                copied_data.get("oracle_id")
                or getattr(copied_card, "oracle_id", "")
                or ""
            ),
            "copied_type_line": _card_type_line(sink, copied_card),
            "copied_mana_cost": str(copied_data.get("mana_cost") or ""),
            "copied_power": copied_data.get("power"),
            "copied_toughness": copied_data.get("toughness"),
            "copied_colors": list(_card_colors(sink, copied_card)),
            "copied_oracle_text": str(copied_data.get("oracle_text") or ""),
            "until_end_of_turn": True,
            "turn_sequence": intent.turn_sequence,
        }
        actor_state = players.get(intent.actor)
        if actor_state is not None:
            entries = _ensure_stats_list(actor_state, NASCENT_METAMORPH_STATS_KEY)
            entries.append(rider)
        annotations = _ensure_annotations_list(state)
        annotations.append({"kind": NASCENT_METAMORPH_ANNOTATION, **rider})

    details = {
        "source_ref": intent.source_ref,
        "target_opponent": intent.target_opponent,
        "revealed_refs": revealed_refs,
        "revealed_count": len(revealed_refs),
        "copied_ref": copied_ref,
        "copied_name": str(copied_data.get("name") or ""),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        NASCENT_METAMORPH_EVENT,
        f"{NASCENT_METAMORPH_NAME}: revealed {len(revealed_refs)} card(s) from {intent.target_opponent}; copied={copied_ref or 'none'}",
        details,
    )
    return intent.actor, details


def execute_p2_b4_28_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, EverAfterIntent):
        return _execute_ever_after(sink, intent)
    if isinstance(intent, NascentMetamorphIntent):
        return _execute_nascent_metamorph(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_28 intent: {type(intent).__name__}")
