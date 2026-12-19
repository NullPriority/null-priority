"""Draw-step trigger exiling active player's top card: land to battlefield, else cast without paying mana cost if able."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_transitions import ZoneTransitionOwner
from .effect_shape_walkers import nested_effects
from .resolving_cast_payments import commit_resolving_exile_cast


FIELD = "draw_step_exile_land_or_free_cast"
TEMPLATE = "each-draw-step-exile-top-land-or-free-cast-v1"
EVENT = "step.begin"
CONDITION = {"all": [{"field": "step", "op": "eq", "value": "draw"}]}
DEPENDENCIES = (
    "casting.permission.one_shot_exile_without_mana",
    "zone.exile.fixed_top_resolving_cast",
    "zone.change.destination_replacement",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def instruction() -> dict:
    return {"op": "choose_objects", FIELD: 1}


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or thaw_value(FrozenMap(program.event_condition or {})) != CONDITION
        or not isinstance(program.ability_id, str)
        or not program.ability_id.startswith("trigger:")
        or program.handlers
        or program.trigger_limit is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or tuple(thaw_value(FrozenMap(effect)) for effect in program.effects) != (instruction(),)
    ):
        raise ValueError("Draw-step exile land-or-free-cast requires its exact untargeted draw-step trigger")
    return DEPENDENCIES


def bind_draw_step_exile_land_or_free_cast(host, item, effects) -> list[dict] | None:
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        target_player = item.context.get("player")
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") != EVENT
            or item.context.get("step") != "draw"
            or tuple(thaw_value(FrozenMap(effect)) for effect in effects) != (instruction(),)
            or type(target_player) is not str
            or target_player not in host.state.players
        ):
            raise ValueError("Draw-step exile land-or-free-cast lost its original ability or committed draw-step event")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    library = host.state.players[target_player].zones["library"]
    if not library:
        return []
    top_id = library[-1]
    exiled = ZoneTransitionOwner(host).move_card(
        top_id,
        "exile",
        reason=f"{item.label or 'Omen Machine'} exiles top card of {target_player}'s library",
        log=True,
    )
    if exiled is None or exiled.zone != "exile":
        return []

    data = host._effective_card_data(exiled)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    if "land" in types:
        ZoneTransitionOwner(host).move_card(
            exiled.object_id,
            "battlefield",
            controller=target_player,
            putting_player=target_player,
            reason=f"{item.label or 'Omen Machine'} puts exiled land onto the battlefield",
            semantic_events=True,
        )
        return []

    try:
        commit_resolving_exile_cast(
            host,
            actor=target_player,
            response={"card": exiled.ref, "from": "exile", "auto_pay": True},
            payment_id=f"{item.ref}:omen-machine:{exiled.logical_object_id}",
            force_without_mana_cost=True,
        )
    except GameRuleError:
        # "casts it without paying its mana cost if able" — leave uncastable card in exile.
        pass
    return []
