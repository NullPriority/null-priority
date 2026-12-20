"""Consolidated P2 Stage B runtime module: damage_removal_03_runtime.

Bundles: p2_b4_44_runtime, p2_b5_01_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_bd992ab6 as _ensure_annotations_list
from .semantic_runtime_helpers_03 import shared_log_event_70ad093b as _log_event
from .semantic_runtime_helpers_02 import shared_in_graveyard_4c762151 as _in_graveyard
from .semantic_runtime_helpers_03 import shared_is_land_card_8c729111 as _is_land_card


# === p2_b4_44_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AWAKEN_SKY_TYRANT_ORACLE_ID = "0607b289-74a6-4f3a-b15c-a639244873b6"
AWAKEN_SKY_TYRANT_NAME = "Awaken the Sky Tyrant"
AWAKEN_SKY_TYRANT_CAPABILITY = (
    "trigger.damage_to_you.sacrifice_for_dragon_token"
)
AWAKEN_SKY_TYRANT_TEMPLATE_ID = "p2-b4-44-awaken-sky-tyrant-v1"
AWAKEN_SKY_TYRANT_OP = "p2_b4_44_awaken_sky_tyrant"
AWAKEN_SKY_TYRANT_HANDLER_ID = "choice.p2_b4_44.awaken_sky_tyrant.v1"
AWAKEN_SKY_TYRANT_EVENT = "p2.b4_44.awaken_sky_tyrant.resolved"
AWAKEN_SKY_TYRANT_NO_SAC_EVENT = "p2.b4_44.awaken_sky_tyrant.no_sacrifice"
AWAKEN_SKY_TYRANT_STATS_KEY = "p2_b4_44_awaken_sky_tyrant_records"
AWAKEN_SKY_TYRANT_TOKEN_ANNOTATION = "p2_b4_44_dragon_token"

BIOMANTIC_MASTERY_ORACLE_ID = "c302d64b-8026-401a-a8dd-52cf01160046"
BIOMANTIC_MASTERY_NAME = "Biomantic Mastery"
BIOMANTIC_MASTERY_CAPABILITY = (
    "spell.draw_for_two_distinct_target_players_creatures"
)
BIOMANTIC_MASTERY_TEMPLATE_ID = "p2-b4-44-biomantic-mastery-v1"
BIOMANTIC_MASTERY_OP = "p2_b4_44_biomantic_mastery"
BIOMANTIC_MASTERY_HANDLER_ID = "choice.p2_b4_44.biomantic_mastery.v1"
BIOMANTIC_MASTERY_EVENT = "p2.b4_44.biomantic_mastery.resolved"
BIOMANTIC_MASTERY_FIZZLE_EVENT = "p2.b4_44.biomantic_mastery.fizzled"
BIOMANTIC_MASTERY_STATS_KEY = "p2_b4_44_biomantic_mastery_records"

P2_B4_44_ORACLE_IDS: dict[str, str] = {
    AWAKEN_SKY_TYRANT_NAME: AWAKEN_SKY_TYRANT_ORACLE_ID,
    BIOMANTIC_MASTERY_NAME: BIOMANTIC_MASTERY_ORACLE_ID,
}

P2_B4_44_OPS: frozenset[str] = frozenset(
    {
        AWAKEN_SKY_TYRANT_OP,
        BIOMANTIC_MASTERY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





















def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if not _on_battlefield(card):
        return False
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in types:
            return True
    return False








def _next_token_object_id(state: Any, prefix: str = "sky_tyrant_dragon") -> str:
    cards = getattr(state, "cards", None) or {}
    seq = len(cards) + 1
    while f"{prefix}_{seq}" in cards:
        seq += 1
    return f"{prefix}_{seq}"


def _sacrifice_card_safe(sink: Any, card: Any, *, controller: str) -> bool:
    """Move ``card`` from battlefield to owner's graveyard using ZoneTransitionOwner."""
    if not _on_battlefield(card):
        return False
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=controller)
        return not _on_battlefield(card)
    except Exception:
        pass
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(controller)
    if ctrl_state is not None:
        zones = getattr(ctrl_state, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list):
                bf[:] = [
                    x
                    for x in bf
                    if x != object_id and x != getattr(card, "ref", None)
                ]
    owner_state = players.get(card_owner)
    if owner_state is not None:
        zones = getattr(owner_state, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list):
                bf[:] = [
                    x
                    for x in bf
                    if x != object_id and x != getattr(card, "ref", None)
                ]
            gy = zones.get("graveyard")
            if isinstance(gy, list) and object_id not in gy:
                gy.append(object_id)
    card.zone = "graveyard"
    card.tapped = False
    return True


def _draw_one_card(sink: Any, seat: str) -> str | None:
    """Draw a single card for ``seat``, returning its object_id or None if library is empty."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, dict):
            stats["empty_library_draw_attempted"] = True
        return None

    top_id = library.pop(0)
    card = (getattr(state, "cards", None) or {}).get(top_id)
    if card is not None:
        try:
            from ..zone_transitions import ZoneTransitionOwner

            owner = ZoneTransitionOwner(sink)
            # Put card back briefly so ZoneTransitionOwner handles removal cleanly.
            library.insert(0, top_id)
            owner.move_card(top_id, "hand", controller=seat)
            return str(top_id)
        except Exception:
            if top_id in library:
                library.remove(top_id)
            card.zone = "hand"
            card.controller = seat
    hand = zones.get("hand")
    if isinstance(hand, list) and top_id not in hand:
        hand.append(top_id)
    return str(top_id)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def should_trigger_awaken_sky_tyrant(
    host_or_query: Any,
    *,
    enchantment_ref_or_id: str,
    damage_source_controller: str,
    damaged_player: str,
    amount: int = 1,
) -> bool:
    """Return True if damage dealt satisfies Awaken the Sky Tyrant's trigger condition."""
    if amount <= 0:
        return False
    card = _card_by_object_id_or_ref(host_or_query, enchantment_ref_or_id)
    if card is None or not _on_battlefield(card):
        return False
    controller = _card_controller(card)
    if not controller or damaged_player != controller:
        return False
    if not damage_source_controller or damage_source_controller == controller:
        return False
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if damage_source_controller in players:
        src_pstate = players[damage_source_controller]
        if not getattr(src_pstate, "in_game", True):
            return False
    return True


def legal_biomantic_mastery_players(
    host_or_query: Any,
    *,
    active_seat: str | None = None,
) -> tuple[str, ...]:
    """Return legal target players (``in_game``) in APNAP order."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    anchor = active_seat if active_seat in turn_order else turn_order[0]
    ordered = apnap_order(turn_order, anchor)
    return tuple(
        seat
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def count_creatures_controlled_by(host_or_query: Any, seat: str) -> int:
    """Count creatures currently on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return sum(
        1
        for card in cards.values()
        if _is_creature_on_battlefield(host_or_query, card)
        and _card_controller(card) == seat
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AwakenSkyTyrantIntent:
    actor: str
    source_ref: str
    source_object_id: str
    damage_source_ref: str | None
    damage_source_controller: str | None
    damage_amount: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class BiomanticMasteryIntent:
    actor: str
    source_ref: str
    first_target_player: str | None
    second_target_player: str | None
    turn_sequence: int


P2_B4_44_INTENT_TYPES = (
    AwakenSkyTyrantIntent,
    BiomanticMasteryIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_44_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_44_OPS:
        return None
    if raw_effect.get("p2_b4_44_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_44_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    elif source_ref and not source_oid:
        card = _card_by_ref(host, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == AWAKEN_SKY_TYRANT_OP:
            for key in (
                "damage_source_ref",
                "damage_source_controller",
                "damage_amount",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == BIOMANTIC_MASTERY_OP:
            for key in ("first_target_player", "second_target_player"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_awaken_sky_tyrant(
    sink: Any,
    intent: AwakenSkyTyrantIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(
        sink, intent.source_object_id or intent.source_ref
    )
    controller = intent.actor

    # CR 400.7: must still be the exact same object on the battlefield.
    if (
        card is None
        or not _on_battlefield(card)
        or (
            intent.source_object_id
            and str(getattr(card, "object_id", "") or "") != intent.source_object_id
        )
    ):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "sacrificed": False,
            "token_created": False,
            "reason": "source_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            AWAKEN_SKY_TYRANT_NO_SAC_EVENT,
            f"{AWAKEN_SKY_TYRANT_NAME}: not on battlefield at resolution; no Dragon token created",
            details,
        )
        return controller, details

    controller = _card_controller(card) or intent.actor
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")

    sacrificed = _sacrifice_card_safe(sink, card, controller=controller)
    if not sacrificed:
        details = {
            "source_ref": card_ref,
            "source_object_id": card_oid,
            "sacrificed": False,
            "token_created": False,
            "reason": "sacrifice_failed",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            AWAKEN_SKY_TYRANT_NO_SAC_EVENT,
            f"{AWAKEN_SKY_TYRANT_NAME}: could not be sacrificed; no Dragon token created",
            details,
        )
        return controller, details

    # "If you do, create a 5/5 red Dragon creature token with flying."
    token_oid = _next_token_object_id(state)
    token_ref = f"token:{token_oid}"
    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=AWAKEN_SKY_TYRANT_ORACLE_ID,
        printed_name="Dragon",
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "kind": AWAKEN_SKY_TYRANT_TOKEN_ANNOTATION,
            "type_line": "Token Creature — Dragon",
            "power": 5,
            "toughness": 5,
            "colors": ["R"],
            "keywords": ["flying"],
            "created_by_source_ref": card_ref,
            "created_by_source_object_id": card_oid,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    token.is_token = True
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[token_oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller) or players.get(intent.actor)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list) and token_oid not in bf:
                bf.append(token_oid)

    record = {
        "source_ref": card_ref,
        "source_object_id": card_oid,
        "controller": controller,
        "damage_source_ref": intent.damage_source_ref,
        "damage_source_controller": intent.damage_source_controller,
        "damage_amount": int(intent.damage_amount),
        "sacrificed": True,
        "token_created": True,
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "token_name": "Dragon",
        "token_power": 5,
        "token_toughness": 5,
        "token_colors": ["R"],
        "token_keywords": ["flying"],
        "turn_sequence": intent.turn_sequence,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, AWAKEN_SKY_TYRANT_STATS_KEY).append(record)
    _ensure_annotations_list(state).append(
        {"kind": AWAKEN_SKY_TYRANT_TOKEN_ANNOTATION, **record}
    )

    _log_event(
        sink,
        controller,
        AWAKEN_SKY_TYRANT_EVENT,
        f"{AWAKEN_SKY_TYRANT_NAME}: sacrificed to create a 5/5 red Dragon token with flying",
        record,
    )
    return controller, record


def _execute_biomantic_mastery(
    sink: Any,
    intent: BiomanticMasteryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.actor

    first = intent.first_target_player
    second = intent.second_target_player

    first_legal = (
        first is not None
        and first in players
        and bool(getattr(players[first], "in_game", True))
    )
    second_legal = (
        second is not None
        and second != first
        and second in players
        and bool(getattr(players[second], "in_game", True))
    )

    if not first_legal and not second_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": controller,
            "first_target_player": first,
            "second_target_player": second,
            "first_creature_count": 0,
            "second_creature_count": 0,
            "first_drawn_count": 0,
            "second_drawn_count": 0,
            "total_drawn": 0,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            BIOMANTIC_MASTERY_FIZZLE_EVENT,
            f"{BIOMANTIC_MASTERY_NAME}: no legal target players at resolution",
            details,
        )
        return controller, details

    first_count = 0
    first_drawn: list[str] = []
    if first_legal and first is not None:
        first_count = count_creatures_controlled_by(sink, first)
        for _ in range(first_count):
            drawn_id = _draw_one_card(sink, controller)
            if drawn_id is None:
                break
            first_drawn.append(drawn_id)

    second_count = 0
    second_drawn: list[str] = []
    if second_legal and second is not None:
        second_count = count_creatures_controlled_by(sink, second)
        for _ in range(second_count):
            drawn_id = _draw_one_card(sink, controller)
            if drawn_id is None:
                break
            second_drawn.append(drawn_id)

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "first_target_player": first,
        "second_target_player": second,
        "first_legal": first_legal,
        "second_legal": second_legal,
        "first_creature_count": first_count,
        "second_creature_count": second_count,
        "first_drawn_count": len(first_drawn),
        "second_drawn_count": len(second_drawn),
        "first_drawn_ids": first_drawn,
        "second_drawn_ids": second_drawn,
        "total_drawn": len(first_drawn) + len(second_drawn),
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = players.get(controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BIOMANTIC_MASTERY_STATS_KEY).append(record)

    _log_event(
        sink,
        controller,
        BIOMANTIC_MASTERY_EVENT,
        f"{BIOMANTIC_MASTERY_NAME}: drew {record['total_drawn']} card(s) ({len(first_drawn)} + {len(second_drawn)})",
        record,
    )
    return controller, record


def execute_p2_b4_44_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AwakenSkyTyrantIntent):
        return _execute_awaken_sky_tyrant(sink, intent)
    if isinstance(intent, BiomanticMasteryIntent):
        return _execute_biomantic_mastery(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_44 intent: {type(intent).__name__}")


# === p2_b5_01_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SCATTERING_STROKE_ORACLE_ID = "314a9604-34ec-4529-bd14-7b63be28669f"
SCATTERING_STROKE_NAME = "Scattering Stroke"
SCATTERING_STROKE_CAPABILITY = "spell.scattering_stroke.counter_clash_delayed_mana"
SCATTERING_STROKE_TEMPLATE_ID = "p2-b5-01-scattering-stroke-v1"
SCATTERING_STROKE_OP = "p2_b5_01_scattering_stroke"
SCATTERING_STROKE_HANDLER_ID = "choice.p2_b5_01.scattering_stroke.v1"
SCATTERING_STROKE_EVENT = "p2.b5_01.scattering_stroke.resolved"
SCATTERING_STROKE_ANNOTATION = "p2_b5_01_scattering_stroke_rider"
SCATTERING_STROKE_STATS_KEY = "p2_b5_01_scattering_stroke_riders"

SCATTERING_STROKE_MANA_OP = "p2_b5_01_scattering_stroke_mana"
SCATTERING_STROKE_MANA_HANDLER_ID = "choice.p2_b5_01.scattering_stroke_mana.v1"
SCATTERING_STROKE_MANA_EVENT = "p2.b5_01.scattering_stroke.mana_added"

VENGEFUL_REBIRTH_ORACLE_ID = "522297b1-493a-4c62-a82a-3017c44183e8"
VENGEFUL_REBIRTH_NAME = "Vengeful Rebirth"
VENGEFUL_REBIRTH_CAPABILITY = "spell.vengeful_rebirth.regrowth_damage_self_exile"
VENGEFUL_REBIRTH_TEMPLATE_ID = "p2-b5-01-vengeful-rebirth-v1"
VENGEFUL_REBIRTH_OP = "p2_b5_01_vengeful_rebirth"
VENGEFUL_REBIRTH_HANDLER_ID = "choice.p2_b5_01.vengeful_rebirth.v1"
VENGEFUL_REBIRTH_EVENT = "p2.b5_01.vengeful_rebirth.resolved"

P2_B5_01_ORACLE_IDS: dict[str, str] = {
    SCATTERING_STROKE_NAME: SCATTERING_STROKE_ORACLE_ID,
    VENGEFUL_REBIRTH_NAME: VENGEFUL_REBIRTH_ORACLE_ID,
}

P2_B5_01_OPS: frozenset[str] = frozenset(
    {
        SCATTERING_STROKE_OP,
        SCATTERING_STROKE_MANA_OP,
        VENGEFUL_REBIRTH_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

























def _is_damageable_permanent(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if any(t in types for t in ("creature", "planeswalker", "battle")):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and (
        annotations.get("is_creature") is True
        or annotations.get("is_planeswalker") is True
        or annotations.get("is_battle") is True
    ):
        return True
    return False


def _card_mana_value(host_or_query: Any, card: Any | None) -> int:
    if card is None:
        return 0
    mv = getattr(card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return max(0, int(mv))
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_mv = annotations.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return max(0, int(ann_mv))
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return max(0, int(rec_mv))
    return 0








def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> bool:
    """Move ``card`` to ``destination`` via ZoneTransitionOwner with fallback."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest = destination.lower()
    owner_seat = _card_owner(card)
    target_ctrl = controller if controller is not None else owner_seat
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        kwargs: dict[str, Any] = {}
        if dest == "battlefield":
            kwargs["controller"] = target_ctrl
        elif dest == "exile" and exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        owner.move_card(object_id, dest, **kwargs)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    players = getattr(state, "players", None) or {}
    pstate_owner = players.get(owner_seat)
    if pstate_owner is not None:
        zones = getattr(pstate_owner, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
    dst_player = players.get(target_ctrl) if dest == "battlefield" else pstate_owner
    if dst_player is not None:
        zones = getattr(dst_player, "zones", None)
        if isinstance(zones, dict):
            dst_zone = zones.get(dest)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = dest
    if dest == "battlefield":
        card.controller = target_ctrl
        card.tapped = False
    return True


def _library_list(state: Any, seat: str) -> list[str]:
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    lib = zones.get("library")
    if isinstance(lib, list):
        return lib
    return []


def _reveal_and_place_top_card(
    host_or_query: Any,
    seat: str,
    placement: str,
) -> tuple[str | None, int | None, str]:
    """Reveal the top card of ``seat``'s library and place it on top or bottom.

    Library convention: index ``0`` is the top of the library (consistent with
    ``pop(0)`` / ``insert(0, ...)`` / ``append(...)``).
    Returns ``(card_ref, mana_value, placement_taken)``.
    """
    state = _resolve_state(host_or_query)
    lib = _library_list(state, seat)
    if not lib:
        return None, None, "empty"
    top_id = str(lib[0])
    card = _card_by_object_id_or_ref(state, top_id)
    card_ref = str(getattr(card, "ref", "") or top_id) if card is not None else top_id
    mv = _card_mana_value(host_or_query, card)
    norm_place = "bottom" if str(placement).lower() == "bottom" else "top"
    if norm_place == "bottom" and len(lib) > 1:
        moved = lib.pop(0)
        lib.append(moved)
    return card_ref, mv, norm_place


def _find_stack_item(state: Any, identifier: str) -> tuple[int, Any] | tuple[None, None]:
    if not identifier:
        return None, None
    stack = getattr(state, "stack", None) or []
    for idx, item in enumerate(stack):
        if str(getattr(item, "stack_id", "") or "") == identifier:
            return idx, item
        if str(getattr(item, "ref", "") or "") == identifier:
            return idx, item
        if str(getattr(item, "card_object_id", "") or "") == identifier:
            return idx, item
    return None, None


def _is_spell_stack_item(item: Any) -> bool:
    kind = str(getattr(item, "kind", "") or "").lower()
    if kind in ("trigger", "triggered", "triggered_ability", "activated", "activated_ability", "ability"):
        return False
    return True


def _stack_item_mana_value(host_or_query: Any, item: Any) -> int:
    state = _resolve_state(host_or_query)
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        ctx_mv = item_ctx.get("mana_value")
        if isinstance(ctx_mv, (int, float)) and not isinstance(ctx_mv, bool):
            return max(0, int(ctx_mv))
    card_oid = str(
        getattr(item, "card_object_id", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    if card_oid:
        card = _card_by_object_id_or_ref(state, card_oid)
        if card is not None:
            return _card_mana_value(host_or_query, card)
    return 0


def _counter_spell_item(sink: Any, identifier: str) -> dict[str, Any]:
    """Counter a spell on the stack and move its card (if any) to owner's graveyard."""
    state = _resolve_state(sink)
    idx, item = _find_stack_item(state, identifier)
    if item is None or not _is_spell_stack_item(item):
        return {
            "countered": False,
            "target_stack_id": identifier or None,
            "mana_value": 0,
            "reason": "illegal_or_missing_spell",
        }
    mv = _stack_item_mana_value(sink, item)
    stack = getattr(state, "stack", None)
    if isinstance(stack, list) and idx is not None:
        stack.pop(idx)
    card_oid = str(getattr(item, "card_object_id", "") or "")
    moved_card_ref: str | None = None
    if card_oid:
        card = _card_by_object_id_or_ref(state, card_oid)
        if card is not None:
            moved_card_ref = str(getattr(card, "ref", "") or "")
            _move_card_to_zone(sink, card, "graveyard")
    return {
        "countered": True,
        "target_stack_id": str(getattr(item, "stack_id", "") or getattr(item, "ref", "") or identifier),
        "card_ref": moved_card_ref,
        "mana_value": mv,
    }


def _add_colorless_mana(state: Any, seat: str, amount: int) -> int:
    if amount <= 0:
        return 0
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        pool = {}
        setattr(pstate, "mana_pool", pool)
    pool["C"] = int(pool.get("C", 0) or 0) + amount
    return amount


def _deal_damage_to_target(
    sink: Any,
    source_ref: str,
    target_ref: str,
    amount: int,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if amount <= 0:
        return {"dealt": False, "damage": 0, "target_ref": target_ref, "reason": "zero_damage"}
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        pstate = players[target_ref]
        current_life = int(getattr(pstate, "life", 0) or 0)
        pstate.life = current_life - amount
        return {
            "dealt": True,
            "target_kind": "player",
            "target_ref": target_ref,
            "damage": amount,
            "life_after": pstate.life,
            "source_ref": source_ref,
        }
    card = _card_by_object_id_or_ref(state, target_ref)
    if card is None or not _on_battlefield(card) or not _is_damageable_permanent(sink, card):
        return {
            "dealt": False,
            "damage": 0,
            "target_ref": target_ref,
            "reason": "illegal_or_missing_damage_target",
        }
    tl = _card_type_line(sink, card)
    types = type_parts(tl)[0] if tl else set()
    annotations = getattr(card, "annotations", None)
    is_pw = "planeswalker" in types or (
        isinstance(annotations, Mapping) and annotations.get("is_planeswalker") is True
    )
    if is_pw:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            setattr(card, "counters", counters)
        before = int(counters.get("loyalty", 0) or 0)
        counters["loyalty"] = max(0, before - amount)
        return {
            "dealt": True,
            "target_kind": "planeswalker",
            "target_ref": str(card.ref),
            "damage": amount,
            "loyalty_after": counters["loyalty"],
            "source_ref": source_ref,
        }
    marked = int(getattr(card, "marked_damage", 0) or 0)
    card.marked_damage = marked + amount
    return {
        "dealt": True,
        "target_kind": "permanent",
        "target_ref": str(card.ref),
        "damage": amount,
        "marked_damage_after": card.marked_damage,
        "source_ref": source_ref,
    }


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_spells_on_stack(host_or_query: Any, *, exclude_ref: str = "") -> tuple[str, ...]:
    """Return stack_ids (or refs) of legal spell targets currently on the stack."""
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or []
    result: list[str] = []
    for item in stack:
        if not _is_spell_stack_item(item):
            continue
        sid = str(getattr(item, "stack_id", "") or getattr(item, "ref", "") or "")
        ref = str(getattr(item, "ref", "") or "")
        if exclude_ref and (sid == exclude_ref or ref == exclude_ref):
            continue
        if sid and sid not in result:
            result.append(sid)
    return tuple(result)


def legal_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return seats of active opponents of ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    opponents: list[str] = []
    for seat, pstate in players.items():
        if seat == actor:
            continue
        if getattr(pstate, "in_game", True):
            opponents.append(str(seat))
    return tuple(opponents)


def legal_graveyard_cards_for_controller(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of all cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_damage_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs/seats of all legal 'any target' recipients (players and damageable permanents)."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if getattr(pstate, "in_game", True):
            targets.append(str(seat))
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_damageable_permanent(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in targets:
                targets.append(ref)
    return tuple(targets)


def check_scattering_stroke_main_phase_triggers(
    host_or_query: Any,
    active_seat: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Find and mark unfired Scattering Stroke delayed mana triggers for
    ``active_seat`` at the beginning of their next main phase (CR 400.7, CR 603.7),
    ordered in APNAP order.
    """
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    seat_order = apnap_order(turn_order, active_seat) if turn_order else tuple(players.keys())

    fired_effects: list[dict[str, Any]] = []
    for seat in seat_order:
        pstate = players.get(seat)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(SCATTERING_STROKE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, dict):
                continue
            if entry.get("triggered"):
                continue
            if str(entry.get("controller") or seat) != active_seat:
                continue
            entry["triggered"] = True
            fired_effects.append(
                {
                    "op": SCATTERING_STROKE_MANA_OP,
                    "p2_b5_01_version": 1,
                    "_actor": active_seat,
                    "_source_ref": str(entry.get("source_ref") or ""),
                    "amount": int(entry.get("mana_amount", 0) or 0),
                    "turn_sequence": seq,
                }
            )
    return tuple(fired_effects)


def cleanup_scattering_stroke_riders(
    host_or_query: Any,
    *,
    seat: str | None = None,
) -> int:
    """Remove triggered Scattering Stroke delayed-trigger riders."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for p_seat, pstate in players.items():
        if seat is not None and p_seat != seat:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(SCATTERING_STROKE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping) or entry.get("triggered"):
                removed += 1
            else:
                kept.append(dict(entry))
        stats[SCATTERING_STROKE_STATS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScatteringStrokeIntent:
    actor: str
    source_ref: str
    target_stack_id: str | None
    opponent_seat: str | None
    actor_placement: str
    opponent_placement: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScatteringStrokeManaIntent:
    actor: str
    source_ref: str
    amount: int
    add_mana: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class VengefulRebirthIntent:
    actor: str
    source_ref: str
    graveyard_card_ref: str | None
    damage_target_ref: str | None
    turn_sequence: int


P2_B5_01_INTENT_TYPES = (
    ScatteringStrokeIntent,
    ScatteringStrokeManaIntent,
    VengefulRebirthIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_01_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_01_OPS:
        return None
    if raw_effect.get("p2_b5_01_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_01_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == SCATTERING_STROKE_OP:
            for key in ("target_stack_id", "opponent_seat", "actor_placement", "opponent_placement"):
                if key not in bound and item_ctx.get(key) is not None:
                    bound[key] = str(item_ctx[key])
        elif op == SCATTERING_STROKE_MANA_OP:
            if "amount" not in bound and item_ctx.get("amount") is not None:
                bound["amount"] = int(item_ctx["amount"])
            if "add_mana" not in bound and item_ctx.get("add_mana") is not None:
                bound["add_mana"] = bool(item_ctx["add_mana"])
        elif op == VENGEFUL_REBIRTH_OP:
            for key in ("graveyard_card_ref", "damage_target_ref"):
                if key not in bound and item_ctx.get(key) is not None:
                    bound[key] = str(item_ctx[key])

    targets = getattr(item, "targets", None)
    if targets:
        if op == SCATTERING_STROKE_OP and "target_stack_id" not in bound and isinstance(targets[0], str):
            bound["target_stack_id"] = targets[0]
        elif op == VENGEFUL_REBIRTH_OP:
            if "graveyard_card_ref" not in bound and len(targets) >= 1 and isinstance(targets[0], str):
                bound["graveyard_card_ref"] = targets[0]
            if "damage_target_ref" not in bound and len(targets) >= 2 and isinstance(targets[1], str):
                bound["damage_target_ref"] = targets[1]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_scattering_stroke(
    sink: Any,
    intent: ScatteringStrokeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    counter_info: dict[str, Any]
    if intent.target_stack_id:
        counter_info = _counter_spell_item(sink, intent.target_stack_id)
    else:
        counter_info = {
            "countered": False,
            "target_stack_id": None,
            "mana_value": 0,
            "reason": "no_legal_spell_target",
        }
    countered_mv = int(counter_info.get("mana_value", 0) or 0)

    opponent = intent.opponent_seat
    if not opponent:
        opps = legal_opponents(sink, actor)
        opponent = opps[0] if opps else None

    actor_card_ref: str | None = None
    actor_mv: int | None = None
    actor_place = "none"
    opp_card_ref: str | None = None
    opp_mv: int | None = None
    opp_place = "none"
    clash_won = False

    if opponent:
        actor_card_ref, actor_mv, actor_place = _reveal_and_place_top_card(
            sink, actor, intent.actor_placement
        )
        opp_card_ref, opp_mv, opp_place = _reveal_and_place_top_card(
            sink, opponent, intent.opponent_placement
        )
        if actor_mv is not None and opp_mv is not None:
            clash_won = actor_mv > opp_mv
        elif actor_mv is not None and opp_mv is None:
            # CR 701.23d: controller revealed a card while opponent could not.
            clash_won = True

    rider_armed = False
    if clash_won:
        rider = {
            "kind": SCATTERING_STROKE_ANNOTATION,
            "source_ref": intent.source_ref,
            "controller": actor,
            "mana_amount": countered_mv,
            "expires": "next_main_phase",
            "triggered": False,
            "turn_sequence": intent.turn_sequence,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, SCATTERING_STROKE_STATS_KEY).append(rider)
        _ensure_annotations_list(state).append(dict(rider))
        rider_armed = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "countered": bool(counter_info.get("countered")),
        "target_stack_id": counter_info.get("target_stack_id"),
        "countered_card_ref": counter_info.get("card_ref"),
        "countered_mana_value": countered_mv,
        "opponent_seat": opponent,
        "actor_revealed_ref": actor_card_ref,
        "actor_revealed_mv": actor_mv,
        "actor_placement": actor_place,
        "opponent_revealed_ref": opp_card_ref,
        "opponent_revealed_mv": opp_mv,
        "opponent_placement": opp_place,
        "clash_won": clash_won,
        "delayed_mana_armed": rider_armed,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCATTERING_STROKE_EVENT,
        (
            f"{SCATTERING_STROKE_NAME}: countered={details['countered']} (mv={countered_mv}), "
            f"clash_won={clash_won}, armed={rider_armed}"
        ),
        details,
    )
    return actor, details


def _execute_scattering_stroke_mana(
    sink: Any,
    intent: ScatteringStrokeManaIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    added = 0
    if intent.add_mana and intent.amount > 0:
        added = _add_colorless_mana(state, actor, intent.amount)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "amount_offered": intent.amount,
        "add_mana": intent.add_mana,
        "mana_added": added,
        "mana_symbol": "C",
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCATTERING_STROKE_MANA_EVENT,
        f"{SCATTERING_STROKE_NAME}: added {added} {{C}} (accepted={intent.add_mana})",
        details,
    )
    return actor, details


def _execute_vengeful_rebirth(
    sink: Any,
    intent: VengefulRebirthIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    returned = False
    is_nonland = False
    returned_mv = 0
    returned_ref: str | None = None
    damage_info: dict[str, Any] = {"dealt": False, "damage": 0}

    if intent.graveyard_card_ref:
        gy_card = _card_by_ref(sink, intent.graveyard_card_ref)
        if gy_card is not None and _in_graveyard(gy_card) and _card_owner(gy_card) == actor:
            returned_mv = _card_mana_value(sink, gy_card)
            is_nonland = not _is_land_card(sink, gy_card)
            returned_ref = str(getattr(gy_card, "ref", "") or "")
            returned = _move_card_to_zone(sink, gy_card, "hand")

    if returned and is_nonland and intent.damage_target_ref:
        damage_info = _deal_damage_to_target(
            sink,
            intent.source_ref,
            intent.damage_target_ref,
            returned_mv,
        )

    exiled_self = False
    if intent.source_ref:
        src_card = _card_by_ref(state, intent.source_ref)
        if src_card is not None:
            exiled_self = _move_card_to_zone(
                sink,
                src_card,
                "exile",
                exiling_controller=actor,
            )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "returned": returned,
        "returned_card_ref": returned_ref,
        "returned_is_nonland": is_nonland,
        "returned_mana_value": returned_mv,
        "damage_dealt": bool(damage_info.get("dealt")),
        "damage_amount": int(damage_info.get("damage", 0) or 0),
        "damage_target_ref": damage_info.get("target_ref", intent.damage_target_ref),
        "damage_target_kind": damage_info.get("target_kind"),
        "exiled_self": exiled_self,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VENGEFUL_REBIRTH_EVENT,
        (
            f"{VENGEFUL_REBIRTH_NAME}: returned={returned_ref} (nonland={is_nonland}, mv={returned_mv}), "
            f"damage={details['damage_amount']} to {details['damage_target_ref']}, exiled_self={exiled_self}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_01_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ScatteringStrokeIntent):
        return _execute_scattering_stroke(sink, intent)
    if isinstance(intent, ScatteringStrokeManaIntent):
        return _execute_scattering_stroke_mana(sink, intent)
    if isinstance(intent, VengefulRebirthIntent):
        return _execute_vengeful_rebirth(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_01 intent: {type(intent).__name__}")
