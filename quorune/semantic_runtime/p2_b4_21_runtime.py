"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-141`` (``p2-b4-21``).

Cards covered:
1. Pyromancer's Goggles (``f76bcbfe-483f-4e63-8425-76feca1abf3e``)
   - ``{T}: Add {R}. When that mana is spent to cast a red instant or sorcery
     spell, copy that spell and you may choose new targets for the copy.``

2. Reconstruct History (``97fad58a-8ee4-4f01-a47a-5ddc9ed845af``)
   - ``Return up to one target artifact card, up to one target enchantment
     card, up to one target instant card, up to one target sorcery card, and
     up to one target planeswalker card from your graveyard to your hand.
     Exile Reconstruct History.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PYROMANCERS_GOGGLES_ORACLE_ID = "f76bcbfe-483f-4e63-8425-76feca1abf3e"
PYROMANCERS_GOGGLES_NAME = "Pyromancer's Goggles"
PYROMANCERS_GOGGLES_CAPABILITY = (
    "activated.pyromancers_goggles.add_r_delayed_copy_red_instant_or_sorcery"
)
PYROMANCERS_GOGGLES_TEMPLATE_ID = "p2-b4-21-pyromancers-goggles-v1"
PYROMANCERS_GOGGLES_MANA_OP = "p2_b4_21_pyromancers_goggles_mana"
PYROMANCERS_GOGGLES_COPY_OP = "p2_b4_21_pyromancers_goggles_copy"
PYROMANCERS_GOGGLES_MANA_HANDLER_ID = "choice.p2_b4_21.pyromancers_goggles_mana.v1"
PYROMANCERS_GOGGLES_COPY_HANDLER_ID = "choice.p2_b4_21.pyromancers_goggles_copy.v1"
PYROMANCERS_GOGGLES_MANA_ADDED_EVENT = "p2.b4_21.pyromancers_goggles.mana_added"
PYROMANCERS_GOGGLES_MANA_SPENT_EVENT = "p2.b4_21.pyromancers_goggles.mana_spent"
PYROMANCERS_GOGGLES_COPY_EVENT = "p2.b4_21.pyromancers_goggles.copy_resolved"
PYROMANCERS_GOGGLES_STATS_KEY = "p2_b4_21_pyromancers_goggles_mana"

RECONSTRUCT_HISTORY_ORACLE_ID = "97fad58a-8ee4-4f01-a47a-5ddc9ed845af"
RECONSTRUCT_HISTORY_NAME = "Reconstruct History"
RECONSTRUCT_HISTORY_CAPABILITY = (
    "spell.reconstruct_history.return_typed_graveyard_cards_exile_self"
)
RECONSTRUCT_HISTORY_TEMPLATE_ID = "p2-b4-21-reconstruct-history-v1"
RECONSTRUCT_HISTORY_OP = "p2_b4_21_reconstruct_history"
RECONSTRUCT_HISTORY_HANDLER_ID = "choice.p2_b4_21.reconstruct_history.v1"
RECONSTRUCT_HISTORY_EVENT = "p2.b4_21.reconstruct_history.resolved"

RECONSTRUCT_HISTORY_SLOTS: tuple[str, ...] = (
    "artifact",
    "enchantment",
    "instant",
    "sorcery",
    "planeswalker",
)

P2_B4_21_ORACLE_IDS: dict[str, str] = {
    PYROMANCERS_GOGGLES_NAME: PYROMANCERS_GOGGLES_ORACLE_ID,
    RECONSTRUCT_HISTORY_NAME: RECONSTRUCT_HISTORY_ORACLE_ID,
}

P2_B4_21_OPS: frozenset[str] = frozenset(
    {
        PYROMANCERS_GOGGLES_MANA_OP,
        PYROMANCERS_GOGGLES_COPY_OP,
        RECONSTRUCT_HISTORY_OP,
    }
)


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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(types)


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _player_stats(state: Any, seat: str) -> dict[str, Any]:
    player_state = state.players.get(seat)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {seat}")
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    return stats


def _current_turn_sequence(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0))


def _normalize_color_set(colors: Any) -> frozenset[str]:
    if not colors:
        return frozenset()
    if isinstance(colors, str):
        return frozenset({colors.strip().upper()})
    return frozenset(str(c).strip().upper() for c in colors if c is not None and str(c).strip())


def is_red_instant_or_sorcery(spell_colors: Any, spell_type_line: str) -> bool:
    """Return True iff the spell is red and is an instant or sorcery."""
    color_set = _normalize_color_set(spell_colors)
    if not (color_set & {"R", "RED"}):
        return False
    if not spell_type_line or not isinstance(spell_type_line, str):
        return False
    types, _subtypes, _supertypes = type_parts(spell_type_line)
    return bool(set(types) & {"instant", "sorcery"})


def pyromancers_goggles_mana_riders(
    state_or_host: Any,
    actor: str,
    *,
    only_unconsumed: bool = False,
) -> tuple[dict[str, Any], ...]:
    """Return recorded Pyromancer's Goggles mana riders for ``actor``."""
    state = _resolve_state(state_or_host)
    player_state = state.players.get(actor)
    if player_state is None:
        return ()
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    entries = stats.get(PYROMANCERS_GOGGLES_STATS_KEY, ())
    if not isinstance(entries, (list, tuple)):
        return ()
    out: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if only_unconsumed and entry.get("consumed") is True:
            continue
        out.append(dict(entry))
    return tuple(out)


def clear_pyromancers_goggles_mana(
    state_or_host: Any,
    actor: str | None = None,
) -> int:
    """Mark/remove unspent Pyromancer's Goggles mana riders (CR 500.4 step end)."""
    state = _resolve_state(state_or_host)
    seats = (actor,) if actor is not None else tuple(state.players.keys())
    cleared = 0
    for seat in seats:
        player_state = state.players.get(seat)
        if player_state is None:
            continue
        stats = getattr(player_state, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(PYROMANCERS_GOGGLES_STATS_KEY)
        if not isinstance(entries, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in entries:
            if isinstance(entry, Mapping) and entry.get("consumed") is not True:
                cleared += 1
            else:
                kept.append(dict(entry))
        stats[PYROMANCERS_GOGGLES_STATS_KEY] = kept
    return cleared


def _next_stack_id(state: Any, prefix: str = "stack") -> str:
    existing = {str(getattr(item, "stack_id", "")) for item in getattr(state, "stack", ())}
    idx = len(existing) + 1
    while f"{prefix}:{idx}" in existing:
        idx += 1
    return f"{prefix}:{idx}"


def _stack_item_by_ref(state: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (item for item in getattr(state, "stack", ()) if getattr(item, "ref", None) == ref),
        None,
    )


def legal_reconstruct_history_candidates(
    host_or_query: Any,
    actor: str,
) -> dict[str, tuple[str, ...]]:
    """Return mapping from each of the 5 card type slots to sorted card refs in
    ``actor``'s graveyard that have that card type."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(actor)
    result: dict[str, list[str]] = {slot: [] for slot in RECONSTRUCT_HISTORY_SLOTS}
    if player_state is None:
        return {slot: () for slot in RECONSTRUCT_HISTORY_SLOTS}
    graveyard = tuple(player_state.zones.get("graveyard", ()))
    for oid in graveyard:
        card = state.cards.get(oid)
        if card is None:
            continue
        types = _card_types(host_or_query, card)
        for slot in RECONSTRUCT_HISTORY_SLOTS:
            if slot in types:
                result[slot].append(card.ref)
    return {slot: tuple(sorted(refs)) for slot, refs in result.items()}


def spend_pyromancers_goggles_mana(
    sink: Any,
    actor: str,
    *,
    spell_ref: str,
    spell_colors: Any,
    spell_type_line: str,
    original_targets: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Consume one unspent Pyromancer's Goggles ``{R}`` mana rider for ``actor``
    when casting a spell. If the spell is a red instant or sorcery, queues a
    delayed copy trigger on ``sink.state.stack``."""
    state = sink.state
    player_state = state.players.get(actor)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {actor}")

    stats = _player_stats(state, actor)
    entries = list(stats.get(PYROMANCERS_GOGGLES_STATS_KEY, ()))
    rider_index: int | None = None
    for idx, entry in enumerate(entries):
        if isinstance(entry, Mapping) and entry.get("consumed") is not True:
            rider_index = idx
            break

    if rider_index is None:
        return {
            "outcome": "no_goggles_mana_available",
            "trigger_copy": False,
            "spell_ref": spell_ref,
        }

    rider = dict(entries[rider_index])
    rider["consumed"] = True
    rider["spent_on_spell_ref"] = spell_ref
    entries[rider_index] = rider
    stats[PYROMANCERS_GOGGLES_STATS_KEY] = entries

    mana_pool = getattr(player_state, "mana_pool", None)
    if isinstance(mana_pool, dict) and mana_pool.get("R", 0) > 0:
        mana_pool["R"] = int(mana_pool["R"]) - 1

    should_copy = is_red_instant_or_sorcery(spell_colors, spell_type_line)
    trigger_ref: str | None = None
    if should_copy:
        from ..model import StackItem

        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            trigger_seq = len(stack) + 1
            trigger_ref = f"p2_b4_21:goggles_copy_trigger:{rider.get('source_ref', '')}:{spell_ref}:{trigger_seq}"
            trigger_item = StackItem(
                ref=trigger_ref,
                stack_id=_next_stack_id(state, "p2_b4_21_goggles_trigger"),
                label=f"{PYROMANCERS_GOGGLES_NAME} delayed copy trigger",
                kind="triggered_ability",
                controller=actor,
                source_object_id=rider.get("source_object_id"),
                card_object_id=None,
                context={
                    "effects": [
                        {
                            "op": PYROMANCERS_GOGGLES_COPY_OP,
                            "p2_b4_21_version": 1,
                            "player": actor,
                            "_actor": actor,
                            "_source_ref": str(rider.get("source_ref") or ""),
                            "spell_ref": spell_ref,
                            "original_targets": list(original_targets),
                        }
                    ]
                },
            )
            stack.append(trigger_item)

    details = {
        "outcome": "copy_trigger_queued" if should_copy else "spent_no_copy",
        "trigger_copy": should_copy,
        "source_ref": rider.get("source_ref"),
        "spell_ref": spell_ref,
        "spell_type_line": spell_type_line,
        "spell_colors": sorted(_normalize_color_set(spell_colors)),
        "trigger_ref": trigger_ref,
    }
    _log_event(
        sink,
        actor,
        PYROMANCERS_GOGGLES_MANA_SPENT_EVENT,
        (
            f"{PYROMANCERS_GOGGLES_NAME}: mana spent on red instant/sorcery {spell_ref}; queued copy trigger"
            if should_copy
            else f"{PYROMANCERS_GOGGLES_NAME}: mana spent on {spell_ref} (no copy trigger)"
        ),
        details,
    )
    return details


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyromancersGogglesManaIntent:
    """Tap Pyromancer's Goggles, add {R}, and register a delayed copy trigger rider."""

    actor: str
    source_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("PyromancersGogglesManaIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("PyromancersGogglesManaIntent requires a valid source_ref")


@dataclass(frozen=True, slots=True)
class PyromancersGogglesCopyIntent:
    """Copy a red instant or sorcery spell paid with Pyromancer's Goggles mana."""

    actor: str
    source_ref: str
    spell_ref: str
    new_targets: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("PyromancersGogglesCopyIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("PyromancersGogglesCopyIntent requires a valid source_ref")
        if type(self.spell_ref) is not str or not self.spell_ref:
            raise SemanticNodeError("PyromancersGogglesCopyIntent requires a valid spell_ref")
        if not isinstance(self.new_targets, tuple) or not all(
            type(t) is str and t for t in self.new_targets
        ):
            raise SemanticNodeError(
                "PyromancersGogglesCopyIntent new_targets must be tuple[str, ...]"
            )


@dataclass(frozen=True, slots=True)
class ReconstructHistoryIntent:
    """Return up to one card of each of the five types from graveyard to hand,
    then exile Reconstruct History."""

    actor: str
    source_ref: str
    artifact_ref: str | None = None
    enchantment_ref: str | None = None
    instant_ref: str | None = None
    sorcery_ref: str | None = None
    planeswalker_ref: str | None = None

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("ReconstructHistoryIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("ReconstructHistoryIntent requires a valid source_ref")
        for slot in RECONSTRUCT_HISTORY_SLOTS:
            val = getattr(self, f"{slot}_ref")
            if val is not None and (type(val) is not str or not val):
                raise SemanticNodeError(
                    f"ReconstructHistoryIntent {slot}_ref must be a non-empty str or None"
                )

    def slot_targets(self) -> tuple[tuple[str, str], ...]:
        out: list[tuple[str, str]] = []
        for slot in RECONSTRUCT_HISTORY_SLOTS:
            val = getattr(self, f"{slot}_ref")
            if val is not None:
                out.append((slot, val))
        return tuple(out)


P2_B4_21_INTENT_TYPES: tuple[type, ...] = (
    PyromancersGogglesManaIntent,
    PyromancersGogglesCopyIntent,
    ReconstructHistoryIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_21_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_21_OPS:
        return None
    if raw_effect.get("p2_b4_21_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_21_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            raw_effect.get("_source_ref")
            or getattr(item, "source_ref", None)
            or getattr(item, "ref", "")
            or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_pyromancers_goggles_mana(
    sink: Any,
    intent: PyromancersGogglesManaIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    source = _card_by_ref(sink, intent.source_ref)
    if source is not None:
        if getattr(source, "zone", None) != "battlefield" or getattr(source, "phased_out", False):
            details = {
                "outcome": "fizzled",
                "reason": "source_not_on_battlefield",
                "source_ref": intent.source_ref,
            }
            _log_event(
                sink,
                intent.actor,
                PYROMANCERS_GOGGLES_MANA_ADDED_EVENT,
                f"{PYROMANCERS_GOGGLES_NAME}: activation failed (not on battlefield)",
                details,
            )
            return intent.actor, details
        if getattr(source, "tapped", False):
            details = {
                "outcome": "fizzled",
                "reason": "source_already_tapped",
                "source_ref": intent.source_ref,
            }
            _log_event(
                sink,
                intent.actor,
                PYROMANCERS_GOGGLES_MANA_ADDED_EVENT,
                f"{PYROMANCERS_GOGGLES_NAME}: activation failed (already tapped)",
                details,
            )
            return intent.actor, details
        source.tapped = True

    player_state = state.players.get(intent.actor)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {intent.actor}")
    mana_pool = getattr(player_state, "mana_pool", None)
    if isinstance(mana_pool, dict):
        mana_pool["R"] = int(mana_pool.get("R", 0)) + 1

    rider: dict[str, Any] = {
        "kind": PYROMANCERS_GOGGLES_STATS_KEY,
        "source_ref": intent.source_ref,
        "source_object_id": getattr(source, "object_id", None) if source is not None else None,
        "actor": intent.actor,
        "mana_color": "R",
        "amount": 1,
        "consumed": False,
        "turn_sequence": _current_turn_sequence(state),
    }
    stats = _player_stats(state, intent.actor)
    entries = list(stats.get(PYROMANCERS_GOGGLES_STATS_KEY, ()))
    entries.append(rider)
    stats[PYROMANCERS_GOGGLES_STATS_KEY] = entries
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        "outcome": "mana_added",
        "source_ref": intent.source_ref,
        "mana_color": "R",
        "amount": 1,
        "rider_count": sum(1 for e in entries if isinstance(e, Mapping) and e.get("consumed") is not True),
    }
    _log_event(
        sink,
        intent.actor,
        PYROMANCERS_GOGGLES_MANA_ADDED_EVENT,
        f"{PYROMANCERS_GOGGLES_NAME}: tapped to add {{R}} with delayed copy trigger",
        details,
    )
    return intent.actor, details


def _execute_pyromancers_goggles_copy(
    sink: Any,
    intent: PyromancersGogglesCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    original = _stack_item_by_ref(state, intent.spell_ref)
    if original is None:
        details = {
            "outcome": "fizzled",
            "reason": "spell_no_longer_on_stack",
            "source_ref": intent.source_ref,
            "spell_ref": intent.spell_ref,
        }
        _log_event(
            sink,
            intent.actor,
            PYROMANCERS_GOGGLES_COPY_EVENT,
            f"{PYROMANCERS_GOGGLES_NAME}: copy fizzled (original spell no longer on stack)",
            details,
        )
        return intent.actor, details

    from ..model import StackItem

    orig_context = dict(getattr(original, "context", None) or {})
    chosen_targets = list(intent.new_targets) if intent.new_targets else list(orig_context.get("targets", ()))
    copy_context = dict(orig_context)
    copy_context["is_copy"] = True
    copy_context["copy_of_ref"] = original.ref
    copy_context["copied_by"] = PYROMANCERS_GOGGLES_NAME
    if chosen_targets:
        copy_context["targets"] = chosen_targets

    copy_ref = f"copy:{original.ref}:{len(state.stack) + 1}"
    copy_item = StackItem(
        ref=copy_ref,
        stack_id=_next_stack_id(state, "p2_b4_21_copy"),
        label=f"{original.label} (copy)",
        kind="spell_copy",
        controller=intent.actor,
        source_object_id=getattr(original, "source_object_id", None),
        card_object_id=None,
        context=copy_context,
    )
    state.stack.append(copy_item)

    details = {
        "outcome": "copied",
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "copy_ref": copy_ref,
        "copy_label": copy_item.label,
        "chosen_targets": chosen_targets,
        "chose_new_targets": bool(intent.new_targets),
    }
    _ensure_annotations_list(state).append(dict(details))
    _log_event(
        sink,
        intent.actor,
        PYROMANCERS_GOGGLES_COPY_EVENT,
        f"{PYROMANCERS_GOGGLES_NAME}: copied {original.label} as {copy_ref}",
        details,
    )
    return intent.actor, details


def _execute_reconstruct_history(
    sink: Any,
    intent: ReconstructHistoryIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players.get(intent.actor)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {intent.actor}")

    graveyard_set = set(player_state.zones.get("graveyard", ()))
    returned_refs: list[str] = []
    returned_by_slot: dict[str, str] = {}
    skipped_refs: list[str] = []
    seen_oids: set[str] = set()
    to_move: list[tuple[str, str, str]] = []

    for slot, ref in intent.slot_targets():
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or card.object_id not in graveyard_set
            or card.object_id in seen_oids
            or slot not in _card_types(sink, card)
        ):
            skipped_refs.append(ref)
            continue
        seen_oids.add(card.object_id)
        to_move.append((slot, card.object_id, card.ref))

    if to_move:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        oids = tuple(oid for _slot, oid, _ref in to_move)
        dest_controllers = {oid: intent.actor for oid in oids}
        move_sim = getattr(owner, "move_cards_simultaneously", None)
        if callable(move_sim):
            changes = tuple((oid, "hand") for oid in oids)
            move_sim(
                changes,
                destination_controllers=dest_controllers,
                reason=RECONSTRUCT_HISTORY_NAME,
            )
        else:
            for _slot, oid, _ref in to_move:
                owner.move_card(
                    oid,
                    "hand",
                    controller=intent.actor,
                    reason=RECONSTRUCT_HISTORY_NAME,
                )
        for slot, _oid, ref in to_move:
            returned_refs.append(ref)
            returned_by_slot[slot] = ref

    # Always exile Reconstruct History on resolution.
    exiled_self = False
    exiled_self_ref: str | None = None
    self_card = _card_by_ref(sink, intent.source_ref)
    if self_card is not None and self_card.zone != "exile":
        from ..zone_transitions import ZoneTransitionOwner

        moved = ZoneTransitionOwner(sink).move_card(
            self_card.object_id,
            "exile",
            controller=self_card.owner,
            exiling_controller=intent.actor,
            reason=RECONSTRUCT_HISTORY_NAME,
        )
        exiled_self = True
        exiled_self_ref = getattr(moved, "ref", self_card.ref)

    details = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "returned_refs": returned_refs,
        "returned_by_slot": returned_by_slot,
        "skipped_refs": skipped_refs,
        "exiled_self": exiled_self,
        "exiled_self_ref": exiled_self_ref,
    }
    _log_event(
        sink,
        intent.actor,
        RECONSTRUCT_HISTORY_EVENT,
        f"{RECONSTRUCT_HISTORY_NAME}: returned {len(returned_refs)} card(s) to hand"
        + (" and exiled itself" if exiled_self else ""),
        details,
    )
    return intent.actor, details


def execute_p2_b4_21_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PyromancersGogglesManaIntent):
        return _execute_pyromancers_goggles_mana(sink, intent)
    if isinstance(intent, PyromancersGogglesCopyIntent):
        return _execute_pyromancers_goggles_copy(sink, intent)
    if isinstance(intent, ReconstructHistoryIntent):
        return _execute_reconstruct_history(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_21 intent: {type(intent).__name__}")
