"""Consolidated P2 Stage B runtime module: static_control_14_runtime.

Bundles: p2_b3_15_runtime, p2_b4_16_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import card_has_semantic_capability, SemanticNodeError
from .intents import ShuffleLibraryIntent
from .roll_d4_treasure_pass_right import player_to_right
from .zone_move_intent import ZoneMoveIntent
from .semantic_runtime_helpers_02 import shared_card_by_ref_21aea180 as _card_by_ref
from ..rules.die_roll_occurrence import plan_fixed_die_roll
from ..turn_history import current_turn_history_events
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_01 import shared_card_type_line_7f5749e7 as _card_type_line
from .semantic_runtime_helpers_02 import shared_is_creature_b91ed467 as _is_creature
from .semantic_runtime_helpers_01 import shared_log_event_4de3b2dd as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_9b07a60a as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_turn_seed_e8fc1f29 as _turn_seed
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_fc903167 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_logical_incarnation_613ac2d5 as _logical_incarnation


# === p2_b3_15_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GILRAEN_ORACLE_ID = "27e83bae-0ffe-4cc7-a6c0-cbca25f2ba4e"
GILRAEN_NAME = "Gilraen, Dúnedain Protector"
GILRAEN_CAPABILITY = "activated.gilraen.exile_choose_now_or_end_step_counters"
GILRAEN_TEMPLATE_ID = "p2-b3-15-gilraen-blink-v1"
GILRAEN_BLINK_OP = "p2_b3_15_gilraen_blink"
GILRAEN_DELAYED_RETURN_OP = "p2_b3_15_gilraen_delayed_return"
GILRAEN_BLINK_HANDLER_ID = "choice.p2_b3_15.gilraen_blink.v1"
GILRAEN_DELAYED_RETURN_HANDLER_ID = "choice.p2_b3_15.gilraen_delayed_return.v1"
GILRAEN_CHOICES: tuple[str, ...] = ("return_now", "return_at_end_step")

HITHLAIN_ROPE_ORACLE_ID = "76dfa5c2-1ea6-4f89-9903-26998636845e"
HITHLAIN_ROPE_NAME = "Hithlain Rope"
HITHLAIN_ROPE_STATIC_CAPABILITY = "static.hithlain_rope.cant_be_sacrificed"
HITHLAIN_ROPE_RAMP_CAPABILITY = "activated.hithlain_rope.search_basic_land_pass_right"
HITHLAIN_ROPE_DRAW_CAPABILITY = "activated.hithlain_rope.draw_pass_right"
HITHLAIN_ROPE_STATIC_OP = "p2_b3_15_hithlain_rope_cant_sacrifice"
HITHLAIN_ROPE_RAMP_OP = "p2_b3_15_hithlain_rope_search_basic_land"
HITHLAIN_ROPE_DRAW_OP = "p2_b3_15_hithlain_rope_draw"
HITHLAIN_ROPE_RAMP_HANDLER_ID = "choice.p2_b3_15.hithlain_rope_search_basic_land.v1"
HITHLAIN_ROPE_DRAW_HANDLER_ID = "choice.p2_b3_15.hithlain_rope_draw.v1"

P2_B3_15_ORACLE_IDS: dict[str, str] = {
    GILRAEN_NAME: GILRAEN_ORACLE_ID,
    HITHLAIN_ROPE_NAME: HITHLAIN_ROPE_ORACLE_ID,
}

P2_B3_15_OPS: frozenset[str] = frozenset(
    {
        GILRAEN_BLINK_OP,
        GILRAEN_DELAYED_RETURN_OP,
        HITHLAIN_ROPE_RAMP_OP,
        HITHLAIN_ROPE_DRAW_OP,
    }
)


# ---------------------------------------------------------------------------
# Static sacrifice prohibition (Hithlain Rope)
# ---------------------------------------------------------------------------

def is_static_sacrifice_prohibited(state: Any, subject: Any) -> bool:
    """Return True iff ``subject`` has an active static 'can't be sacrificed' ability.

    Fast guard: checks battlefield, not phased out, oracle_id matches
    ``HITHLAIN_ROPE_ORACLE_ID``, and no active ``loses_all_abilities`` marker.
    """
    if subject is None:
        return False
    if getattr(subject, "zone", None) != "battlefield":
        return False
    if getattr(subject, "phased_out", False):
        return False
    if not card_has_semantic_capability(subject, HITHLAIN_ROPE_STATIC_CAPABILITY):
        return False
    annotations = getattr(subject, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("loses_all_abilities") is True:
            return False
        if annotations.get("copy_overrides") is not None:
            return False
    return True


# ---------------------------------------------------------------------------
# Basic land check (Hithlain Rope)
# ---------------------------------------------------------------------------

def is_basic_land_row(row: Any) -> bool:
    """Return True iff ``row`` is a non-token basic land card."""
    if row is None or getattr(row, "token", False):
        return False
    supertypes = {str(s).casefold() for s in (getattr(row, "supertypes", None) or ())}
    types = {str(t).casefold() for t in (getattr(row, "types", None) or ())}
    if "basic" in supertypes and "land" in types:
        return True
    type_line = str(getattr(row, "type_line", "") or "")
    if type_line:
        parsed_types, _, parsed_supertypes = type_parts(type_line)
        return (
            "basic" in {s.casefold() for s in parsed_supertypes}
            and "land" in {t.casefold() for t in parsed_types}
        )
    return False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def _return_exiled_card_under_owner(
    sink: Any,
    *,
    actor: str,
    object_id: str,
    expected_logical_object_id: str,
    expected_zone_change_counter: int,
    with_counters: bool,
    reason: str,
) -> dict[str, Any]:
    """Return the exact exiled card incarnation to the battlefield under its owner's control."""
    card = sink.state.cards.get(object_id)
    if (
        card is None
        or getattr(card, "is_token", False)
        or getattr(card, "zone", None) != "exile"
        or getattr(card, "logical_object_id", None) != expected_logical_object_id
        or getattr(card, "zone_change_counter", None) != expected_zone_change_counter
    ):
        return {"returned": False, "reason": "exiled_card_unavailable"}

    owner = card.owner
    sink.move_object_intent(
        ZoneMoveIntent(
            actor=actor,
            object_ref=card.ref,
            expected_zones=("exile",),
            destination="battlefield",
            reason=reason,
            optional_if_missing=True,
            expected_zone_change_counter=expected_zone_change_counter,
        )
    )
    moved = sink.state.cards.get(object_id)
    if moved is None or moved.zone != "battlefield":
        return {"returned": False, "reason": "entry_prevented"}

    # Ensure owner controls the returned permanent.
    if moved.controller != owner:
        sink.change_control(moved.object_id, owner, reason=reason)

    if with_counters:
        moved.counters["vigilance"] = int(moved.counters.get("vigilance", 0)) + 1
        moved.counters["lifelink"] = int(moved.counters.get("lifelink", 0)) + 1

    return {
        "returned": True,
        "object_id": moved.object_id,
        "controller": moved.controller,
        "counters": dict(moved.counters) if with_counters else {},
    }


def _pass_control_to_right(
    sink: Any,
    *,
    actor: str,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    reason: str,
) -> str | None:
    """Transfer control of Hithlain Rope (if still on battlefield) to the player to actor's right."""
    if not source_object_id:
        return None
    src_card = sink.state.cards.get(source_object_id)
    if (
        src_card is None
        or src_card.zone != "battlefield"
        or src_card.phased_out
    ):
        return None
    if source_logical_object_id and src_card.logical_object_id != source_logical_object_id:
        return None
    recipient = player_to_right(sink, actor)
    if recipient is None or recipient == src_card.controller:
        return recipient
    sink.change_control(src_card.object_id, recipient, reason=reason)
    return recipient


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GilraenBlinkIntent:
    actor: str
    target_ref: str
    expected_target_logical_id: str
    return_now: bool
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("target_ref", self.target_ref),
            ("expected_target_logical_id", self.expected_target_logical_id),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Gilraen blink intent requires nonempty {label}")
        if type(self.return_now) is not bool:
            raise SemanticNodeError("Gilraen blink intent requires bool return_now")


@dataclass(frozen=True, slots=True)
class GilraenDelayedReturnIntent:
    actor: str
    object_id: str
    expected_logical_object_id: str
    expected_zone_change_counter: int
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("object_id", self.object_id),
            ("expected_logical_object_id", self.expected_logical_object_id),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Gilraen delayed return intent requires nonempty {label}")
        if type(self.expected_zone_change_counter) is not int or self.expected_zone_change_counter < 0:
            raise SemanticNodeError("Gilraen delayed return intent requires non-negative zone_change_counter")


@dataclass(frozen=True, slots=True)
class HithlainRopeSearchLandIntent:
    actor: str
    selected_ref: str | None
    expected_logical_id: str | None
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        for label, value in (("actor", self.actor), ("reason", self.reason)):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Hithlain Rope search intent requires nonempty {label}")


@dataclass(frozen=True, slots=True)
class HithlainRopeDrawIntent:
    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        for label, value in (("actor", self.actor), ("reason", self.reason)):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Hithlain Rope draw intent requires nonempty {label}")


P2_B3_15_INTENT_TYPES: tuple[type, ...] = (
    GilraenBlinkIntent,
    GilraenDelayedReturnIntent,
    HithlainRopeSearchLandIntent,
    HithlainRopeDrawIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_15_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GilraenBlinkIntent):
        return intent.actor, _execute_gilraen_blink(sink, intent)
    if isinstance(intent, GilraenDelayedReturnIntent):
        return intent.actor, _execute_gilraen_delayed_return(sink, intent)
    if isinstance(intent, HithlainRopeSearchLandIntent):
        return intent.actor, _execute_hithlain_rope_search_land(sink, intent)
    if isinstance(intent, HithlainRopeDrawIntent):
        return intent.actor, _execute_hithlain_rope_draw(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-15 intent: {intent!r}")


def _execute_gilraen_blink(sink: Any, intent: GilraenBlinkIntent) -> dict[str, Any]:
    from ..trigger_processing import schedule_delayed_trigger

    card = _card_by_ref(sink, intent.target_ref)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.controller != intent.actor
        or card.logical_object_id != intent.expected_target_logical_id
    ):
        return {"exiled": False, "reason": "target_unavailable"}

    was_token = bool(getattr(card, "is_token", False))
    object_id = card.object_id
    pre_zcc = card.zone_change_counter

    sink.move_object_intent(
        ZoneMoveIntent(
            actor=intent.actor,
            object_ref=card.ref,
            expected_zones=("battlefield",),
            destination="exile",
            reason=intent.reason,
            optional_if_missing=True,
            expected_zone_change_counter=pre_zcc,
        )
    )

    exiled = sink.state.cards.get(object_id)
    if exiled is None or was_token or getattr(exiled, "zone", None) != "exile":
        # Tokens cease to exist (ruling 12765) or replacement moved the card elsewhere.
        return {"exiled": True, "token": was_token, "returned": False}

    exiled_logical_id = exiled.logical_object_id
    exiled_zcc = exiled.zone_change_counter

    if intent.return_now:
        res = _return_exiled_card_under_owner(
            sink,
            actor=intent.actor,
            object_id=object_id,
            expected_logical_object_id=exiled_logical_id,
            expected_zone_change_counter=exiled_zcc,
            with_counters=False,
            reason=intent.reason,
        )
        return {"exiled": True, "mode": "return_now", **res}

    schedule_delayed_trigger(
        sink,
        controller=intent.actor,
        label="Gilraen: return exiled card with vigilance and lifelink counters",
        event_kind="step.begin",
        condition={"step": "end_step"},
        stack_template={
            "label": "Gilraen, Dúnedain Protector — end step return",
            "context": {
                "dynamic_effects": [
                    {
                        "op": GILRAEN_DELAYED_RETURN_OP,
                        "p2_b3_15_version": 1,
                        "actor": intent.actor,
                        "object_id": object_id,
                        "expected_logical_object_id": exiled_logical_id,
                        "expected_zone_change_counter": exiled_zcc,
                    }
                ]
            },
        },
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
        referred_object_ids=(object_id,),
        once=True,
    )
    return {
        "exiled": True,
        "mode": "return_at_end_step",
        "object_id": object_id,
        "exiled_logical_object_id": exiled_logical_id,
        "exiled_zcc": exiled_zcc,
    }


def _execute_gilraen_delayed_return(
    sink: Any,
    intent: GilraenDelayedReturnIntent,
) -> dict[str, Any]:
    return _return_exiled_card_under_owner(
        sink,
        actor=intent.actor,
        object_id=intent.object_id,
        expected_logical_object_id=intent.expected_logical_object_id,
        expected_zone_change_counter=intent.expected_zone_change_counter,
        with_counters=True,
        reason=intent.reason,
    )


def _execute_hithlain_rope_search_land(
    sink: Any,
    intent: HithlainRopeSearchLandIntent,
) -> dict[str, Any]:
    moved_ref: str | None = None
    if intent.selected_ref is not None:
        card = _card_by_ref(sink, intent.selected_ref)
        if (
            card is not None
            and card.zone == "library"
            and card.owner == intent.actor
            and (
                intent.expected_logical_id is None
                or card.logical_object_id == intent.expected_logical_id
            )
        ):
            sink.move_object_intent(
                ZoneMoveIntent(
                    actor=intent.actor,
                    object_ref=card.ref,
                    expected_zones=("library",),
                    destination="battlefield",
                    reason=intent.reason,
                    owned_only=True,
                    optional_if_missing=True,
                    expected_zone_change_counter=card.zone_change_counter,
                )
            )
            moved = sink.state.cards.get(card.object_id)
            if moved is not None and moved.zone == "battlefield":
                moved.tapped = True
                moved_ref = moved.ref

    sink.shuffle_library_intent(
        ShuffleLibraryIntent(
            actor=intent.actor,
            player=intent.actor,
            reason=intent.reason,
        )
    )
    transferred_to = _pass_control_to_right(
        sink,
        actor=intent.actor,
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
        reason=intent.reason,
    )
    return {
        "land_put_ref": moved_ref,
        "shuffled": True,
        "transferred_to": transferred_to,
    }


def _execute_hithlain_rope_draw(
    sink: Any,
    intent: HithlainRopeDrawIntent,
) -> dict[str, Any]:
    drawn_ids = sink.draw(intent.actor, 1, reason=intent.reason)
    transferred_to = _pass_control_to_right(
        sink,
        actor=intent.actor,
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
        reason=intent.reason,
    )
    return {
        "drawn": len(drawn_ids) if drawn_ids is not None else 0,
        "transferred_to": transferred_to,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_15_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == GILRAEN_BLINK_OP:
        targets = list(getattr(item, "targets", ()) or ())
        target_ref = str(targets[0]) if targets else ""
        target_card = _card_by_ref(host, target_ref) if target_ref else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_target_ref": target_ref,
            "_target_logical_id": (
                target_card.logical_object_id if target_card is not None else ""
            ),
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": (getattr(item, "context", None) or {}).get(
                "source_logical_object_id"
            ),
        }
    if op == GILRAEN_DELAYED_RETURN_OP:
        return dict(raw_effect)
    if op in (HITHLAIN_ROPE_RAMP_OP, HITHLAIN_ROPE_DRAW_OP):
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": (getattr(item, "context", None) or {}).get(
                "source_logical_object_id"
            ),
        }
    return None


# === p2_b4_16_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RECKLESS_ENDEAVOR_ORACLE_ID = "928bf0d9-89be-462d-aeb7-74a65e95535c"
RECKLESS_ENDEAVOR_NAME = "Reckless Endeavor"
RECKLESS_ENDEAVOR_CAPABILITY = (
    "spell.reckless_endeavor.roll_two_d12_damage_creatures_treasures"
)
RECKLESS_ENDEAVOR_TEMPLATE_ID = "p2-b4-16-reckless-endeavor-v1"
RECKLESS_ENDEAVOR_OP = "p2_b4_16_reckless_endeavor"
RECKLESS_ENDEAVOR_HANDLER_ID = "choice.p2_b4_16.reckless_endeavor.v1"
RECKLESS_ENDEAVOR_DIE_ROLLED_EVENT = "p2.b4_16.reckless_endeavor.die_rolled"
RECKLESS_ENDEAVOR_EVENT = "p2.b4_16.reckless_endeavor.resolved"
RECKLESS_ENDEAVOR_ANNOTATION = "p2_b4_16_reckless_endeavor_roll"

REVIVIFY_ORACLE_ID = "55eb3c21-6834-4c62-8ab9-54b901531fed"
REVIVIFY_NAME = "Revivify"
REVIVIFY_CAPABILITY = "spell.revivify.roll_d20_return_creatures_died_this_turn"
REVIVIFY_TEMPLATE_ID = "p2-b4-16-revivify-v1"
REVIVIFY_OP = "p2_b4_16_revivify"
REVIVIFY_HANDLER_ID = "choice.p2_b4_16.revivify.v1"
REVIVIFY_DIE_ROLLED_EVENT = "p2.b4_16.revivify.die_rolled"
REVIVIFY_EVENT = "p2.b4_16.revivify.resolved"
REVIVIFY_ANNOTATION = "p2_b4_16_revivify_roll"

P2_B4_16_ORACLE_IDS: dict[str, str] = {
    RECKLESS_ENDEAVOR_NAME: RECKLESS_ENDEAVOR_ORACLE_ID,
    REVIVIFY_NAME: REVIVIFY_ORACLE_ID,
}

P2_B4_16_OPS: frozenset[str] = frozenset(
    {
        RECKLESS_ENDEAVOR_OP,
        REVIVIFY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

















def roll_reckless_endeavor_dice(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> tuple[int, int]:
    """Roll two deterministic d12 results using ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_16:reckless_endeavor:{source_ref}:t{turn_seq}:r{ordinal}"
    occurrence = plan_fixed_die_roll(
        12,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
        rolls=2,
    )
    return (occurrence.results[0], occurrence.results[1])


def roll_revivify_d20(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> int:
    """Roll a deterministic d20 using ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_16:revivify:{source_ref}:t{turn_seq}:r{ordinal}"
    occurrence = plan_fixed_die_roll(
        20,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
    )
    return occurrence.single_result


def _graveyard_from_battlefield_incarnations_this_turn(host_or_query: Any) -> frozenset[str]:
    state = _resolve_state(host_or_query)
    history = getattr(state, "turn_history", None)
    if history is None:
        return frozenset()
    turn_seq = _current_turn_sequence(state)
    eligible: set[str] = set()
    try:
        events = current_turn_history_events(
            history,
            turn_sequence=turn_seq,
            kind="card_arrived_graveyard",
        )
    except Exception:
        events = ()
    for event in events:
        event_turn = getattr(event, "turn_sequence", None)
        if event_turn is not None and event_turn != turn_seq:
            continue
        if getattr(event, "origin", None) != "battlefield":
            continue
        inc = getattr(event, "object_incarnation", None)
        if isinstance(inc, str) and inc:
            eligible.add(inc)
    return frozenset(eligible)


def revivify_eligible_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return creature cards in ``controller``'s graveyard that were put there
    from the battlefield this turn, sorted by ``object_id``."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(controller)
    if player_state is None:
        return ()
    graveyard = tuple(player_state.zones.get("graveyard", ()))
    if not graveyard:
        return ()
    eligible_ids = _graveyard_from_battlefield_incarnations_this_turn(host_or_query)
    if not eligible_ids:
        return ()
    cards: list[Any] = []
    for oid in graveyard:
        card = state.cards.get(oid)
        if card is None or card.zone != "graveyard":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        inc = _logical_incarnation(card)
        if (
            inc in eligible_ids
            or str(card.object_id) in eligible_ids
            or str(getattr(card, "ref", "")) in eligible_ids
        ):
            cards.append(card)
    return tuple(sorted(cards, key=lambda c: str(c.object_id)))


def battlefield_creatures(host_or_query: Any) -> tuple[Any, ...]:
    """Return all non-phased-out creature permanents on the battlefield, sorted by object_id."""
    state = _resolve_state(host_or_query)
    cards: list[Any] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if _is_creature(host_or_query, card):
            cards.append(card)
    return tuple(sorted(cards, key=lambda c: str(c.object_id)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RecklessEndeavorIntent:
    """Deal damage equal to the chosen d12 result to each creature, then create
    Treasure tokens equal to the other d12 result."""

    actor: str
    source_ref: str
    die_results: tuple[int, int]
    chosen_index: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("RecklessEndeavorIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("RecklessEndeavorIntent requires a valid source_ref")
        if (
            not isinstance(self.die_results, tuple)
            or len(self.die_results) != 2
            or any(type(v) is not int or not (1 <= v <= 12) for v in self.die_results)
        ):
            raise SemanticNodeError(
                f"RecklessEndeavorIntent die_results must be two ints in 1..12; got {self.die_results!r}"
            )
        if type(self.chosen_index) is not int or self.chosen_index not in (0, 1):
            raise SemanticNodeError(
                f"RecklessEndeavorIntent chosen_index must be 0 or 1; got {self.chosen_index!r}"
            )


@dataclass(frozen=True, slots=True)
class RevivifyIntent:
    """Roll a d20, add the number of eligible creature cards in controller's
    graveyard that died this turn, and return them to hand (1-14) or battlefield (15+)."""

    actor: str
    source_ref: str
    natural_roll: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("RevivifyIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("RevivifyIntent requires a valid source_ref")
        if type(self.natural_roll) is not int or not (1 <= self.natural_roll <= 20):
            raise SemanticNodeError(
                f"RevivifyIntent natural_roll must be an int in 1..20; got {self.natural_roll!r}"
            )


P2_B4_16_INTENT_TYPES: tuple[type, ...] = (
    RecklessEndeavorIntent,
    RevivifyIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_16_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_16_OPS:
        return None
    if raw_effect.get("p2_b4_16_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_16_version for {op}")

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

def _execute_reckless_endeavor(
    sink: Any,
    intent: RecklessEndeavorIntent,
) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens

    state = sink.state
    damage_amount = intent.die_results[intent.chosen_index]
    treasure_count = intent.die_results[1 - intent.chosen_index]
    turn_seq = _current_turn_sequence(state)

    roll_record: dict[str, Any] = {
        "kind": RECKLESS_ENDEAVOR_ANNOTATION,
        "source_ref": intent.source_ref,
        "player": intent.actor,
        "sides": 12,
        "die_results": list(intent.die_results),
        "chosen_index": intent.chosen_index,
        "damage_amount": damage_amount,
        "treasure_count": treasure_count,
        "turn_sequence": turn_seq,
    }
    _ensure_annotations_list(state).append(roll_record)
    _log_event(
        sink,
        intent.actor,
        RECKLESS_ENDEAVOR_DIE_ROLLED_EVENT,
        (
            f"{RECKLESS_ENDEAVOR_NAME}: {intent.actor} rolled "
            f"{intent.die_results[0]} and {intent.die_results[1]} on two d12 "
            f"(damage={damage_amount}, treasures={treasure_count})"
        ),
        dict(roll_record),
    )

    creatures = battlefield_creatures(sink)
    damaged_refs: list[str] = []
    deal_damage = getattr(sink, "deal_damage", None)
    for creature in creatures:
        dealt = False
        if callable(deal_damage):
            try:
                deal_damage(
                    source=intent.source_ref,
                    target=creature.object_id,
                    amount=damage_amount,
                    combat=False,
                    reason=RECKLESS_ENDEAVOR_NAME,
                )
                dealt = True
            except Exception:
                dealt = False
        if not dealt:
            creature.marked_damage = int(getattr(creature, "marked_damage", 0) or 0) + damage_amount
        damaged_refs.append(creature.ref)

    treasure_refs: list[str] = []
    if treasure_count > 0 and intent.actor in state.players:
        treasure_chars: dict[str, Any] = {
            "type_line": "Artifact — Treasure",
            "colors": [],
            "oracle_text": "{T}, Sacrifice this artifact: Add one mana of any color.",
        }
        refs = create_tokens(
            sink,
            intent.actor,
            name="Treasure",
            quantity=treasure_count,
            tapped=False,
            characteristics=treasure_chars,
            reason=RECKLESS_ENDEAVOR_NAME,
        )
        treasure_refs = list(refs or ())

    details: dict[str, Any] = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "die_results": list(intent.die_results),
        "chosen_index": intent.chosen_index,
        "damage_amount": damage_amount,
        "damaged_creatures": damaged_refs,
        "treasure_count": treasure_count,
        "treasure_tokens": treasure_refs,
    }
    _log_event(
        sink,
        intent.actor,
        RECKLESS_ENDEAVOR_EVENT,
        (
            f"{RECKLESS_ENDEAVOR_NAME}: dealt {damage_amount} damage to "
            f"{len(damaged_refs)} creature(s) and created {len(treasure_refs)} Treasure token(s)"
        ),
        details,
    )
    return intent.actor, details


def _execute_revivify(
    sink: Any,
    intent: RevivifyIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transitions import ZoneTransitionOwner

    state = sink.state
    eligible_cards = revivify_eligible_creatures(sink, intent.actor)
    bonus = len(eligible_cards)
    total = intent.natural_roll + bonus
    destination = "battlefield" if total >= 15 else "hand"
    turn_seq = _current_turn_sequence(state)

    roll_record: dict[str, Any] = {
        "kind": REVIVIFY_ANNOTATION,
        "source_ref": intent.source_ref,
        "player": intent.actor,
        "sides": 20,
        "natural_result": intent.natural_roll,
        "is_highest_natural": intent.natural_roll == 20,
        "died_this_turn_count": bonus,
        "total": total,
        "destination": destination,
        "turn_sequence": turn_seq,
    }
    _ensure_annotations_list(state).append(roll_record)
    _log_event(
        sink,
        intent.actor,
        REVIVIFY_DIE_ROLLED_EVENT,
        (
            f"{REVIVIFY_NAME}: {intent.actor} rolled {intent.natural_roll} on a d20 "
            f"+ {bonus} = {total} -> {destination}"
        ),
        dict(roll_record),
    )

    returned_refs: list[str] = []
    if eligible_cards:
        owner = ZoneTransitionOwner(sink)
        if destination == "battlefield":
            dest_controllers = {str(card.object_id): intent.actor for card in eligible_cards}
            changes = [(card.object_id, "battlefield") for card in eligible_cards]
            moved = owner.move_cards_simultaneously(
                changes,
                destination_controllers=dest_controllers,
                reason=REVIVIFY_NAME,
            )
            if moved:
                for card in moved:
                    returned_refs.append(getattr(card, "ref", str(card)))
            else:
                for card in eligible_cards:
                    returned_refs.append(card.ref)
        else:
            for card in eligible_cards:
                moved = owner.move_card(
                    card.object_id,
                    "hand",
                    controller=intent.actor,
                    reason=REVIVIFY_NAME,
                )
                returned_refs.append(
                    getattr(moved, "ref", card.ref) if moved is not None else card.ref
                )

    details: dict[str, Any] = {
        "outcome": f"returned_to_{destination}",
        "source_ref": intent.source_ref,
        "natural_result": intent.natural_roll,
        "is_highest_natural": intent.natural_roll == 20,
        "died_this_turn_count": bonus,
        "total": total,
        "destination": destination,
        "returned_card_refs": returned_refs,
    }
    _log_event(
        sink,
        intent.actor,
        REVIVIFY_EVENT,
        (
            f"{REVIVIFY_NAME}: rolled {intent.natural_roll} + {bonus} = {total}; "
            f"returned {len(returned_refs)} creature card(s) to {destination}"
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b4_16_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RecklessEndeavorIntent):
        return _execute_reckless_endeavor(sink, intent)
    if isinstance(intent, RevivifyIntent):
        return _execute_revivify(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_16 intent: {type(intent).__name__}")


__all__ = [
    "GILRAEN_BLINK_HANDLER_ID",
    "GILRAEN_BLINK_OP",
    "GILRAEN_CAPABILITY",
    "GILRAEN_CHOICES",
    "GILRAEN_DELAYED_RETURN_HANDLER_ID",
    "GILRAEN_DELAYED_RETURN_OP",
    "GILRAEN_NAME",
    "GILRAEN_ORACLE_ID",
    "GILRAEN_TEMPLATE_ID",
    "GilraenBlinkIntent",
    "GilraenDelayedReturnIntent",
    "HITHLAIN_ROPE_DRAW_HANDLER_ID",
    "HITHLAIN_ROPE_DRAW_OP",
    "HITHLAIN_ROPE_DRAW_CAPABILITY",
    "HITHLAIN_ROPE_NAME",
    "HITHLAIN_ROPE_ORACLE_ID",
    "HITHLAIN_ROPE_RAMP_CAPABILITY",
    "HITHLAIN_ROPE_RAMP_HANDLER_ID",
    "HITHLAIN_ROPE_RAMP_OP",
    "HITHLAIN_ROPE_STATIC_CAPABILITY",
    "HITHLAIN_ROPE_STATIC_OP",
    "HithlainRopeDrawIntent",
    "HithlainRopeSearchLandIntent",
    "P2_B3_15_INTENT_TYPES",
    "P2_B3_15_OPS",
    "P2_B3_15_ORACLE_IDS",
    "bind_p2_b3_15_effect",
    "execute_p2_b3_15_intent",
    "is_basic_land_row",
    "is_static_sacrifice_prohibited",
]
