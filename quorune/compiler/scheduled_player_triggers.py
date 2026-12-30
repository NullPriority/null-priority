from __future__ import annotations

"""Fixed scheduled-player predicates and nontargeted result binding."""

from copy import deepcopy
from . import regex_working_set as re

from ..additional_beginning_model import (
    ADDITIONAL_BEGINNING_CAPABILITY,
    ADDITIONAL_BEGINNING_CONTROLLER_VARIANT,
    ADDITIONAL_BEGINNING_ENCHANTED_VARIANT,
    ADDITIONAL_BEGINNING_VARIANTS,
    additional_beginning_condition,
    additional_beginning_effect,
)
from ..entry_designations import (
    ENTRY_DESIGNATION_CAPABILITY, LINKED_OPPONENT_UPKEEP_TEMPLATE, LINKED_OPPONENT_UPKEEP_VARIANT,
    linked_opponent_upkeep_condition,
)
from ..power_sacrifice_model import CONTROLLER_SACRIFICE_LIFE_TEMPLATE, controller_sacrifice_toughness_life_effect
from ..rules.affected_player_sacrifice_capability_shapes import upkeep_sacrifice_life_condition
from ..rules.scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY, SCHEDULED_PLAYER_MECHANIC, upkeep_source_counter_draw_effect
from .affected_player_sacrifice_templates import FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
from .fixed_controller_effect_sequences import _clauses
from .event_result_value_templates import scheduled_fractional_life_instruction
from .affected_player_discard_templates import (
    FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC,
    FIXED_CONTROLLER_DISCARD_MECHANIC,
)

SCHEDULED_PLAYER_VARIANTS = frozenset({'each_player_upkeep','each_opponent_upkeep','enchanted_object_controller_upkeep',
                                     'enchanted_player_upkeep',
                                     'each_player_draw','each_opponent_draw','each_other_player_draw',
                                     'each_player_end_step', 'each_player_first_main'})


_UPKEEP_SACRIFICE_LIFE_VARIANT = "controller_upkeep_selected_sacrifice_life"
_UPKEEP_COUNT_DAMAGE = re.compile(
    r"This enchantment deals damage to that player equal to the number of "
    r"(?P<objects>Swamps|artifacts|nonbasic lands) they control\.", re.I,
)
_END_STEP_KEEP_UP_TO_TWO = re.compile(
    r"At the beginning of each opponent['’]s end step, "
    r"(?P<body>that player chooses up to two creatures they control, then sacrifices the rest\.)",
    re.I,
)
_UPKEEP_SACRIFICE_LIFE = re.compile(
    r"At the beginning of your upkeep, (?P<body>sacrifice a creature\. You gain life equal to that creature['’]s toughness\.)",
    re.I,
)


_ADDITIONAL_BEGINNING = re.compile(
    r"At the beginning of (?:(?P<own>your postcombat main phase|each of your postcombat main phases)|"
    r"enchanted player['’]s postcombat main phase|each of enchanted player['’]s postcombat main phases), "
    r"(?P<body>there is an additional beginning phase after this phase[.]?)",
    re.I,
)


_OPPONENT_MAIN_MANA = re.compile(
    r"At the beginning of each of your main phases, if you haven['’]t added mana with this ability this turn, "
    r"you may add X mana of any one color, where X is the number of "
    r"(?P<type>Plains|Islands|Swamps|Mountains|Forests) target opponent controls\.?",
    re.I,
)


def end_step_greater_land_tokens_node(*, node_id, line, material_line, span, capability_registry,
                                      capability_profile, residuals):
    """Check the controller's end step now, and the land comparison only on resolution."""
    if " ".join(material_line.split()).casefold() != (
        "at the beginning of your end step, create x 1/1 white spirit creature tokens with flying, "
        "where x is the number of opponents who control more lands than you."
    ):
        return None
    from ..rules.condition_schema_common import controller_step_condition
    from ..rules.scheduled_player_shapes import (
        LAND_LEAD_TOKEN_TEMPLATE, land_lead_token_effect, land_lead_token_dependencies,
    )
    from .gated_node import build_gated_triggered_node

    effect = land_lead_token_effect()
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals, event="step.begin",
        event_condition=controller_step_condition("end_step"), effects=(effect,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-111-tokens"),
        template_id=LAND_LEAD_TOKEN_TEMPLATE, dependencies=land_lead_token_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        reason="End-step token count requires each current opponent's land count and a fixed flying token",
    )


def main_phase_opponent_mana_node(*, node_id, line, material_line, span, card_name,
                                  capability_registry, capability_profile, residuals):
    match = _OPPONENT_MAIN_MANA.fullmatch(material_line.strip())
    if match is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.target_player_query_amounts import (
        MAIN_PHASE_OPPONENT_MANA_LIMIT_VERSION, MAIN_PHASE_OPPONENT_MANA_TEMPLATE,
        main_phase_opponent_mana_condition, main_phase_opponent_mana_effect,
        main_phase_opponent_mana_requirements, main_phase_opponent_mana_target_schema,
    )
    from ..rules.trigger_limits import OPTIONAL_RESULT_LIMIT_KIND, TriggerLimitSpec
    from .gated_node import build_gated_triggered_node

    subtype = match["type"].casefold()
    subtype = subtype if subtype == "plains" else subtype.removesuffix("s")
    effects = (main_phase_opponent_mana_effect(subtype),)
    targets = main_phase_opponent_mana_target_schema()
    required = main_phase_opponent_mana_requirements(effects, targets)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=required, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        event="step.begin", event_condition=main_phase_opponent_mana_condition(),
        trigger_limit=TriggerLimitSpec(MAIN_PHASE_OPPONENT_MANA_LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND).to_dict(),
        reason="Optional main-phase mana requires its target, public count and successful-result authority",
        template_id=MAIN_PHASE_OPPONENT_MANA_TEMPLATE,
        effects=effects, target_schema=targets,
        mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_typed_event_effect_trigger"),
    )


_POSTCOMBAT_LIFE_LOSS_MANA = re.compile(
    r"At the beginning of each of your postcombat main phases, "
    r"(?P<body>add \{[WUBRGC]\} for each 1 life your opponents have lost this turn\.)", re.I,
)


def scheduled_player_binding_spec(text, *, card_name=None):
    from ..native_rules import native
    from ..rules import end_step_draw_then_damage

    if native.is_end_step_draw_then_opponent_hand_damage_text(" ".join(text.split())):
        result = end_step_draw_then_damage
        return FixedPublicEventBindingSpec(
            event="step.begin", variant=result.TEMPLATE, body=text.split(",", 1)[1].strip(),
            template_id=result.TEMPLATE, mechanic="cr-603-handling-triggered-abilities",
            condition=result.condition(), capabilities=result.DEPENDENCIES,
        )
    if retention := _END_STEP_KEEP_UP_TO_TWO.fullmatch(text):
        from ..rules.keep_three_sacrifice import (
            KEEP_UP_TO_TWO_CAPABILITY, KEEP_UP_TO_TWO_TEMPLATE, KEEP_UP_TO_TWO_VARIANT,
            opponent_end_step_retention_condition,
        )

        return FixedPublicEventBindingSpec(
            event="step.begin", variant=KEEP_UP_TO_TWO_VARIANT, body=retention["body"],
            template_id=KEEP_UP_TO_TWO_TEMPLATE, mechanic="cr-603-handling-triggered-abilities",
            condition=opponent_end_step_retention_condition(),
            capabilities=(KEEP_UP_TO_TWO_CAPABILITY, SCHEDULED_PLAYER_CAPABILITY),
        )
    if historic_mana := _POSTCOMBAT_LIFE_LOSS_MANA.fullmatch(text):
        from ..rules.postcombat_life_loss_mana import REQUIREMENTS, TEMPLATE, VARIANT, condition

        return FixedPublicEventBindingSpec(
            event="step.begin", variant=VARIANT, body=historic_mana["body"],
            template_id=TEMPLATE, mechanic="cr-603-handling-triggered-abilities",
            condition=condition(), capabilities=REQUIREMENTS,
        )
    from ..rules.end_step_nonattacker_damage import CAPABILITY, TEMPLATE, VARIANT, end_step_nonattacker_condition
    from ..rules.source_references import SourceReferenceSpec

    end_step = re.fullmatch(
        r"At the beginning of each player['’]s end step, "
        r"(?P<body>(?P<source>.+?) deals damage to that player equal to the number of creatures "
        r"that player controls that didn['’]t attack this turn\.)",
        text, re.I,
    )
    if end_step is not None and card_name and SourceReferenceSpec(card_name).matches(end_step["source"]):
        return FixedPublicEventBindingSpec(
            event="step.begin", variant=VARIANT, body=end_step["body"],
            template_id=TEMPLATE, mechanic="cr-603-handling-triggered-abilities",
            condition=end_step_nonattacker_condition(), capabilities=(CAPABILITY, SCHEDULED_PLAYER_CAPABILITY),
        )
    if extra := _ADDITIONAL_BEGINNING.fullmatch(text):
        enchanted = extra["own"] is None
        return FixedPublicEventBindingSpec(
            event="step.begin",
            variant=ADDITIONAL_BEGINNING_ENCHANTED_VARIANT if enchanted else ADDITIONAL_BEGINNING_CONTROLLER_VARIANT,
            body=extra["body"],
            template_id="postcombat-additional-beginning-trigger-v1",
            mechanic="cr-603-handling-triggered-abilities",
            condition=additional_beginning_condition(enchanted=enchanted),
            capabilities=(ADDITIONAL_BEGINNING_CAPABILITY, "trigger.placement.apnap"),
        )
    from .target_hand_amount_templates import upkeep_target_hand_life_binding_spec

    if hand_life := upkeep_target_hand_life_binding_spec(text):
        return hand_life
    if sacrifice := _UPKEEP_SACRIFICE_LIFE.fullmatch(text):
        return FixedPublicEventBindingSpec(
            event="step.begin", variant=_UPKEEP_SACRIFICE_LIFE_VARIANT, body=sacrifice["body"],
            template_id=CONTROLLER_SACRIFICE_LIFE_TEMPLATE, mechanic="cr-603-handling-triggered-abilities",
            condition=upkeep_sacrifice_life_condition(),
        )
    linked = re.fullmatch(r"At the beginning of the chosen player['’]s upkeep, (?P<body>.+)", text, re.I)
    if linked is not None:
        return FixedPublicEventBindingSpec(
            event="step.begin", variant=LINKED_OPPONENT_UPKEEP_VARIANT,
            body=linked["body"], template_id=LINKED_OPPONENT_UPKEEP_TEMPLATE,
            mechanic="cr-603-handling-triggered-abilities", condition=linked_opponent_upkeep_condition(),
            capabilities=(SCHEDULED_PLAYER_CAPABILITY, ENTRY_DESIGNATION_CAPABILITY),
        )
    enchanted_player = re.fullmatch(r"At the beginning of enchanted player['’]s upkeep, (?P<body>.+)", text, re.I)
    if enchanted_player is not None:
        return FixedPublicEventBindingSpec(
            event='step.begin', variant='enchanted_player_upkeep', body=enchanted_player['body'],
            template_id='fixed-counter-step-trigger-v1', mechanic='cr-603-handling-triggered-abilities',
            condition={'all': [
                {'field': 'step', 'op': 'eq', 'value': 'upkeep'},
                {'field': 'source_attached_player', 'op': 'eq', 'value': '$context.player'},
            ]},
            capabilities=(SCHEDULED_PLAYER_CAPABILITY, 'attachment.reference.current_or_lki'),
        )
    match=re.fullmatch(r"At the beginning of each (?P<who>player|opponent|other player)['’]s (?P<step>upkeep|draw step|end step|first main phase|precombat main phase), (?P<body>.+)",text,re.I)
    attached=re.fullmatch(r"At the beginning of the upkeep of enchanted (?P<type>creature|permanent|artifact|enchantment|land)['’]s controller, (?P<body>.+)",text,re.I)
    if match is None and attached is None:return None
    raw_step = match['step'].casefold() if match is not None else 'upkeep'
    if raw_step in {'first main phase', 'precombat main phase'}:
        if match['who'].casefold() != 'player':
            return None
        conditions = [{'field': 'step', 'op': 'eq', 'value': 'main'},
                      {'field': 'phase', 'op': 'eq', 'value': 'precombat_main'}]
        return FixedPublicEventBindingSpec(event='step.begin',variant='each_player_first_main',body=match['body'],
            template_id='fixed-counter-step-trigger-v1',mechanic='cr-603-handling-triggered-abilities',
            condition={'all':conditions},capabilities=(SCHEDULED_PLAYER_CAPABILITY,))
    step={'draw step':'draw','end step':'end_step'}.get(raw_step,'upkeep')
    if step=='end_step' and match is not None and match['who'].casefold()!='player':return None
    conditions=[{'field':'step','op':'eq','value':step}]
    if attached is not None:
        conditions.append({'field':'source_attachment_controller','op':'eq','value':'$context.player','required_type':attached['type'].casefold()})
        return FixedPublicEventBindingSpec(event='step.begin',variant='enchanted_object_controller_upkeep',body=attached['body'],
            template_id='fixed-counter-step-trigger-v1',mechanic='cr-603-handling-triggered-abilities',condition={'all':conditions},
            capabilities=(SCHEDULED_PLAYER_CAPABILITY,'attachment.reference.current_or_lki'))
    who=match['who'].casefold().replace(' ','_')
    if who=='other_player' and step!='draw':return None
    if who in {'opponent','other_player'}:conditions.append({'field':'player','op':'ne','value':'$source.controller'})
    capabilities = (SCHEDULED_PLAYER_CAPABILITY,)
    if who == "player" and step == "upkeep" and _UPKEEP_COUNT_DAMAGE.fullmatch(match["body"]):
        capabilities += ("damage.source.stack_current_or_lki",)
    return FixedPublicEventBindingSpec(event='step.begin',variant='each_'+who+'_'+step,body=match['body'],
        template_id='fixed-counter-step-trigger-v1',mechanic='cr-603-handling-triggered-abilities',
        condition={'all':conditions},capabilities=capabilities)


def _scheduled_creature_return_result(binding, body):
    if (binding.variant != "each_player_upkeep" or body != binding.body
            or re.fullmatch(r"That player returns a creature they control to its owner['’]s hand[.]?", body, re.I) is None):
        return None
    from ..rules.event_player_choice_shapes import UPKEEP_CREATURE_RETURN_MECHANIC, upkeep_creature_return_effect

    return (
        ("scheduled-player-fixed-creature-return-v1", (upkeep_creature_return_effect(),), None,
         (UPKEEP_CREATURE_RETURN_MECHANIC, SCHEDULED_PLAYER_MECHANIC)),
        True,
    )


def scheduled_player_result(binding, body, *, effect_template, card_name):
    from ..rules import end_step_draw_then_damage

    result = end_step_draw_then_damage
    if binding.variant == result.TEMPLATE and body == binding.body:
        return (result.TEMPLATE, result.effects(), None, (SCHEDULED_PLAYER_MECHANIC,)), False
    if binding.variant in {"your first main phase", "your precombat main phase"} and body == binding.body:
        from ..native_rules import native
        EventPlayerTargets = native.EventPlayerTargets

        if EventPlayerTargets.first_main_charge_mana_text(body):
            from ..rules.first_main_charge_removal_mana import MECHANICS, TEMPLATE, first_main_charge_mana_effect

            return (TEMPLATE, (first_main_charge_mana_effect(),), None, MECHANICS), True
        if re.fullmatch(r"sacrifice this enchantment unless you pay \{E\}\.?", body.strip(), re.I):
            from ..semantic_choices.energy_source_maintenance import (
                ENERGY_SOURCE_MAINTENANCE_MECHANIC,
                ENERGY_SOURCE_MAINTENANCE_TEMPLATE,
                instruction as energy_maintenance_instruction,
            )

            return (
                ENERGY_SOURCE_MAINTENANCE_TEMPLATE,
                (energy_maintenance_instruction(1),),
                None,
                (ENERGY_SOURCE_MAINTENANCE_MECHANIC,),
            ), True
    if binding.variant in {"each end step", "the end step"} and body == binding.body:
        from ..native_rules import native
        EventPlayerTargets = native.EventPlayerTargets

        if EventPlayerTargets.enchanted_player_graveyard_mill(body):
            from ..rules.enchanted_player_graveyard_mill import TEMPLATE, enchantment_end_step_mill_effect

            return (TEMPLATE, (enchantment_end_step_mill_effect(),), None, ("mill",)), True
    if binding.variant == "each_player_first_main" and body == binding.body:
        mana_match = re.fullmatch(r"That player adds (?P<symbols>(?:\{[WUBRGC]\})+)\.?", body.strip(), re.I)
        if mana_match is not None:
            from collections import Counter
            from ..resolution_conditions import FIXED_RESOLUTION_MANA_MECHANIC

            symbols = re.findall(r"\{([WUBRGC])\}", mana_match["symbols"].upper())
            if 1 <= len(symbols) <= 10:
                counts = Counter(symbols)
                effects = tuple(
                    {"op": "mana", "player": "$context.player", "color": color,
                     "amount": counts[color], "source": "$source"}
                    for color in "WUBRGC" if counts[color]
                )
                return ("scheduled-player-fixed-mana-v1", effects, None,
                        (SCHEDULED_PLAYER_MECHANIC, FIXED_RESOLUTION_MANA_MECHANIC)), False
    if binding.variant == "each_opponent_upkeep" and body == binding.body:
        from ..native_rules import native
        EventPlayerTargets = native.EventPlayerTargets

        if EventPlayerTargets.upkeep_dungeon_untap_text(body):
            from ..rules.upkeep_dungeon_creature_untap import MECHANIC, TEMPLATE, upkeep_dungeon_untap_effect

            return (TEMPLATE, (upkeep_dungeon_untap_effect(),), None, (SCHEDULED_PLAYER_MECHANIC, MECHANIC)), True
        if EventPlayerTargets.opponent_upkeep_life_loss_counter(body):
            from ..rules.upkeep_player_loss_counter import (
                TEMPLATE, upkeep_player_loss_effects, upkeep_player_loss_targets,
            )

            return (TEMPLATE, upkeep_player_loss_effects(), upkeep_player_loss_targets(),
                    (SCHEDULED_PLAYER_MECHANIC, "cr-119-life", "cr-122-counters", "cr-115-targets")), True
    from ..rules.keep_three_sacrifice import (
        KEEP_UP_TO_TWO_TEMPLATE, KEEP_UP_TO_TWO_VARIANT, keep_up_to_two_sacrifice_effect,
    )

    if binding.variant == KEEP_UP_TO_TWO_VARIANT and body == binding.body:
        return (KEEP_UP_TO_TWO_TEMPLATE, (keep_up_to_two_sacrifice_effect(),), None,
                (SCHEDULED_PLAYER_MECHANIC, FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC, "sacrifice")), True
    if binding.variant in ADDITIONAL_BEGINNING_VARIANTS and body == binding.body:
        return ("postcombat-additional-beginning-v1", (additional_beginning_effect(),), None, ()), True
    if binding.variant == _UPKEEP_SACRIFICE_LIFE_VARIANT and body == binding.body:
        return (
            (CONTROLLER_SACRIFICE_LIFE_TEMPLATE, (controller_sacrifice_toughness_life_effect(),), None,
             (FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC, "sacrifice", "cr-119-life")),
            True,
        )
    return _scheduled_upkeep_and_clause_result(binding, body, result, effect_template=effect_template, card_name=card_name)


def _each_player_upkeep_result(binding, body, *, card_name):
    if binding.variant != "each_player_upkeep" or body != binding.body:
        return None
    if match := _UPKEEP_COUNT_DAMAGE.fullmatch(body):
        from ..query_effect_amount_model import PublicQueryAmountSpec
        from .public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC
        from .query_characteristic_templates import query_characteristic_quantity

        quantity = query_characteristic_quantity(match["objects"] + " you control", source_name=card_name)
        if quantity is None:
            return None
        effect = {"op": "damage", "source": "$source", "target": "$context.player",
                  "amount": PublicQueryAmountSpec(quantity).to_dict()}
        return ("upkeep-controlled-permanent-damage-v1", (effect,), None,
                (SCHEDULED_PLAYER_MECHANIC, PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC, "cr-120-damage")), True
    if " ".join(body.casefold().split()) == (
        "that player may choose any number of tapped creatures without flying they control and pay {2} "
        "for each creature chosen this way. if the player does, untap those creatures."
    ):
        from ..rules.paid_upkeep_untap import MECHANIC as PAID_MECHANIC, effect as paid_untap
        return ("scheduled-paid-untap-nonfliers-v1", (paid_untap(),), None,
                (SCHEDULED_PLAYER_MECHANIC, PAID_MECHANIC, "tap-and-untap")), True
    from ..native_rules import native
    EventPlayerTargets = native.EventPlayerTargets

    if EventPlayerTargets.upkeep_random_discard_text(body):
        from ..random_discard import RANDOM_DISCARD_MECHANIC
        from ..rules.scheduled_player_shapes import upkeep_random_discard_effect

        return (
            ("scheduled-upkeep-random-discard-v1", (upkeep_random_discard_effect(),), None,
             (SCHEDULED_PLAYER_MECHANIC, RANDOM_DISCARD_MECHANIC, "cr-402-hand")),
            True,
        )
    if creature_return := _scheduled_creature_return_result(binding, body):
        return creature_return
    if re.fullmatch(r"That player draws a card for each \+1/\+1 counter on this creature\.", body, re.I):
        return ("scheduled-upkeep-source-counter-draw-v1", (upkeep_source_counter_draw_effect(),), None,
                (SCHEDULED_PLAYER_MECHANIC,)), True
    if re.fullmatch(r"That player mills X cards, where X is the number of cards in their hand\.", body, re.I):
        from ..rules.scheduled_player_shapes import upkeep_hand_count_mill_effect

        return ("scheduled-upkeep-hand-count-mill-v1", (upkeep_hand_count_mill_effect(),), None,
                (SCHEDULED_PLAYER_MECHANIC,)), True
    if re.fullmatch(r"That player sacrifices a permanent of their choice for each soot counter on this artifact\.", body, re.I):
        from ..rules.upkeep_source_counter_sacrifice import upkeep_source_counter_sacrifice_effect

        return ("upkeep-source-counter-sacrifice-v1", (upkeep_source_counter_sacrifice_effect(),), None,
                (SCHEDULED_PLAYER_MECHANIC, FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC, "sacrifice")), True
    if re.fullmatch(
        r"That player taps an untapped artifact, creature, or land they control for each fade counter on this artifact\.",
        body, re.I,
    ):
        from ..rules.upkeep_fade_counter_tap import (
            UPKEEP_FADE_TAP_TEMPLATE,
            upkeep_fade_tap_effect,
        )

        return (
            UPKEEP_FADE_TAP_TEMPLATE,
            (upkeep_fade_tap_effect(),),
            None,
            (SCHEDULED_PLAYER_MECHANIC, "tap-and-untap"),
        ), True
    if body.casefold() == "that player untaps a land they control.":
        from ..untargeted_untap_model import UNTARGETED_UNTAP_MECHANIC, scheduled_land_untap_effect

        return ("scheduled-player-land-untap-v2", (scheduled_land_untap_effect(),), None,
                (SCHEDULED_PLAYER_MECHANIC, UNTARGETED_UNTAP_MECHANIC, "tap-and-untap")), True
    from .scheduled_upkeep_counter_toggle_reflexive_templates import (
        scheduled_upkeep_counter_toggle_result,
    )
    if upkeep_toggle := scheduled_upkeep_counter_toggle_result(binding, body):
        return upkeep_toggle
    return None


def _scheduled_upkeep_and_clause_result(binding, body, result, *, effect_template, card_name):
    from .oracle_source_text import without_parenthetical_reminder
    if (binding.active_zone == "battlefield" and binding.event.value == "step.begin" and binding.variant == "your end step" and body == binding.body
            and without_parenthetical_reminder(body).strip().casefold() == ("each player may put two +1/+1 counters on a creature they control. "
                                    "goad each creature that had counters put on it this way.")):
        from ..rules.apnap_counter_attack_truce import GOAD_MODE, optional_counter_attack_truce_effect

        return ("apnap-counter-goad-v1", (optional_counter_attack_truce_effect(version=2),),
                None, (GOAD_MODE,)), True
    if binding.event.value == "step.begin" and binding.variant == "your upkeep" and body == binding.body:
        if re.fullmatch(
            r"Each player may put two \+1/\+1 counters on a creature they control\. "
            r"If a player does, creatures that player controls can['’]t attack you or "
            r"planeswalkers you control until your next turn\.", body, re.I,
        ):
            from ..rules.apnap_counter_attack_truce import MECHANIC, optional_counter_attack_truce_effect

            return ("apnap-counter-attack-truce-v1", (optional_counter_attack_truce_effect(),), None, (MECHANIC,)), True
        from .upkeep_power_counter_results import upkeep_power_counter_result
        if power_balance := upkeep_power_counter_result(body, card_name=card_name):
            return power_balance, True

        from .damage_templates import upkeep_other_controlled_creatures_damage_template
        from .upkeep_hand_difference_templates import controller_upkeep_hand_surplus_result

        if damage := upkeep_other_controlled_creatures_damage_template(body):
            return damage, True
        if life := controller_upkeep_hand_surplus_result(binding, body, effect_template=effect_template, card_name=card_name):
            return life
    from .target_hand_amount_templates import upkeep_target_hand_life_result

    if hand_life := upkeep_target_hand_life_result(binding, body):
        return hand_life
    if binding.variant == LINKED_OPPONENT_UPKEEP_VARIANT:
        from .upkeep_hand_difference_templates import upkeep_hand_difference_result
        return upkeep_hand_difference_result(binding, body, effect_template=effect_template, card_name=card_name)
    from ..rules.end_step_nonattacker_damage import TEMPLATE, VARIANT, end_step_nonattacker_effect

    if binding.variant == VARIANT and body == binding.body:
        return (TEMPLATE, (end_step_nonattacker_effect(),), None,
                (SCHEDULED_PLAYER_MECHANIC, "cr-120-damage")), True
    if binding.variant not in SCHEDULED_PLAYER_VARIANTS:return None
    if binding.variant == "enchanted_object_controller_upkeep" and body == binding.body:
        counter_match = re.fullmatch(
            r"Put a (?P<counter>[+-]\d+/[+-]\d+) counter on that creature\.", body, re.I,
        )
        if counter_match is not None:
            from ..attachment_references import AttachmentReferenceKind
            compiled = effect_template(
                f"Put a {counter_match['counter']} counter on enchanted creature.",
                card_name=card_name,
                source_attachment_relation=AttachmentReferenceKind.ENCHANTED,
            )
            if compiled[0] is not None:
                return compiled, False
    if each_upkeep := _each_player_upkeep_result(binding, body, card_name=card_name):
        return each_upkeep
    from .scheduled_end_step_life_loss_draw_templates import (
        scheduled_end_step_life_loss_draw_result,
    )
    if end_step_draw := scheduled_end_step_life_loss_draw_result(binding, body):
        return end_step_draw
    from .scheduled_life_return import scheduled_life_return_result
    if life_return := scheduled_life_return_result(binding, body):
        return life_return
    if binding.variant in {'each_player_upkeep', 'each_opponent_upkeep'}:
        from .event_player_choice_templates import scheduled_sacrifice_body
        from .affected_player_sacrifice_templates import fixed_affected_player_sacrifice_effect_template

        if sacrifice := scheduled_sacrifice_body(body):
            choice = fixed_affected_player_sacrifice_effect_template("Target player sacrifices " + sacrifice)
            if choice is not None:
                effect = deepcopy(dict(choice.effects[0]))
                if effect.pop('target', None) != '$target.0' or effect.get('players') != ['$target.0']:
                    return None
                effect['players'] = ['$context.player']
                return ('scheduled-player-fixed-sacrifice-v1', (effect,), None,
                    tuple(m for m in (*choice.mechanics, SCHEDULED_PLAYER_MECHANIC) if m != 'cr-115-targets')), True
    from .upkeep_hand_difference_templates import upkeep_hand_difference_result
    difference=upkeep_hand_difference_result(binding,body,effect_template=effect_template,card_name=card_name)
    if difference is not None:return difference
    from .hand_library_redraw_templates import hand_library_redraw_template
    if binding.variant == 'each_player_draw' and (redraw := hand_library_redraw_template(body)) is not None:
        from ..hand_library_redraw_model import HandLibraryScope
        if redraw.redraw.scope is HandLibraryScope.EVENT_PLAYER:
            template,effects,schema,mechanics = redraw.compiled()
            return (template,effects,schema,(*mechanics,SCHEDULED_PLAYER_MECHANIC)),True
    if re.search(r'\b(?:that player|them)\b',body,re.I) and re.search(r'\bdeals? [1-9]\d* damage to (?:that player|them)\.',body,re.I):
        fixed=re.sub(r'\b(?:that player|them)\b','target player',body,flags=re.I)
        template,effects,schema,mechanics=effect_template(fixed,card_name=card_name)
        if template is None or len(effects)!=1 or schema is None or schema.get('zones')!=['player'] or schema.get('count')!=1:return None
        effect=deepcopy(dict(effects[0]))
        if effect.get('op')!='damage' or effect.get('target')!='$target.0':return None
        effect['target']='$context.player'
        return ('scheduled-player-fixed-damage-v1',(effect,),None,tuple(dict.fromkeys((
            *(m for m in mechanics if m!='cr-115-targets'),SCHEDULED_PLAYER_MECHANIC)))),True
    if not re.match(r'(?:that player|they)\b',body,re.I):return None
    normalized=scheduled_fractional_life_instruction(body) if 'half' in body.casefold() else None
    if 'half' in body.casefold() and normalized is None:return None
    if normalized is None:
        normalized=re.sub(r'\b(?:that player|they)\b','you',body,flags=re.I)
        normalized=re.sub(r'\b(loses|gains|draws|mills|discards)\b',lambda m:m[0][:-1],normalized,flags=re.I)
    template,effects,schema,mechanics=effect_template(normalized,card_name=card_name)
    if template is None or schema is not None or not 1<=len(effects)<=2:return None
    clauses = _clauses(body) if len(effects) == 2 else (body,)
    if clauses is None or len(clauses) != len(effects):return None
    results=[]
    return _compile_scheduled_player_clauses(effects, clauses, mechanics, result, results)


def _compile_scheduled_player_clauses(effects, clauses, mechanics, result, results):
    result_mechanics=[]
    player = '$context.player'
    for clause, effect in zip(clauses, effects):
        discard = effect.get('op') == 'choose_cards_apnap'
        if discard:
            if effect.get('actor') != '$controller' or effect.get('players') != ['$controller']:
                return None
        elif effect.get('op') not in {'life','lose_life','draw','mill'} or effect.get('player')!='$controller':return None
        subject = re.match(r'(that player|they|you)\b', clause, re.I)
        if subject is not None:
            player = '$controller' if subject[1].casefold() == 'you' else '$context.player'
        elif not re.match(r'(?:loses?|gains?|draws?|mills?|discards?)\b', clause, re.I):
            return None
        result=deepcopy(dict(effect))
        if discard:
            if player == '$context.player' and effect.get('count') not in {1, 2, 3}:
                return None
            result['players']=[player]
            result_mechanics.append(FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC if player == '$context.player' else FIXED_CONTROLLER_DISCARD_MECHANIC)
        else:
            result['player']=player
        results.append(result)
    return ('scheduled-player-fixed-result-v1',tuple(results),None,tuple(dict.fromkeys((
        *(m for m in mechanics if m not in {'fixed-controller-effect-sequence', 'closed-effect-program', 'bound-effect-program', FIXED_CONTROLLER_DISCARD_MECHANIC}),
        *result_mechanics,SCHEDULED_PLAYER_MECHANIC)))),True
