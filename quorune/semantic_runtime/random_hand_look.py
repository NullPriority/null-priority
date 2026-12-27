"""Random selection from a live hand, with separate private and public instructions."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from random import Random
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..rules.delayed_draw_capability_shapes import fixed_next_turn_draw_node_capabilities
from ..rules import random_hand_exile_cast as public_exile
from .context import SemanticNodeError, SemanticSourceContext

LOOK_RANDOM_HAND_CARD_OPERATION = "look_random_hand_card"
LOOK_RANDOM_HAND_CARD_MECHANIC = "random-target-hand-look"
LOOK_RANDOM_HAND_CARD_CAPABILITY = "hand.look.random_target_player"
LOOK_RANDOM_HAND_DELAYED_DRAW_TEMPLATE = "look-random-hand-card-next-turn-draw-v1"
_PLAYER_TARGET_SCHEMA = {
    "zones": ["player"],
    "categories": ["player"],
    "player_relation": "any",
    "count": 1,
}


def look_random_hand_card_effect(player: str = "$target.0") -> dict[str, Any]:
    return {"op": LOOK_RANDOM_HAND_CARD_OPERATION, "player": player}


def look_random_hand_card_target_schema() -> dict[str, Any]:
    return dict(_PLAYER_TARGET_SCHEMA)


def random_hand_look_delayed_draw_template(text: str):
    """Compile 'Look at a card at random in target player's hand. You draw a card at the beginning of the next turn's upkeep.'"""
    import re

    from ..compiler.delayed_draw_templates import FixedNextTurnDrawTemplate, fixed_next_turn_upkeep_draw_effect_template

    normalized = " ".join(text.strip().split()).replace("’", "'")
    match = re.fullmatch(
        r"Look at a card at random in target player's hand\. (?:You )?(?P<followup>draw a card at the beginning of the next turn's upkeep\.)",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    if fixed_next_turn_upkeep_draw_effect_template(match["followup"]) is None:
        return None
    _name, followup, _schema, draw_mechanics = FixedNextTurnDrawTemplate().compiled()
    return (
        LOOK_RANDOM_HAND_DELAYED_DRAW_TEMPLATE,
        (look_random_hand_card_effect(), *followup),
        look_random_hand_card_target_schema(),
        (LOOK_RANDOM_HAND_CARD_MECHANIC, "cr-115-targets", *draw_mechanics),
    )


def random_hand_look_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        LOOK_RANDOM_HAND_CARD_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == LOOK_RANDOM_HAND_CARD_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        LOOK_RANDOM_HAND_CARD_MECHANIC not in mechanics
        or "cr-115-targets" not in mechanics
        or len(effects) != 2
        or thaw_value(target_schema) != _PLAYER_TARGET_SCHEMA
        or type(target_schema["count"]) is not int
        or thaw_value(effects[0]) != look_random_hand_card_effect()
    ):
        return ()
    followup = fixed_next_turn_draw_node_capabilities(
        effects=effects[1:], target_schema=None, mechanic_ids=mechanics,
    )
    if not followup:
        return ()
    return tuple(sorted({LOOK_RANDOM_HAND_CARD_CAPABILITY, "target.revalidate_resolution", *followup}))


def random_hand_look_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        LOOK_RANDOM_HAND_CARD_MECHANIC not in program.coverage
        and LOOK_RANDOM_HAND_CARD_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == LOOK_RANDOM_HAND_CARD_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = random_hand_look_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Random target hand look requires its exact target and delayed upkeep draw")
    return required


def is_closed_random_hand_look_program(program) -> bool:
    owners = random_hand_look_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class LookRandomHandCardIntent:
    actor: str
    player: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.player, self.reason)):
            raise ValueError("Random hand look intent requires exact actor, player, and reason")


@dataclass(frozen=True, slots=True)
class LookRandomHandCardHandler:
    operation: str = LOOK_RANDOM_HAND_CARD_OPERATION
    handler_id: str = "generic.look-random-hand-card.v1"
    schema_version: int = 1
    family: str = LOOK_RANDOM_HAND_CARD_CAPABILITY
    rule_references: tuple[str, ...] = ("402.3", "608.2b", "608.2c", "608.2h")
    capability_dependencies: tuple[str, ...] = ("target.revalidate_resolution",)

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "player", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or "player" not in effect
        ):
            raise SemanticNodeError("Random hand look fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            player = effect["player"]
            context.query.require_active_seat(player)
            intent = LookRandomHandCardIntent(
                actor=context.actor,
                player=player,
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


@dataclass(frozen=True, slots=True)
class RevealRandomHandCardIntent(LookRandomHandCardIntent):
    """Public operation on the existing player-intent route, never a selectable card."""

    source: SemanticSourceContext
    replacement_selections: tuple = ()

    def __post_init__(self):
        from .zone_move_intent import _freeze_replacement_selections

        LookRandomHandCardIntent.__post_init__(self)
        if (not isinstance(self.source, SemanticSourceContext) or self.actor == self.player
                or self.source.instruction_pointer != 0):
            raise ValueError("A random reveal requires the original opposing activation")
        if not isinstance(self.replacement_selections, (list, tuple)):
            raise ValueError("Invalid replacement selections")
        object.__setattr__(self, "replacement_selections", _freeze_replacement_selections(
            self.replacement_selections, family="Random hand exile",
        ))


@dataclass(frozen=True, slots=True)
class RevealRandomHandCardHandler:
    operation: str = public_exile.OPERATION
    handler_id: str = "generic.reveal-random-hand-exile-cast.v1"
    schema_version: int = 1
    family: str = public_exile.CAPABILITY
    rule_references: tuple[str, ...] = ("400.7", "603.7", "608.2b", "608.2c", "701.20a")
    capability_dependencies: tuple[str, ...] = public_exile.DEPENDENCIES

    def lower(self, effect, context):
        from .intents import IntentPlan

        try:
            player = public_exile.validate_instruction(effect)
            context.query.require_active_seat(context.actor)
            context.query.require_active_seat(player)
            intent = RevealRandomHandCardIntent(
                context.actor, player, effect.get("reason") or context.default_reason,
                context.source, effect.get("_replacement_selections", ()),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def _random_hand_card(host, intent, hand_ids):
    domain = "random-hand-look-v1"
    if isinstance(intent, RevealRandomHandCardIntent):
        domain = f"random-hand-reveal-v1|{intent.source.stack_ref}"
    rng = Random(
        f"{host.state.config.seed}|{domain}|{host.state.revision}|"
        f"{host.state.event_sequence}|{intent.actor}|{intent.player}"
    )
    card = host.state.cards.get(rng.choice(hand_ids))
    if card is None or card.zone != "hand" or card.owner != intent.player:
        raise GameRuleError("Target hand membership changed before random selection")
    return card


def _public_reveal(host, intent, hand_ids):
    from ..effect_runtime.hand_inspection import commit_selected_hand_reveal, validate_entry_hand_reveal

    item = public_exile.require_activation(host, intent)
    retained = public_exile.pending_selection(host, item, intent)
    if retained is None:
        if not hand_ids:
            return None
        card = _random_hand_card(host, intent, hand_ids)
        selection = {
            "object_id": card.object_id, "logical_object_id": card.logical_object_id,
            "ref": card.ref, "player": intent.player, "oracle_id": card.oracle_id,
            "name": host.display_name(card.object_id),
        }
        validate_entry_hand_reveal(host, selection)
        commit_selected_hand_reveal(
            host, selection, source_ref=item.ref, summary="A random hand card was revealed.",
        )
    else:
        card = retained
    return public_exile.resolve_revealed_card(host, item, intent, card)


def execute_look_random_hand_card(host: Any, intent: LookRandomHandCardIntent) -> str | None:
    """Dispatch only the typed public variant away from the private look."""
    host._require_seat(intent.actor, in_game=True)
    host._require_seat(intent.player, in_game=True)
    hand_ids = tuple(host.state.players[intent.player].zones["hand"])
    if isinstance(intent, RevealRandomHandCardIntent):
        return _public_reveal(host, intent, hand_ids)
    if not hand_ids:
        host._log(
            intent.actor,
            "hand.look.random_empty",
            f"{intent.player} had no cards in hand to look at.",
            {"player": intent.player, "count": 0, "reason": intent.reason},
            importance=1,
            changed_players=[intent.player],
        )
        return None
    card = _random_hand_card(host, intent, hand_ids)
    known_to = getattr(card, "known_to", None)
    if known_to is not None:
        card.known_to = sorted(set(known_to).union({intent.actor}))
    host._log(
        intent.actor,
        "hand.look.random",
        f"{intent.actor} looked at a card at random in {intent.player}'s hand.",
        {
            "player": intent.player,
            "object": card.ref,
            "card": host.display_name(card.object_id),
            "reason": intent.reason,
        },
        visibility=[intent.actor, "analyst"],
        importance=1,
        changed_objects=[card.object_id],
        changed_players=[intent.player],
    )
    return card.ref
