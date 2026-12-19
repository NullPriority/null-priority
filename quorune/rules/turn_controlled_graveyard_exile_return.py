"""Turn-scoped controlled permanent graveyard-to-exile replacement with delayed owner return (Cosmic Intervention)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousEffectError
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import SetField


from ..replacement_shield_model import (
    COSMIC_INTERVENTION_CAPABILITY,
    COSMIC_INTERVENTION_KIND,
    COSMIC_INTERVENTION_RETURN_FIELD,
    ResolvedTurnControlledGraveyardExileReturn,
)

COSMIC_INTERVENTION_DEPENDENCIES = (
    COSMIC_INTERVENTION_CAPABILITY,
    "zone.change.destination_replacement",
)


def is_closed_cosmic_intervention_program(program) -> bool:
    """Return True iff `program` is an exact, capability-closed Cosmic Intervention spell effect."""
    return (
        program.event == "resolve"
        and program.active_zone == "stack"
        and program.target_schema is None
        and program.cost_schema is None
        and program.event_condition is None
        and not program.handlers
        and len(program.effects) == 1
        and dict(program.effects[0]) == {
            "op": "move_if_in_zone",
            "replacement_shield_v1": {
                "kind": "turn_controlled_graveyard_exile_return",
                "schema_version": 1,
            },
        }
        and set(COSMIC_INTERVENTION_DEPENDENCIES).issubset(program.capability_dependencies)
    )


def turn_controlled_graveyard_exile_return_effect(
    shield: ResolvedTurnControlledGraveyardExileReturn,
    subject,
) -> ReplacementEffect | None:
    if (
        subject.origin != "battlefield"
        or subject.destination != "graveyard"
        or subject.controller != shield.controller
    ):
        return None
    return ReplacementEffect(
        effect_id=f"{shield.effect_id}:{subject.logical_object_id}",
        source_id=shield.source_id,
        event_kind="zone.change",
        replacement_class=ReplacementClass.OTHER,
        conditions={
            "origin": {"eq": "battlefield"},
            "destination": {"eq": "graveyard"},
            "logical_object_id": {"eq": subject.logical_object_id},
        },
        operations=(
            SetField("destination", "exile"),
            SetField(
                COSMIC_INTERVENTION_RETURN_FIELD,
                {
                    "schema_version": 1,
                    "source_id": shield.source_id,
                    "controller": shield.controller,
                    "owner": subject.owner,
                    "logical_object_id": subject.logical_object_id,
                },
            ),
        ),
        label="Exile controlled permanent instead of putting it into a graveyard (return at next end step)",
    )


def collect_turn_controlled_graveyard_exile_return_effects(host, subjects) -> tuple[ReplacementEffect, ...]:
    shields = [
        effect for effect in (host.state.continuous_effects or ())
        if isinstance(effect, ResolvedTurnControlledGraveyardExileReturn)
    ]
    if not shields:
        return ()
    effects: list[ReplacementEffect] = []
    for shield in shields:
        for subject in subjects:
            replacement = turn_controlled_graveyard_exile_return_effect(shield, subject)
            if replacement is not None:
                effects.append(replacement)
    return tuple(effects)


def committed_cosmic_intervention_exile(host, card, prepared) -> dict[str, object] | None:
    """Validate and capture a Cosmic Intervention exile arrival for next-end-step owner return."""
    if card.zone != "exile" or card.is_token or card.is_spell_copy or prepared.event is None:
        return None
    event = prepared.event
    raw = event.payload.get(COSMIC_INTERVENTION_RETURN_FIELD)
    if raw is None:
        return None
    if (
        not isinstance(raw, Mapping)
        or set(raw) != {"schema_version", "source_id", "controller", "owner", "logical_object_id"}
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
        or raw["owner"] != card.owner
    ):
        raise ValueError("Cosmic Intervention exile arrival lost its original return metadata")
    entry = {
        "schema_version": 1,
        "source_id": raw["source_id"],
        "controller": raw["controller"],
        "owner": card.owner,
        "object_id": card.object_id,
        "logical_object_id": card.logical_object_id,
        "card_ref": card.ref,
        "zone_change_counter": card.zone_change_counter,
    }
    return entry


def commit_cosmic_intervention_shield(host, *, source_ref: str, controller: str, capability_registry=None):
    """Commit a Cosmic Intervention shield only when its capability is registered and trusted."""
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry() if capability_registry is None else capability_registry
    if registry.capability(COSMIC_INTERVENTION_CAPABILITY) is None:
        raise GameRuleError(f"Unsupported capability: {COSMIC_INTERVENTION_CAPABILITY}")
    if type(source_ref) is not str or not source_ref or controller not in host.active_seats:
        raise GameRuleError("Cosmic Intervention shield requires an exact source and active controller")
    shield = ResolvedTurnControlledGraveyardExileReturn(
        effect_id=host._next_ref("CI"),
        source_id=source_ref,
        controller=controller,
        timestamp=host._next_zone_timestamp(),
    )
    commit_continuous_effect(host.state, shield)
    return shield


def schedule_cosmic_intervention_return(host, card, prepared):
    """Validate and schedule the next-end-step owner return for a Cosmic Intervention exile."""
    entry = committed_cosmic_intervention_exile(host, card, prepared)
    if entry is None:
        return None
    from ..delayed_object_model import OBJECT_TIMINGS
    from ..trigger_processing import schedule_delayed_trigger

    instruction = {
        "op": "move_if_in_zone",
        COSMIC_INTERVENTION_RETURN_FIELD: entry,
    }
    return schedule_delayed_trigger(
        host,
        controller=entry["owner"],
        label="Return exiled permanent to the battlefield under its owner's control",
        event_kind="step.begin",
        condition=OBJECT_TIMINGS["next_end_step"],
        stack_template={"label": "Return exiled permanent", "context": {"dynamic_effects": [instruction]}},
        source_object_id=entry["object_id"],
        source_logical_object_id=entry["logical_object_id"],
        referred_object_ids=(entry["object_id"],),
        once=True,
    )


def apply_cosmic_intervention_return(host, effect: Mapping[str, object], *, actor: str, reason: str):
    """Return the exact Cosmic Intervention exiled incarnation under its owner's control."""
    from ..errors import GameRuleError

    raw = effect.get(COSMIC_INTERVENTION_RETURN_FIELD)
    expected = {
        "schema_version", "source_id", "controller", "owner",
        "object_id", "logical_object_id", "card_ref", "zone_change_counter",
    }
    if (
        not isinstance(raw, Mapping)
        or set(raw) != expected
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
        or type(raw["zone_change_counter"]) is not int
        or any(
            type(raw[key]) is not str or not raw[key]
            for key in ("source_id", "controller", "owner", "object_id", "logical_object_id", "card_ref")
        )
    ):
        raise GameRuleError("Cosmic Intervention delayed return metadata is closed")
    if actor != raw["owner"] or raw["owner"] not in host.active_seats:
        return None
    card = host.state.cards.get(raw["object_id"])
    if (
        card is None
        or card.zone != "exile"
        or card.is_token
        or card.is_spell_copy
        or card.owner != raw["owner"]
        or card.ref != raw["card_ref"]
        or card.logical_object_id != raw["logical_object_id"]
        or card.zone_change_counter != raw["zone_change_counter"]
    ):
        return None
    moved = host.move_card(
        card.object_id,
        "battlefield",
        controller=raw["owner"],
        putting_player=raw["owner"],
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    return moved.ref if moved is not None and moved.zone == "battlefield" else None
