"""Bind a complete attacker-pronoun characteristic instruction to its occurrence."""

from . import regex_working_set as re
from dataclasses import replace

from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..qualified_attack_model import QUALIFIED_ATTACK_VARIANT
from ..query_effect_amount_model import (
    PUBLIC_QUERY_AMOUNT_KIND, PublicQueryAmountSpec, attack_shared_type_amount_spec,
)
from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
from .public_event_closure_variants import ATTACHED_CREATURE_ATTACK_VARIANTS


_OTHER_CONTROLLED_CREATURES = re.compile(
    r"(?P<result>gets [+-]\d+/[+-]\d+ until end of turn) for each other creature you control\.?", re.I,
)


_FIXED_KEYWORD_GRANT = re.compile(r"gains (?P<keyword>[a-z ]+) until end of turn\.", re.I)

_ATTACKING_OPPONENT_GOLD = re.compile(
    r"create a Gold token\. Each opponent attacking that player does the same\.", re.IGNORECASE,
)


_ATTACKING_OPPONENT_CREATURE = re.compile(
    r"(?P<creation>create .+? token\.) Each opponent attacking that player does the same\.", re.IGNORECASE,
)
ATTACHED_PLAYER_VANILLA_TOKEN_TEMPLATE = "attached-player-attack-token-v2"


_OTHER_ATTACK_DRAW = re.compile(
    r"Whenever another player attacks with two or more creatures, "
    r"(?P<draw>they draw a card if none of those creatures attacked you\.)",
    re.IGNORECASE,
)


def other_attack_draw_binding(text):
    from ..rules.attack_batches import (
        OTHER_ATTACK_DRAW_DEPENDENCIES, OTHER_ATTACK_DRAW_VARIANT, other_attack_draw_condition,
    )
    from .fixed_public_event_trigger_bindings import _spec

    match = _OTHER_ATTACK_DRAW.fullmatch(text)
    if match is None:
        return None
    return _spec(
        "creature.attacks", OTHER_ATTACK_DRAW_VARIANT, match["draw"], "fixed-counter-public-attack-trigger-v1",
        "trigger-event-normalized-public-action", condition=other_attack_draw_condition(),
        capabilities=OTHER_ATTACK_DRAW_DEPENDENCIES,
    )


def other_attack_draw_result(binding):
    from ..rules.attack_batches import OTHER_ATTACK_DRAW_VARIANT, other_attack_draw_effect

    if binding.variant != OTHER_ATTACK_DRAW_VARIANT:
        return None
    return "other-declared-attack-draw-v1", (other_attack_draw_effect(),), None, ("cr-121-drawing-a-card",)


def monarch_attack_hand_damage_result(binding, body, *, card_name):
    from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
    from ..rules.attack_batches import (
        MONARCH_ATTACK_HAND_TEMPLATE, monarch_attack_hand_damage_condition, monarch_attack_hand_damage_effect,
    )
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type

    if (binding.event.value != DIRECT_PLAYER_ATTACK_EVENT or binding.variant != "opponent_attacks_controller"
            or binding.event_condition != monarch_attack_hand_damage_condition()):
        return None
    match = re.fullmatch(
        r"(?P<dealer>.+?) deals damage to that player equal to the number of cards "
        r"in (?:their|that player['’]s) hand[.]?", " ".join(body.split()), re.IGNORECASE,
    )
    if match is None or (source_self_permanent_type(match["dealer"]) is None
                         and not SourceReferenceSpec(card_name).matches(match["dealer"])):
        return None
    return MONARCH_ATTACK_HAND_TEMPLATE, (monarch_attack_hand_damage_effect(),), None, ("cr-120-damage",)


def attached_player_attack_token_body_is_closed(body):
    return _ATTACKING_OPPONENT_GOLD.fullmatch(body) is not None


def direct_player_attack_token_result(binding, body):
    from ..attack_batch_model import ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_EVENT

    if binding.variant == ATTACHED_PLAYER_ATTACK_VARIANT:
        if attached_player_attack_token_body_is_closed(body):
            from ..rules.attack_batches import attacking_opponent_token_effects

            return "attached-player-attack-token-v1", attacking_opponent_token_effects(), None, ("cr-111-tokens",)
        return _attached_player_vanilla_token_result(body)
    if binding.event.value != DIRECT_PLAYER_ATTACK_EVENT or binding.variant != "controller_attacks_player":
        return None
    match = re.fullmatch(r"(?P<creation>Create .+ tapped and attacking) that player[.]",
                         " ".join(body.split()).replace("’", "'"), re.I)
    if match is None:
        return None
    from .attacking_token_results import fixed_attacking_token_template
    from .token_templates import fixed_token_creation_effect_template
    from ..rules.per_opponent_attacking_tokens import (
        DECLARED_DEFENDER_TOKEN_MECHANIC, OPPONENT_ATTACKING_TOKEN_MECHANIC, declared_defender_token_effect,
    )

    token = fixed_attacking_token_template(match["creation"] + ".", compile_fixed=fixed_token_creation_effect_template)
    if token is None or token.effect["quantity"] != 1:
        return None
    return (
        "declared-defender-attacking-token-v1", (declared_defender_token_effect(token.effect),), None,
        (*token.mechanics, OPPONENT_ATTACKING_TOKEN_MECHANIC, DECLARED_DEFENDER_TOKEN_MECHANIC),
    )


def _attached_player_vanilla_token_result(body):
    match = _ATTACKING_OPPONENT_CREATURE.fullmatch(body)
    if match is None:
        return None
    from ..rules.attack_batches import attacking_opponent_vanilla_token_effects
    from .token_templates import fixed_token_creation_effect_template

    template = fixed_token_creation_effect_template(match["creation"])
    if template is not None and template.target_schema is None:
        effects = attacking_opponent_vanilla_token_effects(template.effect)
        if effects:
            return ATTACHED_PLAYER_VANILLA_TOKEN_TEMPLATE, effects, None, template.mechanics
    return None


def attached_player_attack_token_body_capability(body):
    from ..rules.attack_batches import (
        ATTACKING_OPPONENT_TOKEN_CAPABILITY, ATTACKING_OPPONENT_VANILLA_TOKEN_CAPABILITY,
    )

    if attached_player_attack_token_body_is_closed(body):
        return ATTACKING_OPPONENT_TOKEN_CAPABILITY
    if _attached_player_vanilla_token_result(body) is not None:
        return ATTACKING_OPPONENT_VANILLA_TOKEN_CAPABILITY
    return None


def _seal_attack_relative_amounts(effect):
    sealed = False
    for field in ("power", "toughness"):
        raw = effect.get(field)
        if isinstance(raw, dict) and raw.get("kind") == PUBLIC_QUERY_AMOUNT_KIND:
            spec = PublicQueryAmountSpec.from_dict(raw)
            effect[field] = replace(spec, schema_version=3,
                quantity=replace(spec.quantity, exclude_source=True)).to_dict()
            sealed = True
    return sealed


def qualified_attack_characteristic_result(binding,body,*,effect_template,card_name):
    from .earthbend_templates import controller_counter_earthbend_result
    if counted_earthbend := controller_counter_earthbend_result(binding, body):
        return counted_earthbend, True

    from .attacking_token_results import fixed_attacking_token_template
    from ..rules.attacking_token_results import ATTACKER_CONTROLLER_TOKEN_VERSION
    from .token_templates import fixed_token_creation_effect_template
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    token = re.fullmatch(r"You may have its controller (create .+ tapped and attacking\.)", body, re.I)
    if token is not None and binding.variant == QUALIFIED_ATTACK_VARIANT:
        creation = fixed_attacking_token_template(
            token[1], compile_fixed=fixed_token_creation_effect_template,
        )
        if creation is not None:
            result = {**creation.effect, "player": "$context.controller", "token_entry_version": ATTACKER_CONTROLLER_TOKEN_VERSION}
            return FixedOptionalEffectTemplate(
                "optional-attacker-controller-token-v1", (result,), None,
                (FIXED_OPTIONAL_EFFECT_MECHANIC, *creation.mechanics),
            ).compiled(), True

    from ..creature_subtypes import canonical_creature_subtype
    from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_VARIANT
    from ..rules.creature_subtype_set_results import (
        CreatureSubtypeSetResult, CREATURE_SUBTYPE_SET_RESULT_MECHANIC, grouped_player_attack_binding_is_closed,
    )

    becomes = re.fullmatch(r"Target creature that player controls becomes an? ([a-z][a-z'-]*)\.", body, re.I)
    if (
        becomes is not None and binding.variant == QUALIFIED_ATTACK_BATCH_VARIANT
        and grouped_player_attack_binding_is_closed(binding.event.value, binding.event_condition)
    ):
        subtype = canonical_creature_subtype(becomes[1])
        if subtype is not None:
            result = CreatureSubtypeSetResult("attacked_player_creature", subtype)
            return (
                "fixed-defending-player-creature-permanent-subtype-v1", (result.to_instruction(),),
                result.to_target_schema(), (CREATURE_SUBTYPE_SET_RESULT_MECHANIC, "cr-611-continuous-effects", "cr-115-targets"),
            ), True

    if binding.event.value != 'creature.attacks' or not (
        binding.variant in {QUALIFIED_ATTACK_VARIANT, *ATTACHED_CREATURE_ATTACK_VARIANTS}
        or binding.variant.startswith('public_attack_')
    ):
        return None
    from .fixed_stat_multipliers import attack_occurrence_multiplier_template
    from ..rules.attack_event_results import attack_event_characteristic_capabilities
    from ..rules.event_damage_sources import GOADED_ATTACK_VARIANT, goaded_attack_damage_effect

    if binding.variant == GOADED_ATTACK_VARIANT and body.casefold() == "it deals 1 damage to its controller.":
        return ("goaded-attacker-dealer-damage-v1", (goaded_attack_damage_effect(),), None, ("cr-120-damage",)), True

    if (
        binding.variant == "public_attack_a_creature_you_control"
        and " ".join(body.casefold().split()) ==
            "it gets +1/+0 until end of turn for each other attacking creature that shares a creature type with it."
    ):
        from .public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC

        base = FixedSourceCharacteristicsTemplate("attack-occurrence", power=1, toughness=0).compiled()
        effect = {**base[1][0], "card": "$event.permanent_object", "power": attack_shared_type_amount_spec().to_dict()}
        mechanics = (*base[3], PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC)
        return ("fixed-attack-shared-type-power-v1", (effect,), None, mechanics), True

    multiplier = attack_occurrence_multiplier_template(body)
    if multiplier is not None and attack_event_characteristic_capabilities(
        effects=multiplier[1], target_schema=None, mechanic_ids=multiplier[3],
    ):
        return multiplier, True
    match=re.fullmatch(r'(?:it|that creature|that permanent) (?P<body>.+)',body,re.I)
    if match is None:return None
    other = _OTHER_CONTROLLED_CREATURES.fullmatch(match['body'])
    material = f"{other['result']} for each creature you control." if other is not None else match['body']
    compiled = effect_template('This permanent '+material, card_name=card_name)
    if not (len(compiled[1]) == 1 and compiled[1][0].get('op') == 'apply_source_characteristics_until_end_of_turn'):
        grant = _FIXED_KEYWORD_GRANT.fullmatch(material)
        keyword = grant['keyword'].title() if grant is not None else None
        if keyword in FIXED_CHARACTERISTIC_KEYWORDS:
            compiled = FixedSourceCharacteristicsTemplate(
                source_kind='attack-occurrence', keywords=(keyword,),
            ).compiled()
    if (compiled[0] is not None and compiled[2] is None and len(compiled[1])==1
            and compiled[1][0].get('card') in {'$source','$source.zone_object'}):
        effect = {**compiled[1][0], 'card': '$event.permanent_object'}
        if other is not None:
            try:
                if not _seal_attack_relative_amounts(effect):
                    return (None, (), None, ()), False
            except (ValueError, TypeError):
                return (None, (), None, ()), False
        effects = (effect,)
        if attack_event_characteristic_capabilities(effects=effects,target_schema=None,mechanic_ids=compiled[3]):
            return ('fixed-attack-occurrence-characteristics-v1',effects,None,compiled[3]),True
    return (None,(),None,()),False


def vehicle_attack_first_strike_mode(header, body):
    if (not header.casefold().startswith("whenever a vehicle you control attacks, choose one ")
            or body.casefold() != "that vehicle gains first strike until end of turn."):
        return None
    _, effects, _, mechanics = FixedSourceCharacteristicsTemplate(
        source_kind="attack-occurrence", keywords=("First Strike",),
    ).compiled()
    return ("fixed-vehicle-attack-first-strike-v1", ({**effects[0], "card": "$event.permanent_object"},),
            None, mechanics)
