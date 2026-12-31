from __future__ import annotations

"""Optional hand spell casts with the printed mana-value restrictions."""

from . import regex_working_set as re
from ..native_rules import native
from ..bounded_hand_cast_model import (
    BOUNDED_HAND_CAST_MECHANIC, BoundedHandCastSpec, LEGENDARY_WIZARD_HAND_CAST_CONDITION,
    EQUIPPED_DAMAGE_HAND_CAST_VERSION, EQUIPPED_DAMAGE_INSTANT_SORCERY_VERSION,
    SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION, damaged_player_hand_cast_effect, legendary_wizard_hand_cast_effect,
    announced_x_hand_cast_effect, own_combat_hand_cast_effect, COMBAT_COMMANDER_VERSION,
)
from ..mana_value_limit import ManaValueLimitSpec
from ..replacement.immutable import FrozenMap


LEGENDARY_WIZARD_HAND_CAST_TEMPLATE = "legendary-wizard-bounded-hand-free-cast-v1"
OWN_COMBAT_HAND_CAST_TEMPLATE = "own-hand-cast-after-source-combat-damage-v1"
_ANNOUNCED_X_DAMAGE_AND_CAST = re.compile(
    r"(?P<damage>.+? deals X damage to any target\.) You may cast a spell with mana value X or less "
    r"from your hand without paying its mana cost\.", re.I,
)


def announced_x_damage_hand_cast_spell_compiler(fallback):
    from ..rules.announced_x_damage_hand_cast import TEMPLATE, announced_x_damage_hand_cast_node_capabilities

    def compile_spell(text, **context):
        match = _ANNOUNCED_X_DAMAGE_AND_CAST.fullmatch(" ".join(text.split()))
        if match is not None:
            template, damage, target, mechanics = fallback(match["damage"], **context)
            effects = (*damage, announced_x_hand_cast_effect())
            if template is not None and announced_x_damage_hand_cast_node_capabilities(effects, target, None):
                return TEMPLATE, effects, target, (*mechanics, BOUNDED_HAND_CAST_MECHANIC)
        return fallback(text, **context)

    return compile_spell


def equipped_damage_hand_cast_trigger_result(binding, body):
    from ..rules.bounded_hand_cast import (
        EQUIPPED_DAMAGE_HAND_CAST_TEMPLATE, EQUIPPED_DAMAGE_INSTANT_SORCERY_TEMPLATE,
        EQUIPPED_PLAYER_COMBAT_DAMAGE, equipped_damage_hand_cast_instructions,
    )

    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != EQUIPPED_PLAYER_COMBAT_DAMAGE):
        return None
    match native.native_equipped_damage_hand_cast_result(body):
        case "draw_then_cast":
            version = EQUIPPED_DAMAGE_HAND_CAST_VERSION
            template = EQUIPPED_DAMAGE_HAND_CAST_TEMPLATE
            mechanics = (BOUNDED_HAND_CAST_MECHANIC, "cr-121-drawing-a-card")
        case "instant_or_sorcery":
            version = EQUIPPED_DAMAGE_INSTANT_SORCERY_VERSION
            template = EQUIPPED_DAMAGE_INSTANT_SORCERY_TEMPLATE
            mechanics = (BOUNDED_HAND_CAST_MECHANIC,)
        case _:
            return None
    return (template, equipped_damage_hand_cast_instructions(version), None, mechanics), True


def damaged_player_hand_cast_trigger_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or body != binding.body
            or FrozenMap(binding.event_condition or {}) != SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION):
        return None
    normalized = " ".join(body.split())
    if re.fullmatch(
        r"Look at that player['’]s hand\. You may cast a spell from among those cards "
        r"without paying its mana cost\.", normalized, re.I,
    ) is not None:
        return (
            "damaged-player-inspected-hand-cast-v1", (damaged_player_hand_cast_effect(),),
            None, (BOUNDED_HAND_CAST_MECHANIC,),
        ), True
    if re.fullmatch(
        r"You may look at that player['’]s hand\. If you do, you may cast a spell from among "
        r"those cards without paying its mana cost\.", normalized, re.I,
    ) is not None:
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

        wrapped = FixedOptionalEffectTemplate(
            "damaged-player-inspected-hand-cast-v1",
            (damaged_player_hand_cast_effect(),),
            None,
            (FIXED_OPTIONAL_EFFECT_MECHANIC, BOUNDED_HAND_CAST_MECHANIC),
        )
        return wrapped.compiled(), True
    return None


def hidden_hand_guess_trigger_result(binding, body):
    from ..bounded_hand_cast_model import HIDDEN_HAND_GUESS_MECHANIC, hidden_hand_guess_effect

    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or body != binding.body
            or FrozenMap(binding.event_condition or {}) != SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION
            or " ".join(body.split()).casefold() != (
                "choose a card in your hand. that player guesses whether the card's mana value "
                "is greater than 4. if the player guessed wrong, you may cast the card "
                "without paying its mana cost."
            )):
        return None
    return (
        "hidden-hand-guess-v1", (hidden_hand_guess_effect(),), None,
        (BOUNDED_HAND_CAST_MECHANIC, HIDDEN_HAND_GUESS_MECHANIC),
    ), True


def own_combat_hand_cast_trigger_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or body != binding.body
            or FrozenMap(binding.event_condition or {}) != SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION
            or not (native.own_combat_free_cast_result(body) or native.combat_commander_result(body))):
        return None
    return (
        OWN_COMBAT_HAND_CAST_TEMPLATE,
        (BoundedHandCastSpec(None, COMBAT_COMMANDER_VERSION).effect()
         if native.combat_commander_result(body) else own_combat_hand_cast_effect(),),
        None, (BOUNDED_HAND_CAST_MECHANIC,),
    ), True


def bounded_hand_cast_template(text):
    match = re.fullmatch(r'You may cast a spell with mana value (?P<maximum>0|[1-9][0-9]*) or less '
        r'from your hand without paying its mana cost\.', ' '.join(text.strip().split()), re.I)
    if match is None:
        return None
    return BoundedHandCastSpec(ManaValueLimitSpec(int(match['maximum'])))


def clash_win_hand_cast_trigger_result(binding, body):
    from ..rules.clash import CLASH_MECHANIC, CLASH_WIN_CONDITION, clash_win_instructions

    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("clash.won", "controller_wins_clash", "battlefield")
            or binding.event_condition != CLASH_WIN_CONDITION or body != binding.body
            or " ".join(body.split()).casefold() != (
                "draw a card. then you may cast a spell from your hand with mana value 8 or less "
                "without paying its mana cost."
            )):
        return None
    return ("clash-win-draw-bounded-hand-cast-v1", clash_win_instructions(), None,
            (CLASH_MECHANIC, "cr-121-drawing-a-card", BOUNDED_HAND_CAST_MECHANIC)), True


def legendary_wizard_hand_cast_trigger_result(binding, body):
    if (body != binding.body or binding.event.value != "step.begin" or binding.active_zone != "battlefield"
            or FrozenMap(binding.event_condition or {}) != LEGENDARY_WIZARD_HAND_CAST_CONDITION):
        return None
    if not re.fullmatch(
        r"You may cast an instant or sorcery spell with mana value X or less from your hand without paying "
        r"its mana cost, where X is twice the number of legendary Wizards you control\.",
        " ".join(body.split()),
        re.I,
    ):
        return None
    return (
        LEGENDARY_WIZARD_HAND_CAST_TEMPLATE, (legendary_wizard_hand_cast_effect(),), None,
        (BOUNDED_HAND_CAST_MECHANIC,),
    ), True


_COUNTER_ARTIFACT_CAST = re.compile(
    r"You may cast an artifact spell from your hand with mana value less than or equal to "
    r"the number of (?P<name>[a-z][a-z0-9+/-]*?) counters on (?P<source>.+?) without paying its mana cost[.]",
    re.I,
)


def counter_artifact_hand_cast_template(text, *, source_name):
    from ..bounded_hand_cast_model import counter_artifact_hand_cast_effect
    from ..rules.source_references import SourceReferenceSpec

    match = _COUNTER_ARTIFACT_CAST.fullmatch(" ".join(text.split()))
    if match is None or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    effect = counter_artifact_hand_cast_effect(match["name"].casefold())
    return "source-counter-bounded-artifact-hand-cast-v1", (effect,), None, (BOUNDED_HAND_CAST_MECHANIC,)


def counter_artifact_hand_cast_activation_gate(*, effects, target_schema, active_zone, cost_schema,
                                                capability_registry, capability_profile, **scope):
    from ..bounded_hand_cast_model import (
        COUNTER_ARTIFACT_HAND_CAST_CAPABILITY, bounded_hand_cast_payload_dependencies,
        is_counter_artifact_hand_cast_effect,
    )
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if not any(is_counter_artifact_hand_cast_effect(effect) for effect in effects):
        return None
    if (len(effects) != 1 or target_schema is not None or active_zone != "battlefield"
            or (cost_schema or {}).get("tap_source") is not True):
        return DependencyGate(blockers=(f"capability:{COUNTER_ARTIFACT_HAND_CAST_CAPABILITY}",))
    return explicit_capabilities_gate(
        bounded_hand_cast_payload_dependencies(effects[0]),
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
