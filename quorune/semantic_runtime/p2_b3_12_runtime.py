"""Stage B semantic runtime for P2 Bundle ``p2-b3-12`` (``p2-sb-72``).

Cards wired end-to-end:
1. Butterbur, Bree Innkeeper (``ec136f6f-015b-4200-97b6-a2c1bf39e135``)
   - ``{2}{G}{W}`` Legendary Creature — Human Peasant (3/3)
   - ``At the beginning of your end step, if you don't control a Food, create a Food token.``
   - Intervening-if (CR 603.4): re-checked on resolution before creating the Food token.
   - Reuses ``FOOD_TOKEN_CHARACTERISTICS`` and ``quorune.token_creation.create_tokens``.

2. Call for Aid (``6d650eef-1156-4e3b-8fa8-90a6ee04d9a8``)
   - ``{4}{R}`` Sorcery
   - ``Gain control of all creatures target opponent controls until end of turn.
      Untap those creatures. They gain haste until end of turn.
      You can't attack that player this turn. You can't sacrifice those creatures this turn.``
   - Reuses ``gain_control_of_refs``, ``set_permanent_tapped``, Layer 6 haste via
     ``create_resolution_continuous_effect``, ``ResolvedNextTurnAttackRestriction``
     (with ``own_turn=state.players[actor].turns_begun``), and
     ``ResolvedSacrificeProhibition``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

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
