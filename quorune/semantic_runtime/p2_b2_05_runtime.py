"""Stage B real runtime handlers, intents, and stack binders for P2 Batch 2 ``p2-sb-20`` (``p2-b2-05``).

1. Knowledge Is Power (``8806ee05-10d5-4492-b672-2f6bcab94be0``)
   - ``KnowledgeIsPowerAnthemHandler`` / ``knowledge_is_power_static_quantity``
     Layer 7c static ability giving creatures you control +X/+X, where X is the number
     of cards you've drawn this turn (from ``player.stats["cards_drawn_by_turn"]``).
2. Mission Briefing (``c3a68018-9eff-47e6-a612-182886d28fe3``)
   - ``MissionBriefingGrantIntent`` / ``execute_mission_briefing_grant_intent``
     Grants paid graveyard cast permission for the chosen instant/sorcery card for the
     current turn and exact ``logical_object_id`` incarnation via the existing
     ``LOYALTY_GRAVEYARD_CAST_FIELD`` hook (which automatically enforces timing rules
     and attaches ``CastGrantRiderBinding("graveyard_exile", ...)`` when cast).
   - Choice handler lives in ``quorune.semantic_choices.p2_b2_05_choices``.
3. Mob Verdict (``cb91e09e-f7fb-44bc-b78f-de29705bd2d6``)
   - Stack binder ``bind_mob_verdict_effect``; secret-council choice handler lives in
     ``quorune.semantic_choices.p2_b2_05_choices`` using ``requires_round_responder``
     so each player's secret vote remains concealed until all active players have voted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectOrigin,
    ContinuousOperation,
    Layer,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KNOWLEDGE_IS_POWER_ORACLE_ID = "8806ee05-10d5-4492-b672-2f6bcab94be0"
KNOWLEDGE_IS_POWER_NAME = "Knowledge Is Power"
KNOWLEDGE_IS_POWER_CAPABILITY = "continuous.anthem.cards_drawn_this_turn"
KNOWLEDGE_IS_POWER_HANDLER_ID = "p2.b2.05.knowledge-is-power-anthem.v1"
KNOWLEDGE_IS_POWER_TEMPLATE_ID = "p2-b2-05-knowledge-is-power-draw-anthem-v1"
KNOWLEDGE_IS_POWER_RUNTIME_DEPS: tuple[str, ...] = (
    "continuous.power_toughness.fixed_anthem",
    "zone.draw.library_to_hand",
)

MISSION_BRIEFING_ORACLE_ID = "c3a68018-9eff-47e6-a612-182886d28fe3"
MISSION_BRIEFING_NAME = "Mission Briefing"
MISSION_BRIEFING_CAPABILITY = "spell.mission_briefing.surveil_and_cast_graveyard_exile"
MISSION_BRIEFING_OP = "p2_b2_05_mission_briefing_choose_graveyard_spell"
MISSION_BRIEFING_HANDLER_ID = "choice.p2_b2_05.mission-briefing.v1"
MISSION_BRIEFING_TEMPLATE_ID = "p2-b2-05-mission-briefing-surveil-gy-cast-v1"
MISSION_BRIEFING_RUNTIME_DEPS: tuple[str, ...] = (
    "library.surveil.fixed_controller",
    "casting.permission.source_graveyard_exile",
    "casting.permission.targeted_graveyard_loyalty",
    "zone.impulse_access.fixed",
)

MOB_VERDICT_ORACLE_ID = "cb91e09e-f7fb-44bc-b78f-de29705bd2d6"
MOB_VERDICT_NAME = "Mob Verdict"
MOB_VERDICT_CAPABILITY = "spell.mob_verdict.secret_council_vote_damage_draw"
MOB_VERDICT_OP = "p2_b2_05_mob_verdict_secret_council"
MOB_VERDICT_HANDLER_ID = "choice.p2_b2_05.mob-verdict-secret-council.v1"
MOB_VERDICT_TEMPLATE_ID = "p2-b2-05-mob-verdict-secret-council-v1"
MOB_VERDICT_REVEAL_EVENT = "p2.b2.05.mob_verdict.votes_revealed"
MOB_VERDICT_RUNTIME_DEPS: tuple[str, ...] = (
    "damage.batch.fixed_set",
    "zone.draw.library_to_hand",
)

P2_B2_05_OPS = frozenset(
    {
        MISSION_BRIEFING_OP,
        MOB_VERDICT_OP,
    }
)


# ---------------------------------------------------------------------------
# 1. Knowledge Is Power — Layer 7c static anthem scaled by cards drawn this turn
# ---------------------------------------------------------------------------

def knowledge_is_power_static_descriptor() -> dict[str, Any]:
    return {
        "handler_id": KNOWLEDGE_IS_POWER_HANDLER_ID,
        "schema_version": 1,
        "event": "characteristics.evaluate",
    }


def knowledge_is_power_static_quantity(
    state: Any,
    source: Any,
    descriptor: Mapping[str, Any],
    fallback: Any,
) -> Any:
    if descriptor.get("handler_id") != KNOWLEDGE_IS_POWER_HANDLER_ID:
        return fallback
    player = state.players.get(source.controller)
    if player is None:
        return 0
    tracker = player.stats.get("cards_drawn_by_turn")
    if not isinstance(tracker, Mapping):
        return 0
    raw = tracker.get(str(state.turn_sequence), 0)
    return raw if type(raw) is int and raw >= 0 else 0


@dataclass(frozen=True, slots=True)
class KnowledgeIsPowerAnthemHandler:
    handler_id: str = KNOWLEDGE_IS_POWER_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.anthem.cards_drawn_this_turn"
    event: str = "characteristics.evaluate"
    source_component_layer: Layer = Layer.POWER_TOUGHNESS
    rule_references: tuple[str, ...] = ("121.1", "604.1", "611.3a", "611.3b", "613.4c")
    capability_dependencies: tuple[str, ...] = KNOWLEDGE_IS_POWER_RUNTIME_DEPS

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        if (
            not isinstance(descriptor, Mapping)
            or type(descriptor.get("schema_version")) is not int
            or FrozenMap(descriptor) != FrozenMap(knowledge_is_power_static_descriptor())
        ):
            raise SemanticNodeError("Knowledge Is Power static descriptor is malformed")

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[ContinuousEffect, ...]:
        self.validate(descriptor)
        count = context.resolved_quantity
        if type(count) is not int or count < 0:
            raise SemanticNodeError("Knowledge Is Power cards-drawn-this-turn count is unavailable")
        if count == 0:
            return ()
        return (
            ContinuousEffect(
                effect_id=f"{context.source_object_id}:{context.component_id}",
                source_id=context.source_object_id,
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                timestamp=context.source_timestamp,
                origin=ContinuousEffectOrigin.STATIC_ABILITY,
                applies=ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                    controller=context.source_controller,
                ),
                operations=(ContinuousOperation("modify_power_toughness", (count, count)),),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Mission Briefing — graveyard spell cast permission + exile replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MissionBriefingGrantIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    source_label: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.source_label,
            )
        ):
            raise SemanticNodeError("Mission Briefing grant intent requires nonempty identities")


def execute_mission_briefing_grant_intent(
    sink: Any,
    intent: MissionBriefingGrantIntent,
) -> str | None:
    """Grant paid graveyard cast permission for this turn and incarnation (CR 601.3 / 614.6 / 400.7)."""
    from ..rules.loyalty_graveyard_cast import LOYALTY_GRAVEYARD_CAST_FIELD

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if (
        card is None
        or card.zone != "graveyard"
        or card.owner != intent.actor
        or card.face_down
        or not card.is_card_object
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    card.annotations[LOYALTY_GRAVEYARD_CAST_FIELD] = {
        "schema_version": 1,
        "player": intent.actor,
        "identity": card.logical_object_id,
        "turn_sequence": sink.state.turn_sequence,
        "source": intent.source_label,
    }
    sink._log(
        intent.actor,
        "permission.cast",
        f"{intent.actor} may cast {card.printed_name} from their graveyard this turn (exile instead of graveyard).",
        {
            "player": intent.actor,
            "object": card.ref,
            "zone": "graveyard",
            "turn_sequence": sink.state.turn_sequence,
            "without_mana_cost": False,
            "exile_instead_of_graveyard": True,
            "reason": intent.source_label,
        },
        importance=2,
    )
    return card.ref


# ---------------------------------------------------------------------------
# Stack-item binding helpers (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b2_05_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == MISSION_BRIEFING_OP:
        if raw_effect.get("p2_b2_05_version") != 1:
            raise ValueError("Mission Briefing effect requires p2_b2_05_version == 1")
        if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
            raise ValueError("Mission Briefing requires an active controller")
        types_any = raw_effect.get("types_any", ("instant", "sorcery"))
        if not isinstance(types_any, (list, tuple)) or tuple(sorted(str(t).casefold() for t in types_any)) != (
            "instant",
            "sorcery",
        ):
            raise ValueError("Mission Briefing types_any must be ['instant', 'sorcery']")
        return {
            "op": MISSION_BRIEFING_OP,
            "p2_b2_05_version": 1,
            "player": item.controller,
            "types_any": ("instant", "sorcery"),
        }
    if op == MOB_VERDICT_OP:
        if raw_effect.get("p2_b2_05_version") != 1:
            raise ValueError("Mob Verdict effect requires p2_b2_05_version == 1")
        if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
            raise ValueError("Mob Verdict requires an active controller")
        damage_per_vote = raw_effect.get("damage_per_vote", 2)
        draw_per_vote = raw_effect.get("draw_per_vote", 1)
        if type(damage_per_vote) is not int or damage_per_vote < 1:
            raise ValueError("Mob Verdict damage_per_vote must be a positive integer")
        if type(draw_per_vote) is not int or draw_per_vote < 1:
            raise ValueError("Mob Verdict draw_per_vote must be a positive integer")
        if "_caster" in raw_effect:
            if raw_effect.get("_caster") != item.controller:
                raise ValueError("Mob Verdict continuation caster must match stack controller")
            player = raw_effect.get("player")
            if type(player) is not str or player not in host.state.players or not host.state.players[player].in_game:
                raise ValueError("Mob Verdict round responder must be an active player")
            order = raw_effect.get("_order")
            votes = raw_effect.get("_votes")
            if not isinstance(order, (list, tuple)) or not isinstance(votes, (list, tuple)):
                raise ValueError("Mob Verdict continuation order/votes are malformed")
            return {
                "op": MOB_VERDICT_OP,
                "p2_b2_05_version": 1,
                "player": player,
                "damage_per_vote": damage_per_vote,
                "draw_per_vote": draw_per_vote,
                "_caster": item.controller,
                "_order": tuple(order),
                "_votes": tuple(tuple(row) for row in votes),
            }
        return {
            "op": MOB_VERDICT_OP,
            "p2_b2_05_version": 1,
            "player": item.controller,
            "damage_per_vote": damage_per_vote,
            "draw_per_vote": draw_per_vote,
        }
    return None


# ---------------------------------------------------------------------------
# Intent dispatch registry hook (called from creation_execution.py)
# ---------------------------------------------------------------------------

P2_B2_05_INTENT_TYPES = (MissionBriefingGrantIntent,)


def execute_p2_b2_05_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MissionBriefingGrantIntent):
        return intent.actor, execute_mission_briefing_grant_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_05 intent {type(intent).__name__}")


__all__ = [
    "KNOWLEDGE_IS_POWER_CAPABILITY",
    "KNOWLEDGE_IS_POWER_HANDLER_ID",
    "KNOWLEDGE_IS_POWER_NAME",
    "KNOWLEDGE_IS_POWER_ORACLE_ID",
    "KNOWLEDGE_IS_POWER_RUNTIME_DEPS",
    "KNOWLEDGE_IS_POWER_TEMPLATE_ID",
    "KnowledgeIsPowerAnthemHandler",
    "MISSION_BRIEFING_CAPABILITY",
    "MISSION_BRIEFING_HANDLER_ID",
    "MISSION_BRIEFING_NAME",
    "MISSION_BRIEFING_OP",
    "MISSION_BRIEFING_ORACLE_ID",
    "MISSION_BRIEFING_RUNTIME_DEPS",
    "MISSION_BRIEFING_TEMPLATE_ID",
    "MOB_VERDICT_CAPABILITY",
    "MOB_VERDICT_HANDLER_ID",
    "MOB_VERDICT_NAME",
    "MOB_VERDICT_OP",
    "MOB_VERDICT_ORACLE_ID",
    "MOB_VERDICT_REVEAL_EVENT",
    "MOB_VERDICT_RUNTIME_DEPS",
    "MOB_VERDICT_TEMPLATE_ID",
    "MissionBriefingGrantIntent",
    "P2_B2_05_INTENT_TYPES",
    "P2_B2_05_OPS",
    "bind_p2_b2_05_effect",
    "execute_mission_briefing_grant_intent",
    "execute_p2_b2_05_intent",
    "knowledge_is_power_static_descriptor",
    "knowledge_is_power_static_quantity",
]
