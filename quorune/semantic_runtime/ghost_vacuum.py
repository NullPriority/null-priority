"""Closed CR 607 linked graveyard-exile to 1/1 flying Spirit return (Ghost Vacuum)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..rules.source_references import SourceReferenceSpec
from .context import SemanticNodeError

GHOST_VACUUM_EXILE_OPERATION = "exile_graveyard_card_for_ghost_vacuum"
GHOST_VACUUM_RETURN_OPERATION = "return_ghost_vacuum_creatures_as_spirits"
GHOST_VACUUM_EXILE_MECHANIC = "ghost-vacuum-linked-graveyard-exile"
GHOST_VACUUM_RETURN_MECHANIC = "ghost-vacuum-return-flying-spirits"
GHOST_VACUUM_CAPABILITY = "zone.move.linked_exile_creatures_as_flying_spirits"
GHOST_VACUUM_EXILE_TEMPLATE = "ghost-vacuum-linked-graveyard-exile-v1"
GHOST_VACUUM_RETURN_TEMPLATE = "ghost-vacuum-return-spirit-copies-v1"
GHOST_VACUUM_PAIR = "ghost-vacuum-linked-exile-pair-v1"

_GRAVEYARD_CARD_TARGET = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "owner_relation": "any",
    "count": 1,
}


def ghost_vacuum_exile_effect() -> dict[str, Any]:
    return {"op": GHOST_VACUUM_EXILE_OPERATION, "card": "$target.0"}


def ghost_vacuum_return_effect() -> dict[str, Any]:
    return {"op": GHOST_VACUUM_RETURN_OPERATION, "source": "$source"}


def ghost_vacuum_return_template(text: str, *, source_name: str):
    import re

    normalized = " ".join(text.strip().split()).replace("’", "'")
    head = normalized[:35]
    if ("\u017f" not in head and "\u212a" not in head
            and head.lower() != "put each creature card exiled with "):
        return None
    source = SourceReferenceSpec(source_name).regex_pattern
    if re.fullmatch(
        rf"Put each creature card exiled with (?:{source}|this artifact) onto the battlefield under your control "
        r"with a flying counter on it\. Each of them is a 1/1 Spirit in addition to its other types\."
        r"(?: Activate only as a sorcery\.?)?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        GHOST_VACUUM_RETURN_TEMPLATE,
        (ghost_vacuum_return_effect(),),
        None,
        (
            GHOST_VACUUM_RETURN_MECHANIC,
            "cr-400-zones",
            "cr-607-linked-abilities",
            "cr-613-interaction-of-continuous-effects",
        ),
    )


def ghost_vacuum_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        GHOST_VACUUM_EXILE_MECHANIC in mechanics
        or any(isinstance(e, Mapping) and e.get("op") == GHOST_VACUUM_EXILE_OPERATION for e in effects)
    ):
        if (
            GHOST_VACUUM_EXILE_MECHANIC not in mechanics
            or len(effects) != 1
            or thaw_value(effects[0]) != ghost_vacuum_exile_effect()
            or thaw_value(target_schema) != _GRAVEYARD_CARD_TARGET
        ):
            return ()
        return (
            GHOST_VACUUM_CAPABILITY,
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        )
    if (
        GHOST_VACUUM_RETURN_MECHANIC in mechanics
        or any(isinstance(e, Mapping) and e.get("op") == GHOST_VACUUM_RETURN_OPERATION for e in effects)
    ):
        if (
            GHOST_VACUUM_RETURN_MECHANIC not in mechanics
            or target_schema is not None
            or len(effects) != 1
            or thaw_value(effects[0]) != ghost_vacuum_return_effect()
        ):
            return ()
        return (
            GHOST_VACUUM_CAPABILITY,
            "activation.source_zone_change.fixed",
            "zone.change.destination_replacement",
        )
    return ()


def ghost_vacuum_runtime_dependencies(program) -> tuple[str, ...]:
    ops = {e.get("op") for e in program.effects if isinstance(e, Mapping)}
    if (
        GHOST_VACUUM_EXILE_MECHANIC not in program.coverage
        and GHOST_VACUUM_RETURN_MECHANIC not in program.coverage
        and GHOST_VACUUM_EXILE_OPERATION not in ops
        and GHOST_VACUUM_RETURN_OPERATION not in ops
    ):
        return ()
    required = ghost_vacuum_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Ghost Vacuum linked exile/return requires its exact paired effects")
    return required


def is_closed_ghost_vacuum_program(program) -> bool:
    owners = ghost_vacuum_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


def paired_ghost_vacuum_exile(nodes, residuals, *, capability_registry, capability_profile):
    """Pair '{T}: Exile target card from a graveyard.' with Ghost Vacuum's return ability (CR 607.2a)."""
    if len(nodes) != 2:
        return nodes
    exile_node, return_node = nodes
    if (
        tuple(exile_node.effects) != ({"op": "exile_public_graveyard_card", "card": "$target.0"},)
        or thaw_value(exile_node.target_schema) != _GRAVEYARD_CARD_TARGET
        or tuple(return_node.effects) != (ghost_vacuum_return_effect(),)
        or not return_node.exact
    ):
        return nodes
    from ..compiler.dependency_gate import explicit_capabilities_gate

    mechanics = (*exile_node.mechanics, GHOST_VACUUM_EXILE_MECHANIC)
    required = ghost_vacuum_node_capabilities(
        effects=(ghost_vacuum_exile_effect(),),
        target_schema=exile_node.target_schema,
        mechanic_ids=mechanics,
    )
    if not required:
        return nodes
    gate = explicit_capabilities_gate(
        (*exile_node.capability_dependencies, *required),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if gate.blockers or gate.closure is None:
        return nodes
    return [
        replace(
            exile_node,
            effects=(ghost_vacuum_exile_effect(),),
            template_id=GHOST_VACUUM_EXILE_TEMPLATE,
            mechanics=mechanics,
            capability_dependencies=gate.capabilities,
            capability_closure=gate.closure.reachable,
            capability_profile=gate.closure.profile,
            capability_fingerprint=gate.closure.fingerprint,
        ),
        return_node,
    ]


@dataclass(frozen=True, slots=True)
class ExileGraveyardCardForGhostVacuumIntent:
    actor: str
    card_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.card_ref, self.reason)):
            raise ValueError("Ghost Vacuum exile intent requires actor, card_ref, and reason")


@dataclass(frozen=True, slots=True)
class ReturnGhostVacuumCreaturesIntent:
    actor: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.reason)):
            raise ValueError("Ghost Vacuum return intent requires actor, source_ref, and reason")


@dataclass(frozen=True, slots=True)
class ExileGraveyardCardForGhostVacuumHandler:
    operation: str = GHOST_VACUUM_EXILE_OPERATION
    handler_id: str = "generic.ghost-vacuum-linked-graveyard-exile.v1"
    schema_version: int = 1
    family: str = GHOST_VACUUM_CAPABILITY
    rule_references: tuple[str, ...] = ("406.1", "607.2a", "608.2b")
    capability_dependencies: tuple[str, ...] = (
        "target.revalidate_resolution",
        "zone.change.destination_replacement",
    )

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "card", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or type(effect.get("card")) is not str
            or not effect["card"]
        ):
            raise SemanticNodeError("Ghost Vacuum exile fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = ExileGraveyardCardForGhostVacuumIntent(
                actor=context.actor,
                card_ref=effect["card"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


@dataclass(frozen=True, slots=True)
class ReturnGhostVacuumCreaturesHandler:
    operation: str = GHOST_VACUUM_RETURN_OPERATION
    handler_id: str = "generic.ghost-vacuum-return-flying-spirits.v1"
    schema_version: int = 1
    family: str = GHOST_VACUUM_CAPABILITY
    rule_references: tuple[str, ...] = ("122.1b", "607.2a", "608.2b", "613.1d", "613.4b")
    capability_dependencies: tuple[str, ...] = (
        "zone.change.destination_replacement",
    )

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "source", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or type(effect.get("source")) is not str
            or not effect["source"]
        ):
            raise SemanticNodeError("Ghost Vacuum return fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = ReturnGhostVacuumCreaturesIntent(
                actor=context.actor,
                source_ref=effect["source"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def _resolving_source_identity(host: Any):
    from ..continuous_effect_model import ContinuousObjectIdentity

    item = next((frame for frame in reversed(host.state.stack) if frame.context.get("currently_resolving") is True), None)
    if item is None:
        raise GameRuleError("Ghost Vacuum requires a resolving stack item")
    src_oid = item.source_object_id
    src_lid = item.context.get("source_logical_object_id")
    if not src_oid or not src_lid:
        src_card = host.state.cards.get(src_oid) if src_oid else None
        if src_card is None:
            raise GameRuleError("Ghost Vacuum resolving stack item lost its source identity")
        src_lid = src_card.logical_object_id
    return item, ContinuousObjectIdentity(src_oid, src_lid)


def execute_ghost_vacuum_exile(host: Any, intent: ExileGraveyardCardForGhostVacuumIntent) -> str:
    from ..linked_ability_exile_state import exile_graveyard_card_for_linked_ability

    _item, source_id = _resolving_source_identity(host)
    return exile_graveyard_card_for_linked_ability(
        host,
        object_ref=intent.card_ref,
        source=source_id,
        ability_pair=GHOST_VACUUM_PAIR,
        actor=intent.actor,
        reason=intent.reason,
    )


def execute_ghost_vacuum_return(host: Any, intent: ReturnGhostVacuumCreaturesIntent) -> tuple[str, ...]:
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
    from ..entry_counter_model import EffectEntryCounter
    from ..linked_ability_exile_state import current_linked_ability_exile
    from ..zone_transitions import ZoneTransitionOwner

    item, source_id = _resolving_source_identity(host)
    linked = current_linked_ability_exile(host, source=source_id, ability_pair=GHOST_VACUUM_PAIR)
    creature_cards = []
    for identity in linked:
        card = host.state.cards.get(identity.object_id)
        if card is None or card.zone != "exile":
            continue
        data = host._effective_card_data(card)
        types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        if "creature" in types:
            creature_cards.append(card)
    if not creature_cards:
        return ()
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in creature_cards),
        destination_controllers={card.object_id: intent.actor for card in creature_cards},
        effect_entry_counters={
            card.object_id: (
                EffectEntryCounter(
                    counter_name="flying",
                    amount=1,
                    placing_player=intent.actor,
                    source_ref=intent.source_ref,
                    rule_id="ghost-vacuum-flying-counter",
                ),
            )
            for card in creature_cards
        },
        reason=intent.reason,
    )
    returned_cards = tuple(
        host.state.cards[item_move.object_id]
        for item_move in moved
        if item_move.object_id in host.state.cards
        and host.state.cards[item_move.object_id].zone == "battlefield"
    )
    if not returned_cards:
        return ()
    res_source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=source_id.object_id,
        logical_object_id=source_id.logical_object_id,
        card_ref=intent.source_ref,
    )
    create_resolution_continuous_effect(
        host,
        source=res_source,
        targets=returned_cards,
        layer=Layer.TYPE,
        sublayer="4",
        operations=(ContinuousOperation(op="add_types", field="subtypes", value=("Spirit",)),),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    create_resolution_continuous_effect(
        host,
        source=res_source,
        targets=returned_cards,
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7b",
        operations=(ContinuousOperation(op="set_power_toughness", value=(1, 1)),),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    return tuple(card.ref for card in returned_cards)
