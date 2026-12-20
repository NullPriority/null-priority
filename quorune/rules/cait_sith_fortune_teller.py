"""Cait Sith, Fortune Teller — Lucky Slots beginning-of-combat trigger.

At the beginning of combat on your turn, scry 1, then exile the top card of your
library. You may play that card this turn. When you exile a card this way, target
creature you control gets +X/+0 until end of turn, where X is that card's mana value.
"""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


OPERATION = "exile"
FIELD = "cait_sith_lucky_slots"
PUMP_OP = "cait_sith_lucky_slots_pump"
APPLY_FIELD = "cait_sith_lucky_slots_apply_pump"
TEMPLATE = "beginning-combat-scry-impulse-reflexive-pump-v1"
EVENT = "step.begin"
EVENT_CONDITION = {
    "all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "beginning_combat"},
    ]
}
DEPENDENCIES = (
    "library.scry.fixed_controller",
    "zone.impulse_access.fixed",
    "trigger.reflexive.fixed_action_result",
    "continuous.power_toughness.recipient_quantity",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)


def scry_effect() -> dict:
    return {"op": "scry", "player": "$controller", "count": 1}


def exile_effect() -> dict:
    return {"op": OPERATION, "schema_version": 1, FIELD: 1, "player": "$controller"}


def effects() -> tuple[dict, dict]:
    return (scry_effect(), exile_effect())


def matches_clause(text: str) -> bool:
    normalized = " ".join(text.replace("’", "'").split())
    normalized = re.sub(r"^[A-Z][A-Za-z' ]{0,40} [—-] ", "", normalized)
    return re.fullmatch(
        r"at the beginning of combat on your turn, scry 1, then exile the top card of your library\. "
        r"you may play that card this turn\. when you exile a card this way, target creature you control "
        r"gets \+x/\+0 until end of turn, where x is that card's mana value\.",
        normalized,
        re.IGNORECASE,
    ) is not None


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        FIELD in effect or APPLY_FIELD in effect or effect.get("op") == PUMP_OP
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(EVENT_CONDITION)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 2
        or thaw_value(FrozenMap(program.effects[0])) != scry_effect()
        or thaw_value(FrozenMap(program.effects[1])) != exile_effect()
        or type(program.effects[1].get("schema_version")) is not int
        or type(program.effects[1].get(FIELD)) is not int
    ):
        raise ValueError("Cait Sith, Fortune Teller requires its exact beginning-of-combat Lucky Slots trigger")
    return DEPENDENCIES


def _validate_resolving_trigger(host, effect: Mapping, *, actor: str):
    from ..continuous_effect_state import ResolutionEffectSource

    source_meta = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
    if item is None:
        raise ValueError("Cait Sith, Fortune Teller lost its resolving stack item")
    # The reflexive trigger placed when a card is exiled has event == 'trigger.reflexive'
    # and inherits its trusted parent via reflexive_parent.
    if item.context.get("event") == "trigger.reflexive":
        if (
            item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor
            or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or not item.context.get("reflexive_parent")
        ):
            raise ValueError("Cait Sith, Fortune Teller reflexive trigger lost its resolving context")
        return item
    program = host.semantics.get(item.semantic_key)
    if (
        item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
        or item.context.get("event") != EVENT
        or item.context.get("step") != "beginning_combat"
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not program_dependencies(program)
        or not set(DEPENDENCIES).issubset(program.capability_dependencies)
    ):
        raise ValueError("Cait Sith, Fortune Teller lost its trusted resolving beginning-of-combat trigger")
    return item


def _card_mana_value(host, card) -> int:
    data = host._effective_card_data(card)
    mv = data.get("mana_value")
    if mv is None:
        return 0
    try:
        return max(0, int(mv))
    except (TypeError, ValueError):
        return 0


def apply_lucky_slots(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    """Exile the top card with END_OF_TURN play permission and enqueue the CR 603.12 reflexive trigger."""
    from ..impulse_access import ImpulseAccessRequest, resolve_fixed_impulse_access
    from ..impulse_access_model import ImpulseAccessDuration
    from ..model import StackItem
    from ..trigger_processing import enqueue_trigger_batch

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    if (
        set(clean) != {"op", "schema_version", FIELD, "player"}
        or clean.get("op") != OPERATION
        or type(clean.get("schema_version")) is not int
        or type(clean.get(FIELD)) is not int
        or clean.get("player") != actor
    ):
        raise GameRuleError("Cait Sith, Fortune Teller exile instruction is malformed")
    try:
        item = _validate_resolving_trigger(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    request = ImpulseAccessRequest(
        actor=actor,
        player=actor,
        count=1,
        duration=ImpulseAccessDuration.END_OF_TURN,
        reason=reason or "Cait Sith, Fortune Teller — Lucky Slots",
    )
    result = resolve_fixed_impulse_access(
        host,
        request,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    if not result.exiled_refs:
        return None
    exiled_ref = result.exiled_refs[0]
    exiled_card = next((c for c in host.state.cards.values() if c.ref == exiled_ref), None)
    if exiled_card is None or exiled_card.zone != "exile":
        return None
    mana_value = _card_mana_value(host, exiled_card)
    reflexive_ref = host._next_ref("S")
    reflexive_item = StackItem(
        stack_id=host._stable_runtime_id("stack", reflexive_ref),
        ref=reflexive_ref,
        kind="triggered_ability",
        controller=actor,
        label=f"{item.label} — reflexive (+{mana_value}/+0)",
        source_object_id=item.source_object_id,
        visibility=list(host.seats),
        context={
            "event": "trigger.reflexive",
            "reflexive_parent": item.ref,
            "cait_sith_exiled_ref": exiled_ref,
            "cait_sith_power": mana_value,
            "dynamic_effects": [
                {
                    "op": PUMP_OP,
                    "schema_version": 1,
                    "player": actor,
                    "power": mana_value,
                    "exiled_ref": exiled_ref,
                    "stack_ref": reflexive_ref,
                }
            ],
        },
    )
    enqueue_trigger_batch(host, [reflexive_item])
    return exiled_ref


def apply_pump(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    """Apply +X/+0 until end of turn to the chosen creature you control."""
    from ..continuous_effects import ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ContinuousEffectStateError,
        create_resolution_continuous_effect,
        resolution_effect_source,
    )

    del operation, reason
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    if (
        set(clean) != {"op", APPLY_FIELD, "target", "power"}
        or clean.get("op") != "move"
        or type(clean.get(APPLY_FIELD)) is not int
        or type(clean.get("target")) is not str
        or not clean["target"]
        or type(clean.get("power")) is not int
        or clean["power"] < 0
    ):
        raise GameRuleError("Cait Sith, Fortune Teller pump instruction is malformed")
    try:
        _validate_resolving_trigger(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    target_ref = clean["target"]
    power = clean["power"]
    card = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
    if (
        card is None
        or card.zone != "battlefield"
        or card.controller != actor
        or "creature" not in host._type_parts(host._effective_card_data(card)["type_line"])[0]
    ):
        return None
    if power == 0:
        return 0
    if host.state.continuous_effects is not None:
        try:
            create_resolution_continuous_effect(
                host,
                source=resolution_effect_source(host, effect),
                targets=(card,),
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                operations=(ContinuousOperation("modify_power_toughness", [power, 0]),),
            )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
    else:
        until_end = card.annotations.setdefault("until_end_of_turn", {})
        until_end["power"] = int(until_end.get("power", 0)) + power
    return power
