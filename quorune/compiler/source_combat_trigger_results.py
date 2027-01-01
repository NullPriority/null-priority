"""Compile closed results bound to a source's combat occurrence."""

from . import regex_working_set as re


_EXTRA_COMBAT_AFTER_DAMAGE = re.compile(
    r"Untap (?P<selection>it|each creature you control)\. "
    r"After this phase, there is an additional combat phase\.",
    re.IGNORECASE,
)


def _extra_combat_after_source_damage_result(binding, body):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
        or body != binding.body
    ):
        return None
    match = _EXTRA_COMBAT_AFTER_DAMAGE.fullmatch(body)
    if match is None:
        return None

    from ..extra_combat_model import ExtraCombatUntap, extra_combat_effect

    untap = (
        ExtraCombatUntap.SOURCE if match["selection"].casefold() == "it"
        else ExtraCombatUntap.CONTROLLED_CREATURES
    )
    return "fixed-source-damage-untap-extra-combat-v1", (extra_combat_effect(untap),), None, ()


def _equipment_source_excluding_destruction_result(binding, body):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ('damage.dealt', 'equipped_creature_combat_damage_a_player', 'battlefield')
        or body != binding.body
        or body.casefold() != 'destroy all permanents other than this equipment.'
    ):
        return None
    from ..rules.qualified_destruction import (
        SOURCE_INCARNATION_EXCLUSION_FIELD, SOURCE_INCARNATION_EXCLUDING_SET,
    )

    effect = {
        'op': 'destroy_all',
        'source': '$source.zone_object',
        'set': SOURCE_INCARNATION_EXCLUDING_SET.to_dict(),
        SOURCE_INCARNATION_EXCLUSION_FIELD: 1,
    }
    return 'destroy-all-except-original-equipment-v1', (effect,), None, ('destroy', 'destroy-fixed-set')


def _equipped_counter_proliferate_result(binding, body):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
        or body != binding.body
        or body.casefold() != "put a +1/+1 counter on a creature you control, then proliferate."
    ):
        return None

    from ..counter_placement_targets import controlled_creature_counter_choice_effect
    from ..rules.fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
    from .proliferate_templates import ProliferateEffectTemplate

    proliferate = ProliferateEffectTemplate()
    return ("equipped-counter-then-proliferate-v1",
            (controlled_creature_counter_choice_effect(), *proliferate.effects), None,
            ("cr-122-counters", *proliferate.mechanics, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC))


def _target_each_kind_increment_result(binding, body):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        not in {
            ("damage.dealt.self", "source_combat_damage_player", "battlefield"),
            ("permanent.enter", "source_enters_or_dies", "battlefield"),
        }
        or body != binding.body
        or " ".join(body.split()).casefold() != (
            "for each kind of counter on target permanent or player, "
            "give that permanent or player another counter of that kind."
        )
    ):
        return None

    from ..semantic_runtime.counter_placement_handlers import (
        TARGET_EACH_KIND_INCREMENT_MECHANIC,
        TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID,
        target_each_kind_increment_effect,
        target_each_kind_increment_target_schema,
    )

    return (
        TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID,
        (target_each_kind_increment_effect(),),
        target_each_kind_increment_target_schema(),
        ("cr-122-counters", "cr-115-targets", TARGET_EACH_KIND_INCREMENT_MECHANIC),
    )


def _optional_combat_creature_mill_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.combat_damage_library_access import COMBAT_DAMAGE_LIBRARY_CONDITION
    from ..rules.committed_mill_cards import optional_combat_creature_mill_effect
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC

    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
        or body != binding.body or FrozenMap(binding.event_condition or {}) != COMBAT_DAMAGE_LIBRARY_CONDITION
        or " ".join(body.split()).casefold() != (
            "you may mill that many cards. if you do, you may put a creature card from among them into your hand."
        )
    ):
        return None
    return ("source-combat-damage-mill-creature-to-hand-v1", (optional_combat_creature_mill_effect(),),
            None, (FIXED_OPTIONAL_EFFECT_MECHANIC, "mill"))


def _attacking_color_bonuses(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("creature.attacks", "source_attacks", "battlefield")
            or body != binding.body
            or binding.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
            or " ".join(body.casefold().split()) != (
                "attacking red creatures get +2/+0 and attacking white creatures get +0/+2 until end of turn."
            )):
        return None
    from ..rules.occurrence_object_results import attacking_color_bonus_effects
    from .closed_effect_programs import CLOSED_EFFECT_PROGRAM_MECHANIC, ClosedEffectProgramTemplate
    from .fixed_public_characteristic_sets import FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID

    # The trailing duration applies to both sets. A creature can belong to both.
    return ClosedEffectProgramTemplate(
        component_template_ids=(FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID,) * 2,
        component_effect_counts=(1, 1), _effects=attacking_color_bonus_effects(), _target_schema=None,
        mechanic_ids=(CLOSED_EFFECT_PROGRAM_MECHANIC, "cr-611-continuous-effects"),
    ).compiled()


def _bound_source_combat_result(binding, body, *, allow_optional, card_name):
    """Lower fixed results from an original source combat occurrence."""
    from ..combat_damage_library_exile import combat_damage_cast_exile_effect, combat_damage_exile_effect
    from ..replacement.immutable import FrozenMap
    from ..rules.combat_damage_library_access import COMBAT_DAMAGE_LIBRARY_CONDITION
    from .exiled_target_library_search_templates import equipped_exiled_target_search_result
    from .graveyard_return_choice_templates import combat_surveil_land_return_template
    from .impulse_access_templates import IMPULSE_ACCESS_MECHANIC_ID
    from .public_tap_state_set_templates import combat_recipient_land_tap_untap_result
    from .targeted_graveyard_cast_templates import equipped_surveil_graveyard_cast_template

    from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC
    from ..rules.combat_point_counters import ATTACK_WIN_CONDITION, ATTACK_WIN_TEMPLATE, attack_counter_hand_win_effect

    if ((binding.event.value, binding.variant, binding.active_zone)
            == ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            and body == binding.body):
        source_result = " ".join(body.casefold().replace("’", "'").split())
        if source_result == "return it to its owner's hand.":
            from .self_return_templates import fixed_self_return_effect_template

            return fixed_self_return_effect_template("Return this creature to its owner's hand.").compiled()
        if allow_optional and source_result == (
            "you may exile it, then return it to the battlefield transformed under its owner's control."
        ):
            from .linked_exile_return_templates import linked_exile_return_effect_template

            return linked_exile_return_effect_template(
                "You may exile this creature, then return it to the battlefield transformed under its owner's control.",
                card_name=card_name, source_is_permanent=True, allow_owner_transform=True,
            )
    if bonuses := _attacking_color_bonuses(binding, body):
        return bonuses
    if ((binding.event.value, binding.variant, binding.active_zone) == ("creature.attacks", "source_attacks", "battlefield")
            and binding.event_condition == ATTACK_WIN_CONDITION and body == binding.body
            and " ".join(body.casefold().split()) == ("you win the game if there are twenty or more counters on it "
                                                     "or you have twenty or more cards in hand.")):
        return ATTACK_WIN_TEMPLATE, (attack_counter_hand_win_effect(),), None, (RESOLUTION_CONDITION_MECHANIC,)

    from .threshold_looting import source_combat_threshold_loot_result

    if threshold_loot := source_combat_threshold_loot_result(binding, body, source_name=card_name):
        return threshold_loot
    if surveil_result := (combat_surveil_land_return_template(binding, body)
                          or equipped_surveil_graveyard_cast_template(binding, body)):
        return surveil_result
    if ((binding.event.value, binding.variant, binding.active_zone)
            == ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            and body == binding.body and FrozenMap(binding.event_condition or {}) == COMBAT_DAMAGE_LIBRARY_CONDITION
            and " ".join(body.split()).casefold() == ("that player exiles the top two cards of their library. "
                "until end of turn, you may play those cards without paying their mana costs.")):
        return ("combat-damage-recipient-top-exile-free-play-v1", (combat_damage_exile_effect(),),
                None, (IMPULSE_ACCESS_MECHANIC_ID,))
    if ((binding.event.value, binding.variant, binding.active_zone)
            == ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            and body == binding.body and FrozenMap(binding.event_condition or {}) == COMBAT_DAMAGE_LIBRARY_CONDITION
            and " ".join(body.split()).casefold() == ("create a treasure token and exile the top card "
                "of that player's library. until end of turn, you may cast that card.")):
        from .token_templates import fixed_token_creation_effect_template

        treasure = fixed_token_creation_effect_template("Create a Treasure token.")
        return ("combat-damage-recipient-treasure-and-top-cast-v1", (treasure.effect, combat_damage_cast_exile_effect()),
                None, (*treasure.mechanics, IMPULSE_ACCESS_MECHANIC_ID))
    if ((binding.event.value, binding.variant, binding.active_zone)
            == ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            and body == binding.body and FrozenMap(binding.event_condition or {}) == COMBAT_DAMAGE_LIBRARY_CONDITION
            and " ".join(body.split()).casefold() == (
                "that player exiles a card from their hand. "
                "you may play that card for as long as it remains exiled."
            )):
        from ..object_predicate import ObjectQuerySpec

        return (
            "combat-damage-recipient-hand-exile-linked-play-v1",
            ({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": ["$context.target"],
                "target": "$context.target",
                "zone": "hand",
                "predicate": ObjectQuerySpec(zones=("hand",)).to_dict(),
                "count": 1,
                "then": "exile",
                "hidden": True,
                "prompt": "Choose a card from your hand to exile.",
                "grant_linked_normal_play": True,
            },),
            None,
            ("fixed-affected-player-hand-exile", "cr-402-hand"),
        )
    if exiled_search := equipped_exiled_target_search_result(binding, body):
        return exiled_search
    if land_set := combat_recipient_land_tap_untap_result(binding, body):
        return land_set
    if counter_proliferate := _equipped_counter_proliferate_result(binding, body):
        return counter_proliferate
    if target_increment := _target_each_kind_increment_result(binding, body):
        return target_increment
    if allow_optional:
        from .optional_effect_templates import optional_entry_exempt_discard_trigger_result
        from .self_transform_templates import optional_equipped_source_transform_result

        if combat_mill := _optional_combat_creature_mill_result(binding, body):
            return combat_mill
        if entry_exempt := optional_entry_exempt_discard_trigger_result(binding, body):
            return entry_exempt
        transform = optional_equipped_source_transform_result(binding, body)
        if transform is not None:
            return transform
    source_excluding = _equipment_source_excluding_destruction_result(binding, body)
    if source_excluding is not None:
        return source_excluding
    from .die_roll_draw_templates import (
        combat_die_draw_hand_size_result, combat_die_graveyard_reanimation_result, combat_die_token_count_result,
        equipped_attack_die_result,
    )

    if die_result := (combat_die_draw_hand_size_result(binding, body)
                      or equipped_attack_die_result(binding, body)
                      or combat_die_token_count_result(binding, body)
                      or combat_die_graveyard_reanimation_result(binding, body)):
        return die_result
    extra_combat = _extra_combat_after_source_damage_result(binding, body)
    if extra_combat is not None:
        return extra_combat
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        == ("creature.becomes_blocked", "this_creature_becomes_blocked", "battlefield")
        and body == binding.body
    ):
        if allow_optional:
            from .hand_inspection_templates import blocked_defender_hand_observation_result

            if observation := blocked_defender_hand_observation_result(body):
                return observation
        if re.fullmatch(r"Regenerate it[.]?", body, re.I):
            from .regeneration_templates import self_regeneration_effect_template

            return self_regeneration_effect_template("Regenerate this creature.").compiled()
        if re.fullmatch(r"Defending player discards a card at random[.]?", body, re.I):
            from ..random_discard import random_discard_effect_template

            result = random_discard_effect_template("Discard a card at random.")
            effect = {**result[1][0], "players": ["$context.defending_player"]}
            return "fixed-blocked-defender-random-discard-v1", (effect,), None, result[3]
    from .affected_player_sacrifice_templates import most_lands_attack_sacrifice_result
    from .dynamic_punisher_sacrifice_templates import dynamic_punisher_sacrifice_trigger_template
    from .event_player_choice_templates import attacked_defender_exile_result
    from .keyword_filtered_gy_return_templates import keyword_filtered_gy_return_result
    from .next_spell_cost_templates import recurring_attack_spell_cost_template
    from .temporary_cast_restrictions import attacked_defender_cast_restriction
    from .turn_died_gy_batch_return_templates import turn_died_gy_batch_return_trigger_template
    from ..rules.next_loyalty_ability_copy import next_loyalty_ability_copy_result

    return (attacked_defender_cast_restriction(binding, body)
            or attacked_defender_exile_result(binding, body)
            or dynamic_punisher_sacrifice_trigger_template(binding, body)
            or keyword_filtered_gy_return_result(binding, body)
            or turn_died_gy_batch_return_trigger_template(binding, body)
            or recurring_attack_spell_cost_template(binding, body)
            or most_lands_attack_sacrifice_result(binding, body)
            or next_loyalty_ability_copy_result(binding, body))
