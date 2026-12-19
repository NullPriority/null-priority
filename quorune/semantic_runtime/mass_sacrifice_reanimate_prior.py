"""Closed mass-sacrifice-others then return prior graveyard creatures (Bringer of the Last Gift)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .context import SemanticNodeError

MASS_SAC_REANIMATE_PRIOR_OPERATION = "sacrifice_other_creatures_then_return_prior_graveyard"
MASS_SAC_REANIMATE_PRIOR_MECHANIC = "sacrifice-other-creatures-return-prior-graveyard"
MASS_SAC_REANIMATE_PRIOR_CAPABILITY = "zone.reanimate.all_non_sacrificed_after_mass_sacrifice"
MASS_SAC_REANIMATE_PRIOR_TEMPLATE = "cast-entry-sacrifice-others-return-prior-graveyard-v1"


def mass_sac_reanimate_prior_effect() -> dict[str, Any]:
    return {"op": MASS_SAC_REANIMATE_PRIOR_OPERATION, "source": "$source"}


def mass_sac_reanimate_prior_template(text: str):
    import re

    normalized = " ".join(text.strip().split()).replace("’", "'")
    if re.fullmatch(
        r"each player sacrifices all other creatures they control\. "
        r"then each player returns all creature cards from their graveyard "
        r"that weren't put there this way to the battlefield\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        MASS_SAC_REANIMATE_PRIOR_TEMPLATE,
        (mass_sac_reanimate_prior_effect(),),
        None,
        (MASS_SAC_REANIMATE_PRIOR_MECHANIC,),
    )


def mass_sac_reanimate_prior_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        MASS_SAC_REANIMATE_PRIOR_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == MASS_SAC_REANIMATE_PRIOR_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        MASS_SAC_REANIMATE_PRIOR_MECHANIC not in mechanics
        or target_schema is not None
        or len(effects) != 1
        or thaw_value(effects[0]) != mass_sac_reanimate_prior_effect()
    ):
        return ()
    return (
        MASS_SAC_REANIMATE_PRIOR_CAPABILITY,
        "trigger.condition.source_entry_cast",
        "zone.change.destination_replacement",
    )


def mass_sac_reanimate_prior_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        MASS_SAC_REANIMATE_PRIOR_MECHANIC not in program.coverage
        and MASS_SAC_REANIMATE_PRIOR_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == MASS_SAC_REANIMATE_PRIOR_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = mass_sac_reanimate_prior_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Mass sacrifice then return prior graveyard creatures requires its exact untargeted effect")
    return required


def is_closed_mass_sac_reanimate_prior_program(program) -> bool:
    owners = mass_sac_reanimate_prior_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class MassSacrificeReanimatePriorIntent:
    actor: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.reason)):
            raise ValueError("Mass-sacrifice-reanimate-prior intent requires actor, source_ref, and reason")


@dataclass(frozen=True, slots=True)
class MassSacrificeReanimatePriorHandler:
    operation: str = MASS_SAC_REANIMATE_PRIOR_OPERATION
    handler_id: str = "generic.sacrifice-other-creatures-then-return-prior-graveyard.v1"
    schema_version: int = 1
    family: str = MASS_SAC_REANIMATE_PRIOR_CAPABILITY
    rule_references: tuple[str, ...] = ("101.4", "400.7", "608.2b", "701.17a")
    capability_dependencies: tuple[str, ...] = (
        "trigger.condition.source_entry_cast",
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
            raise SemanticNodeError("Mass-sacrifice-reanimate-prior fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = MassSacrificeReanimatePriorIntent(
                actor=context.actor,
                source_ref=effect["source"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def _is_creature_card(host: Any, card: Any) -> bool:
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return "creature" in types


def execute_mass_sac_reanimate_prior(
    host: Any, intent: MassSacrificeReanimatePriorIntent,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    from ..zone_transitions import ZoneTransitionOwner

    item = next((frame for frame in reversed(host.state.stack) if frame.context.get("currently_resolving") is True), None)
    if item is None:
        raise GameRuleError("Mass-sacrifice-reanimate-prior requires a resolving stack item")
    src_oid = item.source_object_id
    src_lid = item.context.get("source_logical_object_id")
    order = tuple(host.apnap_order())

    # Step 1: snapshot every active player's current graveyard creature incarnations before sacrifice.
    prior_gy: dict[str, list[tuple[str, str]]] = {}
    to_sacrifice: list[str] = []
    for seat in order:
        player = host.state.players.get(seat)
        if player is None or seat not in host.active_seats:
            continue
        prior_gy[seat] = []
        for oid in tuple(player.zones["graveyard"]):
            card = host.state.cards.get(oid)
            if card is not None and card.zone == "graveyard" and _is_creature_card(host, card):
                prior_gy[seat].append((card.object_id, card.logical_object_id))
        for oid in tuple(player.zones["battlefield"]):
            card = host.state.cards.get(oid)
            if (
                card is None
                or card.zone != "battlefield"
                or card.phased_out
                or card.controller != seat
                or not _is_creature_card(host, card)
            ):
                continue
            if card.object_id == src_oid and (src_lid is None or card.logical_object_id == src_lid):
                continue
            to_sacrifice.append(card.object_id)

    transitions = ZoneTransitionOwner(host)
    sacrificed_refs: list[str] = []
    if to_sacrifice:
        sac_moved = transitions.move_cards_simultaneously(
            tuple((oid, "graveyard") for oid in to_sacrifice),
            reason=intent.reason,
        )
        sacrificed_refs = [m.ref for m in sac_moved]

    # Step 2: return only snapshotted graveyard creatures whose exact incarnation is still in graveyard.
    to_return: list[tuple[str, str]] = []
    dest_controllers: dict[str, str] = {}
    for seat in order:
        for oid, lid in prior_gy.get(seat, ()):
            card = host.state.cards.get(oid)
            if card is not None and card.zone == "graveyard" and card.logical_object_id == lid:
                to_return.append((oid, "battlefield"))
                dest_controllers[oid] = seat

    returned_refs: list[str] = []
    if to_return:
        ret_moved = transitions.move_cards_simultaneously(
            tuple(to_return),
            destination_controllers=dest_controllers,
            reason=intent.reason,
        )
        returned_refs = [m.ref for m in ret_moved]
    return tuple(sacrificed_refs), tuple(returned_refs)
