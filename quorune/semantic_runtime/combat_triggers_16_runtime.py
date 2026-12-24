"""Consolidated P2 Stage B runtime module: combat_triggers_16_runtime.

Bundles: p2_b3_12_runtime, p2_b6_56_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


# === p2_b3_12_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BUTTERBUR_ORACLE_ID = "ec136f6f-015b-4200-97b6-a2c1bf39e135"
BUTTERBUR_NAME = "Butterbur, Bree Innkeeper"
BUTTERBUR_TEMPLATE_ID = "p2-b3-12-butterbur-end-step-food-v1"
BUTTERBUR_CAPABILITY = "trigger.end_step.if_no_food_create_food"
BUTTERBUR_OP = "p2_b3_12_butterbur_end_step_food"
BUTTERBUR_DEPS: tuple[str, ...] = (
    BUTTERBUR_CAPABILITY,
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)

CALL_FOR_AID_ORACLE_ID = "6d650eef-1156-4e3b-8fa8-90a6ee04d9a8"
CALL_FOR_AID_NAME = "Call for Aid"
CALL_FOR_AID_TEMPLATE_ID = "p2-b3-12-call-for-aid-v1"
CALL_FOR_AID_CAPABILITY = "spell.call_for_aid.mass_threaten_opponent_creatures"
CALL_FOR_AID_OP = "p2_b3_12_call_for_aid"
CALL_FOR_AID_DEPS: tuple[str, ...] = (
    CALL_FOR_AID_CAPABILITY,
    "control.gain_until_end_of_turn",
    "permanent.untap.effect",
    "keyword.grant.haste_until_eot",
    "combat.attack.restriction.player_during_next_turn",
    "permanent.sacrifice.prohibition_until_eot",
)

P2_B3_12_OPS: frozenset[str] = frozenset({
    BUTTERBUR_OP,
    CALL_FOR_AID_OP,
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _card_subtypes(host: Any, card: Any) -> set[str]:
    """Return casefolded subtypes for a battlefield permanent."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            subtypes = getattr(result, "subtypes", None)
            if subtypes is not None:
                return {str(s).casefold() for s in subtypes if s}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping):
        raw_subtypes = chars.get("subtypes")
        if raw_subtypes:
            return {str(s).casefold() for s in raw_subtypes if s}
        tl = str(chars.get("type_line") or "")
        if tl:
            _, subs, _ = type_parts(tl)
            return {str(s).casefold() for s in subs if s}
    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        rec = card_db.lookup_by_oracle_id(getattr(card, "oracle_id", "")) if hasattr(card_db, "lookup_by_oracle_id") else None
        if rec is None and hasattr(card_db, "lookup"):
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            if name:
                try:
                    rec = card_db.lookup(str(name))
                except Exception:
                    rec = None
        if rec is not None:
            tl = str(getattr(rec, "type_line", "") or "")
            if tl:
                _, subs, _ = type_parts(tl)
                return {str(s).casefold() for s in subs if s}
    return set()


def _card_is_creature(host: Any, card: Any) -> bool:
    """Return True if a battlefield permanent is currently a creature."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            types = getattr(result, "types", None)
            if types is not None:
                return any(str(t).casefold() == "creature" for t in types)
        except Exception:
            pass
    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping):
        raw_types = chars.get("types")
        if raw_types:
            return any(str(t).casefold() == "creature" for t in raw_types)
        tl = str(chars.get("type_line") or "")
        if tl:
            types, _, _ = type_parts(tl)
            return any(str(t).casefold() == "creature" for t in types)
    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                tl = str(getattr(rec, "type_line", "") or "")
                if tl:
                    types, _, _ = type_parts(tl)
                    return any(str(t).casefold() == "creature" for t in types)
            except Exception:
                pass
    return False


def controller_controls_food(host: Any, controller: str) -> bool:
    """Return True if ``controller`` controls any non-phased-out Food permanent."""
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != controller:
            continue
        if "food" in _card_subtypes(host, card):
            return True
    return False


def _extract_target_opponent(item: Any, controller: str) -> str:
    """Extract the single target opponent seat from a resolving StackItem."""
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        raise ValueError(f"{CALL_FOR_AID_NAME} requires a target opponent")
    raw = targets[0]
    if isinstance(raw, Mapping):
        seat = str(raw.get("id") or raw.get("ref") or raw.get("player") or "").strip()
    else:
        seat = str(raw).strip()
    if not seat or seat == controller:
        raise ValueError(f"{CALL_FOR_AID_NAME} target must be an opponent, got {seat!r}")
    return seat


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ButterburEndStepFoodIntent:
    actor: str
    stack_ref: str
    reason: str = BUTTERBUR_NAME


@dataclass(frozen=True, slots=True)
class CallForAidIntent:
    actor: str
    stack_ref: str
    target_opponent: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = CALL_FOR_AID_NAME


P2_B3_12_INTENT_TYPES = (
    ButterburEndStepFoodIntent,
    CallForAidIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_12_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_12_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op == BUTTERBUR_OP:
        return ButterburEndStepFoodIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            reason=BUTTERBUR_NAME,
        )
    if op == CALL_FOR_AID_OP:
        target_opponent = _extract_target_opponent(item, str(item.controller))
        src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
        src_lid = None
        if isinstance(getattr(item, "context", None), Mapping):
            src_lid = item.context.get("source_logical_object_id") or None
        if src_oid and not src_lid:
            src_card = host.state.cards.get(src_oid)
            if src_card is not None:
                src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
        return CallForAidIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_opponent=target_opponent,
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            reason=CALL_FOR_AID_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_butterbur_end_step_food_intent(
    sink: Any,
    intent: ButterburEndStepFoodIntent,
) -> dict[str, Any]:
    """CR 603.4 intervening-if: create a Food token iff controller controls no Food."""
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return {"created": (), "skipped": "player_not_in_game"}

    if controller_controls_food(sink, intent.actor):
        sink._log(
            intent.actor,
            "trigger.intervening_if_false",
            f"{BUTTERBUR_NAME}: {intent.actor} already controls a Food; no token created.",
            {"controller": intent.actor, "source": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"created": (), "skipped": "controls_food"}

    from ..fixed_token_production import FOOD_TOKEN_CHARACTERISTICS
    from ..token_creation import create_tokens

    food_refs = create_tokens(
        sink,
        intent.actor,
        name="Food Token",
        quantity=1,
        tapped=False,
        characteristics=dict(FOOD_TOKEN_CHARACTERISTICS),
        reason=intent.reason,
    )
    return {"created": tuple(food_refs)}


def execute_call_for_aid_intent(
    sink: Any,
    intent: CallForAidIntent,
) -> dict[str, Any]:
    """Resolve Call for Aid against ``intent.target_opponent``."""
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        commit_continuous_effect,
        create_resolution_continuous_effect,
    )
    from ..control_effects import gain_control_of_refs
    from ..next_turn_attack_restriction_model import ResolvedNextTurnAttackRestriction
    from ..sacrifice_prohibition_model import ResolvedSacrificeProhibition, sacrifice_is_prohibited
    from ..tap_state import set_permanent_tapped

    actor_player = sink.state.players.get(intent.actor)
    opp_player = sink.state.players.get(intent.target_opponent)
    if actor_player is None or not actor_player.in_game:
        return {"stolen": (), "attack_restricted": False, "skipped": "actor_not_in_game"}
    if opp_player is None or not opp_player.in_game or intent.target_opponent == intent.actor:
        return {"stolen": (), "attack_restricted": False, "skipped": "target_illegal"}

    # Snapshot all creatures target opponent currently controls on the battlefield.
    creatures = sorted(
        (
            card
            for card in sink.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller == intent.target_opponent
            and _card_is_creature(sink, card)
        ),
        key=lambda c: c.ref,
    )

    source_oid = intent.source_object_id or None
    source_lid = intent.source_logical_object_id or None
    if source_oid and not source_lid:
        src_card = sink.state.cards.get(source_oid)
        if src_card is not None:
            source_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    source = ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_lid,
        stack_ref=intent.stack_ref,
    )

    stolen_refs: list[str] = []
    if creatures:
        gain_control_of_refs(
            sink,
            actor=intent.actor,
            object_refs=tuple(c.ref for c in creatures),
            controller=intent.actor,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            source=source,
            reason=intent.reason,
        )
        for card in creatures:
            stolen_refs.append(card.ref)
            if card.zone == "battlefield" and not card.phased_out:
                set_permanent_tapped(
                    sink,
                    card.ref,
                    actor=intent.actor,
                    tapped=False,
                    reason=intent.reason,
                    logical_object_id=card.logical_object_id,
                )
            if card.zone == "battlefield" and not card.phased_out:
                create_resolution_continuous_effect(
                    sink,
                    source=source,
                    targets=(card,),
                    layer=Layer.ABILITY,
                    sublayer="6",
                    operations=(ContinuousOperation("add_ability", "Haste"),),
                    duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                )
                sink._log(
                    intent.actor,
                    "effect.modify",
                    f"{card.ref} gained haste until end of turn.",
                    {"object": card.ref, "keywords": ["Haste"], "reason": intent.reason},
                    importance=1,
                    changed_objects=[card.object_id],
                )
            if card.zone == "battlefield" and not sacrifice_is_prohibited(sink.state, card):
                commit_continuous_effect(
                    sink.state,
                    ResolvedSacrificeProhibition(
                        effect_id=f"cannot-sacrifice:{intent.stack_ref}:{card.object_id}",
                        timestamp=sink._next_zone_timestamp(),
                        subject=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
                    ),
                )

    # "You can't attack that player this turn."
    # Note: Uses ResolvedNextTurnAttackRestriction with own_turn=actor.turns_begun,
    # which expires automatically at cleanup of the current turn.
    attack_effect = ResolvedNextTurnAttackRestriction(
        effect_id=f"cant-attack:{intent.stack_ref}:{intent.target_opponent}",
        source_id=intent.stack_ref,
        timestamp=sink._next_zone_timestamp(),
        restricted_player=intent.actor,
        protected_player=intent.target_opponent,
        own_turn=actor_player.turns_begun,
    )
    commit_continuous_effect(sink.state, attack_effect)
    sink._log(
        intent.actor,
        "combat.declaration_restriction",
        f"{intent.actor} can't attack {intent.target_opponent} this turn ({CALL_FOR_AID_NAME}).",
        {
            "player": intent.actor,
            "protected_player": intent.target_opponent,
            "own_turn": attack_effect.own_turn,
            "continuous_effect": attack_effect.effect_id,
            "stolen_creatures": stolen_refs,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[c.object_id for c in creatures],
        changed_players=[intent.actor, intent.target_opponent],
    )

    return {
        "stolen": tuple(stolen_refs),
        "attack_restricted": True,
        "attack_restriction_id": attack_effect.effect_id,
    }


def execute_p2_b3_12_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, ButterburEndStepFoodIntent):
        return execute_butterbur_end_step_food_intent(sink, intent)
    if isinstance(intent, CallForAidIntent):
        return execute_call_for_aid_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-12 intent: {type(intent).__name__}")


# No custom SemanticHandler classes needed; both ops bind directly via
# bind_p2_b3_12_effect and execute via execute_p2_b3_12_intent.
P2_B3_12_HANDLERS: tuple[Any, ...] = ()


# === p2_b6_56_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MAEVE_ORACLE_ID = "2494daad-c81d-4a80-ba5d-e7011af8de46"
MAEVE_NAME = "Maeve, Insidious Singer"
MAEVE_TEMPLATE_ID = "p2-b6-56-maeve-insidious-singer-v1"
MAEVE_OP = "p2_b6_56_maeve_insidious_singer"
MAEVE_HANDLER_ID = "choice.p2_b6_56.maeve_insidious_singer.v1"
MAEVE_CAPABILITY = "activated.maeve_insidious_singer.goad_delayed_attack_draw"
MAEVE_EVENT = "p2.b6_56.maeve_insidious_singer.resolved"
MAEVE_TRIGGER_EVENT = "p2.b6_56.maeve_insidious_singer.attack_draw"
MAEVE_GOAD_STATS_KEY = "p2_b6_56_maeve_goad_records"
MAEVE_WATCHER_STATS_KEY = "p2_b6_56_maeve_attack_watchers"
MAEVE_MANA_COST = "{2}{U}"

SPLIT_DECISION_ORACLE_ID = "5f725d51-e133-488c-9ca9-1c7b0523b5bd"
SPLIT_DECISION_NAME = "Split Decision"
SPLIT_DECISION_TEMPLATE_ID = "p2-b6-56-split-decision-v1"
SPLIT_DECISION_OP = "p2_b6_56_split_decision"
SPLIT_DECISION_VOTE_OP = "p2_b6_56_split_decision_vote"
SPLIT_DECISION_HANDLER_ID = "choice.p2_b6_56.split_decision.v1"
SPLIT_DECISION_VOTE_HANDLER_ID = "choice.p2_b6_56.split_decision_vote.v1"
SPLIT_DECISION_CAPABILITY = "spell.split_decision.will_of_the_council_counter_or_copy"
SPLIT_DECISION_EVENT = "p2.b6_56.split_decision.resolved"
SPLIT_DECISION_COUNTER_EVENT = "p2.b6_56.split_decision.countered"
SPLIT_DECISION_COPY_EVENT = "p2.b6_56.split_decision.copied"
SPLIT_DECISION_STATS_KEY = "p2_b6_56_split_decision_records"
SPLIT_DECISION_OPTIONS: tuple[str, ...] = ("denial", "duplication")

P2_B6_56_ORACLE_IDS: dict[str, str] = {
    MAEVE_NAME: MAEVE_ORACLE_ID,
    SPLIT_DECISION_NAME: SPLIT_DECISION_ORACLE_ID,
}

P2_B6_56_OPS: frozenset[str] = frozenset(
    {
        MAEVE_OP,
        SPLIT_DECISION_OP,
        SPLIT_DECISION_VOTE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------







def _voting_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    raw_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not raw_order:
        return (controller,) if controller else ()
    ordered = apnap_order(raw_order, controller) if controller in raw_order else raw_order
    active = tuple(
        seat
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )
    return active






def _card_type_line(host_or_query: Any, card: Any) -> str:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        oid = getattr(card, "oracle_id", None)
        if oid:
            try:
                rec = card_db.by_oracle_id(oid)
                if rec is not None:
                    tl = getattr(rec, "type_line", None) or (
                        rec.get("type_line") if isinstance(rec, Mapping) else None
                    )
                    if tl:
                        return str(tl)
            except Exception:
                pass
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            try:
                rec = card_db.lookup(name)
                if rec is not None:
                    tl = getattr(rec, "type_line", None) or (
                        rec.get("type_line") if isinstance(rec, Mapping) else None
                    )
                    if tl:
                        return str(tl)
            except Exception:
                pass
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if tl:
            return str(tl)
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if _is_creature_card(host_or_query, card):
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(sorted(set(refs)))


def _stack_item_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    return next(
        (entry for entry in stack if getattr(entry, "ref", None) == ref),
        None,
    )


def _stack_item_type_line(host_or_query: Any, stack_item: Any) -> str:
    ctx = getattr(stack_item, "context", None)
    if isinstance(ctx, Mapping):
        tl = ctx.get("type_line")
        if tl:
            return str(tl)
    card_oid = getattr(stack_item, "card_object_id", None)
    if card_oid:
        card = _card_by_object_id_or_ref(host_or_query, str(card_oid))
        if card is not None:
            return _card_type_line(host_or_query, card)
    src_oid = getattr(stack_item, "source_object_id", None)
    if src_oid:
        card = _card_by_object_id_or_ref(host_or_query, str(src_oid))
        if card is not None:
            return _card_type_line(host_or_query, card)
    return ""


def _is_instant_or_sorcery_spell(host_or_query: Any, stack_item: Any) -> bool:
    if stack_item is None:
        return False
    kind = str(getattr(stack_item, "kind", "") or "").lower()
    if kind and kind != "spell":
        return False
    tl = _stack_item_type_line(host_or_query, stack_item)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "instant" in types or "sorcery" in types


def _legal_instant_or_sorcery_stack_refs(
    host_or_query: Any,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    refs: list[str] = []
    for entry in stack:
        ref = str(getattr(entry, "ref", "") or "")
        if not ref or ref == exclude_ref:
            continue
        if _is_instant_or_sorcery_spell(host_or_query, entry):
            refs.append(ref)
    return tuple(refs)




def _ensure_player_stat_list(player: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        player.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _draw_one_card(sink: Any, seat: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            drawn = draw_fn(seat, 1)
            if isinstance(drawn, (list, tuple)) and drawn:
                return str(drawn[0])
            return None
        except Exception:
            pass
    state = _resolve_state(sink)
    player = state.players.get(seat)
    if player is None:
        return None
    library = player.zones.get("library")
    hand = player.zones.get("hand")
    if not library or hand is None:
        return None
    oid = str(library.pop(0))
    hand.append(oid)
    card = state.cards.get(oid)
    if card is not None:
        card.zone = "hand"
    return oid


def _move_countered_spell_to_graveyard(sink: Any, target_item: Any, actor: str) -> str | None:
    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    if isinstance(stack, list) and target_item in stack:
        stack.remove(target_item)
    card_oid = getattr(target_item, "card_object_id", None)
    if not card_oid:
        return None
    card = state.cards.get(str(card_oid))
    if card is None:
        return None
    owner = str(getattr(card, "owner", None) or getattr(target_item, "controller", actor))
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        try:
            ZoneTransitionOwner(sink).move_card(str(card_oid), "graveyard", actor=actor)
            return str(card_oid)
        except Exception:
            pass
    owner_player = state.players.get(owner)
    if owner_player is not None:
        src_zone = owner_player.zones.get("stack")
        if isinstance(src_zone, list) and str(card_oid) in src_zone:
            src_zone.remove(str(card_oid))
        gy = owner_player.zones.setdefault("graveyard", [])
        if str(card_oid) not in gy:
            gy.append(str(card_oid))
    card.zone = "graveyard"
    return str(card_oid)


def _create_spell_copy_on_stack(
    sink: Any,
    target_item: Any,
    *,
    controller: str,
    new_targets: tuple[str, ...] = (),
) -> Any:
    from ..entity_models import StackItem

    state = _resolve_state(sink)
    stack = state.stack
    copy_index = 1
    existing_refs = {str(getattr(entry, "ref", "")) for entry in stack}
    base_ref = f"{target_item.ref}:copy"
    copy_ref = f"{base_ref}:{copy_index}"
    while copy_ref in existing_refs:
        copy_index += 1
        copy_ref = f"{base_ref}:{copy_index}"

    src_ctx = dict(getattr(target_item, "context", None) or {})
    src_ctx["is_copy"] = True
    src_ctx["copy_of"] = str(target_item.ref)
    src_ctx["copied_by"] = controller
    if new_targets:
        src_ctx["targets"] = list(new_targets)
        src_ctx["new_targets_chosen"] = True

    tl = _stack_item_type_line(sink, target_item)
    if tl and "type_line" not in src_ctx:
        src_ctx["type_line"] = tl

    copy_item = StackItem(
        ref=copy_ref,
        stack_id=copy_ref,
        label=f"{getattr(target_item, 'label', 'Spell')} (Copy)",
        kind="spell",
        controller=controller,
        source_object_id=str(getattr(target_item, "source_object_id", "") or ""),
        card_object_id=None,
        context=src_ctx,
    )
    stack.append(copy_item)
    return copy_item


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MaeveInsidiousSingerGoadIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    turn_sequence: int
    reason: str = f"{MAEVE_NAME} goads target creature and watches for attacks this turn."


@dataclass(frozen=True)
class SplitDecisionResolveIntent:
    controller: str
    source_ref: str
    target_ref: str
    order: tuple[str, ...]
    votes: tuple[tuple[str, str], ...]
    new_targets: tuple[str, ...] = ()
    reason: str = f"{SPLIT_DECISION_NAME} resolves will of the council vote."


P2_B6_56_INTENT_TYPES: tuple[type, ...] = (
    MaeveInsidiousSingerGoadIntent,
    SplitDecisionResolveIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_maeve_goad(
    sink: Any,
    intent: MaeveInsidiousSingerGoadIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = state.players.get(intent.controller)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat: {intent.controller}")

    target_card = _card_by_ref(sink, intent.target_ref)
    if target_card is None or not _is_creature_card(sink, target_card):
        result = {
            "event": MAEVE_EVENT,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "goaded": False,
            "watcher_registered": False,
            "reason": "target_no_longer_legal",
        }
        _log_event(
            sink,
            intent.controller,
            MAEVE_EVENT,
            f"{MAEVE_NAME} ability skipped because target is no longer a creature on the battlefield.",
            result,
        )
        return intent.controller, result

    turns_begun = int(getattr(player, "turns_begun", 0) or 0)
    expires_at = turns_begun + 1
    goad_applied = False
    prevented = False

    prohibition_fn = getattr(sink, "_goad_prohibition_source", None)
    if callable(prohibition_fn):
        try:
            prohibition = prohibition_fn(target_card)
            if prohibition is not None:
                prevented = True
        except Exception:
            pass

    if not prevented:
        goaded_by = getattr(target_card, "goaded_by", None)
        if isinstance(goaded_by, list):
            already = any(
                getattr(d, "player", None) == intent.controller for d in goaded_by
            )
            if not already:
                try:
                    from ..entity_models import GoadDesignation

                    goaded_by.append(
                        GoadDesignation(
                            player=intent.controller,
                            expires_at_turns_begun=expires_at,
                        )
                    )
                except Exception:
                    goaded_by.append(intent.controller)
            goad_applied = True
        else:
            goad_applied = True

    goad_record = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_object_id": str(target_card.object_id),
        "target_ref": str(target_card.ref),
        "goaded_by": intent.controller,
        "turn_sequence": intent.turn_sequence,
        "expires_at_turns_begun": expires_at,
        "prevented": prevented,
    }
    _ensure_player_stat_list(player, MAEVE_GOAD_STATS_KEY).append(goad_record)

    # CR 603.7: Register delayed trigger for this turn scoped to the exact object (CR 400.7),
    # even if the creature was already goaded by this player.
    watcher_record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_object_id": str(target_card.object_id),
        "target_ref": str(target_card.ref),
        "turn_sequence": intent.turn_sequence,
        "active": True,
    }
    _ensure_player_stat_list(player, MAEVE_WATCHER_STATS_KEY).append(watcher_record)

    result = {
        "event": MAEVE_EVENT,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_object_id": str(target_card.object_id),
        "target_ref": str(target_card.ref),
        "goaded": goad_applied and not prevented,
        "prevented": prevented,
        "watcher_registered": True,
        "turn_sequence": intent.turn_sequence,
        "expires_at_turns_begun": expires_at,
    }
    _log_event(
        sink,
        intent.controller,
        MAEVE_EVENT,
        f"{MAEVE_NAME} goaded {target_card.ref} and registered delayed attack-draw trigger.",
        result,
    )
    return intent.controller, result


def resolve_maeve_attack_draw_triggers(
    sink: Any,
    attacker_ref: str,
    defender_seat: str,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Fire Maeve's delayed triggered ability whenever the goaded creature
    attacks one of the ability controller's opponents this turn.
    """
    state = _resolve_state(sink)
    current_turn = _current_turn_sequence(sink) if turn_sequence is None else turn_sequence
    attacker = _card_by_ref(sink, attacker_ref)
    if attacker is None:
        return []
    attacker_oid = str(attacker.object_id)

    triggered: list[dict[str, Any]] = []
    for seat, player in (getattr(state, "players", None) or {}).items():
        if not bool(getattr(player, "in_game", True)):
            continue
        stats = getattr(player, "stats", None)
        if not isinstance(stats, dict):
            continue
        watchers = stats.get(MAEVE_WATCHER_STATS_KEY)
        if not isinstance(watchers, list):
            continue
        for w in watchers:
            if not isinstance(w, dict) or not w.get("active", True):
                continue
            if w.get("target_object_id") != attacker_oid:
                continue
            if w.get("turn_sequence") != current_turn:
                continue
            # Must be attacking one of the watcher controller's opponents.
            if defender_seat == seat:
                continue
            defender_player = state.players.get(defender_seat)
            if defender_player is None or not bool(getattr(defender_player, "in_game", True)):
                continue
            drawn_oid = _draw_one_card(sink, seat)
            detail = {
                "event": MAEVE_TRIGGER_EVENT,
                "controller": seat,
                "attacker_ref": attacker_ref,
                "attacker_object_id": attacker_oid,
                "defender_seat": defender_seat,
                "turn_sequence": current_turn,
                "drawn_object_id": drawn_oid,
            }
            _log_event(
                sink,
                seat,
                MAEVE_TRIGGER_EVENT,
                f"{seat} drew a card from {MAEVE_NAME}'s delayed trigger ({attacker_ref} attacked {defender_seat}).",
                detail,
            )
            triggered.append(detail)
    return triggered


def _execute_split_decision(
    sink: Any,
    intent: SplitDecisionResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = state.players.get(intent.controller)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat: {intent.controller}")

    denial_votes = sum(1 for _, choice in intent.votes if choice == "denial")
    duplication_votes = sum(1 for _, choice in intent.votes if choice == "duplication")
    outcome = "counter" if denial_votes > duplication_votes else "copy"

    target_item = _stack_item_by_ref(sink, intent.target_ref)
    if target_item is None:
        result = {
            "event": SPLIT_DECISION_EVENT,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "outcome": "no_target",
            "denial_votes": denial_votes,
            "duplication_votes": duplication_votes,
            "votes": [[seat, choice] for seat, choice in intent.votes],
            "order": list(intent.order),
        }
        _ensure_player_stat_list(player, SPLIT_DECISION_STATS_KEY).append(result)
        _log_event(
            sink,
            intent.controller,
            SPLIT_DECISION_EVENT,
            f"{SPLIT_DECISION_NAME} resolved with no target spell remaining on the stack.",
            result,
        )
        return intent.controller, result

    countered_oid: str | None = None
    copy_ref: str | None = None
    if outcome == "counter":
        countered_oid = _move_countered_spell_to_graveyard(sink, target_item, intent.controller)
        _log_event(
            sink,
            intent.controller,
            SPLIT_DECISION_COUNTER_EVENT,
            f"{SPLIT_DECISION_NAME} countered {intent.target_ref} ({denial_votes} denial vs {duplication_votes} duplication).",
            {
                "target_ref": intent.target_ref,
                "countered_object_id": countered_oid,
                "denial_votes": denial_votes,
                "duplication_votes": duplication_votes,
            },
        )
    else:
        copy_item = _create_spell_copy_on_stack(
            sink,
            target_item,
            controller=intent.controller,
            new_targets=intent.new_targets,
        )
        copy_ref = str(copy_item.ref)
        _log_event(
            sink,
            intent.controller,
            SPLIT_DECISION_COPY_EVENT,
            f"{SPLIT_DECISION_NAME} copied {intent.target_ref} as {copy_ref} ({denial_votes} denial vs {duplication_votes} duplication).",
            {
                "target_ref": intent.target_ref,
                "copy_ref": copy_ref,
                "new_targets": list(intent.new_targets),
                "denial_votes": denial_votes,
                "duplication_votes": duplication_votes,
            },
        )

    result = {
        "event": SPLIT_DECISION_EVENT,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "outcome": outcome,
        "denial_votes": denial_votes,
        "duplication_votes": duplication_votes,
        "votes": [[seat, choice] for seat, choice in intent.votes],
        "order": list(intent.order),
        "countered_object_id": countered_oid,
        "copy_ref": copy_ref,
    }
    _ensure_player_stat_list(player, SPLIT_DECISION_STATS_KEY).append(result)
    _log_event(
        sink,
        intent.controller,
        SPLIT_DECISION_EVENT,
        f"{SPLIT_DECISION_NAME} finished vote with outcome '{outcome}'.",
        result,
    )
    return intent.controller, result


def execute_p2_b6_56_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MaeveInsidiousSingerGoadIntent):
        return _execute_maeve_goad(sink, intent)
    if isinstance(intent, SplitDecisionResolveIntent):
        return _execute_split_decision(sink, intent)
    raise TypeError(f"Unsupported p2_b6_56 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_56_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B6_56_OPS:
        return None
    controller = str(getattr(item, "controller", "") or "")
    source_ref = str(getattr(item, "ref", "") or "")
    source_object_id = str(getattr(item, "source_object_id", "") or "")

    bound: dict[str, Any] = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    bound["source_object_id"] = source_object_id
    bound.setdefault("player", controller)
    bound.setdefault("turn_sequence", _current_turn_sequence(host))

    if op == SPLIT_DECISION_OP and "order" not in bound:
        bound["order"] = list(_voting_order(host, controller))
        bound.setdefault("votes", [])
        if "target_ref" not in bound:
            ctx = getattr(item, "context", None)
            if isinstance(ctx, Mapping):
                targets = ctx.get("targets")
                if isinstance(targets, (list, tuple)) and targets:
                    bound["target_ref"] = str(targets[0])
    return bound
