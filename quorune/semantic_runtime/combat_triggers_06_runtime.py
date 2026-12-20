"""Consolidated P2 Stage B runtime module: combat_triggers_06_runtime.

Bundles: p2_b3_01_runtime, p2_b5_48_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import random
import re

from ..characteristic_evaluation import type_parts
from ..entity_models import GoadDesignation
from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from .context import card_has_rules_name, SemanticNodeError
from .intents import RecordChoiceIntent
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_02 import shared_card_owner_2134a8d8 as _card_owner
from .semantic_runtime_helpers_02 import shared_card_controller_62e1619e as _card_controller
from .semantic_runtime_helpers_01 import shared_parse_optional_int_d6d574f3 as _parse_optional_int


# === p2_b3_01_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_RANI_ORACLE_ID = "ac9b0bdf-caf8-4dba-a900-e59de35e77d7"
THE_RANI_NAME = "The Rani"
THE_RANI_MARK_CAPABILITY = "trigger.the_rani.etb_or_attack_mark_aura_token"
THE_RANI_INVESTIGATE_CAPABILITY = "trigger.the_rani.goaded_combat_damage_investigate"
THE_RANI_MARK_TEMPLATE_ID = "p2-b3-01-the-rani-mark-token-v1"
THE_RANI_INVESTIGATE_TEMPLATE_ID = "p2-b3-01-the-rani-investigate-v1"
THE_RANI_MARK_OP = "p2_b3_01_the_rani_mark_token"
THE_RANI_INVESTIGATE_OP = "p2_b3_01_the_rani_investigate"
THE_RANI_MARK_HANDLER_ID = "choice.p2_b3_01.the_rani_mark_token.v1"
THE_RANI_INVESTIGATE_HANDLER_ID = "choice.p2_b3_01.the_rani_investigate.v1"
THE_RANI_MARK_EVENT = "p2.b3_01.the_rani.mark_created"
THE_RANI_INVESTIGATE_EVENT = "p2.b3_01.the_rani.investigated"
THE_RANI_MARK_EFFECT_PREFIX = "p2-b3-01:mark-of-the-rani:"
THE_RANI_MARK_TOKEN_NAME = "Mark of the Rani"
THE_RANI_MARK_DEPS: tuple[str, ...] = ("combat.goad.attached_creature",)
THE_RANI_INVESTIGATE_DEPS: tuple[str, ...] = ("keyword_action.investigate.fixed",)

THE_SEVENTH_DOCTOR_ORACLE_ID = "43e1b053-2cb9-4b1d-9e38-100cfa7267b6"
THE_SEVENTH_DOCTOR_NAME = "The Seventh Doctor"
THE_SEVENTH_DOCTOR_CAPABILITY = (
    "trigger.the_seventh_doctor.attack_guess_mv_free_cast_or_investigate"
)
THE_SEVENTH_DOCTOR_TEMPLATE_ID = "p2-b3-01-the-seventh-doctor-attack-v1"
THE_SEVENTH_DOCTOR_OP = "p2_b3_01_the_seventh_doctor_attack"
THE_SEVENTH_DOCTOR_HANDLER_ID = "choice.p2_b3_01.the_seventh_doctor_attack.v1"
THE_SEVENTH_DOCTOR_REVEAL_EVENT = "p2.b3_01.the_seventh_doctor.guess_revealed"
THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT = "p2.b3_01.the_seventh_doctor.investigated"
THE_SEVENTH_DOCTOR_CAST_EVENT = "p2.b3_01.the_seventh_doctor.free_cast"
THE_SEVENTH_DOCTOR_GUESS_VALUES: tuple[str, ...] = ("greater", "not_greater")
THE_SEVENTH_DOCTOR_DEPS: tuple[str, ...] = ("keyword_action.investigate.fixed",)

P2_B3_01_ORACLE_IDS: dict[str, str] = {
    THE_RANI_NAME: THE_RANI_ORACLE_ID,
    THE_SEVENTH_DOCTOR_NAME: THE_SEVENTH_DOCTOR_ORACLE_ID,
}

P2_B3_01_OPS: frozenset[str] = frozenset(
    {
        THE_RANI_MARK_OP,
        THE_RANI_INVESTIGATE_OP,
        THE_SEVENTH_DOCTOR_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared live-state helpers
# ---------------------------------------------------------------------------

def _card_types(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    data = host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    types, subtypes, supertypes = type_parts(type_line)
    return (
        {str(t).casefold() for t in types},
        {str(s).casefold() for s in subtypes},
        {str(s).casefold() for s in supertypes},
    )


def is_battlefield_creature(host: Any, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    types, _, _ = _card_types(host, card)
    return "creature" in types


def count_controlled_artifacts(host: Any, seat: str) -> int:
    """Count unphased battlefield artifacts controlled by ``seat``."""
    total = 0
    for card in host.state.cards.values():
        if (
            card.zone != "battlefield"
            or card.controller != seat
            or getattr(card, "phased_out", False)
        ):
            continue
        types, _, _ = _card_types(host, card)
        if "artifact" in types:
            total += 1
    return total


def card_mana_value(host: Any, card: Any) -> int:
    """Return the integer mana value (CMC) of ``card``."""
    from .damage_removal_01_runtime import _card_mana_value

    return int(_card_mana_value(host, card))


def is_creature_goaded(host: Any, card: Any) -> bool:
    """Return True iff ``card`` is goaded (designation or attached Mark of the Rani)."""
    if card is None:
        return False
    if getattr(card, "goaded_by", None):
        return True
    obj_id = card.object_id
    for other in host.state.cards.values():
        if (
            other.zone == "battlefield"
            and not getattr(other, "phased_out", False)
            and getattr(other, "attached_to", None) == obj_id
            and card_has_rules_name(other, THE_RANI_MARK_TOKEN_NAME)
        ):
            return True
    return False


def _active_opponent_order(host: Any, controller: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if controller not in seats:
        raise SemanticNodeError(f"Controller {controller!r} is not in turn order")
    ordered = apnap_order(seats, controller)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != controller and seat in active)


def _resolve_defending_player(host: Any, item: Any, controller: str) -> str | None:
    context = getattr(item, "context", None) or {}
    for key in ("defending_player", "defender", "attacking_player_target"):
        candidate = context.get(key)
        if isinstance(candidate, str) and candidate != controller and candidate in host.active_seats:
            return candidate
    source_obj_id = getattr(item, "source_object_id", None)
    combat = getattr(host.state, "combat", None)
    if combat is not None and source_obj_id:
        attackers = getattr(combat, "attackers", None) or {}
        if isinstance(attackers, Mapping):
            target = attackers.get(source_obj_id)
            if isinstance(target, str) and target != controller and target in host.active_seats:
                return target
    opponents = _active_opponent_order(host, controller)
    return opponents[0] if opponents else None


def _resolve_damage_dealer(host: Any, context: Mapping[str, Any]) -> Any | None:
    for key in ("source_object_id", "source_ref", "source", "card"):
        val = context.get(key)
        if not isinstance(val, str) or not val:
            continue
        card = host.state.cards.get(val)
        if card is not None:
            return card
        card = next((c for c in host.state.cards.values() if c.ref == val), None)
        if card is not None:
            return card
    return None


def _create_clue_token(sink: Any, actor: str, *, reason: str) -> tuple[str, ...]:
    from ..fixed_token_production import PREDEFINED_TOKENS, predefined_token_identity
    from ..token_creation import create_tokens

    if actor not in sink.active_seats:
        return ()
    token_def = PREDEFINED_TOKENS["clue token"]
    name, chars = predefined_token_identity(token_def.name, token_def.characteristics)
    return create_tokens(
        sink,
        actor,
        name=name,
        quantity=1,
        tapped=False,
        characteristics=chars,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheRaniMarkTokenIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str = "The Rani — create Mark of the Rani Aura token"


@dataclass(frozen=True, slots=True)
class P2B301InvestigateIntent:
    actor: str
    stack_ref: str
    event_code: str
    reason: str = "Investigate"


@dataclass(frozen=True, slots=True)
class TheSeventhDoctorCastIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str = "The Seventh Doctor — cast card without paying its mana cost"


P2_B3_01_INTENT_TYPES: tuple[type, ...] = (
    TheRaniMarkTokenIntent,
    P2B301InvestigateIntent,
    TheSeventhDoctorCastIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_the_rani_mark_token_intent(
    sink: Any,
    intent: TheRaniMarkTokenIntent,
) -> tuple[str, dict[str, Any]]:
    from ..continuous_effects import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..object_predicate import ObjectQuerySpec
    from ..token_creation import create_tokens

    actor = intent.actor
    if actor not in sink.active_seats:
        return actor, {"created": False, "reason": "controller_inactive"}

    target = next((c for c in sink.state.cards.values() if c.ref == intent.target_ref), None)
    if (
        target is None
        or not is_battlefield_creature(sink, target)
        or (
            intent.expected_logical_object_id
            and target.logical_object_id != intent.expected_logical_object_id
        )
    ):
        return actor, {"created": False, "reason": "target_illegal"}

    # Note: create_tokens() rejects raw Aura type_line without a pre-compiled
    # Enchant descriptor on the synthetic token oracle_id. Create the token as
    # a red Enchantment through create_tokens() (preserving token replacement
    # effects), then attach it and grant the Aura subtype + +2/+2 via
    # ContinuousEffects bound UNTIL_UNATTACHED.
    aura_characteristics: dict[str, Any] = {
        "type_line": "Enchantment",
        "colors": ["R"],
        "oracle_text": 'Enchant creature\nEnchanted creature gets +2/+2 and is goaded.',
        "keywords": ["Enchant"],
    }

    with sink.transaction():
        refs = create_tokens(
            sink,
            actor,
            name=THE_RANI_MARK_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=aura_characteristics,
            reason=intent.reason,
        )
        if not refs:
            return actor, {"created": False, "reason": "token_creation_suppressed"}

        token_ref = refs[0]
        token_card = next(
            (c for c in sink.state.cards.values() if c.ref == token_ref),
            None,
        )
        if token_card is None:
            return actor, {"created": False, "reason": "token_missing"}

        token_card.attached_to = target.object_id

        # Grant Aura subtype on the token itself while attached.
        type_effect = ContinuousEffect(
            effect_id=f"{THE_RANI_MARK_EFFECT_PREFIX}type:{token_card.object_id}",
            source_id=token_card.object_id,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Aura",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(
                ContinuousObjectIdentity(token_card.object_id, token_card.logical_object_id),
            ),
        )
        commit_continuous_effect(sink.state, type_effect)

        # Commit +2/+2 continuous effect bound to the Aura attachment.
        effect_id = f"{THE_RANI_MARK_EFFECT_PREFIX}{token_card.object_id}"
        effect = ContinuousEffect(
            effect_id=effect_id,
            source_id=token_card.object_id,
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("modify_power_toughness", (2, 2)),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(
                ContinuousObjectIdentity(target.object_id, target.logical_object_id),
            ),
        )
        commit_continuous_effect(sink.state, effect)

        # Apply goad designation owned by controller.
        actor_state = sink.state.players.get(actor)
        turns_begun = int(getattr(actor_state, "turns_begun", 0) or 0)
        expires_at = turns_begun + 1
        turn_seq = int(getattr(sink.state, "turn_sequence", 0) or 0)
        existing = list(getattr(target, "goaded_by", None) or ())
        if not any(
            getattr(d, "player", None) == actor
            and int(getattr(d, "expires_at_turns_begun", 0)) >= expires_at
            for d in existing
        ):
            existing.append(
                GoadDesignation(
                    player=actor,
                    expires_at_turns_begun=expires_at,
                    created_turn_sequence=turn_seq,
                )
            )
            target.goaded_by = existing

        sink.record_choice_intent(
            RecordChoiceIntent(
                actor=actor,
                event_code=THE_RANI_MARK_EVENT,
                message=(
                    f"{actor} creates a {THE_RANI_MARK_TOKEN_NAME} Aura token "
                    f"attached to {target.printed_name}."
                ),
                details=FrozenMap(
                    {
                        "controller": actor,
                        "token_ref": token_ref,
                        "target_ref": target.ref,
                        "target_name": target.printed_name,
                        "pt_bonus": "+2/+2",
                        "goaded": True,
                    }
                ),
                changed_object_refs=(token_ref, target.ref),
                changed_players=(actor,),
            )
        )

    return actor, {
        "created": True,
        "token_ref": token_ref,
        "target_ref": target.ref,
    }


def execute_p2_b3_01_investigate_intent(
    sink: Any,
    intent: P2B301InvestigateIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if actor not in sink.active_seats:
        return actor, {"clue_refs": ()}
    with sink.transaction():
        refs = _create_clue_token(sink, actor, reason=intent.reason)
        if refs:
            sink.record_choice_intent(
                RecordChoiceIntent(
                    actor=actor,
                    event_code=intent.event_code,
                    message=f"{actor} investigates (creates a Clue token).",
                    details=FrozenMap(
                        {
                            "player": actor,
                            "clue_refs": refs,
                        }
                    ),
                    changed_object_refs=refs,
                    changed_players=(actor,),
                )
            )
    return actor, {"clue_refs": refs}


def execute_the_seventh_doctor_cast_intent(
    sink: Any,
    intent: TheSeventhDoctorCastIntent,
) -> tuple[str, dict[str, Any]]:
    from .damage_removal_01_runtime import _commit_selected_free_cast

    actor = intent.actor
    if actor not in sink.active_seats:
        return actor, {"cast": False, "reason": "controller_inactive"}
    with sink.transaction():
        result = _commit_selected_free_cast(
            sink,
            actor=actor,
            stack_ref=intent.stack_ref,
            card_ref=intent.card_ref,
            expected_logical_object_id=intent.expected_logical_object_id,
            origin="hand",
            id_prefix="the-seventh-doctor-free",
            payment_tag="the-seventh-doctor",
        )
        if result.get("cast"):
            sink.record_choice_intent(
                RecordChoiceIntent(
                    actor=actor,
                    event_code=THE_SEVENTH_DOCTOR_CAST_EVENT,
                    message=(
                        f"{actor} casts {result.get('name', intent.card_ref)} "
                        f"without paying its mana cost via {THE_SEVENTH_DOCTOR_NAME}."
                    ),
                    details=FrozenMap(
                        {
                            "player": actor,
                            "card_ref": intent.card_ref,
                            "card_name": str(result.get("name") or ""),
                        }
                    ),
                    changed_object_refs=(intent.card_ref,),
                    changed_players=(actor,),
                )
            )
        else:
            # If the card could not be cast this way, investigate per oracle text.
            clue_refs = _create_clue_token(
                sink,
                actor,
                reason=f"{THE_SEVENTH_DOCTOR_NAME} — investigate (spell not cast)",
            )
            result = {**result, "clue_refs": clue_refs}
    return actor, result


def execute_p2_b3_01_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, TheRaniMarkTokenIntent):
        return execute_the_rani_mark_token_intent(sink, intent)
    if isinstance(intent, P2B301InvestigateIntent):
        return execute_p2_b3_01_investigate_intent(sink, intent)
    if isinstance(intent, TheSeventhDoctorCastIntent):
        return execute_the_seventh_doctor_cast_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_01 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b3_01_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind resolving stack item facts for The Rani and The Seventh Doctor."""
    op = raw_effect.get("op")
    if op not in P2_B3_01_OPS:
        return None
    if raw_effect.get("p2_b3_01_version") != 1:
        raise SemanticNodeError(f"{op} effect version must be 1")

    controller = item.controller
    if controller not in host.active_seats:
        return None

    if op == THE_RANI_MARK_OP:
        if "_stack_ref" in raw_effect and "_source_object_id" in raw_effect:
            return raw_effect
        return FrozenMap(
            {
                "op": THE_RANI_MARK_OP,
                "p2_b3_01_version": 1,
                "player": controller,
                "_stack_ref": item.ref,
                "_source_object_id": str(getattr(item, "source_object_id", None) or ""),
            }
        )

    if op == THE_RANI_INVESTIGATE_OP:
        if "_should_investigate" in raw_effect and "_stack_ref" in raw_effect:
            return raw_effect
        context = getattr(item, "context", None) or {}
        is_combat = context.get("combat") is True
        target_kind = context.get("target_kind")
        damaged_player = context.get("target") or context.get("player")
        is_opponent = (
            isinstance(damaged_player, str)
            and damaged_player != controller
            and damaged_player in host.active_seats
        )
        dealer_goaded = False
        if context.get("source_goaded") is True:
            dealer_goaded = True
        else:
            dealer = _resolve_damage_dealer(host, context)
            dealer_goaded = is_creature_goaded(host, dealer)
        should_investigate = bool(
            is_combat and target_kind == "player" and is_opponent and dealer_goaded
        )
        return FrozenMap(
            {
                "op": THE_RANI_INVESTIGATE_OP,
                "p2_b3_01_version": 1,
                "player": controller,
                "_stack_ref": item.ref,
                "_should_investigate": should_investigate,
            }
        )

    if op == THE_SEVENTH_DOCTOR_OP:
        # Short-circuit when continuation markers are already present (CR multi-step).
        if "_phase" in raw_effect:
            return raw_effect
        defender = _resolve_defending_player(host, item, controller)
        if defender is None:
            return None
        hand_mvs: dict[str, int] = {}
        hand_names: dict[str, str] = {}
        hand_is_land: dict[str, bool] = {}
        for card in host.state.cards.values():
            if card.owner == controller and card.zone == "hand":
                hand_mvs[card.ref] = card_mana_value(host, card)
                hand_names[card.ref] = str(card.printed_name or card.ref)
                types, _, _ = _card_types(host, card)
                hand_is_land[card.ref] = "land" in types
        return FrozenMap(
            {
                "op": THE_SEVENTH_DOCTOR_OP,
                "p2_b3_01_version": 1,
                "player": controller,
                "_controller": controller,
                "_defender": defender,
                "_stack_ref": item.ref,
                "_phase": "choose_card",
                "_hand_mana_values": FrozenMap(hand_mvs),
                "_hand_names": FrozenMap(hand_names),
                "_hand_is_land": FrozenMap(hand_is_land),
            }
        )

    return None


# === p2_b5_48_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

EARTH_RUMBLE_ORACLE_ID = "f04a7763-5fba-42e5-a45a-b3dc2daba902"
EARTH_RUMBLE_NAME = "Earth Rumble"
EARTH_RUMBLE_TEMPLATE_ID = "p2-b5-48-earth-rumble-v1"
EARTH_RUMBLE_OP = "p2_b5_48_earth_rumble"
EARTH_RUMBLE_HANDLER_ID = "choice.p2_b5_48.earth_rumble.v1"
EARTH_RUMBLE_CAPABILITY = "spell.earth_rumble.earthbend_2_reflexive_fight"
EARTH_RUMBLE_EVENT = "p2.b5_48.earth_rumble.resolved"
EARTHBEND_RETURN_KEY = "p2_b5_48_earthbend_returns"
EARTHBEND_RETURN_EVENT = "p2.b5_48.earthbend.returned_tapped"
EARTH_RUMBLE_AMOUNT = 2

JET_REBEL_LEADER_ORACLE_ID = "b9ca8ead-c267-4170-a6c8-04498330c82b"
JET_REBEL_LEADER_NAME = "Jet, Rebel Leader"
JET_REBEL_LEADER_TEMPLATE_ID = "p2-b5-48-jet-rebel-leader-v1"
JET_REBEL_LEADER_OP = "p2_b5_48_jet_rebel_leader"
JET_REBEL_LEADER_HANDLER_ID = "choice.p2_b5_48.jet_rebel_leader.v1"
JET_REBEL_LEADER_CAPABILITY = "trigger.attacks.jet_look_5_put_creature_mv3_attacking"
JET_REBEL_LEADER_EVENT = "p2.b5_48.jet_rebel_leader.resolved"
JET_LOOK_COUNT = 5
JET_MAX_MANA_VALUE = 3

P2_B5_48_ORACLE_IDS: dict[str, str] = {
    EARTH_RUMBLE_NAME: EARTH_RUMBLE_ORACLE_ID,
    JET_REBEL_LEADER_NAME: JET_REBEL_LEADER_ORACLE_ID,
}

P2_B5_48_OPS: frozenset[str] = frozenset(
    {
        EARTH_RUMBLE_OP,
        JET_REBEL_LEADER_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _effective_card_data(host_or_query: Any, card: Any) -> dict[str, Any]:
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return dict(data)
    card_db = getattr(host_or_query, "card_db", None)
    name = str(getattr(card, "printed_name", "") or "")
    if card_db is not None and name:
        try:
            rec = card_db.lookup(name)
        except Exception:
            rec = None
        if rec is not None:
            return {
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "mana_cost": rec.mana_cost or "",
                "mana_value": rec.mana_value,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    annotations = getattr(card, "annotations", None)
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    return {
        "name": name,
        "type_line": str(
            ann_map.get("effective_type_line")
            or getattr(card, "type_line", "")
            or ""
        ),
        "power": ann_map.get("base_power", getattr(card, "printed_power", None)),
        "toughness": ann_map.get("base_toughness", getattr(card, "printed_toughness", None)),
        "mana_cost": str(getattr(card, "mana_cost", "") or ""),
        "mana_value": getattr(card, "mana_value", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    target = card_type.lower()
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if target == "creature" and annotations.get("earthbent"):
            return True
        if target == "land" and annotations.get("earthbent"):
            return True
        added = annotations.get("added_types") or ()
        if isinstance(added, (list, tuple, set, frozenset)) and target in {
            str(t).lower() for t in added
        }:
            return True
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return target in types


def _card_is_land(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "land")


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")




def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        try:
            return int(stat_fn(card.object_id, "power"))
        except Exception:
            pass
    annotations = getattr(card, "annotations", None)
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    if ann_map.get("earthbent"):
        base = _parse_optional_int(ann_map.get("base_power"))
        if base is None:
            base = 0
    else:
        data = _effective_card_data(host_or_query, card)
        base = _parse_optional_int(data.get("power")) or 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _parse_mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        sym = token.strip().upper()
        if sym.isdigit():
            total += int(sym)
        elif sym in ("X", "Y", "Z"):
            total += 0
        elif "/" in sym:
            parts = sym.split("/")
            if parts[0].isdigit():
                total += int(parts[0])
            else:
                total += 1
        else:
            total += 1
    return total


def _mana_value(host_or_query: Any, card: Any) -> int:
    data = _effective_card_data(host_or_query, card)
    raw_mv = data.get("mana_value")
    if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
        return int(raw_mv)
    cost = str(data.get("mana_cost") or "")
    if cost:
        return _parse_mana_value_from_cost(cost)
    return 0


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        player_state.stats = stats
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = []
        stats[key] = entries
    return entries


def _record_log(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _battlefield_cards_for_seat(host_or_query: Any, seat: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    cards = getattr(state, "cards", None) or {}
    if player is None:
        return []
    result: list[Any] = []
    for oid in (getattr(player, "zones", None) or {}).get("battlefield", []):
        card = cards.get(oid)
        if card is not None and getattr(card, "zone", None) == "battlefield":
            result.append(card)
    return result


def _all_battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seen: set[str] = set()
    result: list[Any] = []
    for seat in tuple(getattr(state, "turn_order", ()) or players.keys()):
        for card in _battlefield_cards_for_seat(host_or_query, seat):
            oid = str(getattr(card, "object_id", ""))
            if oid not in seen:
                seen.add(oid)
                result.append(card)
    return result


def legal_controlled_land_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _all_battlefield_cards(host_or_query):
        if _card_controller(card) == controller and _card_is_land(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def legal_controlled_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _all_battlefield_cards(host_or_query):
        if _card_controller(card) == controller and _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def legal_opponent_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _all_battlefield_cards(host_or_query):
        card_ctrl = _card_controller(card)
        if card_ctrl and card_ctrl != controller and _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def top_library_cards(host_or_query: Any, controller: str, count: int = JET_LOOK_COUNT) -> list[Any]:
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return []
    library = (getattr(player, "zones", None) or {}).get("library", [])
    cards = getattr(state, "cards", None) or {}
    limit = max(0, int(count))
    result: list[Any] = []
    for oid in list(library)[:limit]:
        card = cards.get(oid)
        if card is not None:
            result.append(card)
    return result


def legal_jet_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    look_count: int = JET_LOOK_COUNT,
    max_mana_value: int = JET_MAX_MANA_VALUE,
) -> tuple[str, ...]:
    refs: list[str] = []
    for card in top_library_cards(host_or_query, controller, look_count):
        if _card_is_creature(host_or_query, card) and _mana_value(host_or_query, card) <= int(max_mana_value):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def _seeded_rng(state: Any, actor: str, source_ref: str) -> random.Random:
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", 0)
    turn_seq = _current_turn_sequence(state)
    event_count = len(getattr(state, "events", ()) or ())
    return random.Random(f"p2_b5_48:{base_seed}:{turn_seq}:{event_count}:{actor}:{source_ref}")


def _move_card_to_battlefield_tapped(
    sink: Any,
    card: Any,
    *,
    controller: str,
    tapped: bool = True,
) -> None:
    """Move a card onto the battlefield using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(card.object_id)
    from_zone = str(getattr(card, "zone", "") or "")
    owner_seat = _card_owner(card)

    move_card = getattr(sink, "move_card", None)
    if callable(move_card):
        try:
            move_card(oid, "battlefield", controller=controller, tapped=tapped)
            return
        except TypeError:
            pass

    if hasattr(sink, "state") and hasattr(sink, "card_db"):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            zto = ZoneTransitionOwner(sink)
            zto.move_card(oid, "battlefield", controller=controller, tapped=tapped)
            return
        except Exception:
            pass

    players = getattr(state, "players", None) or {}
    if owner_seat in players and from_zone:
        src_list = players[owner_seat].zones.get(from_zone, [])
        if oid in src_list:
            src_list.remove(oid)
    for seat_player in players.values():
        zlist = seat_player.zones.get(from_zone, []) if from_zone else []
        if oid in zlist:
            zlist.remove(oid)

    card.zone = "battlefield"
    card.controller = controller
    card.tapped = bool(tapped)
    if controller in players:
        bf = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)


def _first_opponent_seat(state: Any, controller: str) -> str:
    turn_order = tuple(getattr(state, "turn_order", ()) or (getattr(state, "players", None) or {}).keys())
    for seat in turn_order:
        if seat != controller:
            return str(seat)
    return ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EarthRumbleIntent:
    source_ref: str
    controller: str
    target_land_ref: str
    earthbend_amount: int = EARTH_RUMBLE_AMOUNT
    fighter_ref: str = ""
    opponent_creature_ref: str = ""


@dataclass(frozen=True, slots=True)
class JetRebelLeaderIntent:
    source_ref: str
    controller: str
    chosen_ref: str = ""
    defending_player: str = ""
    look_count: int = JET_LOOK_COUNT
    max_mana_value: int = JET_MAX_MANA_VALUE


P2_B5_48_INTENT_TYPES: tuple[type, ...] = (
    EarthRumbleIntent,
    JetRebelLeaderIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_earth_rumble(sink: Any, intent: EarthRumbleIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    actor = intent.controller
    target_land = _card_by_ref(state, intent.target_land_ref)

    earthbent = False
    counters_added = 0
    fought = False
    fighter_damage_dealt = 0
    opponent_damage_dealt = 0
    earthbend_id = ""

    if (
        target_land is not None
        and getattr(target_land, "zone", None) == "battlefield"
        and _card_controller(target_land) == actor
        and _card_is_land(sink, target_land)
    ):
        # CR 701.66a: animate land as 0/0 creature with haste that's still a land.
        ann = getattr(target_land, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            target_land.annotations = ann
        ann["earthbent"] = True
        ann["base_power"] = 0
        ann["base_toughness"] = 0
        ann["earthbend_source_ref"] = intent.source_ref
        added_types = list(ann.get("added_types") or [])
        if "creature" not in {str(t).lower() for t in added_types}:
            added_types.append("creature")
        if "land" not in {str(t).lower() for t in added_types}:
            added_types.append("land")
        ann["added_types"] = added_types
        granted_kw = list(ann.get("granted_keywords") or [])
        if "haste" not in {str(k).lower() for k in granted_kw}:
            granted_kw.append("haste")
        ann["granted_keywords"] = granted_kw

        # Put N +1/+1 counters on the earthbent land.
        counters = getattr(target_land, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            target_land.counters = counters
        amt = max(0, int(intent.earthbend_amount))
        if amt > 0:
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + amt
            counters_added = amt

        # Register CR 400.7 delayed return-to-battlefield-tapped rider.
        earthbend_id = f"eb_{len(getattr(state, 'events', ()) or ()) + 1}_{target_land.object_id}"
        ann["earthbend_id"] = earthbend_id
        player = (getattr(state, "players", None) or {}).get(actor)
        if player is not None:
            riders = _ensure_stats_list(player, EARTHBEND_RETURN_KEY)
            riders.append(
                {
                    "earthbend_id": earthbend_id,
                    "object_id": str(target_land.object_id),
                    "ref": str(target_land.ref),
                    "owner": _card_owner(target_land),
                    "controller": actor,
                    "source_ref": intent.source_ref,
                    "active": True,
                }
            )
        earthbent = True

        # CR 603.12 reflexive trigger: "When you do, up to one target creature
        # you control fights target creature an opponent controls."
        if intent.fighter_ref and intent.opponent_creature_ref:
            fighter = _card_by_ref(state, intent.fighter_ref)
            opponent_creature = _card_by_ref(state, intent.opponent_creature_ref)
            if (
                fighter is not None
                and opponent_creature is not None
                and getattr(fighter, "zone", None) == "battlefield"
                and getattr(opponent_creature, "zone", None) == "battlefield"
                and _card_controller(fighter) == actor
                and _card_controller(opponent_creature) != actor
                and _card_is_creature(sink, fighter)
                and _card_is_creature(sink, opponent_creature)
            ):
                fighter_power = max(0, _numeric_power(sink, fighter))
                opp_power = max(0, _numeric_power(sink, opponent_creature))
                if fighter_power > 0:
                    opponent_creature.marked_damage = int(
                        getattr(opponent_creature, "marked_damage", 0) or 0
                    ) + fighter_power
                if opp_power > 0:
                    fighter.marked_damage = int(
                        getattr(fighter, "marked_damage", 0) or 0
                    ) + opp_power
                fighter_damage_dealt = fighter_power
                opponent_damage_dealt = opp_power
                fought = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_land_ref": intent.target_land_ref,
        "earthbent": earthbent,
        "earthbend_id": earthbend_id,
        "counters_added": counters_added,
        "fighter_ref": intent.fighter_ref,
        "opponent_creature_ref": intent.opponent_creature_ref,
        "fought": fought,
        "fighter_damage_dealt": fighter_damage_dealt,
        "opponent_damage_dealt": opponent_damage_dealt,
    }
    _record_log(
        sink,
        actor,
        EARTH_RUMBLE_EVENT,
        f"{EARTH_RUMBLE_NAME} resolved",
        details,
    )
    return details


def process_earthbend_return(
    sink: Any,
    card_identifier: str,
    *,
    from_zone: str = "graveyard",
) -> dict[str, Any] | None:
    """Resolve the CR 701.66a delayed return-tapped trigger when an earthbent
    land dies (graveyard) or is exiled (exile).

    Consumes the CR 400.7 rider so the trigger fires at most once per
    earthbend incarnation.
    """
    state = _resolve_state(sink)
    if from_zone not in ("graveyard", "exile"):
        return None
    card = _card_by_object_id_or_ref(state, card_identifier)
    if card is None:
        return None
    card_oid = str(card.object_id)
    card_ref = str(card.ref)

    players = getattr(state, "players", None) or {}
    matched_rider: dict[str, Any] | None = None
    rider_owner_seat = ""
    for seat, player in players.items():
        stats = getattr(player, "stats", None) or {}
        riders = stats.get(EARTHBEND_RETURN_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if rider.get("object_id") == card_oid or rider.get("ref") == card_ref:
                matched_rider = rider
                rider_owner_seat = str(seat)
                break
        if matched_rider is not None:
            break

    if matched_rider is None:
        return None

    matched_rider["active"] = False
    owner = str(matched_rider.get("owner") or _card_owner(card))
    _move_card_to_battlefield_tapped(sink, card, controller=owner, tapped=True)

    # Clear earthbend animation annotations on the new battlefield incarnation (CR 400.7).
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        for key in (
            "earthbent",
            "base_power",
            "base_toughness",
            "earthbend_id",
            "earthbend_source_ref",
            "added_types",
            "granted_keywords",
        ):
            ann.pop(key, None)

    details = {
        "earthbend_id": matched_rider.get("earthbend_id", ""),
        "object_id": card_oid,
        "ref": card_ref,
        "owner": owner,
        "rider_seat": rider_owner_seat,
        "from_zone": from_zone,
        "returned_tapped": True,
    }
    _record_log(
        sink,
        owner,
        EARTHBEND_RETURN_EVENT,
        f"Earthbent land {card_ref} returned to battlefield tapped",
        details,
    )
    return details


def execute_jet_rebel_leader(sink: Any, intent: JetRebelLeaderIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    actor = intent.controller
    player = (getattr(state, "players", None) or {}).get(actor)
    if player is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "looked_refs": (),
            "put_onto_battlefield_ref": "",
            "bottomed_refs": (),
            "tapped_and_attacking": False,
            "defending_player": "",
        }
        _record_log(sink, actor, JET_REBEL_LEADER_EVENT, f"{JET_REBEL_LEADER_NAME} resolved", details)
        return details

    library = player.zones.setdefault("library", [])
    cards = getattr(state, "cards", None) or {}
    look_n = max(0, min(int(intent.look_count), len(library)))
    top_oids = list(library[:look_n])
    looked_cards = [cards[oid] for oid in top_oids if oid in cards]
    looked_refs = tuple(str(getattr(c, "ref", "") or "") for c in looked_cards)

    # Remove looked-at cards from top of library while resolving.
    if look_n > 0:
        del library[:look_n]

    chosen_card = None
    if intent.chosen_ref:
        for c in looked_cards:
            if (
                str(getattr(c, "ref", "") or "") == intent.chosen_ref
                and _card_is_creature(sink, c)
                and _mana_value(sink, c) <= int(intent.max_mana_value)
            ):
                chosen_card = c
                break

    put_ref = ""
    defending = intent.defending_player or _first_opponent_seat(state, actor)
    remaining_oids: list[str] = []

    for oid in top_oids:
        card = cards.get(oid)
        if chosen_card is not None and oid == chosen_card.object_id:
            continue
        if card is not None:
            remaining_oids.append(oid)

    if chosen_card is not None:
        _move_card_to_battlefield_tapped(sink, chosen_card, controller=actor, tapped=True)
        ann = getattr(chosen_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            chosen_card.annotations = ann
        ann["entered_attacking"] = True
        ann["attacking_player"] = defending
        ann["attack_source_ref"] = intent.source_ref
        put_ref = str(chosen_card.ref)

    # Put the remaining cards on the bottom of the library in a deterministic random order.
    if remaining_oids:
        rng = _seeded_rng(state, actor, intent.source_ref)
        rng.shuffle(remaining_oids)
        library.extend(remaining_oids)

    bottomed_refs = tuple(
        str(getattr(cards[oid], "ref", "") or "")
        for oid in remaining_oids
        if oid in cards
    )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "looked_refs": list(looked_refs),
        "put_onto_battlefield_ref": put_ref,
        "bottomed_refs": list(bottomed_refs),
        "tapped_and_attacking": bool(put_ref),
        "defending_player": defending if put_ref else "",
    }
    _record_log(
        sink,
        actor,
        JET_REBEL_LEADER_EVENT,
        f"{JET_REBEL_LEADER_NAME} attack trigger resolved",
        details,
    )
    return details


def execute_p2_b5_48_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, EarthRumbleIntent):
        return execute_earth_rumble(sink, intent)
    if isinstance(intent, JetRebelLeaderIntent):
        return execute_jet_rebel_leader(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_48 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_48_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_48_OPS:
        return None
    state = _resolve_state(host)
    source_obj_id = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    source_card = (getattr(state, "cards", None) or {}).get(source_obj_id) if source_obj_id else None
    source_ref = str(
        raw_effect.get("_source_ref")
        or raw_effect.get("source_ref")
        or (getattr(source_card, "ref", "") if source_card is not None else "")
        or ""
    )
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    bound.setdefault("p2_b5_48_version", 1)

    if op == EARTH_RUMBLE_OP:
        bound.setdefault("earthbend_amount", EARTH_RUMBLE_AMOUNT)
        bound["legal_land_refs"] = list(legal_controlled_land_refs(host, actor))
        bound["legal_controller_creature_refs"] = list(legal_controlled_creature_refs(host, actor))
        bound["legal_opponent_creature_refs"] = list(legal_opponent_creature_refs(host, actor))
        return bound

    if op == JET_REBEL_LEADER_OP:
        look_count = int(bound.get("look_count", JET_LOOK_COUNT))
        max_mv = int(bound.get("max_mana_value", JET_MAX_MANA_VALUE))
        bound["look_count"] = look_count
        bound["max_mana_value"] = max_mv
        bound["looked_refs"] = [
            str(getattr(c, "ref", "") or "")
            for c in top_library_cards(host, actor, look_count)
        ]
        bound["eligible_creature_refs"] = list(
            legal_jet_creature_refs(host, actor, look_count=look_count, max_mana_value=max_mv)
        )
        bound.setdefault("defending_player", _first_opponent_seat(state, actor))
        return bound

    return None


__all__ = [
    "P2B301InvestigateIntent",
    "P2_B3_01_INTENT_TYPES",
    "P2_B3_01_OPS",
    "P2_B3_01_ORACLE_IDS",
    "THE_RANI_INVESTIGATE_CAPABILITY",
    "THE_RANI_INVESTIGATE_DEPS",
    "THE_RANI_INVESTIGATE_EVENT",
    "THE_RANI_INVESTIGATE_HANDLER_ID",
    "THE_RANI_INVESTIGATE_OP",
    "THE_RANI_INVESTIGATE_TEMPLATE_ID",
    "THE_RANI_MARK_CAPABILITY",
    "THE_RANI_MARK_DEPS",
    "THE_RANI_MARK_EFFECT_PREFIX",
    "THE_RANI_MARK_EVENT",
    "THE_RANI_MARK_HANDLER_ID",
    "THE_RANI_MARK_OP",
    "THE_RANI_MARK_TEMPLATE_ID",
    "THE_RANI_MARK_TOKEN_NAME",
    "THE_RANI_NAME",
    "THE_RANI_ORACLE_ID",
    "THE_SEVENTH_DOCTOR_CAPABILITY",
    "THE_SEVENTH_DOCTOR_CAST_EVENT",
    "THE_SEVENTH_DOCTOR_DEPS",
    "THE_SEVENTH_DOCTOR_GUESS_VALUES",
    "THE_SEVENTH_DOCTOR_HANDLER_ID",
    "THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT",
    "THE_SEVENTH_DOCTOR_NAME",
    "THE_SEVENTH_DOCTOR_OP",
    "THE_SEVENTH_DOCTOR_ORACLE_ID",
    "THE_SEVENTH_DOCTOR_REVEAL_EVENT",
    "THE_SEVENTH_DOCTOR_TEMPLATE_ID",
    "TheRaniMarkTokenIntent",
    "TheSeventhDoctorCastIntent",
    "bind_p2_b3_01_effect",
    "card_mana_value",
    "count_controlled_artifacts",
    "execute_p2_b3_01_intent",
    "execute_p2_b3_01_investigate_intent",
    "execute_the_rani_mark_token_intent",
    "execute_the_seventh_doctor_cast_intent",
    "is_battlefield_creature",
    "is_creature_goaded",
]
