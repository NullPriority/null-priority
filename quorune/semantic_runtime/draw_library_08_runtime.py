"""Consolidated P2 Stage B runtime module: draw_library_08_runtime.

Bundles: p2_b4_15_runtime, p2_b4_23_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import plan_fixed_die_roll
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_type_line_7f5749e7 as _card_type_line
from .semantic_runtime_helpers_02 import shared_is_creature_b91ed467 as _is_creature
from .semantic_runtime_helpers_01 import shared_log_event_4de3b2dd as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_9b07a60a as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_turn_seed_e8fc1f29 as _turn_seed
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_fc903167 as _current_turn_sequence
from ..turn_history import current_turn_history_events


# === p2_b4_15_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

HURL_THROUGH_HELL_ORACLE_ID = "4254c048-7207-4ca0-bd20-ebb418d9ed1a"
HURL_THROUGH_HELL_NAME = "Hurl Through Hell"
HURL_THROUGH_HELL_CAPABILITY = (
    "spell.hurl_through_hell.exile_creature_cast_any_color_until_next_turn"
)
HURL_THROUGH_HELL_TEMPLATE_ID = "p2-b4-15-hurl-through-hell-v1"
HURL_THROUGH_HELL_OP = "p2_b4_15_hurl_through_hell"
HURL_THROUGH_HELL_HANDLER_ID = "choice.p2_b4_15.hurl_through_hell.v1"
HURL_THROUGH_HELL_EVENT = "p2.b4_15.hurl_through_hell.resolved"
HURL_THROUGH_HELL_STATS_KEY = "p2_b4_15_hurl_through_hell_permissions"

NETHERESE_PUZZLE_WARD_ORACLE_ID = "561e8ecc-1f2b-4fd4-8f92-a0acea449816"
NETHERESE_PUZZLE_WARD_NAME = "Netherese Puzzle-Ward"
NETHERESE_FOCUS_BEAM_CAPABILITY = "trigger.netherese_puzzle_ward.upkeep_roll_d4_scry"
NETHERESE_FOCUS_BEAM_TEMPLATE_ID = "p2-b4-15-netherese-puzzle-ward-focus-beam-v1"
NETHERESE_FOCUS_BEAM_OP = "p2_b4_15_netherese_focus_beam"
NETHERESE_FOCUS_BEAM_HANDLER_ID = "choice.p2_b4_15.netherese_focus_beam.v1"
NETHERESE_DIE_ROLLED_EVENT = "p2.b4_15.netherese_puzzle_ward.die_rolled"
NETHERESE_SCRY_EVENT = "p2.b4_15.netherese_puzzle_ward.scry_resolved"
NETHERESE_DIE_ROLL_ANNOTATION = "p2_b4_15_die_roll"

NETHERESE_PERFECT_ILLUMINATION_CAPABILITY = (
    "trigger.netherese_puzzle_ward.highest_natural_die_draw"
)
NETHERESE_PERFECT_ILLUMINATION_TEMPLATE_ID = (
    "p2-b4-15-netherese-puzzle-ward-perfect-illumination-v1"
)
NETHERESE_PERFECT_ILLUMINATION_OP = "p2_b4_15_netherese_perfect_illumination"
NETHERESE_PERFECT_ILLUMINATION_HANDLER_ID = (
    "choice.p2_b4_15.netherese_perfect_illumination.v1"
)
NETHERESE_PERFECT_ILLUMINATION_EVENT = (
    "p2.b4_15.netherese_puzzle_ward.perfect_illumination_resolved"
)

P2_B4_15_ORACLE_IDS: dict[str, str] = {
    HURL_THROUGH_HELL_NAME: HURL_THROUGH_HELL_ORACLE_ID,
    NETHERESE_PUZZLE_WARD_NAME: NETHERESE_PUZZLE_WARD_ORACLE_ID,
}

P2_B4_15_OPS: frozenset[str] = frozenset(
    {
        HURL_THROUGH_HELL_OP,
        NETHERESE_FOCUS_BEAM_OP,
        NETHERESE_PERFECT_ILLUMINATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _player_stats(state: Any, seat: str) -> dict[str, Any]:
    player_state = state.players.get(seat)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {seat}")
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    return stats






def _active_player_seat(state: Any) -> str:
    return str(
        getattr(state, "active_player", None)
        or getattr(state, "priority_player", None)
        or ""
    )


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield, non-phased-out creatures."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if _is_creature(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def roll_netherese_d4(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> int:
    """Return a deterministic d4 roll using ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_15:netherese:{source_ref}:t{turn_seq}:r{ordinal}"
    occurrence = plan_fixed_die_roll(
        4,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
    )
    return occurrence.single_result


def top_n_library_cards(
    host_or_query: Any,
    player: str,
    count: int,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``player``'s library, top-first."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return ()
    library = tuple(player_state.zones.get("library", ()))
    if not library:
        return ()
    top_oids = list(reversed(library[-count:]))
    return tuple(card for oid in top_oids if (card := state.cards.get(oid)) is not None)


def hurl_through_hell_permissions(
    state_or_host: Any,
    actor: str,
) -> tuple[dict[str, Any], ...]:
    """Return all recorded Hurl Through Hell exile-cast permissions for ``actor``."""
    state = _resolve_state(state_or_host)
    player_state = state.players.get(actor)
    if player_state is None:
        return ()
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    entries = stats.get(HURL_THROUGH_HELL_STATS_KEY, ())
    if not isinstance(entries, (list, tuple)):
        return ()
    return tuple(dict(entry) for entry in entries if isinstance(entry, Mapping))


def is_hurl_through_hell_permission_expired(
    state_or_host: Any,
    entry: Mapping[str, Any],
) -> bool:
    """Return whether a Hurl Through Hell permission has expired.

    "Until the end of your next turn":
    - If granted during ``actor``'s own turn at ``granted_turn_sequence``,
      it remains active through that turn and through ``actor``'s next turn.
      Once ``actor``'s next turn ends (i.e. ``turn_sequence > expires_after_turn_sequence``),
      it is expired.
    - If explicitly marked ``expired: True`` or ``active: False``, it is expired.
    """
    if entry.get("expired") is True or entry.get("active") is False:
        return True
    state = _resolve_state(state_or_host)
    current_turn = _current_turn_sequence(state)
    expires_after = entry.get("expires_after_turn_sequence")
    if isinstance(expires_after, int) and current_turn > expires_after:
        return True
    return False


def _compute_expires_after_turn_sequence(state: Any, actor: str) -> int:
    """Compute the turn_sequence at which ``actor``'s next turn ends."""
    current_turn = _current_turn_sequence(state)
    turn_order = tuple(getattr(state, "turn_order", None) or state.players.keys())
    num_players = len(turn_order)
    if num_players <= 0 or actor not in turn_order:
        return current_turn + 1
    active = _active_player_seat(state)
    if active not in turn_order:
        return current_turn + num_players
    active_idx = turn_order.index(active)
    actor_idx = turn_order.index(actor)
    if active_idx == actor_idx:
        # Granted during actor's own turn: expires at end of actor's NEXT turn.
        return current_turn + num_players
    distance = (actor_idx - active_idx) % num_players
    # Granted during another player's turn: expires at end of actor's upcoming turn.
    return current_turn + distance


def hurl_through_hell_can_cast(
    state_or_host: Any,
    actor: str,
    card_ref: str,
) -> bool:
    """Return True if ``actor`` currently has an active Hurl Through Hell permission
    to cast the exiled card identified by ``card_ref``."""
    state = _resolve_state(state_or_host)
    card = _card_by_ref(state, card_ref)
    if card is None or card.zone != "exile":
        return False
    for entry in hurl_through_hell_permissions(state, actor):
        if is_hurl_through_hell_permission_expired(state, entry):
            continue
        if (
            entry.get("exiled_object_id") == card.object_id
            or entry.get("exiled_card_ref") == card.ref
        ):
            return True
    return False


def hurl_through_hell_spend_any_color(
    state_or_host: Any,
    actor: str,
    card_ref: str,
) -> bool:
    """Return True if ``actor`` may spend mana as though it were mana of any color
    to cast the exiled card identified by ``card_ref`` via Hurl Through Hell."""
    state = _resolve_state(state_or_host)
    card = _card_by_ref(state, card_ref)
    if card is None or card.zone != "exile":
        return False
    for entry in hurl_through_hell_permissions(state, actor):
        if is_hurl_through_hell_permission_expired(state, entry):
            continue
        if (
            entry.get("exiled_object_id") == card.object_id
            or entry.get("exiled_card_ref") == card.ref
        ) and entry.get("spend_mana_as_any_color") is True:
            return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HurlThroughHellIntent:
    """Exile target creature and grant cast-with-any-color-mana until end of next turn."""

    actor: str
    source_ref: str
    target_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("HurlThroughHellIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("HurlThroughHellIntent requires a valid source_ref")
        if type(self.target_ref) is not str or not self.target_ref:
            raise SemanticNodeError("HurlThroughHellIntent requires a valid target_ref")


@dataclass(frozen=True, slots=True)
class NethereseFocusBeamIntent:
    """Roll a d4 and scry X, where X is the natural result."""

    actor: str
    source_ref: str
    roll_result: int
    sides: int
    top_refs: tuple[str, ...]
    bottom_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("NethereseFocusBeamIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("NethereseFocusBeamIntent requires a valid source_ref")
        if type(self.sides) is not int or self.sides < 2:
            raise SemanticNodeError("NethereseFocusBeamIntent sides must be an int >= 2")
        if type(self.roll_result) is not int or not (1 <= self.roll_result <= self.sides):
            raise SemanticNodeError(
                f"NethereseFocusBeamIntent roll_result must be in 1..{self.sides}"
            )
        if not isinstance(self.top_refs, tuple) or not all(
            type(r) is str and r for r in self.top_refs
        ):
            raise SemanticNodeError("NethereseFocusBeamIntent top_refs must be tuple[str, ...]")
        if not isinstance(self.bottom_refs, tuple) or not all(
            type(r) is str and r for r in self.bottom_refs
        ):
            raise SemanticNodeError(
                "NethereseFocusBeamIntent bottom_refs must be tuple[str, ...]"
            )


@dataclass(frozen=True, slots=True)
class NetheresePerfectIlluminationIntent:
    """Draw a card when the controller rolled a die's highest natural result."""

    actor: str
    source_ref: str
    sides: int
    natural_result: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError(
                "NetheresePerfectIlluminationIntent requires a valid actor"
            )
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError(
                "NetheresePerfectIlluminationIntent requires a valid source_ref"
            )
        if type(self.sides) is not int or self.sides < 2:
            raise SemanticNodeError(
                "NetheresePerfectIlluminationIntent sides must be an int >= 2"
            )
        if type(self.natural_result) is not int or not (1 <= self.natural_result <= self.sides):
            raise SemanticNodeError(
                f"NetheresePerfectIlluminationIntent natural_result must be in 1..{self.sides}"
            )


P2_B4_15_INTENT_TYPES: tuple[type, ...] = (
    HurlThroughHellIntent,
    NethereseFocusBeamIntent,
    NetheresePerfectIlluminationIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_15_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_15_OPS:
        return None
    if raw_effect.get("p2_b4_15_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_15_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_hurl_through_hell(
    sink: Any,
    intent: HurlThroughHellIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_ref)
    if target is None or target.zone != "battlefield" or getattr(target, "phased_out", False):
        details = {
            "outcome": "fizzled",
            "reason": "target_missing",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
        }
        _log_event(
            sink,
            intent.actor,
            HURL_THROUGH_HELL_EVENT,
            f"{HURL_THROUGH_HELL_NAME}: fizzled (target missing)",
            details,
        )
        return intent.actor, details

    if not _is_creature(sink, target):
        details = {
            "outcome": "fizzled",
            "reason": "target_not_creature",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
        }
        _log_event(
            sink,
            intent.actor,
            HURL_THROUGH_HELL_EVENT,
            f"{HURL_THROUGH_HELL_NAME}: fizzled (target not a creature)",
            details,
        )
        return intent.actor, details

    owner_seat = target.owner
    card_name = target.printed_name
    original_oid = target.object_id
    original_ref = target.ref

    from ..zone_transitions import ZoneTransitionOwner

    moved = ZoneTransitionOwner(sink).move_card(
        target.object_id,
        "exile",
        controller=owner_seat,
        exiling_controller=intent.actor,
        reason=HURL_THROUGH_HELL_NAME,
    )
    exiled_card = moved if moved is not None and hasattr(moved, "object_id") else (
        state.cards.get(original_oid) or _card_by_ref(sink, original_ref)
    )
    exiled_oid = getattr(exiled_card, "object_id", original_oid)
    exiled_ref = getattr(exiled_card, "ref", original_ref)

    granted_turn = _current_turn_sequence(state)
    expires_after_turn = _compute_expires_after_turn_sequence(state, intent.actor)
    granted_on_own_turn = _active_player_seat(state) == intent.actor

    permission_entry: dict[str, Any] = {
        "kind": HURL_THROUGH_HELL_STATS_KEY,
        "source_ref": intent.source_ref,
        "actor": intent.actor,
        "owner_seat": owner_seat,
        "exiled_object_id": exiled_oid,
        "exiled_card_ref": exiled_ref,
        "card_name": card_name,
        "duration": "until_end_of_next_turn",
        "granted_turn_sequence": granted_turn,
        "granted_on_own_turn": granted_on_own_turn,
        "expires_after_turn_sequence": expires_after_turn,
        "spend_mana_as_any_color": True,
        "active": True,
    }

    stats = _player_stats(state, intent.actor)
    existing = list(stats.get(HURL_THROUGH_HELL_STATS_KEY, ()))
    existing.append(permission_entry)
    stats[HURL_THROUGH_HELL_STATS_KEY] = existing

    _ensure_annotations_list(state).append(dict(permission_entry))

    details = {
        "outcome": "exiled_with_cast_permission",
        "source_ref": intent.source_ref,
        "exiled_object_id": exiled_oid,
        "exiled_card_ref": exiled_ref,
        "card_name": card_name,
        "owner_seat": owner_seat,
        "duration": "until_end_of_next_turn",
        "granted_turn_sequence": granted_turn,
        "expires_after_turn_sequence": expires_after_turn,
        "spend_mana_as_any_color": True,
    }
    _log_event(
        sink,
        intent.actor,
        HURL_THROUGH_HELL_EVENT,
        f"{HURL_THROUGH_HELL_NAME}: exiled {card_name}; {intent.actor} may cast it "
        f"spending mana as any color until the end of their next turn",
        details,
    )
    return intent.actor, details


def _execute_netherese_focus_beam(
    sink: Any,
    intent: NethereseFocusBeamIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    is_highest = intent.roll_result == intent.sides
    turn_seq = _current_turn_sequence(state)

    roll_record = {
        "kind": NETHERESE_DIE_ROLL_ANNOTATION,
        "source_ref": intent.source_ref,
        "player": intent.actor,
        "sides": intent.sides,
        "natural_result": intent.roll_result,
        "is_highest_natural": is_highest,
        "turn_sequence": turn_seq,
    }
    _ensure_annotations_list(state).append(roll_record)
    _log_event(
        sink,
        intent.actor,
        NETHERESE_DIE_ROLLED_EVENT,
        f"{NETHERESE_PUZZLE_WARD_NAME}: {intent.actor} rolled {intent.roll_result} on a d{intent.sides}"
        + (" (highest natural result!)" if is_highest else ""),
        dict(roll_record),
    )

    player_state = state.players.get(intent.actor)
    moved_to_bottom: list[str] = []
    kept_on_top: list[str] = []
    if player_state is not None:
        library = list(player_state.zones.get("library", ()))
        if library and (intent.top_refs or intent.bottom_refs):
            ref_to_oid = {
                card.ref: oid
                for oid in library
                if (card := state.cards.get(oid)) is not None
            }
            bottom_oids = [ref_to_oid[r] for r in intent.bottom_refs if r in ref_to_oid]
            top_oids = [ref_to_oid[r] for r in intent.top_refs if r in ref_to_oid]
            scry_set = set(bottom_oids) | set(top_oids)
            remaining = [oid for oid in library if oid not in scry_set]
            # library[-1] is the top of library; index 0 is the bottom.
            new_library = list(reversed(bottom_oids)) + remaining + list(reversed(top_oids))
            player_state.zones["library"] = new_library
            moved_to_bottom = list(intent.bottom_refs)
            kept_on_top = list(intent.top_refs)

    details = {
        "outcome": "scried",
        "source_ref": intent.source_ref,
        "sides": intent.sides,
        "natural_result": intent.roll_result,
        "is_highest_natural": is_highest,
        "scry_count": intent.roll_result,
        "kept_on_top": kept_on_top,
        "moved_to_bottom": moved_to_bottom,
    }
    _log_event(
        sink,
        intent.actor,
        NETHERESE_SCRY_EVENT,
        f"{NETHERESE_PUZZLE_WARD_NAME}: {intent.actor} scried {intent.roll_result} "
        f"(top={len(kept_on_top)}, bottom={len(moved_to_bottom)})",
        details,
    )
    return intent.actor, details


def _draw_one_card(sink: Any, actor: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        before = set(sink.state.players[actor].zones.get("hand", ()))
        draw_fn(actor, 1)
        after = list(sink.state.players[actor].zones.get("hand", ()))
        for oid in after:
            if oid not in before:
                card = sink.state.cards.get(oid)
                return card.ref if card is not None else oid
        return None
    player_state = sink.state.players.get(actor)
    if player_state is None:
        return None
    library = player_state.zones.get("library", ())
    if not library:
        return None
    top_oid = library[-1]
    card = sink.state.cards.get(top_oid)
    sink.move_card(top_oid, "hand", controller=actor)
    return card.ref if card is not None else top_oid


def _execute_netherese_perfect_illumination(
    sink: Any,
    intent: NetheresePerfectIlluminationIntent,
) -> tuple[str, dict[str, Any]]:
    is_highest = intent.natural_result == intent.sides
    if not is_highest:
        details = {
            "outcome": "skipped",
            "reason": "not_highest_natural",
            "source_ref": intent.source_ref,
            "sides": intent.sides,
            "natural_result": intent.natural_result,
        }
        _log_event(
            sink,
            intent.actor,
            NETHERESE_PERFECT_ILLUMINATION_EVENT,
            f"{NETHERESE_PUZZLE_WARD_NAME}: Perfect Illumination skipped "
            f"({intent.natural_result}/{intent.sides})",
            details,
        )
        return intent.actor, details

    drawn_ref = _draw_one_card(sink, intent.actor)
    details = {
        "outcome": "drew_card" if drawn_ref is not None else "empty_library",
        "source_ref": intent.source_ref,
        "sides": intent.sides,
        "natural_result": intent.natural_result,
        "drawn_card_ref": drawn_ref,
    }
    _log_event(
        sink,
        intent.actor,
        NETHERESE_PERFECT_ILLUMINATION_EVENT,
        f"{NETHERESE_PUZZLE_WARD_NAME}: Perfect Illumination triggered on "
        f"{intent.natural_result}/{intent.sides}; "
        + (f"{intent.actor} drew a card" if drawn_ref is not None else "library empty"),
        details,
    )
    return intent.actor, details


def execute_p2_b4_15_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, HurlThroughHellIntent):
        return _execute_hurl_through_hell(sink, intent)
    if isinstance(intent, NethereseFocusBeamIntent):
        return _execute_netherese_focus_beam(sink, intent)
    if isinstance(intent, NetheresePerfectIlluminationIntent):
        return _execute_netherese_perfect_illumination(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_15 intent: {type(intent).__name__}")


# === p2_b4_23_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SPECTRAL_SEARCHLIGHT_ORACLE_ID = "511b1174-8ef7-4d17-93de-01b9b81bda6a"
SPECTRAL_SEARCHLIGHT_NAME = "Spectral Searchlight"
SPECTRAL_SEARCHLIGHT_CAPABILITY = (
    "activated.spectral_searchlight.choose_player_add_any_color_mana"
)
SPECTRAL_SEARCHLIGHT_TEMPLATE_ID = "p2-b4-23-spectral-searchlight-v1"
SPECTRAL_SEARCHLIGHT_OP = "p2_b4_23_spectral_searchlight"
SPECTRAL_SEARCHLIGHT_HANDLER_ID = "choice.p2_b4_23.spectral_searchlight.v1"
SPECTRAL_SEARCHLIGHT_EVENT = "p2.b4_23.spectral_searchlight.resolved"
MANA_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")

WILLOWDUSK_ORACLE_ID = "94723d61-3e29-4180-91bc-df37c4086a66"
WILLOWDUSK_NAME = "Willowdusk, Essence Seer"
WILLOWDUSK_CAPABILITY = (
    "activated.willowdusk_essence_seer.sorcery_counters_by_max_life_delta"
)
WILLOWDUSK_TEMPLATE_ID = "p2-b4-23-willowdusk-essence-seer-v1"
WILLOWDUSK_OP = "p2_b4_23_willowdusk_essence_seer"
WILLOWDUSK_HANDLER_ID = "choice.p2_b4_23.willowdusk_essence_seer.v1"
WILLOWDUSK_EVENT = "p2.b4_23.willowdusk_essence_seer.resolved"

_MAIN_PHASE_NAMES: frozenset[str] = frozenset(
    {
        "main",
        "main1",
        "main2",
        "precombat_main",
        "postcombat_main",
    }
)

P2_B4_23_ORACLE_IDS: dict[str, str] = {
    SPECTRAL_SEARCHLIGHT_NAME: SPECTRAL_SEARCHLIGHT_ORACLE_ID,
    WILLOWDUSK_NAME: WILLOWDUSK_ORACLE_ID,
}

P2_B4_23_OPS: frozenset[str] = frozenset(
    {
        SPECTRAL_SEARCHLIGHT_OP,
        WILLOWDUSK_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------











def legal_players_in_game(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted seats of players still in the game."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", {}) or {}
    return tuple(
        sorted(
            str(seat)
            for seat, player_state in players.items()
            if bool(getattr(player_state, "in_game", True))
        )
    )


def legal_other_battlefield_creatures(
    host_or_query: Any,
    source_ref: str,
) -> tuple[str, ...]:
    """Return sorted refs of battlefield, non-phased-out creatures other than ``source_ref``."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if source_ref and card.ref == source_ref:
            continue
        if _is_creature(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def can_activate_willowdusk_sorcery_speed(
    host_or_query: Any,
    actor: str,
) -> bool:
    """Return True if ``actor`` may currently activate a sorcery-speed ability (CR 307.5)."""
    state = _resolve_state(host_or_query)
    if not actor:
        return False
    active = str(getattr(state, "active_player", "") or "")
    if active != actor:
        return False
    priority = getattr(state, "priority_player", None)
    if priority is not None and str(priority) != actor:
        return False
    step = str(getattr(state, "step", "") or "").strip().lower()
    phase = str(getattr(state, "phase", "") or "").strip().lower()
    if step not in _MAIN_PHASE_NAMES and phase not in _MAIN_PHASE_NAMES:
        return False
    stack = getattr(state, "stack", ()) or ()
    if len(stack) > 0:
        return False
    return True


def _sum_turn_life_events(state_or_host: Any, seat: str, kind: str) -> int:
    state = _resolve_state(state_or_host)
    history = getattr(state, "turn_history", None)
    if (
        history is None
        or getattr(history, "schema_version", None) != 1
        or getattr(history, "turn_sequence", None) != getattr(state, "turn_sequence", None)
    ):
        return 0
    events = current_turn_history_events(
        history,
        turn_sequence=state.turn_sequence,
        kind=kind,
    )
    total = 0
    for event in events:
        if getattr(event, "target", None) == seat:
            amount = getattr(event, "amount", 0)
            if isinstance(amount, int) and amount > 0:
                total += amount
    return total


def player_life_gained_this_turn(state_or_host: Any, seat: str) -> int:
    """Return total life gained by ``seat`` during the current turn from ``turn_history``."""
    return _sum_turn_life_events(state_or_host, seat, "player_gained_life")


def player_life_lost_this_turn(state_or_host: Any, seat: str) -> int:
    """Return total life lost by ``seat`` during the current turn from ``turn_history``."""
    return _sum_turn_life_events(state_or_host, seat, "player_lost_life")


def willowdusk_counter_amount(state_or_host: Any, seat: str) -> tuple[int, int, int]:
    """Return ``(life_gained, life_lost, max(life_gained, life_lost))`` for ``seat``."""
    gained = player_life_gained_this_turn(state_or_host, seat)
    lost = player_life_lost_this_turn(state_or_host, seat)
    return gained, lost, max(gained, lost)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SpectralSearchlightIntent:
    """Add one mana of ``chosen_color`` to ``chosen_player``'s mana pool."""

    actor: str
    source_ref: str
    chosen_player: str
    chosen_color: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("SpectralSearchlightIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("SpectralSearchlightIntent requires a valid source_ref")
        if type(self.chosen_player) is not str or not self.chosen_player:
            raise SemanticNodeError(
                "SpectralSearchlightIntent requires a valid chosen_player"
            )
        if type(self.chosen_color) is not str or self.chosen_color not in MANA_COLORS:
            raise SemanticNodeError(
                f"SpectralSearchlightIntent chosen_color must be one of {MANA_COLORS}; "
                f"got {self.chosen_color!r}"
            )


@dataclass(frozen=True, slots=True)
class WillowduskCountersIntent:
    """Put max(life gained this turn, life lost this turn) +1/+1 counters on another creature."""

    actor: str
    source_ref: str
    target_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("WillowduskCountersIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("WillowduskCountersIntent requires a valid source_ref")
        if type(self.target_ref) is not str or not self.target_ref:
            raise SemanticNodeError("WillowduskCountersIntent requires a valid target_ref")


P2_B4_23_INTENT_TYPES: tuple[type, ...] = (
    SpectralSearchlightIntent,
    WillowduskCountersIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_23_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_23_OPS:
        return None
    if raw_effect.get("p2_b4_23_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_23_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_spectral_searchlight(
    sink: Any,
    intent: SpectralSearchlightIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players.get(intent.chosen_player)
    if player_state is None or not bool(getattr(player_state, "in_game", True)):
        details = {
            "outcome": "skipped",
            "reason": "chosen_player_not_in_game",
            "source_ref": intent.source_ref,
            "chosen_player": intent.chosen_player,
            "chosen_color": intent.chosen_color,
            "mana_added": 0,
            "is_mana_ability": True,
        }
        _log_event(
            sink,
            intent.actor,
            SPECTRAL_SEARCHLIGHT_EVENT,
            f"{SPECTRAL_SEARCHLIGHT_NAME}: skipped (player {intent.chosen_player} not in game)",
            details,
        )
        return intent.actor, details

    pool = player_state.mana_pool
    pool[intent.chosen_color] = int(pool.get(intent.chosen_color, 0)) + 1

    details = {
        "outcome": "mana_added",
        "source_ref": intent.source_ref,
        "chosen_player": intent.chosen_player,
        "chosen_color": intent.chosen_color,
        "mana_added": 1,
        "mana_pool_value": int(pool[intent.chosen_color]),
        "is_mana_ability": True,
    }
    _log_event(
        sink,
        intent.actor,
        SPECTRAL_SEARCHLIGHT_EVENT,
        f"{SPECTRAL_SEARCHLIGHT_NAME}: {intent.chosen_player} added {{{intent.chosen_color}}}",
        details,
    )
    return intent.actor, details


def _execute_willowdusk_counters(
    sink: Any,
    intent: WillowduskCountersIntent,
) -> tuple[str, dict[str, Any]]:
    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or target.zone != "battlefield"
        or getattr(target, "phased_out", False)
    ):
        details = {
            "outcome": "fizzled",
            "reason": "target_missing",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "counters_added": 0,
        }
        _log_event(
            sink,
            intent.actor,
            WILLOWDUSK_EVENT,
            f"{WILLOWDUSK_NAME}: fizzled (target missing)",
            details,
        )
        return intent.actor, details

    if target.ref == intent.source_ref:
        details = {
            "outcome": "fizzled",
            "reason": "cannot_target_self",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "counters_added": 0,
        }
        _log_event(
            sink,
            intent.actor,
            WILLOWDUSK_EVENT,
            f"{WILLOWDUSK_NAME}: fizzled (cannot target itself)",
            details,
        )
        return intent.actor, details

    if not _is_creature(sink, target):
        details = {
            "outcome": "fizzled",
            "reason": "target_not_creature",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "counters_added": 0,
        }
        _log_event(
            sink,
            intent.actor,
            WILLOWDUSK_EVENT,
            f"{WILLOWDUSK_NAME}: fizzled (target not a creature)",
            details,
        )
        return intent.actor, details

    gained, lost, amount = willowdusk_counter_amount(sink, intent.actor)
    if amount > 0:
        before = int(target.counters.get("+1/+1", 0))
        target.counters["+1/+1"] = before + amount
    total_counters = int(target.counters.get("+1/+1", 0))

    details = {
        "outcome": "counters_placed" if amount > 0 else "no_life_change",
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_name": target.printed_name,
        "life_gained_this_turn": gained,
        "life_lost_this_turn": lost,
        "counters_added": amount,
        "total_plus_one_counters": total_counters,
    }
    _log_event(
        sink,
        intent.actor,
        WILLOWDUSK_EVENT,
        f"{WILLOWDUSK_NAME}: put {amount} +1/+1 counter(s) on {target.printed_name} "
        f"(gained={gained}, lost={lost})",
        details,
    )
    return intent.actor, details


def execute_p2_b4_23_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SpectralSearchlightIntent):
        return _execute_spectral_searchlight(sink, intent)
    if isinstance(intent, WillowduskCountersIntent):
        return _execute_willowdusk_counters(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_23 intent: {type(intent).__name__}")
