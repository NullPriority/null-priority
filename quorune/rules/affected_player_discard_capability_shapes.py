from __future__ import annotations

from ..apnap_object_payment import DECLINED_LIFE_LOSS, apnap_object_payment_dependencies

"""Capability shapes for fixed affected-player hand choices."""

from typing import Any, Iterable, Mapping, Sequence

from ..library_order_model import (
    AFFECTED_HAND_TOP_CAPABILITY, AFFECTED_HAND_TOP_MECHANIC, HAND_TOP_APNAP_RESULT,
)

from ..compiler.affected_player_discard_templates import (
    FIXED_AFFECTED_PLAYER_DISCARD_CAPABILITY,
    FIXED_AFFECTED_PLAYER_DISCARD_MECHANIC,
    FIXED_AFFECTED_PLAYER_HAND_EXILE_CAPABILITY,
    FIXED_AFFECTED_PLAYER_HAND_EXILE_MECHANIC,
    fixed_affected_player_discard_predicate_is_closed,
    FIXED_CONTROLLER_DISCARD_MECHANIC,
    FIXED_CONTROLLER_DISCARD_CAPABILITY,
    FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC,
    FIXED_CONTEXT_PLAYER_DISCARD_CAPABILITY,
    EQUIPPED_DAMAGE_DISCARD_UNTAP_MECHANIC,
)
from ..replacement.immutable import FrozenMap


CASTING_PLAYER_DISCARD_CAPABILITY = "resolution.effect.casting_player_discard"
CASTING_PLAYER_DISCARD_TEMPLATE = "casting-player-mandatory-discard-v1"


def casting_player_discard_effect():
    from ..compiler.affected_player_discard_templates import fixed_controller_discard_effect_template

    template = fixed_controller_discard_effect_template("Discard a card.")
    return {**template.effects[0], "players": ["$context.controller"]}


def casting_player_discard_dependencies():
    effect = {**casting_player_discard_effect(), "players": ["$controller"]}
    required = fixed_affected_player_discard_node_capabilities(effects=(effect,), target_schema=None,
        mechanic_ids=(FIXED_AFFECTED_PLAYER_DISCARD_MECHANIC, "cr-402-hand"), allow_controller=True)
    if not required:
        raise ValueError("Casting-player discard needs its ordinary mandatory private discard instruction")
    return (CASTING_PLAYER_DISCARD_CAPABILITY, *required, "trigger.event.normalized_spell_cast",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


def casting_player_discard_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .opponent_caster_discard_payment import uses_caster_discard_payment

    effects = tuple(program.effects)
    if (CASTING_PLAYER_DISCARD_CAPABILITY not in program.capability_dependencies
            and not any(
                effect.get("op") == "choose_cards_apnap"
                and effect.get("players") in (["$context.controller"], ("$context.controller",))
                and effect.get("then") == "discard"
                and not uses_caster_discard_payment(effect)
                for effect in effects
            )):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield") or program.event_condition is not None
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or len(effects) != 1 or type(effects[0].get("count")) is not int or effects[0].get("hidden") is not True
            or FrozenMap(effects[0]) != FrozenMap(casting_player_discard_effect())):
        raise ValueError("Casting-player discard needs the original unqualified private spell-cast result")
    return casting_player_discard_dependencies()


def _literal_hand_choice_count_is_closed(value, controller):
    return type(value) is int and value in ({1, 2, 3, 4} if controller else {1, 2, 3})


def _fixed_affected_player_hand_choice_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    allow_controller: bool,
    action: str,
    mechanic: str,
    capability: str,
    allow_targeted_four: bool = False,
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not {
        mechanic,
        "cr-402-hand",
    }.issubset(mechanics) or len(effects) != 1:
        return ()
    effect = effects[0]
    try:
        payment_dependencies = apnap_object_payment_dependencies(effect)
    except ValueError:
        return ()
    targeted = effect.get("players") == ["$target.0"]
    controller = effect.get("players") == ["$controller"]
    if controller and not allow_controller:
        return ()
    count = effect.get("count")
    count_is_closed = _literal_hand_choice_count_is_closed(count, controller) or (
        allow_targeted_four and action == "discard" and targeted and type(count) is int and count == 4
    )
    expected_fields = {
        "op",
        "actor",
        "players",
        "zone",
        "predicate",
        "count",
        "then",
        "hidden",
        "prompt",
        *((DECLINED_LIFE_LOSS,) if payment_dependencies else ()),
        *(("target",) if targeted else ()),
    }
    if (
        set(effect) != expected_fields
        or effect.get("op") != "choose_cards_apnap"
        or effect.get("actor") != "$controller"
        or effect.get("zone") != "hand"
        or not count_is_closed
        or effect.get("then") != action
        or effect.get("hidden") is not True
        or type(effect.get("prompt")) is not str
        or not str(effect.get("prompt")).strip()
        or not isinstance(effect.get("predicate"), Mapping)
        or not fixed_affected_player_discard_predicate_is_closed(
            effect["predicate"]
        )
    ):
        return ()
    dependencies = {
        capability,
        "zone.change.destination_replacement",
        *payment_dependencies,
    }
    if targeted:
        if (
            effect.get("target") != "$target.0"
            or "cr-115-targets" not in mechanics
            or dict(target_schema or {})
            not in (
                {
                    "zones": ["player"],
                    "categories": ["player"],
                    "player_relation": "any",
                    "count": 1,
                },
                {
                    "zones": ["player"],
                    "categories": ["player"],
                    "player_relation": "opponent",
                    "count": 1,
                },
            )
        ):
            return ()
        dependencies.add("target.revalidate_resolution")
    elif target_schema is not None:
        return ()
    elif controller and effect.get("players") != ["$controller"]:
        return ()
    elif not controller and effect.get("players") not in ("all", "opponents"):
        return ()
    return tuple(sorted(dependencies))


def fixed_affected_player_discard_node_capabilities(
    *, effects, target_schema, mechanic_ids, allow_controller: bool = False, allow_targeted_four: bool = False,
) -> tuple[str, ...]:
    return _fixed_affected_player_hand_choice_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        allow_controller=allow_controller, action="discard", allow_targeted_four=allow_targeted_four,
        mechanic=FIXED_AFFECTED_PLAYER_DISCARD_MECHANIC, capability=FIXED_AFFECTED_PLAYER_DISCARD_CAPABILITY,
    )


def fixed_affected_player_hand_exile_node_capabilities(
    *, effects, target_schema, mechanic_ids,
) -> tuple[str, ...]:
    return _fixed_affected_player_hand_choice_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        allow_controller=False, action="exile",
        mechanic=FIXED_AFFECTED_PLAYER_HAND_EXILE_MECHANIC, capability=FIXED_AFFECTED_PLAYER_HAND_EXILE_CAPABILITY,
    )


def fixed_affected_player_hand_top_node_capabilities(*, effects, target_schema, mechanic_ids):
    return _fixed_affected_player_hand_choice_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        allow_controller=False, action=HAND_TOP_APNAP_RESULT,
        mechanic=AFFECTED_HAND_TOP_MECHANIC, capability=AFFECTED_HAND_TOP_CAPABILITY,
    )


def fixed_hand_top_apnap_payload_dependencies(effect: Mapping[str, Any]) -> tuple[str, ...]:
    target_schema = (
        {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
        if effect.get("target") == "$target.0" else None
    )
    required = fixed_affected_player_hand_top_node_capabilities(
        effects=(effect,), target_schema=target_schema,
        mechanic_ids=(AFFECTED_HAND_TOP_MECHANIC, "cr-402-hand", "cr-115-targets"),
    )
    if not required:
        raise ValueError("Hand-to-top order requires a closed affected-player instruction")
    return required


def fixed_hand_exile_payload_dependencies(effect: Mapping[str, Any]) -> tuple[str, ...]:
    """Infer a typed hand-exile minimum even without a coverage annotation."""
    from ..linked_exile_return_model import LINKED_FADING_HAND_BINDING

    if LINKED_FADING_HAND_BINDING in effect:
        from .linked_exile_return_shapes import linked_fading_hand_payload_dependencies

        required = linked_fading_hand_payload_dependencies(effect)
        if not required:
            raise ValueError("Linked hand exile lacks its closed affected-opponent choice")
        return required
    target_schema = (
        {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
        if effect.get("target") == "$target.0" else None
    )
    required = fixed_affected_player_hand_exile_node_capabilities(
        effects=(effect,), target_schema=target_schema,
        mechanic_ids=(FIXED_AFFECTED_PLAYER_HAND_EXILE_MECHANIC, "cr-402-hand", "cr-115-targets"),
    )
    if not required:
        raise ValueError("Typed hand exile lacks a closed affected-player instruction")
    return required


def fixed_controller_discard_node_capabilities(*, effects, target_schema, mechanic_ids):
    if FIXED_CONTROLLER_DISCARD_MECHANIC not in set(mechanic_ids) or len(effects) != 1:
        return ()
    effect = effects[0]
    if effect.get("players") != ["$controller"] or type(effect.get("count")) is not int:
        return ()
    required = fixed_affected_player_discard_node_capabilities(
        effects=effects, target_schema=target_schema,
        mechanic_ids=mechanic_ids, allow_controller=True,
    )
    return tuple(sorted({*required, FIXED_CONTROLLER_DISCARD_CAPABILITY})) if required else ()


EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD = "equipped_damage_discard_player_version"


def bind_equipped_damage_discard_player(state, raw_effect, effect):
    if EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD not in raw_effect:
        return effect
    version = raw_effect[EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD]
    players = effect.get("players")
    if (type(version) is not int or version != 1 or effect.get("op") != "choose_cards_apnap"
            or tuple(raw_effect.get("players", ())) != ("$context.target",)
            or not isinstance(players, (list, tuple)) or len(players) != 1
            or type(players[0]) is not str or players[0] not in state.players):
        raise ValueError("Equipped combat discard requires the exact damaged player")
    if players[0] not in state.active_seats():
        return None
    return {key: value for key, value in effect.items() if key != EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD}


def _equipped_damage_discard_untap_node_capabilities(effects, target_schema, mechanics):
    from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
    from ..object_predicate import ObjectQuerySpec
    from ..replacement.immutable import FrozenMap
    from .public_zone_move_capability_shapes import fixed_public_tap_state_set_node_capabilities

    if len(effects) != 2 or target_schema is not None:
        return ()
    discard, untap = effects
    version = discard.get(EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD)
    if (discard.get("players") != ["$context.target"] or discard.get("count") != 1
            or untap.get("tapped") is not False or type(version) is not int or version != 1):
        return ()
    expected = {"op": "set_public_tap_state", "source": "$source", "tapped": False,
                "set": AffectedPermanentSetSpec(
                    query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
                    controller_relation=PermanentControllerRelation.ACTOR,
                ).to_dict()}
    if FrozenMap(untap) != FrozenMap(expected):
        return ()
    first = fixed_context_player_discard_node_capabilities(
        effects=({key: value for key, value in discard.items() if key != EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD},),
        target_schema=None, mechanic_ids=mechanics - {EQUIPPED_DAMAGE_DISCARD_UNTAP_MECHANIC},
    )
    last = fixed_public_tap_state_set_node_capabilities(
        effects=(untap,), target_schema=None, mechanic_ids=mechanics,
    )
    return tuple(sorted({*first, *last})) if first and last else ()


def equipped_damage_discard_untap_runtime_dependencies(program):
    from ..replacement.immutable import FrozenMap
    from .effect_shape_walkers import nested_effects

    mechanics = set(program.coverage)
    marked = EQUIPPED_DAMAGE_DISCARD_UNTAP_MECHANIC in mechanics
    uses_player = any(EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD in effect
                      for effect in nested_effects((program.effects, program.handlers)))
    if not marked and not uses_player:
        return ()
    if not marked:
        raise ValueError("Equipped combat discard requires its complete two-result scope")
    expected_condition = {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}
    required = _equipped_damage_discard_untap_node_capabilities(program.effects, program.target_schema, mechanics)
    if (not required or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(expected_condition)
            or program.cost_schema is not None or program.handlers):
        raise ValueError("The two results require the exact original equipped combat-damage occurrence")
    return (*required, "attachment.reference.current_or_lki", "trigger.event.normalized_damage",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


def fixed_context_player_discard_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .opponent_caster_discard_payment import caster_discard_payment_node_capabilities, uses_caster_discard_payment

    if any(uses_caster_discard_payment(effect) for effect in effects):
        return caster_discard_payment_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    mechanics = set(mechanic_ids)
    if EQUIPPED_DAMAGE_DISCARD_UNTAP_MECHANIC in mechanics:
        return _equipped_damage_discard_untap_node_capabilities(effects, target_schema, mechanics)
    if len(effects) == 2 and "cr-121-drawing-a-card" in mechanics and target_schema is None:
        draw, discard = reversed(effects) if effects[0].get("op") == "choose_cards_apnap" else effects
        if (draw != {"op": "draw", "player": "$controller", "count": 1, "private": True}
                or type(draw["count"]) is not int or draw["private"] is not True
                or discard.get("players") != ["$context.target"] or discard.get("count") != 1):
            return ()
        required = fixed_context_player_discard_node_capabilities(
            effects=(discard,), target_schema=None, mechanic_ids=mechanics,
        )
        return (*required, "zone.draw.library_to_hand") if required else ()
    if len(effects) == 2 and "cr-111-tokens" in mechanics and target_schema is None:
        from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

        discard, token = effects
        if (discard.get("op") != "choose_cards_apnap" or discard.get("then") != "discard"
                or discard.get("players") != ["$context.target"] or discard.get("count") != 1
                or token.get("op") != "create_token"
                or not set(token).issubset({"op", "controller", "name", "quantity", "tapped", "characteristics"})):
            return ()
        required = fixed_context_player_discard_node_capabilities(
            effects=(discard,), target_schema=None, mechanic_ids=mechanics,
        )
        token_caps = fixed_token_creation_node_capabilities(
            effects=(token,), target_schema=None, mechanic_ids={"cr-111-tokens"},
        )
        return tuple(dict.fromkeys((*required, *token_caps))) if required and token_caps else ()
    if FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC not in mechanics or len(effects) != 1 or target_schema is not None:
        return ()
    effect = effects[0]
    context_amount = effect.get("count") == "$context.amount"
    if (effect.get("players") not in (["$context.player"], ["$context.target"], ["$context.defending_player"], ["$context.previous_controller"])
            or (context_amount and effect.get("players") != ["$context.target"])
            or (not context_amount and (type(effect.get("count")) is not int or effect.get("count") not in {1, 2, 3}))):
        return ()
    restored = {**effect, "players": ["$controller"], **({"count": 1} if context_amount else {})}
    required = fixed_affected_player_discard_node_capabilities(
        effects=(restored,), target_schema=None,
        mechanic_ids=mechanics, allow_controller=True,
    )
    if not required:
        return ()
    extra = ("damage.amount.positive",) if context_amount else ()
    return tuple(sorted({*required, FIXED_CONTEXT_PLAYER_DISCARD_CAPABILITY, *extra}))


def is_closed_fixed_bound_discard_program(program):
    """Admit only a closed producer whose occurrence defines its player slot."""
    from .opponent_caster_discard_payment import (
        caster_discard_payment_program_dependencies, uses_caster_discard_payment,
    )

    if CASTING_PLAYER_DISCARD_CAPABILITY in program.capability_dependencies:
        try:
            required = casting_player_discard_program_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required).issubset(program.capability_dependencies)

    if any(uses_caster_discard_payment(effect) for effect in program.effects):
        try:
            caster = caster_discard_payment_program_dependencies(program)
        except (TypeError, ValueError):
            return False
        return bool(caster) and set(caster).issubset(program.capability_dependencies)
    if EQUIPPED_DAMAGE_DISCARD_UNTAP_MECHANIC in program.coverage:
        try:
            equipped = equipped_damage_discard_untap_runtime_dependencies(program)
        except (TypeError, ValueError):
            return False
        return bool(equipped) and set(equipped).issubset(program.capability_dependencies)
    arguments = dict(effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage)
    required = fixed_controller_discard_node_capabilities(**arguments)
    if required:
        return set(required).issubset(program.capability_dependencies)
    required = fixed_context_player_discard_node_capabilities(**arguments)
    if not required or not set(required).issubset(program.capability_dependencies):
        return False

    def guarantees(condition, field, value):
        if not isinstance(condition, Mapping):
            return False
        if condition == {"field": field, "op": "eq", "value": value}:
            return True
        children = condition.get("all", ())
        return isinstance(children, (list, tuple)) and any(guarantees(child, field, value) for child in children)

    if len(program.effects) == 2:
        from .discard_result_shapes import has_exact_damage_discard_order

        return has_exact_damage_discard_order(program)
    players = program.effects[-1]["players"]
    if players==['$context.defending_player']:
        from .event_player_result_shapes import _event_player_reference_is_closed
        return _event_player_reference_is_closed(program,'$context.defending_player')
    if players==['$context.previous_controller']:
        return program.event == 'creature.dies'
    if players == ["$context.target"]:
        from ..native_rules import native
        if program.effects[-1].get("count") == "$context.amount":
            from .event_player_targets import is_source_combat_damage_player_binding
            return is_source_combat_damage_player_binding(program.event, program.event_condition)
        return native.DamageEventBindings.player_recipient(program.event, program.event_condition) == players[0]
    return program.event == "step.begin" and guarantees(program.event_condition, "step", "upkeep")


def is_closed_fixed_affected_player_discard_program(program):
    required=fixed_affected_player_discard_node_capabilities(effects=program.effects,
        target_schema=program.target_schema,mechanic_ids=program.coverage)
    return bool(required) and set(required).issubset(program.capability_dependencies)


def is_closed_fixed_affected_player_hand_exile_program(program):
    required = fixed_affected_player_hand_exile_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(required) and set(required).issubset(program.capability_dependencies)


__all__ = ["fixed_affected_player_discard_node_capabilities", "fixed_controller_discard_node_capabilities", "fixed_context_player_discard_node_capabilities", "is_closed_fixed_bound_discard_program"]
