"""Compile optional draws bound to represented public occurrences."""

from ..native_rules import native

EVENT_OPTIONAL_DRAW_FIELD = 'event_optional_draw_version'
EVENT_OPTIONAL_DRAW_CAPABILITY = 'resolution.event_player.optional_draw'
EVENT_OPTIONAL_DRAW_MECHANIC = 'fixed-event-player-optional-draw'
EVENT_OPTIONAL_DRAW_TEMPLATE = 'fixed-defending-player-optional-draw-v1'


def tempting_draw_token_template(text):
    token = native.tempting_draw_token_definition(" ".join(text.split()))
    if token is None:
        return None
    from .token_templates import fixed_token_creation_effect_template
    from ..rules.event_optional_draw_shapes import (
        TEMPTING_DRAW_TOKEN_VERSION, tempting_draw_token_effects, validate_event_optional_draw_payload,
    )

    definition = fixed_token_creation_effect_template(f"Create {token}.")
    if definition is None or definition.target_schema is not None:
        return None
    effects = tempting_draw_token_effects(definition.effect)
    try:
        validate_event_optional_draw_payload(effects[2])
    except (KeyError, TypeError, ValueError):
        return None
    return (
        f"tempting-draw-token-v{TEMPTING_DRAW_TOKEN_VERSION}", effects, None,
        (EVENT_OPTIONAL_DRAW_MECHANIC, "cr-121-drawing-a-card", *definition.mechanics),
    )


def _optional_draw_and_proliferate(binding):
    from ..permanent_event_state_model import any_counter_combat_damage_condition
    from .draw_templates import fixed_draw_effect_template
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate
    from .proliferate_templates import ProliferateEffectTemplate

    if binding.event_condition != any_counter_combat_damage_condition():
        return None
    _, draw, _, draw_mechanics = fixed_draw_effect_template("Draw a card.")
    proliferate = ProliferateEffectTemplate()
    optional = FixedOptionalEffectTemplate(
        component_template_id="optional-draw-and-proliferate-v1",
        _component_effects=(*draw, *proliferate.effects), _target_schema=None,
        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, *draw_mechanics, *proliferate.mechanics),
    )
    return optional.compiled(), False


def _damage_dealer_draw(binding, *, life):
    from ..rules.event_optional_draw_shapes import (
        DAMAGE_DEALER_DRAW_VERSION, DAMAGE_DEALER_LIFE_DRAW_VERSION, damage_dealer_draw_condition_matches,
    )
    from ..target_controller_information import damage_dealer_controller_reference
    from .draw_templates import fixed_draw_effect_template
    from .event_player_results import EVENT_PLAYER_RESULT_MECHANIC

    if not damage_dealer_draw_condition_matches(binding.event_condition, life=life):
        return None
    version, template = (
        (DAMAGE_DEALER_LIFE_DRAW_VERSION, "damage-dealer-controller-life-paid-draw-v1")
        if life else (DAMAGE_DEALER_DRAW_VERSION, "damage-dealer-controller-optional-draw-v3")
    )
    _, (effect,), _, mechanics = fixed_draw_effect_template("You may draw a card.")
    controller = damage_dealer_controller_reference()
    effect = {**effect, "player": controller, "drawer": controller, EVENT_OPTIONAL_DRAW_FIELD: version}
    return ((template, (effect,), None,
             (*mechanics, EVENT_PLAYER_RESULT_MECHANIC, EVENT_OPTIONAL_DRAW_MECHANIC)), False)


def _defender_optional_draw(binding, amount):
    from .event_player_results import _event_player, EVENT_PLAYER_RESULT_MECHANIC
    from .draw_templates import fixed_draw_effect_template

    player = _event_player(binding, 'defending player')
    if player != '$context.defending_player':
        return None
    compiled = fixed_draw_effect_template('You may draw ' + amount)
    if compiled is None:
        return None
    name, effects, schema, mechanics = compiled
    if name != 'optional-draw-controller-v1' or len(effects) != 1 or schema is not None:
        return None
    effect, = effects
    if not native.validate_defender_optional_draw_leaf(effect):
        return None
    result = {**effect, 'player': player, 'drawer': player, EVENT_OPTIONAL_DRAW_FIELD: 1}
    return ((EVENT_OPTIONAL_DRAW_TEMPLATE, (result,), None,
             (*mechanics, EVENT_PLAYER_RESULT_MECHANIC, EVENT_OPTIONAL_DRAW_MECHANIC)), False)


def _qualified_cast_recruit(binding):
    from ..replacement.immutable import FrozenMap
    from ..rules.recruit import MECHANIC, opposing_qualified_cast_conditions

    if binding.event_condition is None or FrozenMap(binding.event_condition) not in opposing_qualified_cast_conditions():
        return None
    effect = FrozenMap(native.compiled_recruit_effect(2))
    return ((native.OPPOSING_CAST_RECRUIT_TEMPLATE, (effect,), None, (MECHANIC,)), True)


def fixed_event_optional_draw_result(binding, body, *, effect_template, card_name):
    from .source_counter_mill_templates import source_counter_mill_template
    from .event_creature_controller_results import dead_creature_controller_optional_draw_result
    from ..rules.event_optional_draw_shapes import (
        DAMAGE_DEALER_DRAW_VARIANT, cast_opponent_optional_draw_effect, controller_end_step_condition,
        defending_controller_draw_effect, table_draw_attack_restriction_effect,
    )

    if compiled := source_counter_mill_template(binding, body, card_name=card_name):
        return compiled, False
    if death := dead_creature_controller_optional_draw_result(binding, body):
        return death
    selected = native.event_optional_draw_route(
        binding.event.value, binding.active_zone, binding.variant,
        " ".join(body.split()).casefold(), body.strip(),
        "one_or_more_controlled_creatures_combat_damage_player", DAMAGE_DEALER_DRAW_VARIANT,
    )
    if selected is None:
        return None
    route, amount = selected
    if route == "counter-proliferate":
        return _optional_draw_and_proliferate(binding)
    if route == "table-attack-restriction" and binding.event_condition == controller_end_step_condition():
        return (("table-optional-draw-attack-restriction-v1", (table_draw_attack_restriction_effect(),),
                 None, (EVENT_OPTIONAL_DRAW_MECHANIC,)), True)
    if route == "cast-recruit":
        return _qualified_cast_recruit(binding)
    if route == "cast-opponent-draw":
        from ..rules.event_outcome_shapes import noncreature_cast_condition
        if binding.event_condition == noncreature_cast_condition():
            return (("cast-opponents-optional-draw-v1", (cast_opponent_optional_draw_effect(),),
                     None, (EVENT_OPTIONAL_DRAW_MECHANIC,)), False)
    if route in {"damage-dealer-draw", "damage-dealer-life-draw"}:
        return _damage_dealer_draw(binding, life=route == "damage-dealer-life-draw")
    if route == "defender-combat-removal":
        return (("defender-controller-draw-combat-removal-v1", (defending_controller_draw_effect(),),
                 None, (EVENT_OPTIONAL_DRAW_MECHANIC,)), False)
    if route == "defender-optional-draw":
        return _defender_optional_draw(binding, amount)
    return None


def activated_table_draw_life_template(ability, text, *, public_timing):
    from .activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed

    if (public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions
            or not plain_tap_activation_price_is_closed(activated_ability_cost(ability))):
        return None
    amount = native.parse_selected_draw_life_amount(" ".join(text.casefold().split()))
    if amount is None:
        return None
    return "activated-optional-draw-committed-life-v1", (native.make_selected_draw_life_offer(amount),), None, (
        EVENT_OPTIONAL_DRAW_MECHANIC, "cr-121-drawing-a-card", "cr-119-life",
    )
