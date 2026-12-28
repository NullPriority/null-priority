from __future__ import annotations

"""Closed fixed draw/life leaves addressed to sealed occurrence players."""

from . import regex_working_set as re
from collections.abc import Mapping
from ..native_rules import native
from ..rules.event_subscriptions import FixedEventSubscriptionSet, LAND_PLAY_EVENT
from ..rules.received_damage_events import is_creature_receiving_event
from ..event_player_result_values import event_result_value_capabilities
from ..target_controller_information import (
    OCCURRENCE_CONTROLLER_ENTRY_EVENTS, OCCURRENCE_CONTROLLER_GRAVEYARD_EVENTS, occurrence_controller_reference,
)
from .event_result_value_templates import event_result_instruction
from .public_event_closure_variants import ATTACHED_CREATURE_ATTACK_VARIANTS

EVENT_PLAYER_RESULT_CAPABILITY='resolution.event_player.fixed_result'
EVENT_PLAYER_RESULT_MECHANIC='fixed-event-player-result'
EVENT_PLAYER_DAMAGE_CAPABILITY='resolution.event_player.fixed_damage'
EVENT_PLAYER_DAMAGE_MECHANIC='fixed-event-player-damage'


def _event_player(binding,subject):
    try:
        subscriptions=FixedEventSubscriptionSet.from_condition(binding.event_condition)
    except (TypeError,ValueError):return None
    occurrences=((binding.event.value,binding.event_condition),) if subscriptions is None else tuple(
        (entry.event,entry.condition) for entry in subscriptions.subscriptions)
    if binding.event.value not in {event for event,_condition in occurrences}:return None
    players=tuple(_occurrence_player(event,condition,binding.variant,subject) for event,condition in occurrences)
    return players[0] if players and players[0] is not None and all(player==players[0] for player in players) else None


def _qualified_attack_defender(event,condition,variant):
    from ..qualified_attack_model import QUALIFIED_ATTACK_VARIANT
    if variant!=QUALIFIED_ATTACK_VARIANT:return False
    from ..rules.qualified_attacks import qualified_attack_defender_condition_is_closed
    return qualified_attack_defender_condition_is_closed(event,condition)


def _occurrence_player(event,condition,variant,subject):
    if subject=='you':return '$controller'
    # Both roles name the controller. No third-person player was introduced.
    if variant == "controlled_source_damages_controller":
        return None
    if event == "spell.cast_or_copy" and variant == "opponent_instant_or_sorcery_action" and subject == "they":
        from ..rules.event_player_result_shapes import opponent_spell_action_condition

        if condition == opponent_spell_action_condition():
            return "$context.controller"
    if event == 'creature.attacks' and subject == 'that player':
        from ..qualified_attack_model import OPPOSING_PLAYER_ATTACK_VARIANT, opposing_player_attack_condition
        if variant == OPPOSING_PLAYER_ATTACK_VARIANT and condition == opposing_player_attack_condition():
            return '$context.defending_player'
    if event == 'permanent.graveyard' and variant == 'opponent_permanent_graveyard' and subject == 'that player':
        if condition == {'field': 'owner', 'op': 'ne', 'value': '$source.controller'}:
            return '$context.owner'
    if event == 'creature.attacks' and subject in {'its controller', "that creature's controller", "that creature’s controller"}:
        from ..rules.qualified_attacks import declared_defender_scope_is_closed, qualified_player_defense_is_closed
        if qualified_player_defense_is_closed(condition) or (
            variant == 'public_attack_a_creature' and declared_defender_scope_is_closed(condition)
        ):
            return occurrence_controller_reference()
    if subject == 'its controller' and condition == {
        'field': 'source_attachment_target_ref', 'op': 'eq', 'value': '$context.card',
    } and (
        event == 'creature.attacks' and variant in ATTACHED_CREATURE_ATTACK_VARIANTS
        or event in {'creature.attacks', 'creature.blocks'} and variant == 'enchanted_creature_attacks_or_blocks'
    ):
        return occurrence_controller_reference()
    if subject.replace('\u2019', "'")=="that creature's controller":
        # CR 608.2h uses current information while the original blocker remains.
        if event == 'creature.blocks' and variant == 'a_creature_blocks' and condition is None:
            return occurrence_controller_reference()
        if event == 'creature.becomes_blocked_by' and variant == 'source_block_pair_counterpart':
            return occurrence_controller_reference()
        return '$context.previous_controller' if event=='creature.dies' else None
    if subject=='defending player':
        if event == 'creature.attacks' and (
            variant == 'source_attacks' or variant.startswith('public_attack_') or variant in ATTACHED_CREATURE_ATTACK_VARIANTS
            or _qualified_attack_defender(event,condition,variant)
        ):
            player = '$context.defending_player'
        elif event=='creature.becomes_blocked' and variant in {'this_creature_becomes_blocked','this_creature_becomes_blocked_by_creature'}:player='$context.defending_player'
        elif event=='creature.unblocked' and variant=='source_attacks_unblocked':player='$context.defending_player'
        else:return None
    elif event in {'card.discarded', 'permanent.sacrificed'}:player='$context.previous_controller'
    elif event in {'land.enter','creature.enter','permanent.enter','artifact.enter','enchantment.enter'}:player='$context.controller'
    elif event=='creature.dies':player='$context.previous_controller'
    elif event in {LAND_PLAY_EVENT,'spell.cast','card.drawn','card.second_draw','player.scried','player.surveilled'}:
        player='$context.player'
    else:
        player = native.DamageEventBindings.player_recipient(event, condition)
    return player


def _bound_result_template(binding,text,*,effect_template,card_name):
    compiled=effect_template(text,card_name=card_name)
    if compiled[0] is None and binding.event.value=='spell.cast' and re.search(r"that spell['’]s mana value",text,re.I):
        from .scalar_effect_amounts import scalar_effect_amount_template
        scalar=scalar_effect_amount_template(text,source_name=card_name,event='spell.cast',
            compile_fixed=lambda value:effect_template(value,card_name=card_name))
        if scalar is not None:return scalar
    if compiled[0] is None:
        from .public_query_effect_amounts import public_query_effect_amount_template
        query = public_query_effect_amount_template(text, source_name=card_name,
            compile_fixed=lambda value: effect_template(value, card_name=card_name))
        if query is not None:return query
    return compiled


def _fixed_event_player_clause(binding,body,*,effect_template,card_name):
    match=re.fullmatch(r"(?P<subject>that player|they|defending player|that creature['’]s controller|its controller|you) (?P<verb>draws?|loses?|gains?) (?P<body>.+)",body,re.I)
    if match is None:return None
    player=_event_player(binding,match['subject'].casefold())
    if player is None:return None
    verb=match['verb'].casefold().removesuffix('s')
    normalized=event_result_instruction(match['subject'].casefold(),verb,match['body'])
    if normalized is None:return None
    compiled=_bound_result_template(binding,normalized,effect_template=effect_template,card_name=card_name)
    if compiled[0] is None or compiled[2] is not None or len(compiled[1])!=1:return None
    effect=compiled[1][0];layouts={'draw':('count',{'op','player','count','private'}),
        'life':('delta',{'op','player','delta'}),'lose_life':('amount',{'op','player','amount'})}
    if effect.get('op') not in layouts:return None
    field,fields=layouts[effect['op']]
    if (set(effect)!=fields or effect.get('player')!='$controller'
            or event_result_value_capabilities(effect['op'],field,effect.get(field)) is None
            or effect['op']=='draw' and effect['private'] is not True):return None
    return {**effect,'player':player},compiled[3]


def _spell_cast_count_life_result(binding, body):
    if (
        (binding.event.value, binding.active_zone) != ("spell.cast", "battlefield")
        or binding.spell_subject is None or body != binding.body
    ):
        return None
    from ..event_player_result_values import SpellCastCountLifeSpec

    cases = (
        ("controller", r"You gain 1 life for each spell you['’]ve cast this turn[.]?"),
        ("event_caster", r"They lose 1 life for each spell they['’]ve cast this turn[.]?"),
    )
    for recipient, pattern in cases:
        spec = SpellCastCountLifeSpec(recipient)
        if binding.event_condition == spec.event_condition and re.fullmatch(pattern, body, re.I):
            return (
                "fixed-current-turn-spell-count-life-v1", (spec.effect(),), None,
                (EVENT_PLAYER_RESULT_MECHANIC,),
            ), False
    return None


def attacking_death_binding(material_line, *, spec, card_name):
    from ..native_rules import native as _native_rules_mod
    native_attacking_death_binding = _native_rules_mod.native_attacking_death_binding
    from ..permanent_event_state_model import STATE_QUALIFIED_ZONE_CAPABILITY
    from ..rules.death_controller_opponents import attacking_death_condition
    from .fixed_numbers import fixed_number
    from .public_event_binding_spec import public_event_source_subject
    from .qualified_zone_event_bindings import QUALIFIED_ZONE_CAPABILITY, QUALIFIED_ZONE_VARIANT

    body = native_attacking_death_binding(material_line, card_name, re, public_event_source_subject, fixed_number)
    if body is None:
        return None
    return spec("creature.dies", QUALIFIED_ZONE_VARIANT, body,
                "fixed-counter-public-zone-trigger-v1", "trigger-event-normalized-zone-change",
                condition=attacking_death_condition(),
                capabilities=(QUALIFIED_ZONE_CAPABILITY, STATE_QUALIFIED_ZONE_CAPABILITY))


def _bound_attacking_death_result(binding, body, *, card_name):
    from ..native_rules import native as _native_rules_mod
    native_attacking_death_result = _native_rules_mod.native_attacking_death_result
    from ..rules.death_controller_opponents import ATTACKING_DEATH_BRANCH_TEMPLATE, attacking_death_condition
    from .fixed_numbers import fixed_number
    from .public_event_binding_spec import public_event_source_subject
    from .qualified_zone_event_bindings import QUALIFIED_ZONE_VARIANT

    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("creature.dies", QUALIFIED_ZONE_VARIANT, "battlefield")
            or binding.event_condition != attacking_death_condition() or body != binding.body):
        return None
    effect = native_attacking_death_result(body, card_name, re, public_event_source_subject, fixed_number)
    if effect is None:
        return None
    return (ATTACKING_DEATH_BRANCH_TEMPLATE, (effect,), None, (EVENT_PLAYER_RESULT_MECHANIC,)), False


def _death_controller_opponents_result(binding, body):
    from ..native_rules import native as _native_rules_mod
    native_death_opponents_amounts = _native_rules_mod.native_death_opponents_amounts
    from ..rules.death_controller_opponents import death_opponent_effects, death_opponents_condition_is_closed
    from .fixed_numbers import fixed_number

    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("creature.dies", "qualified_public_zone_query", "battlefield")
            or not death_opponents_condition_is_closed(binding.event_condition)):
        return None
    amounts = native_death_opponents_amounts(body, re, fixed_number)
    if amounts is None:
        return None
    return (
        "fixed-death-controller-opponents-draw-life-v1",
        death_opponent_effects(*amounts), None,
        (EVENT_PLAYER_RESULT_MECHANIC,),
    ), False


def optional_opponent_creature_entry_loss_result(binding, body):
    from ..rules.event_player_result_shapes import (
        OPPONENT_CREATURE_ENTRY_CONDITION, OPPONENT_CREATURE_ENTRY_LOSS_TEMPLATE, opponent_creature_entry_loss_effect,
    )
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC

    if ((binding.event.value, binding.active_zone) == ("creature.enter", "battlefield")
            and binding.event_condition == OPPONENT_CREATURE_ENTRY_CONDITION and body == binding.body
            and re.fullmatch(r"you may have that player lose 1 life\.", body, re.I)):
        return ((OPPONENT_CREATURE_ENTRY_LOSS_TEMPLATE, (opponent_creature_entry_loss_effect(),), None,
                 (FIXED_OPTIONAL_EFFECT_MECHANIC, EVENT_PLAYER_RESULT_MECHANIC, "cr-119-life")), True)
    return None


def fixed_event_player_result(binding,body,*,effect_template,card_name):
    if binding.variant == "opponent_land":
        effects = native.native_opponent_land_counter_effects(
            binding.event.value, binding.active_zone, binding.variant, binding.event_condition, body,
        )
        if effects is not None:
            return ("fixed-opponent-land-entry-life-source-counter-v1", effects, None,
                    (EVENT_PLAYER_RESULT_MECHANIC,)), False
    from .artifact_mana_tap_control import artifact_mana_tap_control_result

    if entry_loss := optional_opponent_creature_entry_loss_result(binding, body):
        return entry_loss
    if control := artifact_mana_tap_control_result(binding, body):
        return control
    from .unblocked_attacker_bindings import unblocked_source_control_result

    if unblocked_control := unblocked_source_control_result(binding, body, card_name=card_name):
        return unblocked_control
    from ..rules.recipient_control_shapes import DAMAGE_DEALER_CONTROL_VARIANT, damage_dealer_control_condition

    if binding.variant == DAMAGE_DEALER_CONTROL_VARIANT:
        if (binding.event.value != "damage.dealt" or binding.active_zone != "battlefield"
                or binding.event_condition != damage_dealer_control_condition()
                or re.fullmatch(r"that creature[\'’]s controller gains control of this land\.?", body.strip(), re.I) is None):
            return None
        from ..recipient_control_model import RECIPIENT_CONTROL_MECHANIC, recipient_control_effect
        from ..target_controller_information import damage_dealer_controller_reference

        control = recipient_control_effect(card="$source.zone_object", controller=damage_dealer_controller_reference())
        return ("damage-dealer-controls-source-land-v1", (control,), None,
                (RECIPIENT_CONTROL_MECHANIC, "cr-611-continuous-effects")), False
    attacking_death = _bound_attacking_death_result(binding, body, card_name=card_name)
    if attacking_death is not None:
        return attacking_death
    death_opponents = _death_controller_opponents_result(binding, body)
    if death_opponents is not None:
        return death_opponents
    spell_count = _spell_cast_count_life_result(binding, body)
    if spell_count is not None:
        return spell_count
    if ((binding.event.value, binding.variant, binding.active_zone) ==
            ("damage.dealt.self", "source_damage_player", "battlefield") and body == binding.body):
        from ..rules.event_player_result_shapes import damaged_player_poison

        count = {"that player gets a poison counter.": 1, "that player gets two poison counters.": 2}.get(
            " ".join(body.casefold().split()))
        if count:
            return ("fixed-damaged-player-poison-v1", (damaged_player_poison(count),), None,
                    (EVENT_PLAYER_RESULT_MECHANIC, "cr-122-counters")), False
    from ..unblocked_attacker_model import (
        UNBLOCKED_ATTACKER_EVENT, UNBLOCKED_ATTACKER_VARIANT, UNBLOCKED_DEFENDER_POISON_MECHANIC,
        UNBLOCKED_LIFE_ONE_NO_DAMAGE_MECHANIC, intrinsic_unblocked_player_condition,
        unblocked_defender_life_one_no_damage_effects, unblocked_defender_poison_effect,
    )
    if (binding.event.value == UNBLOCKED_ATTACKER_EVENT and binding.variant == UNBLOCKED_ATTACKER_VARIANT
            and binding.event_condition == intrinsic_unblocked_player_condition()
            and re.fullmatch(
                r"that player[\x27’]s life total becomes 1\. this creature assigns no combat damage this combat\.?",
                " ".join(body.casefold().split()),
            )):
        return (
            "fixed-unblocked-life-one-no-combat-damage-v1",
            unblocked_defender_life_one_no_damage_effects(),
            None,
            (UNBLOCKED_LIFE_ONE_NO_DAMAGE_MECHANIC, "cr-119-life", "combat-damage-steps"),
        ), False
    if (binding.event.value == UNBLOCKED_ATTACKER_EVENT and binding.variant == UNBLOCKED_ATTACKER_VARIANT
            and re.fullmatch(r"Defending player gets a poison counter[.]?", body.strip(), re.I)
            and _event_player(binding, "defending player") == "$context.defending_player"):
        return ("fixed-unblocked-defender-poison-v1", (unblocked_defender_poison_effect(),), None,
                (UNBLOCKED_DEFENDER_POISON_MECHANIC, "cr-122-counters")), False
    if (binding.event.value == "creature.attacks" and binding.variant in ATTACHED_CREATURE_ATTACK_VARIANTS
            and _event_player(binding, "defending player") == "$context.defending_player"):
        rad_match = re.fullmatch(
            r"Defending player gets (?P<count>a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+) rad counters?[.]?",
            body.strip(),
            re.I,
        )
        if rad_match is not None:
            from ..rad_counter_model import defending_player_rad_effect
            from .fixed_numbers import fixed_number

            count = fixed_number(rad_match.group("count"))
            if count > 0 and (rad_match.group("count").casefold() in {"a", "an", "one", "1"}) == (
                "counters" not in body.casefold()
            ):
                return ("fixed-attached-attack-defender-rad-v1", (defending_player_rad_effect(count),), None,
                        (EVENT_PLAYER_RESULT_MECHANIC, "cr-122-counters")), False
    from .controlled_subtype_damage_batch import controlled_subtype_damage_result
    from .subtype_damage_controller import subtype_damage_result

    if grouped := controlled_subtype_damage_result(binding, body):
        return grouped

    if subtype := subtype_damage_result(binding, body):
        return subtype
    from ..event_player_result_values import DAMAGED_PLAYER_ARTIFACT_TREASURE_TEMPLATE, damaged_player_artifact_treasure_effect

    if metrics := _combat_damaged_player_metrics_result(binding, body):
        return metrics, True

    if ((binding.event.value, binding.variant) == ("damage.dealt.self", "source_combat_damage_player")
            and _event_player(binding, "that player") == "$context.target"
            and native.DamageEventBindings.artifact_treasure_result(body)):
        return (DAMAGED_PLAYER_ARTIFACT_TREASURE_TEMPLATE, (damaged_player_artifact_treasure_effect(),), None,
                (EVENT_PLAYER_RESULT_MECHANIC,)), True
    from .event_optional_draw_results import fixed_event_optional_draw_result
    optional = fixed_event_optional_draw_result(binding, body, effect_template=effect_template, card_name=card_name)
    if optional is not None:return optional
    from .fixed_controller_effect_sequences import _clauses
    clauses=_clauses(body) or (body,)
    lowered=tuple(_fixed_event_player_clause(binding,clause,effect_template=effect_template,card_name=card_name) for clause in clauses)
    if any(value is None for value in lowered) or not any(value[0]['player']!='$controller' for value in lowered):return None
    return ('fixed-event-player-result-v1',tuple(value[0] for value in lowered),None,
        tuple(dict.fromkeys((*[mechanic for value in lowered for mechanic in value[1]],EVENT_PLAYER_RESULT_MECHANIC)))),False


_COMBAT_DAMAGED_PLAYER_METRICS = re.compile(
    r"Draw a card if that player has more cards in hand than each other player[.] "
    r"Then (?:you )?create a Treasure token if that player controls more lands than each other player[.] "
    r"Then (?:you )?gain 3 life if that player has more life than each other player[.]",
    re.I,
)


def _combat_damaged_player_metrics_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")):
        return None
    if body.strip().casefold() == "put a +1/+1 counter on it for each land that player controls.":
        from ..rules.combat_damaged_player_metrics import LAND_COUNTER_TEMPLATE, land_counter_effect

        return LAND_COUNTER_TEMPLATE, (land_counter_effect(),), None, (EVENT_PLAYER_RESULT_MECHANIC,)
    if _COMBAT_DAMAGED_PLAYER_METRICS.fullmatch(body.strip()) is None:
        return None
    from ..rules.combat_damaged_player_metrics import TEMPLATE, effects

    return TEMPLATE, effects(), None, (EVENT_PLAYER_RESULT_MECHANIC,)


def _event_guarantees_type(condition, kind):
    if not isinstance(condition, Mapping):
        return False
    values = condition.get('value')
    if (condition.get('field') == 'types' and condition.get('op') == 'contains_any'
            and isinstance(values, (list, tuple)) and tuple(values) == (kind,)):
        return True
    if isinstance(condition.get('all'), (list, tuple)):
        return any(_event_guarantees_type(child, kind) for child in condition['all'])
    choices = condition.get('any')
    return isinstance(choices, (list, tuple)) and bool(choices) and all(
        _event_guarantees_type(child, kind) for child in choices
    )


def _zone_damage_controller(binding, kind):
    from .aggregated_zone_event_bindings import AGGREGATED_ZONE_VARIANT

    event = binding.event.value
    if (binding.variant == AGGREGATED_ZONE_VARIANT
            or event not in OCCURRENCE_CONTROLLER_ENTRY_EVENTS | OCCURRENCE_CONTROLLER_GRAVEYARD_EVENTS):
        return None
    if kind not in ('permanent', event.split('.', 1)[0]) and not _event_guarantees_type(binding.event_condition, kind):
        return None
    return occurrence_controller_reference() if event in OCCURRENCE_CONTROLLER_ENTRY_EVENTS else '$context.previous_controller'


_DEFENDING_CREATURE_DAMAGE = re.compile(
    r"(?:(?:it|this creature) deals|(?P<optional>you may have it deal)) "
    r"(?P<amount>[1-9][0-9]*) damage to each creature defending player controls\.", re.I,
)


def defending_creature_damage_result(binding, body):
    if binding.variant != "source_attacks" or binding.event.value != "creature.attacks":
        return None
    match = _DEFENDING_CREATURE_DAMAGE.fullmatch(body.strip())
    if match is None:
        return None
    from ..rules.defending_creature_damage import defending_creature_damage_effect

    template = "fixed-defending-player-creature-damage-v1"
    effects = (defending_creature_damage_effect(int(match["amount"])),)
    mechanics = ("cr-120-damage",)
    if match["optional"] is not None:
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

        return FixedOptionalEffectTemplate(template, effects, None,
            (FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics)).compiled(), False
    return (template, effects, None, mechanics), False


def _equipped_combat_hand_count_results(binding, body):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
        or body != binding.body
        or body.casefold() != (
            "this equipment deals damage to that player equal to the number of cards in their hand "
            "and you gain 1 life for each card in your hand."
        )
    ):
        return None

    from ..event_player_result_values import EquippedCombatHandCountSpec

    return (
        "equipped-combat-live-hand-counts-v1",
        (EquippedCombatHandCountSpec("damaged_player").effect(),
         EquippedCombatHandCountSpec("trigger_controller").effect()),
        None, (EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC),
    ), False


def fixed_event_player_damage_result(binding,body,*,effect_template,card_name):
    if ((binding.event.value, binding.variant, binding.active_zone) == ("spell.cast", "any:noncreature", "battlefield")
            and body == binding.body and native.native_noncreature_cast_count_damage(body)):
        from ..rules.noncreature_cast_damage import CONDITION, effect as count_damage

        if binding.event_condition == CONDITION:
            return ("noncreature-cast-count-damage-v1", (count_damage(),), None,
                    (EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC)), True
    if ((binding.event.value, binding.active_zone) == ("spell.cast", "battlefield")
            and body == binding.body
            and body.casefold() == "this creature deals damage equal to its power to that player."):
        from ..creature_power_damage_model import CREATURE_POWER_DAMAGE_MECHANIC
        from ..rules.creature_power_damage_capability_shapes import (
            OPPONENT_CAST_POWER_DAMAGE_TEMPLATE,
            opponent_cast_power_damage_effect,
            opponent_noncreature_cast_condition,
        )

        if binding.event_condition == opponent_noncreature_cast_condition():
            return (
                OPPONENT_CAST_POWER_DAMAGE_TEMPLATE, (opponent_cast_power_damage_effect(),), None,
                (CREATURE_POWER_DAMAGE_MECHANIC, EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC),
            ), False
    if ((binding.event.value, binding.variant, binding.active_zone) == ("creature.attacks", "source_attacks", "battlefield")
            and body == binding.body
            and body.casefold() == "it deals damage to defending player equal to the number of artifacts they control."):
        from ..rules.defending_artifact_damage import TEMPLATE, effect

        return (TEMPLATE, (effect(),), None, ("cr-120-damage",)), True
    if ((binding.event.value, binding.variant, binding.active_zone) == ("creature.attacks", "source_attacks", "battlefield")
            and body == binding.body
            and body.casefold() in {
                "it deals damage equal to the number of equipped creatures you control to defending player.",
                "this creature deals damage equal to the number of equipped creatures you control to defending player.",
            }):
        from ..rules.defending_equipped_damage import TEMPLATE, effect

        return (TEMPLATE, (effect(),), None, ("cr-120-damage",)), True
    from ..land_entry_condition_model import (
        OTHER_LAND_ARRIVAL_EVENT, OTHER_LAND_ARRIVAL_VARIANT,
        other_land_arrival_damage_effect, other_land_arrival_return_effect,
    )
    if (binding.event.value == OTHER_LAND_ARRIVAL_EVENT and binding.variant == OTHER_LAND_ARRIVAL_VARIANT
            and body == binding.body):
        folded_body = body.casefold().replace("’", "'")
        if folded_body == "this creature deals 3 damage to that player.":
            return ("fixed-opponent-land-entry-history-damage-v1", (other_land_arrival_damage_effect(),), None,
                    (EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC)), True
        if folded_body == "they return a land they control to its owner's hand.":
            from .fixed_entry_return_requirements import FIXED_ENTRY_RETURN_MECHANIC

            return ("fixed-opponent-land-entry-history-return-v1", (other_land_arrival_return_effect(),), None,
                    (FIXED_ENTRY_RETURN_MECHANIC,)), False

    from ..triggered_mana_model import (
        LAND_MANA_TAP_EVENT, LAND_MANA_TAP_VARIANT, land_mana_tap_damage_effect,
        SOURCE_MANA_TAP_DAMAGE_MECHANIC, SOURCE_MANA_TAP_EVENT, SOURCE_MANA_TAP_VARIANT,
        source_mana_tap_damage_effect,
    )

    if (binding.event.value == SOURCE_MANA_TAP_EVENT and binding.variant == SOURCE_MANA_TAP_VARIANT
            and body == binding.body and body.casefold() == "it deals 1 damage to each opponent."):
        return ("fixed-source-mana-tap-damage-v1", (source_mana_tap_damage_effect(),), None,
                (SOURCE_MANA_TAP_DAMAGE_MECHANIC, "cr-120-damage")), False
    if (binding.event.value == LAND_MANA_TAP_EVENT and binding.variant == LAND_MANA_TAP_VARIANT
            and body == binding.body and body.casefold() == "this enchantment deals 1 damage to that player."):
        return ("fixed-land-mana-tap-damage-v1", (land_mana_tap_damage_effect(),), None,
                (EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC)), True
    if hand_count := _equipped_combat_hand_count_results(binding, body):
        return hand_count
    if creatures := defending_creature_damage_result(binding, body):
        return creatures
    if binding.event.value == "damage.dealt.self" and binding.active_zone == "battlefield" and body == binding.body:
        from ..rules.event_player_targets import is_source_combat_damage_player_binding
        from ..rules.combat_player_creature_damage import combat_player_creature_damage_effect

        fixed = re.fullmatch(r"It deals ([1-9][0-9]*) damage to each creature that player controls\.", body.strip(), re.I)
        if fixed and is_source_combat_damage_player_binding(binding.event.value, binding.event_condition):
            return ("fixed-combat-player-creature-damage-v1",
                    (combat_player_creature_damage_effect(int(fixed[1])),), None, ("cr-120-damage",)), False
    match=re.fullmatch(r"(?P<prefix>.+? deals .+? to )(?P<subject>that player|them|defending player|that "
                       r"(?P<kind>artifact|creature|enchantment|land|permanent)['’]s controller)\.?",body,re.I)
    if match is None:return None
    if match["subject"].casefold() == "them" and binding.event.value != "permanent.sacrificed":
        return None
    received = (match['kind'] is not None and match['kind'].casefold() == 'creature'
                and is_creature_receiving_event(binding.event.value, binding.event_condition))
    kind = match['kind'].casefold() if match['kind'] is not None else None
    if received:
        player = occurrence_controller_reference()
    elif kind is None or kind == 'creature' and binding.event.value == 'creature.blocks':
        player = _event_player(binding, match['subject'].casefold())
    else:
        player = _zone_damage_controller(binding, kind)
    if player is None:return None
    normalized = match['prefix'] + 'you.'
    if received:
        from .scalar_effect_amounts import scalar_effect_amount_template
        compiled = scalar_effect_amount_template(normalized, source_name=card_name, event=binding.event.value,
            compile_fixed=lambda value: effect_template(value, card_name=card_name))
        if compiled is None:
            return None
    else:
        compiled = _bound_result_template(binding, normalized, effect_template=effect_template, card_name=card_name)
    if compiled[0] is None:
        from .source_self_effect_templates import bound_source_fixed_damage
        compiled = bound_source_fixed_damage(binding, normalized) or compiled
    if compiled[0] is None or compiled[2] is not None or len(compiled[1])!=1:return None
    effect=compiled[1][0]
    if (set(effect)!={'op','source','target','amount'} or effect.get('op')!='damage' or effect.get('source')!='$source'
            or binding.event.value == 'creature.blocks' and type(effect.get('amount')) is not int
            or effect.get('target')!='$controller' or event_result_value_capabilities(
                'damage', 'amount', effect.get('amount'), committed_damage=received) is None):return None
    return ('fixed-event-player-damage-v1',({**effect,'target':player},),None,
        tuple(dict.fromkeys((*compiled[3],EVENT_PLAYER_RESULT_MECHANIC,EVENT_PLAYER_DAMAGE_MECHANIC)))),False
