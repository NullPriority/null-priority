from __future__ import annotations

"""Incarnation-bound death trigger granted by graveyard play/cast permissions.

CR 400.7 / CR 603.3a / CR 603.10a / CR 707.2:
A card played as a land or cast as a permanent spell from a graveyard gains a
non-copiable Layer-6 triggered ability:
    "When this permanent is put into a graveyard from the battlefield, exile it
    and you gain 2 life."
On resolution the trigger exiles the exact graveyard arrival incarnation if it
is still in the graveyard, and grants the controller 2 life unconditionally.
"""

from collections.abc import Mapping
import copy
from typing import Any

from ..ability_fragments import (
    StaticComponentSpec,
    ability_fragment_to_dict,
    canonical_ability_fragments,
)
from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from ..errors import GameRuleError
from ..model import CardInstance, StackItem

DEATH_EXILE_LIFE_FIELD = "death_exile_life_designation"
DEATH_EXILE_LIFE_FRAGMENT_PREFIX = "cast.permission.death_exile_life.v1:"
SERRA_DEATH_LIFE_GAIN = 2


def _fragment_key(program_key: str) -> str:
    return f"{DEATH_EXILE_LIFE_FRAGMENT_PREFIX}{program_key}"


def has_death_exile_life_marker(source: CardInstance) -> bool:
    marker = source.annotations.get(DEATH_EXILE_LIFE_FIELD)
    return isinstance(marker, Mapping) and marker.get("schema_version") == 2


def stage_death_exile_life_on_spell(
    spell: CardInstance,
    *,
    source_ref: str,
    program_key: str,
    life_gain: int = SERRA_DEATH_LIFE_GAIN,
) -> None:
    """Attach the pending granted trigger onto the stack spell incarnation."""
    if (
        spell.zone != "stack"
        or not spell.is_card_object
        or type(source_ref) is not str or not source_ref
        or type(program_key) is not str or not program_key
        or type(life_gain) is not int or life_gain <= 0
    ):
        raise ValueError("Granted death trigger requires an actual stack spell and source identity")
    spell.annotations[DEATH_EXILE_LIFE_FIELD] = {
        "schema_version": 1,
        "logical_object_id": spell.logical_object_id,
        "source_ref": source_ref,
        "program_key": program_key,
        "life_gain": life_gain,
    }


def grant_death_exile_life_on_permanent(
    host: Any,
    card: CardInstance,
    *,
    source_ref: str,
    program_key: str,
    life_gain: int = SERRA_DEATH_LIFE_GAIN,
    stack_ref: str | None = None,
) -> None:
    """Commit the non-copiable Layer-6 death trigger onto the entered permanent."""
    if card.zone != "battlefield" or not card.is_card_object:
        return
    if (
        type(source_ref) is not str or not source_ref
        or type(program_key) is not str or not program_key
        or type(life_gain) is not int or life_gain <= 0
    ):
        raise GameRuleError("Granted death trigger requires a valid source identity")
    ability_key = _fragment_key(program_key)
    effect = create_resolution_continuous_effect(
        host,
        source=ResolutionEffectSource(
            stack_ref=stack_ref or f"land-play:{card.logical_object_id}",
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            card_ref=card.ref,
        ),
        targets=(card,),
        layer=Layer.ABILITY,
        sublayer="6",
        operations=(
            ContinuousOperation(
                "add_ability_fragment",
                ability_fragment_to_dict(StaticComponentSpec(ability_key)),
            ),
        ),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    if effect is None:
        raise GameRuleError("Granted death trigger requires continuous-effect state")
    card.annotations[DEATH_EXILE_LIFE_FIELD] = {
        "schema_version": 2,
        "logical_object_id": card.logical_object_id,
        "source_ref": source_ref,
        "ability_key": ability_key,
        "life_gain": life_gain,
    }


def finalize_death_exile_life_entry(
    host: Any,
    card: CardInstance,
    *,
    stack_ref: str | None = None,
) -> None:
    """Promote a stack-staged trigger to its new battlefield incarnation, or drop it."""
    raw = card.annotations.pop(DEATH_EXILE_LIFE_FIELD, None)
    if not isinstance(raw, Mapping) or raw.get("schema_version") != 1:
        return
    if card.zone != "battlefield" or not card.is_card_object:
        return
    grant_death_exile_life_on_permanent(
        host,
        card,
        source_ref=str(raw["source_ref"]),
        program_key=str(raw["program_key"]),
        life_gain=int(raw["life_gain"]),
        stack_ref=stack_ref,
    )


def death_exile_life_trigger_item(
    host: Any,
    source: CardInstance,
    event: str,
    context: Mapping[str, Any],
    *,
    characteristics: Mapping[str, Any],
) -> StackItem | None:
    """Materialize the incarnation-pinned battlefield->graveyard exile + life trigger."""
    marker = source.annotations.get(DEATH_EXILE_LIFE_FIELD)
    if (
        event != "permanent.graveyard"
        or str(context.get("card") or "") != source.ref
        or not isinstance(marker, Mapping)
        or marker.get("schema_version") != 2
        or marker.get("logical_object_id") != source.logical_object_id
    ):
        return None
    ability_key = marker.get("ability_key")
    life_gain = marker.get("life_gain")
    if (
        type(ability_key) is not str
        or not ability_key.startswith(DEATH_EXILE_LIFE_FRAGMENT_PREFIX)
        or type(life_gain) is not int or life_gain <= 0
    ):
        return None
    if StaticComponentSpec(ability_key) not in canonical_ability_fragments(
        characteristics.get("ability_fragments", ())
    ):
        return None
    controller = str(context.get("previous_controller") or source.controller)
    if controller not in host.active_seats:
        return None
    expected_zcc = context.get("card_zone_change_counter")
    live = host.state.cards.get(source.object_id)
    expected_identity = None
    if live is not None and live.zone == "graveyard" and (
        expected_zcc is None or live.zone_change_counter == int(expected_zcc)
    ):
        expected_identity = live.logical_object_id
        expected_zcc = live.zone_change_counter
    move_effect: dict[str, Any] = {
        "op": "move_if_in_zone",
        "card": source.ref,
        "from": "graveyard",
        "destination": "exile",
        "reason": f"{source.printed_name} granted death trigger",
    }
    if expected_zcc is not None:
        move_effect["expected_zone_change_counter"] = int(expected_zcc)
    if expected_identity is not None:
        move_effect["expected_object_identity"] = expected_identity
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=f"{source.printed_name}: exile it and gain {life_gain} life",
        source_object_id=source.object_id,
        visibility=list(host.seats),
        context={
            "event": event,
            "event_context": copy.deepcopy(dict(context)),
            "source_logical_object_id": source.logical_object_id,
            "dynamic_effects": [
                move_effect,
                {"op": "life", "player": controller, "delta": life_gain},
            ],
            "death_exile_life": True,
        },
    )


__all__ = [
    "DEATH_EXILE_LIFE_FIELD",
    "DEATH_EXILE_LIFE_FRAGMENT_PREFIX",
    "SERRA_DEATH_LIFE_GAIN",
    "death_exile_life_trigger_item",
    "finalize_death_exile_life_entry",
    "grant_death_exile_life_on_permanent",
    "has_death_exile_life_marker",
    "stage_death_exile_life_on_spell",
]
