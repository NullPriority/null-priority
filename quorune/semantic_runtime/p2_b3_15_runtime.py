"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-75`` (``p2-b3-15``).

Cards covered:
1. Gilraen, Dúnedain Protector (``27e83bae-0ffe-4cc7-a6c0-cbca25f2ba4e``, LTC)
   - Node 0: ``{2}, {T}: Exile another target creature you control. You may
     return that card to the battlefield under its owner's control. If you don't,
     at the beginning of the next end step, return that card to the battlefield
     under its owner's control with a vigilance counter and a lifelink counter
     on it.``
   - Per ruling 12764: returning card is a new object; counters/auras/equipment
     on the exiled creature are gone/detached.
   - Per ruling 12765: if a token is exiled, it ceases to exist and won't return.
2. Hithlain Rope (``76dfa5c2-1ea6-4f89-9903-26998636845e``, LTC)
   - Node 0: ``This artifact can't be sacrificed.``
   - Node 1: ``{1}, {T}: Search your library for a basic land card, put it onto
     the battlefield tapped, then shuffle. The player to your right gains
     control of this artifact.``
   - Node 2: ``{2}, {T}: Draw a card. The player to your right gains control of
     this artifact.``
   - Per ruling 37541: in a two-player game, the other player is the player to
     your right.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .intents import ShuffleLibraryIntent
from .roll_d4_treasure_pass_right import player_to_right
from .zone_move_intent import ZoneMoveIntent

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
    if getattr(subject, "oracle_id", None) != HITHLAIN_ROPE_ORACLE_ID:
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

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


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
