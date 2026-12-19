"""Closed death-triggered graveyard Adventure cast permission (Hildibrand / Mosswood)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .context import SemanticNodeError

GRAVEYARD_ADVENTURE_OPERATION = "grant_graveyard_adventure_permission"
GRAVEYARD_ADVENTURE_MECHANIC = "death-grant-graveyard-adventure-until-next-turn"
GRAVEYARD_ADVENTURE_CAPABILITY = "casting.permission.graveyard_adventure_until_end_of_next_turn"
GRAVEYARD_ADVENTURE_TEMPLATE = "death-graveyard-adventure-until-next-turn-v1"
GRAVEYARD_ADVENTURE_PERMISSION = "graveyard_adventure_cast_permission"


def graveyard_adventure_effect() -> dict[str, Any]:
    return {"op": GRAVEYARD_ADVENTURE_OPERATION, "source": "$source"}


def graveyard_adventure_template(text: str):
    import re

    normalized = " ".join(text.strip().split()).replace("’", "'")
    if re.fullmatch(
        r"you may cast it from your graveyard as an Adventure until the end of your next turn\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        GRAVEYARD_ADVENTURE_TEMPLATE,
        (graveyard_adventure_effect(),),
        None,
        (GRAVEYARD_ADVENTURE_MECHANIC,),
    )


def graveyard_adventure_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        GRAVEYARD_ADVENTURE_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == GRAVEYARD_ADVENTURE_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        GRAVEYARD_ADVENTURE_MECHANIC not in mechanics
        or target_schema is not None
        or len(effects) != 1
        or thaw_value(effects[0]) != graveyard_adventure_effect()
    ):
        return ()
    return (
        GRAVEYARD_ADVENTURE_CAPABILITY,
        "casting.lifecycle.adventure",
    )


def graveyard_adventure_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        GRAVEYARD_ADVENTURE_MECHANIC not in program.coverage
        and GRAVEYARD_ADVENTURE_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == GRAVEYARD_ADVENTURE_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = graveyard_adventure_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Graveyard Adventure permission requires its exact untargeted effect")
    return required


def is_closed_graveyard_adventure_program(program) -> bool:
    owners = graveyard_adventure_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


def _is_immediate_graveyard_successor(prior_logical_id: str | None, current_logical_id: str) -> bool:
    if not prior_logical_id:
        return False
    prior_phys, _, prior_gen = prior_logical_id.rpartition("@")
    curr_phys, _, curr_gen = current_logical_id.rpartition("@")
    if not prior_phys or prior_phys != curr_phys:
        return False
    try:
        return int(curr_gen) == int(prior_gen) + 1
    except ValueError:
        return False


def _adventure_face_name(record: Any) -> str | None:
    from ..characteristic_evaluation import type_parts

    if record is None or record.layout != "adventure":
        return None
    matches = [
        str(face["name"])
        for face in record.faces
        if "adventure" in type_parts(str(face.get("type_line") or ""))[1]
    ]
    return matches[0] if len(matches) == 1 else None


def graveyard_adventure_cast_permission(
    host: Any, seat: str, card: Any, *, require_face: bool = True,
) -> bool:
    raw = card.annotations.get(GRAVEYARD_ADVENTURE_PERMISSION)
    if raw is None:
        return False
    if (
        not isinstance(raw, Mapping)
        or set(raw) != {
            "schema_version", "player", "object_id", "logical_object_id",
            "adventure_face", "expires_after_turns_begun",
        }
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
        or any(
            type(raw[k]) is not str or not raw[k]
            for k in ("player", "object_id", "logical_object_id", "adventure_face")
        )
        or type(raw["expires_after_turns_begun"]) is not int
    ):
        raise ValueError("Graveyard Adventure permission has malformed zone-bound identity")
    if (
        card.zone != "graveyard"
        or card.object_id != raw["object_id"]
        or card.logical_object_id != raw["logical_object_id"]
        or seat != raw["player"]
    ):
        return False
    player = host.state.players.get(seat)
    if player is None or player.turns_begun > raw["expires_after_turns_begun"]:
        return False
    current = host.state.cards.get(card.object_id)
    if (
        current is None
        or current.zone != "graveyard"
        or current.logical_object_id != card.logical_object_id
        or current.annotations.get(GRAVEYARD_ADVENTURE_PERMISSION) != raw
    ):
        return False
    record = host.card_record(card)
    if _adventure_face_name(record) != raw["adventure_face"]:
        return False
    if not require_face:
        return True
    face = card.active_face or str(record.faces[0]["name"])
    return face == raw["adventure_face"]


def expire_graveyard_adventure_permissions(state: Any, *, active_player: str) -> None:
    player = state.players.get(active_player)
    if player is None:
        return
    turns = player.turns_begun
    for card in state.cards.values():
        raw = card.annotations.get(GRAVEYARD_ADVENTURE_PERMISSION)
        if not isinstance(raw, Mapping):
            continue
        if (
            raw.get("player") == active_player
            and type(raw.get("expires_after_turns_begun")) is int
            and turns >= raw["expires_after_turns_begun"]
        ):
            card.annotations.pop(GRAVEYARD_ADVENTURE_PERMISSION, None)


@dataclass(frozen=True, slots=True)
class GrantGraveyardAdventureIntent:
    actor: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.reason)):
            raise ValueError("Graveyard Adventure intent requires actor, source_ref, and reason")


@dataclass(frozen=True, slots=True)
class GrantGraveyardAdventureHandler:
    operation: str = GRAVEYARD_ADVENTURE_OPERATION
    handler_id: str = "generic.grant-graveyard-adventure-permission.v1"
    schema_version: int = 1
    family: str = GRAVEYARD_ADVENTURE_CAPABILITY
    rule_references: tuple[str, ...] = ("400.7", "601.3", "608.2b", "715.3d")
    capability_dependencies: tuple[str, ...] = ("casting.lifecycle.adventure",)

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "source", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or type(effect.get("source")) is not str
            or not effect["source"]
        ):
            raise SemanticNodeError("Graveyard Adventure fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = GrantGraveyardAdventureIntent(
                actor=context.actor,
                source_ref=effect["source"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_grant_graveyard_adventure(host: Any, intent: GrantGraveyardAdventureIntent) -> bool:
    item = next((frame for frame in reversed(host.state.stack) if frame.context.get("currently_resolving") is True), None)
    if item is None:
        raise GameRuleError("Graveyard Adventure grant requires a resolving stack item")
    card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    if card is None or card.zone != "graveyard" or card.owner != intent.actor:
        return False
    prior_lid = item.context.get("source_logical_object_id")
    if not _is_immediate_graveyard_successor(prior_lid, card.logical_object_id):
        return False
    record = host.card_record(card)
    adventure_face = _adventure_face_name(record)
    if adventure_face is None:
        return False
    player = host.state.players.get(intent.actor)
    if player is None:
        return False
    card.annotations[GRAVEYARD_ADVENTURE_PERMISSION] = {
        "schema_version": 1,
        "player": intent.actor,
        "object_id": card.object_id,
        "logical_object_id": card.logical_object_id,
        "adventure_face": adventure_face,
        "expires_after_turns_begun": player.turns_begun + 1,
    }
    host._log(
        intent.actor,
        "casting.permission.graveyard_adventure",
        f"{intent.actor} may cast {card.ref} as an Adventure from the graveyard until the end of their next turn.",
        {
            "player": intent.actor,
            "card": card.ref,
            "adventure_face": adventure_face,
            "expires_after_turns_begun": player.turns_begun + 1,
        },
        changed_objects=[card.object_id],
    )
    return True
