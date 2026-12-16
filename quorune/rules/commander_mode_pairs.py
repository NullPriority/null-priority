"""Exact commander-gated pairs using existing damage, APNAP, token and zone owners."""
from collections.abc import Mapping
from ..replacement.immutable import FrozenMap
from .modal_selection import commander_cast_mode_limit_matches, COMMANDER_CAST_MODE_LIMIT, COMMANDER_CAST_MODE_LIMIT_FIELD

COPY = "create a token that's a copy of target permanent, except it's a 4/4 dragon creature with flying in addition to its other types."
DRAW = "target player draws cards equal to the greatest mana value among permanents you control."
SAC = "any number of target opponents each sacrifice a creature with the greatest power among creatures that player controls and lose 3 life."
RETURN = "return target creature card from your graveyard to the battlefield."
DAMAGE = "deals x damage to each creature without flying."
DESTROY = "destroy up to x target artifacts and/or enchantments."
X_MARK = "mana-announced-target-set"


def leaf(text):
    body = text.casefold()
    if body == COPY:
        from ..token_copy_recipes import TokenCopyExceptionSpec, TokenCopyRecipeSpec
        recipe = TokenCopyRecipeSpec("target", TokenCopyExceptionSpec(
            add_card_types=("creature",), add_subtypes=("dragon",), power=4, toughness=4,
            add_keywords=("Flying",)))
        return ("dragon-additive-copy-v1", ({"op": "create_token", "controller": "$controller",
            "quantity": 1, "copy_spec": recipe.to_dict()},),
            {"groups": [{"id": "model", "zones": ["battlefield"],
                         "categories": ["permanent"], "count": 1}]},
            ("fixed-token-production", "fixed-token-copy", "cr-111-tokens", "cr-115-targets", "cr-707-copying-objects"))
    if body == DRAW:
        from ..query_effect_amount_model import CONTROLLER_MAXIMUM_PERMANENT_MANA_AMOUNT
        from ..compiler.draw_templates import fixed_draw_effect_template
        _, (draw,), target, mechanics = fixed_draw_effect_template("Target player draws a card.")
        return ("player-draw-controller-max-v1", ({**draw,
            "count": CONTROLLER_MAXIMUM_PERMANENT_MANA_AMOUNT.to_dict()},), target,
            (*mechanics, "public-query-effect-amount"))
    if body == SAC:
        from ..model import GameConfig
        return ("selected-greatest-sacrifice-loss-v1", ({"op": "selected_greatest_loss",
            "player": "$controller", "seats": "$target_group.opponents"},),
            {"groups": [{"id": "opponents", "zones": ["player"], "categories": ["player"],
                "player_relation": "opponent", "up_to": GameConfig().max_players - 1}]},
            ("cr-115-targets", "cr-119-life", "fixed-affected-player-sacrifice"))
    if body == RETURN:
        from ..compiler.reanimation_templates import fixed_target_reanimation_effect_template
        return fixed_target_reanimation_effect_template(RETURN).compiled()


def x_schema():
    from ..compiler.damage_templates import _permanent_group
    from ..fixed_damage_set_model import FixedDamageSetSpec
    from ..query_effect_amount_model import CastXAmountSpec
    from ..target_cardinality import AnnouncedTargetCardinality
    from .announced_x_ordered_modes import _mode
    amount = CastXAmountSpec().to_dict()
    ground = FixedDamageSetSpec((_permanent_group(types_all=("creature",), keywords_none=("flying",)),))
    return {"mode_count": 1, "min_modes": 1, "max_modes": 2,
        COMMANDER_CAST_MODE_LIMIT_FIELD: dict(COMMANDER_CAST_MODE_LIMIT), "modes": {
        "mode_1": {"groups": [], "effects": [{"op": "damage_fixed_set", "source": "$source",
            "amount": amount, **ground.to_dict()}], "mechanics": ["declared-effect-amount", "cr-120-damage"]},
        "mode_2": _mode({"zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["artifact", "enchantment"],
            "count_parameter": AnnouncedTargetCardinality(selection="up_to").to_dict()},
            ({"op": "destroy_targets", "cards": "$target_group.target", "maximum_targets": amount,
              "announced_target_count": True},),
            ("destroy", "cr-115-targets", X_MARK))}}


def marked(schema):
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    return isinstance(modes, Mapping) and any(isinstance(m, Mapping)
        and isinstance(m.get("mechanics"), (list, tuple)) and X_MARK in m["mechanics"] and COMMANDER_CAST_MODE_LIMIT_FIELD in schema for m in modes.values())


def check(schema, expected):
    if (not commander_cast_mode_limit_matches(schema) or tuple(schema["modes"]) != ("mode_1", "mode_2")
            or FrozenMap(schema) != FrozenMap(expected)
            or any(type(schema[k]) is not int for k in ("min_modes", "max_modes", "mode_count"))):
        raise ValueError("Commander mode pair lost its exact roles")


def dependencies(schema):
    from ..compiler.modal_templates import fixed_nonrepeating_modal_template
    from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY
    from ..power_sacrifice_model import GreatestPowerSacrificeSpec
    from .affected_player_sacrifice_capability_shapes import _greatest_power_sacrifice_dependencies
    if not isinstance(schema, Mapping) or not isinstance(schema.get("modes"), Mapping):
        return ()
    first = schema["modes"].get("mode_1")
    if not isinstance(first, Mapping) or not isinstance(first.get("effects"), (list, tuple)) or not first["effects"]:
        return ()
    effect = first["effects"][0]
    if not isinstance(effect, Mapping) or not COMMANDER_CAST_MODE_LIMIT_FIELD in schema:
        return ()
    if effect.get("op") == "selected_greatest_loss":
        bodies = SAC, RETURN
        deps = (*_greatest_power_sacrifice_dependencies(GreatestPowerSacrificeSpec()),
                "life.change.effect", "zone.reanimate.fixed_target")
    elif effect.get("op") == "create_token" and "copy_spec" in effect:
        bodies = COPY, DRAW
        deps = ("token.creation.fixed_copy", "zone.draw.library_to_hand", PUBLIC_QUERY_AMOUNT_CAPABILITY)
    else:
        return ()
    rows = [(0, "Choose one or both —", None), *((i, "• " + s, None) for i, s in enumerate(bodies, 1))]
    template = fixed_nonrepeating_modal_template(rows, compile_effect=leaf)
    check(schema, {**template.target_schema, COMMANDER_CAST_MODE_LIMIT_FIELD: dict(COMMANDER_CAST_MODE_LIMIT)})
    return ("choice.modal.commander_cast_both", "target.revalidate_resolution", *deps)
