from __future__ import annotations


"""Composition boundary for source-self trigger effect bodies."""

from typing import Any
from . import regex_working_set as re
from ..rules.source_references import CYCLED_SOURCE_DAMAGE_COVERAGE, SourceReferenceSpec, source_self_permanent_type

from .announced_damage_templates import fixed_announced_damage_template
from .creature_power_damage_templates import (
    fixed_creature_power_damage_effect_template,
)
from .damage_templates import source_pronoun_damage_effect_template
from . import explore_templates
from .connive_templates import fixed_connive_effect_template
from .endure_templates import source_endure_trigger_result
from .declared_effect_amounts import declared_effect_amount_template


def bound_source_fixed_damage(binding, body):
    from ..rules.event_player_result_shapes import _source_combat_player_scope

    events = {
        'source_public_tap_state_transition': {'permanent.tap', 'permanent.untap'},
        'source_enters_or_leaves_the_battlefield': {'permanent.enter', 'permanent.leave'},
    }
    source_attack = binding.event.value == 'creature.attacks' and _source_combat_player_scope(binding.event_condition)
    if binding.active_zone != 'battlefield' or not (
        source_attack or binding.event.value in events.get(binding.variant, ())
    ):
        return None
    damage = source_pronoun_damage_effect_template(body)
    return damage.compiled() if damage is not None else None


_RANDOM_OPPONENT_CREATURE_DAMAGE = re.compile(
    r"(?:it|this creature) deals (?P<amount>[1-9][0-9]*) damage to a creature "
    r"an opponent controls chosen at random\.?",
    re.IGNORECASE,
)


def _battlefield_departure_entry_phase_out(body):
    text = " ".join(body.split()).casefold()
    if text == ("untap all creatures, then those creatures phase out until this enchantment leaves the battlefield. "
                "put a time counter on this enchantment for each creature that phased out this way."):
        from ..phasing_model import PHASE_OUT_MECHANIC, creature_set_phase_hold_effect
        from ..rules.counted_creature_phase_hold import COUNTED_CREATURE_PHASE_HOLD_MECHANIC

        return ("entry-untap-counted-creature-phase-hold-v1", (creature_set_phase_hold_effect(),),
                None, (PHASE_OUT_MECHANIC, COUNTED_CREATURE_PHASE_HOLD_MECHANIC), None)
    if text != ("target creature phases out until this enchantment leaves the battlefield. "
                "tap that creature as it phases in this way."):
        return None
    from ..phasing_model import PHASE_OUT_MECHANIC, battlefield_phase_out_effect
    from ..replacement.immutable import thaw_value
    from ..rules.battlefield_phase_hold import BATTLEFIELD_PHASE_HOLD_MECHANIC, BATTLEFIELD_PHASE_HOLD_SCHEMA

    return ("entry-phase-out-until-source-departs-v1", (battlefield_phase_out_effect(),),
            thaw_value(BATTLEFIELD_PHASE_HOLD_SCHEMA), (PHASE_OUT_MECHANIC, BATTLEFIELD_PHASE_HOLD_MECHANIC, "cr-115-targets"), None)


def _entry_target_effect(body, *, card_name):
    from ..rules.controlled_attachment_batch import controlled_attachment_set_entry_result

    if (attachment_set := controlled_attachment_set_entry_result(body, event_phrase="enters")) is not None:
        return attachment_set
    if " ".join(body.casefold().split()) == "you may tap it. if you do, proliferate.":
        from ..rules.optional_entry_tap_proliferate import INSTRUCTION

        return "optional-entry-tap-proliferate-v1", (INSTRUCTION,), None, (), None
    from ..rules.resolved_land_name import resolving_name_instruction

    if instruction := resolving_name_instruction(body):
        template, choice = instruction
        return template, (choice,), None, (), None
    from .fixed_control_templates import creature_exchange_energy_entry_template

    if exchange := creature_exchange_energy_entry_template(body, card_name=card_name):
        return (*exchange, None)
    from ..creature_subtypes import canonical_creature_subtype
    from ..rules.conditional_artifact_results import UNTAP_MECHANICS, entry_untap_subtype_result

    untap = re.fullmatch(
        r"Untap another target creature you control\. If that creature is an? (?P<subtype>[^,.]+), "
        r"put a \+1/\+1 counter on it\.",
        " ".join(body.split()), re.I,
    )
    if untap is not None and (subtype := canonical_creature_subtype(untap["subtype"])) is not None:
        effects, schema = entry_untap_subtype_result(subtype)
        return "self-entry-untap-subtype-counter-v1", effects, schema, UNTAP_MECHANICS, None
    from .airbend_templates import entry_targeted_airbend_template

    if airbend := entry_targeted_airbend_template(body):
        return airbend
    if " ".join(body.casefold().replace("’", "'").split()) == (
        "for each opponent, you may put up to one target creature card from that player's graveyard "
        "onto the battlefield under your control."
    ):
        from ..rules.opponent_graveyard_trigger_return import (
            MECHANIC, opponent_graveyard_return_effect, opponent_graveyard_target_schema,
        )

        return ("opponent-graveyard-targeted-entry-v1", (opponent_graveyard_return_effect(),),
                opponent_graveyard_target_schema(), (MECHANIC, "cr-115-targets"), None)
    normalized = " ".join(body.split()).casefold()
    if normalized == "it and up to one target creature you control phase out.":
        from ..phasing_model import (
            PHASE_OUT_MECHANIC, SOURCE_ENTRY_PHASE_OUT_TEMPLATE,
            source_entry_phase_out_effect, source_entry_phase_out_schema,
        )

        return (SOURCE_ENTRY_PHASE_OUT_TEMPLATE, (source_entry_phase_out_effect(),),
                source_entry_phase_out_schema(), (PHASE_OUT_MECHANIC, "cr-115-targets"), None)
    if normalized != "up to one target creature phases out.":
        return None
    from ..phasing_model import PHASE_OUT_MECHANIC, optional_entry_phase_out_effect, optional_entry_phase_out_schema

    return ("optional-single-creature-entry-phase-out-v1", (optional_entry_phase_out_effect(),),
            optional_entry_phase_out_schema(), (PHASE_OUT_MECHANIC, "cr-115-targets"), None)

def source_death_hand_return_template(body):
    from ..delayed_object_model import (
        DELAYED_OBJECT_MECHANIC, SOURCE_DEATH_HAND_TEMPLATE, source_death_hand_return_effect,
    )

    if re.fullmatch(
        r"return (?:it|this card) to its owner['’]s hand at the beginning of the next end step\.?",
        body.strip(), re.I,
    ):
        return (SOURCE_DEATH_HAND_TEMPLATE, (source_death_hand_return_effect(),),
                None, (DELAYED_OBJECT_MECHANIC,), None)
    return None


def source_death_enchantment_return_template(body):
    from ..event_card_return import EVENT_BATTLEFIELD_RETURN_MECHANIC, event_enchantment_return_effect

    normalized = " ".join(body.split()).casefold().replace("’", "'")
    normalized = normalized.removesuffix(" (it's not a creature.)")
    if normalized != "if it was a creature, return it to the battlefield under its owner's control. it's an enchantment.":
        return None
    return ("fixed-event-death-enchantment-return-v1", (event_enchantment_return_effect(),), None,
            (EVENT_BATTLEFIELD_RETURN_MECHANIC,), None)


def _owner_departure_counter_token_result(body, event_phrase):
    if event_phrase == "leaves the battlefield" and re.fullmatch(
        r"its owner creates a tapped 1/1 white Soldier creature token for each quest counter on it\.",
        " ".join(body.split()), re.I,
    ):
        from ..rules.owner_departure_tokens import owner_departure_token_effect
        from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

        return ("owner-departure-counter-token-v1", (owner_departure_token_effect(),), None,
                ("cr-111-tokens", "fixed-token-production", SCALAR_AMOUNT_MECHANIC), None)
    return None


def commander_battlefield_entry_result(body):
    if " ".join(body.casefold().split()) != (
        "you may put a commander you own from the command zone onto the battlefield. "
        "it gains haste. return it to the command zone at the beginning of the next end step."
    ):
        return None
    from ..rules.commander_return_choice import (
        COMMANDER_BATTLEFIELD_ENTRY_MECHANIC, COMMANDER_BATTLEFIELD_ENTRY_TEMPLATE,
        commander_battlefield_entry_effect,
    )

    return (COMMANDER_BATTLEFIELD_ENTRY_TEMPLATE, (commander_battlefield_entry_effect(),), None,
            (COMMANDER_BATTLEFIELD_ENTRY_MECHANIC,), None)


def _source_death_result(body, *, card_name, effect_template):
    from .library_search_templates import creature_subset_mana_value_search_template
    from .qualified_library_search_templates import creature_stat_library_search_template
    from ..rules.revival_return import revival_death_result

    if source_return := source_death_hand_return_template(body) or source_death_enchantment_return_template(body):
        return source_return
    if revival := revival_death_result(body):
        return revival
    if " ".join(body.casefold().split()) == "you gain life and draw cards equal to its power.":
        from .fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
        from .scalar_effect_amounts import source_scalar_effect_amount_template

        def compile_clause(text):
            return source_scalar_effect_amount_template(
                text, source_name=card_name, event="creature.dies",
                compile_fixed=lambda clause: effect_template(clause, card_name=card_name),
            ) or (None, (), None, ())

        sequence = fixed_effect_clause_sequence_template(
            "You gain life equal to its power. Draw cards equal to its power.",
            compile_clause=compile_clause,
        )
        if sequence is not None:
            return (*sequence.compiled(), None)
    search = (creature_subset_mana_value_search_template(body)
              or creature_stat_library_search_template(body, source_death=True))
    if search is not None:
        return (*search, None)
    random_damage = _RANDOM_OPPONENT_CREATURE_DAMAGE.fullmatch(body.strip())
    if random_damage is not None:
        from ..rules.random_opponent_damage import random_opponent_damage_instruction

        effect = random_opponent_damage_instruction(int(random_damage["amount"]))
        return "damage-source-death-random-opponent-creature-v1", (effect,), None, ("cr-120-damage",), None
    if body.strip().casefold() == "destroy all permanents at the beginning of the next end step.":
        from ..rules.destruction_result_model import next_end_step_destruction_effect

        return ("fixed-destruction-next-end-step-v1", (next_end_step_destruction_effect(),),
                None, ("destroy", "destroy-fixed-set"), None)
    from .fixed_effect_clause_sequences import fixed_proliferate_sequence_template

    if proliferate := fixed_proliferate_sequence_template(body, allow_repeated_clause=True):
        return (*proliferate, None)
    return None


def _unconditional_entry_mill_or_discard(body):
    from .occurrence_object_results import entry_destroy_mill_result
    from ..rules.scoped_committed_mill import scoped_committed_mill_entry_template

    if grouped := entry_destroy_mill_result(body):
        return (*grouped, None)

    if committed_play := scoped_committed_mill_entry_template(body):
        return committed_play
    from .discard_result_templates import (
        selected_land_discard_result_template, source_entry_creature_discard_or_exile_template,
    )
    if " ".join(body.split()).casefold() == (
        "mill four cards. you may put a land card from among them into your hand. "
        "if you put a town card into your hand this way, you gain 2 life."
    ):
        from ..rules.committed_mill_cards import MillOneLandToHandWithTownLife

        effect = MillOneLandToHandWithTownLife().effect()
        return "entry-mill-land-with-town-life-v1", (effect,), None, ("mill",), None
    discard = source_entry_creature_discard_or_exile_template(body) or selected_land_discard_result_template(body)
    if discard is not None:
        return (*discard, None)
    return None


def _source_entry_opening_results(body):
    from .fixed_resolution_characteristics import other_creature_stats
    from ..rules.relative_exile_protection import relative_exile_protection_entry_template
    from .main_phase_combats import own_main_combat_after_entry_untap_template

    if " ".join(body.split()).casefold() == (
        "you may draw cards equal to its power. if you do, discard two cards."
    ):
        from ..rules.variable_private_draw import power_offer
        from .fixed_controller_effect_sequences import fixed_controller_effect_clause
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC
        discard, mechanics = fixed_controller_effect_clause("discard two cards.")
        return ("optional-source-power-draw-discard-v1", (power_offer(discard),), None,
                (FIXED_OPTIONAL_EFFECT_MECHANIC, "cr-121-drawing-a-card", *mechanics), None)
    if stats := other_creature_stats(body, entry=True):
        return (*stats, None)
    if combat := own_main_combat_after_entry_untap_template(body):
        return (*combat, None)
    if protection := relative_exile_protection_entry_template(body):
        return protection
    if body.strip().casefold() == "recruit.":
        from ..rules.recruit import COMPILED_EFFECT, MECHANIC, TEMPLATE

        return TEMPLATE, (COMPILED_EFFECT,), None, (MECHANIC,), None
    if " ".join(body.casefold().split()) == (
        "you draw a card and target opponent may draw a card."
    ):
        from ..rules.target_entry_draw import target_entry_draw_effects, target_entry_draw_schema

        return ("fixed-source-entry-then-target-opponent-draw-v1", target_entry_draw_effects(),
                target_entry_draw_schema(),
                ("cr-121-drawing-a-card", "cr-115-targets", "fixed-event-player-optional-draw"), None)
    if " ".join(body.casefold().split()) == (
        "you may put a land card from your hand onto the battlefield tapped. "
        "if you do, draw a card and repeat this process."
    ):
        from ..rules.hand_entry_followup import HAND_ENTRY_DRAW_REPEAT_MECHANICS, hand_land_entry_draw_repeat_effect

        return ("fixed-private-hand-land-entry-draw-repeat-v1", (hand_land_entry_draw_repeat_effect(),),
                None, HAND_ENTRY_DRAW_REPEAT_MECHANICS, None)
    return None


def _departure_mana_or_damage_result(body, event_phrase):
    if event_phrase == "dies":
        from ..rules.graveyard_draw_loss import death_result
        if result := death_result(body):
            return (*result, None)
        from .fixed_resolution_mana import retained_event_mana_result

        if mana := retained_event_mana_result(body, "creature.dies.self", None):
            return (*mana, None)
        from ..semantic_runtime.graveyard_adventure import graveyard_adventure_template
        if gy_adv := graveyard_adventure_template(body):
            return (*gy_adv, None)
    if event_phrase == "dies" and re.fullmatch(
        r"you may pay any amount of \{r\}\. when you do, it deals that much damage to any target\.",
        " ".join(body.casefold().split()),
    ):
        from ..rules.departing_x_reflexive import RED_DEATH_MECHANIC, RED_DEATH_VERSION, instruction

        return "death-variable-red-reflexive-damage-v1", (instruction(RED_DEATH_VERSION),), None, (RED_DEATH_MECHANIC,), None
    if event_phrase == "leaves the battlefield" and re.fullmatch(
        r"you may pay \{x\}\. when you do, (?:he|she|it|this creature) deals x damage to target player\.",
        " ".join(body.casefold().split()),
    ):
        from ..rules.departing_x_reflexive import MECHANIC, instruction

        return "departure-x-reflexive-player-damage-v1", (instruction(),), None, (MECHANIC,), None
    if owner_tokens := _owner_departure_counter_token_result(body, event_phrase):
        return owner_tokens
    return None


def _entry_cast_guard(body):
    if " ".join(body.casefold().split()) == (
        "if you cast it from your hand and there are five or more other creatures "
        "on the battlefield, destroy all other creatures."
    ):
        from ..rules.qualified_destruction import OTHER_CREATURES_SET, SOURCE_INCARNATION_EXCLUSION_FIELD
        from ..source_entry_cast_information import source_entry_cast_condition as cast_condition

        condition = {**cast_condition(origin="hand"), "minimum_other_creatures": 5}
        effect = {"op": "destroy_all", "source": "$source.zone_object",
                  "set": OTHER_CREATURES_SET.to_dict(), SOURCE_INCARNATION_EXCLUSION_FIELD: 1}
        mechanics = _entry_condition_mechanics(("destroy", "destroy-fixed-set"), condition)
        return body, condition, ("hand-entry-other-creatures-destruction-v1", (effect,), None, mechanics, condition)
    from ..source_entry_cast_information import source_entry_cast_condition, SOURCE_ENTRY_CAST_MECHANIC
    condition = None
    paid = re.fullmatch(r"if \{([WUBRGC])\} was spent to cast it, (.+)", body.strip(), re.I)
    if paid:
        return paid[2], source_entry_cast_condition(any_caster=True, spent_color=paid[1].upper()), None
    treasure_paid = re.fullmatch(
        r"if mana from a treasure was spent to cast it, (.+)", body.strip(), re.I,
    )
    if treasure_paid:
        tail = re.sub(
            r"^(you draw a card) and you (lose \d+ life\.)$", r"\1 and \2", treasure_paid[1], flags=re.I,
        )
        return tail, source_entry_cast_condition(any_caster=True, paid_treasure=True), None
    guard=re.fullmatch(r'if you cast it(?P<origin> from your hand)?, (?P<body>.+)',body.strip(),re.I)
    if guard is not None:
        body = guard['body']
        condition = source_entry_cast_condition(origin='hand' if guard['origin'] else None)
        if body.casefold() == "create two tokens that are copies of it.":
            body = "Create two tokens that are copies of this creature."
        if not guard['origin'] and body.casefold() == 'you gain protection from everything until your next turn.':
            from ..rules.next_personal_turn_protection import (
                CAST_ENTRY_PROTECTION_MECHANIC, CAST_ENTRY_PROTECTION_TEMPLATE, cast_entry_protection_effect,
            )

            return body, condition, (CAST_ENTRY_PROTECTION_TEMPLATE, (cast_entry_protection_effect(),), None,
                    (SOURCE_ENTRY_CAST_MECHANIC, CAST_ENTRY_PROTECTION_MECHANIC), condition)
        if not guard['origin']:
            from ..semantic_runtime.mass_sacrifice_reanimate_prior import mass_sac_reanimate_prior_template

            mass_sac = mass_sac_reanimate_prior_template(body)
            if mass_sac is not None:
                tpl_id, effects, target_schema, mechanics = mass_sac
                return body, condition, (tpl_id, effects, target_schema,
                        (SOURCE_ENTRY_CAST_MECHANIC, *mechanics), condition)
    return body, condition, None


def _entry_condition_mechanics(mechanics, condition):
    from ..source_entry_cast_information import (
        PAID_COLOR_CONDITION_MECHANIC,
        PAID_TREASURE_CONDITION_MECHANIC,
        SOURCE_ENTRY_CAST_MECHANIC,
        SOURCE_ENTRY_CAST_HAND_MECHANIC,
    )

    if condition is None:
        return mechanics
    mechanics = tuple(dict.fromkeys((*mechanics, SOURCE_ENTRY_CAST_MECHANIC)))
    if "spent_color" in condition:
        mechanics = (*mechanics, PAID_COLOR_CONDITION_MECHANIC)
    if condition.get("paid_treasure") is True:
        mechanics = (*mechanics, PAID_TREASURE_CONDITION_MECHANIC)
    if condition.get("origin") == "hand":
        mechanics = (*mechanics, SOURCE_ENTRY_CAST_HAND_MECHANIC)
    return mechanics


def compile_source_self_zone_effect(body,*,card_name,event_phrase,effect_template):
    if event_phrase == "enters":
        from ..native_rules import native
        native_surveil_return_body = native.native_surveil_return_body
        from ..semantic_choices.energy_entry import PREFIX, TAILS, instruction

        # Material Oracle lines can already have lost parenthetical reminders.
        normalized = " ".join(body.split()).casefold().replace("{e} .", "{e}.")
        for prefix in (PREFIX, "you get {e}{e}. then "):
            if normalized.startswith(prefix) and (mode := TAILS.get(normalized[len(prefix):])):
                from .counter_placement_templates import fixed_player_counter_placement_effect_template
                from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC

                gain = fixed_player_counter_placement_effect_template("You get {E}{E}.")
                if gain is not None:
                    return ("fixed-payment-mandatory-prefix-v2", (*gain.effects, instruction(mode)), None,
                            ("fixed-effect-clause-sequence", *gain.mechanics, FIXED_EFFECT_PAYMENT_MECHANIC), None)

        from .hand_entry_templates import fixed_draw_then_hand_entry_template

        if entry := fixed_draw_then_hand_entry_template(body, entry_collection=True):
            return (*entry, None)
        from .will_of_the_council_etb_templates import will_of_the_council_etb_body_result

        if wotc := will_of_the_council_etb_body_result(body, event_phrase=event_phrase):
            return wotc
        if native_surveil_return_body(" ".join(body.split())):
            from ..rules.surveil_reflexive import compiled
            return (*compiled(), None)
        body = re.sub(r"^(?:he|she) (?=deals damage equal to )", "it ", body, flags=re.I)
    if event_phrase == "enters" and (entry := _source_entry_opening_results(body)):
        return entry
    if event_phrase != "enters" and (departure := _departure_mana_or_damage_result(body, event_phrase)):
        return departure
    if event_phrase == "enters":
        from ..rules.name_stickers import MECHANIC, instruction

        normalized = " ".join(body.casefold().split()).removesuffix(" (the vowels are a, e, i, o, u, and y.)")
        if normalized == "you may put a name sticker on it. add {r} for each unique vowel on that sticker.":
            return ("name-sticker-entry-vowels-v1", (instruction(),), None, (MECHANIC,), None)
    if event_phrase == "enters" and " ".join(body.casefold().split()) == (
        "search your library for a card, exile it face down, then shuffle. "
        "for as long as that card remains exiled, you may play it."
    ):
        from ..rules.private_search_play import PRIVATE_SEARCH_PLAY_MECHANIC, private_search_play_effect

        return ("entry-private-search-play-v1", (private_search_play_effect(),), None,
                (PRIVATE_SEARCH_PLAY_MECHANIC,), None)
    if event_phrase == "enters" and (optional := _battlefield_departure_entry_phase_out(body)
            or _entry_target_effect(body, card_name=card_name) or commander_battlefield_entry_result(body)) is not None:
        return optional
    if event_phrase == "enters":
        from .searched_pair_templates import searched_pair_entry_template
        from .discover_templates import each_nonland_exile_cast_entry_template
        from .targeted_graveyard_cast_templates import source_entry_paid_graveyard_cast_template

        if " ".join(body.casefold().split()) == (
            "each opponent sacrifices a creature with the greatest power among creatures they control. "
            "you gain life equal to the greatest power among creatures sacrificed this way."
        ):
            from ..power_sacrifice_model import GreatestPowerSacrificeSpec
            from .affected_player_sacrifice_templates import FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC

            return ("entry-opponents-sacrifice-maximum-life-v1", (GreatestPowerSacrificeSpec(greatest_life=True).effect(),),
                    None, (FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC, "sacrifice", "cr-119-life"), None)
        if paid_cast := source_entry_paid_graveyard_cast_template(body):
            return (*paid_cast, None)
        if pair := (searched_pair_entry_template(body, card_name=card_name)
                    or each_nonland_exile_cast_entry_template(body)):
            return (*pair, None)
    if event_phrase == "dies" and (death := _source_death_result(
            body, card_name=card_name, effect_template=effect_template)) is not None:
        return death
    return _conditional_source_zone_effect(
        body,
        card_name=card_name,
        event_phrase=event_phrase,
        effect_template=effect_template,
    )


def _conditional_source_zone_effect(body,*,card_name,event_phrase,effect_template):
    from .scalar_effect_amounts import source_scalar_effect_amount_template
    condition = None
    if event_phrase == "enters":
        body, condition, result = _entry_cast_guard(body)
        if result is not None:
            return result
    if event_phrase == 'enters':
        if condition is None:
            entry_mill_or_discard = _unconditional_entry_mill_or_discard(body)
            if entry_mill_or_discard is not None:
                return entry_mill_or_discard
        from .manifest_templates import manifest_equipment_entry_template
        from .target_opponent_counter_choice import target_opponent_counter_choice_result
        from .keep_three_sacrifice_templates import keep_three_land_entry_template
        from .collective_source_damage_templates import collective_source_damage_entry_template
        from .optional_source_damage_templates import optional_milled_mana_damage_entry_template
        from .protected_attack_payment_templates import next_turn_attack_payment_template
        from .library_search_templates import (
            optional_literal_name_any_number_search_template, optional_subtype_graveyard_search_template,
            recruiting_library_search_template,
        )
        from .variable_library_selection_templates import devotion_library_win_template

        from .qualified_library_search_templates import creature_stat_library_search_template

        if condition is None:
            from ..rules.black_devotion_library_search import black_devotion_search_result
            from .fixed_library_selection_templates import private_reveal_to_top_template

            if reveal_to_top := private_reveal_to_top_template(body):
                return (*reveal_to_top, None)
            if devotion_search := black_devotion_search_result(body):
                return (*devotion_search, None)
            if devotion_win := devotion_library_win_template(body):
                return (*devotion_win, None)
            library_search = (
                creature_stat_library_search_template(body)
                or optional_literal_name_any_number_search_template(body)
                or optional_subtype_graveyard_search_template(body)
                or recruiting_library_search_template(body)
            )
            if library_search is not None:
                return (*library_search, None)
            entry_result = (target_opponent_counter_choice_result(body) or keep_three_land_entry_template(body)
                            or collective_source_damage_entry_template(body, card_name=card_name)
                            or optional_milled_mana_damage_entry_template(body, card_name=card_name)
                            or next_turn_attack_payment_template(body, card_name=card_name))
            if entry_result is not None:
                return (*entry_result, None)
        from .manifest_templates import manifest_aura_entry_template
        if condition is None and (aura := manifest_aura_entry_template(body)) is not None:
            return (*aura, None)
        if condition is None and (attachment := manifest_equipment_entry_template(body)) is not None:
            return (*attachment, None)
        from .suspect_templates import normalize_entering_source_suspect
        body = normalize_entering_source_suspect(body)
        if condition is None:
            from .mill_templates import entry_mill_land_reflexive_template
            from .token_creation_reflexive_templates import token_creation_reflexive_template
            from .public_library_pile_templates import public_library_piles_template

            piles = public_library_piles_template(body)
            if piles is not None and piles[1][0].get("opponent_role") == "divider":
                return (*piles, None)

            reflexive_creation = entry_mill_land_reflexive_template(body) or token_creation_reflexive_template(
                body, compile_effect=lambda clause: effect_template(clause, card_name=card_name),
            )
            if reflexive_creation is not None:
                return (*reflexive_creation, None)
    from .recipient_control_templates import normalized_source_recipient_control_body
    body=normalized_source_recipient_control_body(body) or body
    compiled = fixed_announced_damage_template(body, card_name=card_name, allow_source_pronoun=True)
    compiled=compiled or source_scalar_effect_amount_template(body,source_name=card_name,
        event={'enters':'permanent.enter','dies':'creature.dies','leaves the battlefield':'permanent.leave'}[event_phrase],
        compile_fixed=lambda text:effect_template(text,card_name=card_name)) or source_self_contextual_effect_template(
            body,card_name=card_name,event_phrase=event_phrase,compile_effect=effect_template)
    if compiled is None:
        from .graveyard_copy_cast_templates import relative_graveyard_copy_template
        relative = (
            relative_graveyard_copy_template(body, card_name=card_name, event="enter")
            if condition is not None else None
        )
        if event_phrase == "dies":
            from .reanimation_templates import (
                bounded_other_creature_death_return_template, relative_target_reanimation_template,
            )

            relative = (bounded_other_creature_death_return_template(body)
                        or relative_target_reanimation_template(body, card_name=card_name, event="dies"))
        compiled = relative or effect_template(body, card_name=card_name)
        if compiled[0] is None:
            compiled = _source_self_reflexive_payment(body, card_name=card_name,
                event_phrase=event_phrase, effect_template=effect_template) or compiled
    template,effects,schema,mechanics=compiled
    if event_phrase == "dies" and schema is None and len(effects) == 1:
        from ..rules.source_death_legendary_counters import MECHANIC, source_death_legendary_counter_projection

        if source_death_legendary_counter_projection(effects[0]) is not None:
            mechanics = (*mechanics, MECHANIC)
    mechanics = _entry_condition_mechanics(mechanics, condition)
    return template,effects,schema,mechanics,condition


def normalized_source_self_zone_event(event_phrase, template):
    from ..delayed_object_model import SOURCE_DEATH_HAND_EVENT, SOURCE_DEATH_HAND_TEMPLATE

    if template == SOURCE_DEATH_HAND_TEMPLATE:
        return SOURCE_DEATH_HAND_EVENT
    return {
        "enters": "permanent.enter.self",
        "dies": "creature.dies.self",
        "leaves the battlefield": "permanent.leave.self",
    }[event_phrase]


def _source_self_reflexive_payment(body, *, card_name, event_phrase, effect_template):
    from .occurrence_object_results import occurrence_power_damage_body
    from .reflexive_payment_templates import reflexive_payment_template

    def compile_child(text):
        if event_phrase in {'enters', 'dies'}:
            source = SourceReferenceSpec(card_name).regex_pattern
            subject = re.match(rf'^(?:it|this creature|{source}) (?=deals damage equal to its power to )', text, re.I)
            if subject is not None:
                power = occurrence_power_damage_body('It ' + text[subject.end():])
                if power is not None:
                    return power
        return source_self_contextual_effect_template(text, card_name=card_name, event_phrase=event_phrase,
            compile_effect=effect_template) or effect_template(text, card_name=card_name)

    return reflexive_payment_template(body, compile_effect=compile_child, bound_trigger=True)


_SOURCE_EVENT = re.compile(
    r"(?P<prefix>(?:When|Whenever) )(?P<subject>.+?)"
    r"(?P<tail> (?:attacks|blocks|becomes blocked|deals combat damage to a player|"
    r"deal combat damage to a player|"
    r"deals combat damage to an opponent|deals damage to an opponent|is dealt damage), .+)",
    re.IGNORECASE,
)
_NAMED_SOURCE_UNION_PREFIX = re.compile(
    r"^Whenever (?s:.*?) or another [A-Za-z][A-Za-z'-]*\b", re.IGNORECASE
)


def named_source_union_candidate(text: str) -> bool:
    """Retain a superset of the existing named-source union prefix."""
    return _NAMED_SOURCE_UNION_PREFIX.match(text) is not None


def normalized_source_event_line(text: str, *, source_name: str, named_only: bool = False) -> str | None:
    """Normalize only an independently closed self-action event subject."""
    event = _SOURCE_EVENT.fullmatch(text)
    if event is None:
        return None
    if named_only and not SourceReferenceSpec(source_name).matches(event['subject']):
        return None
    source = re.fullmatch(
        rf"(?P<prefix>(?:When|Whenever) )(?P<subject>{SourceReferenceSpec(source_name).regex_pattern}"
        r"|this (?:artifact|enchantment|land|permanent|planeswalker|Saga|Spacecraft|Class|Vehicle))"
        r"(?P<tail> (?:attacks|blocks|becomes blocked|deals combat damage to a player|"
        r"deal combat damage to a player|"
        r"deals combat damage to an opponent|deals damage to an opponent|is dealt damage), .+)",
        text, re.IGNORECASE,
    )
    if source is None:
        return None
    tail = source["tail"]
    if tail.casefold().startswith(" deal combat damage to a player,"):
        if source["subject"].casefold().startswith("this "):
            return None
        tail = " deals" + tail[5:]
    # The label identifies this object under CR 201.5, not a type predicate.
    return source["prefix"] + "this creature" + tail


def _source_entry_opponent_damage_and_token(body):
    from ..native_rules import native
    from .fixed_effect_clause_sequences import FixedEffectClauseSequenceTemplate, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
    from .token_templates import fixed_token_creation_effect_template

    clauses = native.split_fixed_effect_sentences(body)
    if clauses is None:
        return None
    damage = source_pronoun_damage_effect_template(clauses[0])
    if damage is None:
        return None
    damage_template, (effect,), target_schema, damage_mechanics = damage.compiled()
    if effect["op"] != "damage_each_opponent" or target_schema is not None:
        return None
    token = fixed_token_creation_effect_template(clauses[1])
    if token is None or token.effect["op"] != "create_token":
        return None
    sequence = FixedEffectClauseSequenceTemplate(
        (damage_template, token.template_id), (effect, token.effect), None,
        tuple(dict.fromkeys((FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, *damage_mechanics, *token.mechanics))),
    )
    return sequence.compiled()


def source_self_contextual_effect_template(
    text: str,
    *,
    card_name: str,
    event_phrase: str,
    compile_effect: Any = None,
) -> tuple[Any, ...] | None:
    """Delegate one source-bound body to its closed typed leaf owner."""
    if event_phrase == "leaves the battlefield" and re.fullmatch(r"You lose the game\.", text.strip(), re.I):
        from ..rules.event_outcome_shapes import _SOURCE_DEPARTURE_LOSS

        return ("departing-source-controller-game-loss-v1", (dict(_SOURCE_DEPARTURE_LOSS),), None, ())
    if event_phrase == "enters" and (paid := re.fullmatch(
            r"Sacrifice it unless \{([WUBRGC])\} was spent to cast it\.", text.strip(), re.I)):
        from ..source_entry_cast_information import PAID_COLOR_SACRIFICE_MECHANIC
        from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC, sacrifice_unless_paid_effect

        return ("source-entry-sacrifice-unless-paid-v1", (sacrifice_unless_paid_effect(paid[1].upper()),),
                None, (SOURCE_SACRIFICE_MECHANIC, PAID_COLOR_SACRIFICE_MECHANIC, "sacrifice"))
    if event_phrase == "enters" and re.fullmatch(r"Sacrifice it unless it escaped\.", text.strip(), re.I):
        from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC, sacrifice_unless_escaped_effect

        return ("source-entry-sacrifice-unless-escaped-v1", (sacrifice_unless_escaped_effect(),), None,
                (SOURCE_SACRIFICE_MECHANIC, "sacrifice"))
    if event_phrase == "enters" and (sequence := _source_entry_opponent_damage_and_token(text)):
        return sequence
    from .fixed_damage_life_sequences import fixed_damage_life_sequence_template
    if compile_effect is not None:
        sequence=fixed_damage_life_sequence_template(text,compile_clause=lambda clause:
            source_self_contextual_effect_template(clause,card_name=card_name,event_phrase=event_phrase,
                compile_effect=compile_effect) or compile_effect(clause,card_name=card_name))
        if sequence is not None:return sequence

    from .event_player_choice_templates import source_death_player_sacrifice_result
    sacrifice = source_death_player_sacrifice_result(text, event_phrase=event_phrase)
    if sacrifice is not None:return sacrifice

    counter_payment = _source_self_counter_payment(text,card_name=card_name,compile_effect=compile_effect)
    if counter_payment is not None:
        return counter_payment

    optional = _source_self_optional_result(text, card_name=card_name,
        event_phrase=event_phrase, compile_effect=compile_effect)
    if optional is not None:
        return optional

    connive = fixed_connive_effect_template(text, source_name=card_name, source_is_permanent=True,
                                           allow_source_pronoun=True)
    if connive is not None:return connive

    endure = source_endure_trigger_result(
        text, source_name=card_name, allow_source_pronoun=True, effect_template=compile_effect,
    )
    if endure is not None:
        return endure

    normalized=normalized_source_result_body(text)
    if normalized is not None and compile_effect is not None:
        value=compile_effect(normalized,card_name=card_name)
        if value[0] is not None:return pin_source_result_incarnation(value)
    explored = explore_templates.single_explore_effect_template(
        text,
        allow_source_pronoun=True,
    )
    creature_power = fixed_creature_power_damage_effect_template(
        text,
        card_name=card_name,
        allow_source_pronoun=True,
    )
    fixed_damage = (
        source_pronoun_damage_effect_template(text)
        if event_phrase in {"enters", "dies", "leaves the battlefield"}
        else None
    )
    compiled = explored or creature_power or fixed_damage
    if compiled is not None:
        return compiled.compiled()
    if event_phrase not in {"enters", "dies"}:
        return None
    def compile_fixed(body: str):
        leaf = source_pronoun_damage_effect_template(body)
        return leaf.compiled() if leaf is not None else (None, (), None, ())
    return declared_effect_amount_template(
        text, source_name=card_name, compile_fixed=compile_fixed,
    )


def _source_self_counter_payment(text, *, card_name, compile_effect):
    if compile_effect is None:return None
    normalized=re.sub(r'^(you may remove [^.]+? counters? from) (?:it|him|her)(?=\.)',
        r'\1 this permanent',text,flags=re.I)
    if normalized==text:return None
    compiled=compile_effect(normalized,card_name=card_name)
    return compiled if compiled[0] is not None else None


def _cycled_goblin_damage_amount(body):
    if not re.fullmatch(
        r"you may have it deal X damage to target creature, where X is the number of Goblins on the battlefield[.]?",
        body, re.I,
    ):
        return None
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PublicQueryAmountSpec

    quantity = CharacteristicQuantitySpec(
        CharacteristicQuantityScope.ALL_ZONES,
        ObjectQuerySpec(zones=("battlefield",), subtypes_all=("goblin",)),
    )
    return PublicQueryAmountSpec(quantity)


def source_cycled_optional_prevention_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("card.cycled.self", "source_cycles", "hand")
            or binding.event_condition is not None):
        return None
    match = re.fullmatch(r"you may (?P<shield>prevent .+)", body, re.I)
    if match is None:
        return None
    from ..rules.prevention_component_shapes import cycled_optional_prevention_effect, cycled_optional_prevention_schema
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC
    from .prevention_templates import fixed_prevention_effect_template

    template, effects, schema, mechanics = fixed_prevention_effect_template(match["shield"], card_name="")
    wrapper = cycled_optional_prevention_effect()
    if template is None or effects != tuple(wrapper["effects"]) or schema != cycled_optional_prevention_schema():
        return None
    return ("self-cycled-optional-prevention-v1", (wrapper,), schema, (FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics))


def source_cycled_optional_damage_result(binding, body):
    """The damage source is the card discarded to pay for its own cycling."""
    if (binding.event.value != 'card.cycled.self' or binding.variant != 'source_cycles'
            or binding.active_zone != 'hand'):
        return None
    match = re.fullmatch(r'you may have it deal (?P<damage>[1-9][0-9]* damage to .+)', body, re.I)
    amount = _cycled_goblin_damage_amount(body) if match is None else None
    if match is None and amount is None:
        return None
    damage_body = match["damage"] if match is not None else "1 damage to target creature."
    leaf = source_pronoun_damage_effect_template("It deals " + damage_body)
    if leaf is None:
        return None
    from .optional_effect_templates import FixedOptionalEffectTemplate, FIXED_OPTIONAL_EFFECT_MECHANIC
    template, effects, target_schema, mechanics = leaf.compiled()
    if amount is not None:
        from .public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC

        effects = ({**effects[0], "amount": amount.to_dict()},)
        mechanics = (*mechanics, PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC)
    return FixedOptionalEffectTemplate(component_template_id=template,
        _component_effects=effects, _target_schema=target_schema,
        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, CYCLED_SOURCE_DAMAGE_COVERAGE, *mechanics)).compiled()


def source_cycled_optional_result(binding, body):
    return source_cycled_optional_damage_result(binding, body) or source_cycled_optional_prevention_result(binding, body)


def _source_self_optional_result(text, *, card_name, event_phrase, compile_effect):
    if compile_effect is None:
        return None
    normalized = re.sub(r'^(you may have) (?:it|him|her) (deal|gain|get|lose)\b',
        r'\1 this permanent \2', text, flags=re.I)
    if normalized == text:
        return None
    from .optional_effect_templates import fixed_optional_effect_template
    def compile_body(body):
        leaf = source_self_contextual_effect_template(body, card_name=card_name,
            event_phrase=event_phrase, compile_effect=compile_effect)
        if leaf is None or leaf[0] is None:
            leaf = compile_effect(body, card_name=card_name)
        if (len(leaf[1]) == 1 and leaf[1][0].get('op') == 'modify_stats_until_end_of_turn'
                and leaf[1][0].get('card') == '$source'):
            from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
            leaf = FixedSourceCharacteristicsTemplate(source_kind='permanent',
                power=leaf[1][0]['power'], toughness=leaf[1][0]['toughness']).compiled()
        return pin_source_result_incarnation(leaf)
    optional = fixed_optional_effect_template(normalized, compile_effect=compile_body)
    return optional.compiled() if optional is not None else None


def named_creature_trigger_material(text, card_name):
    """Bind CR 201.5 self references only at closed subject and object positions."""
    subject = re.fullmatch(
        r"(When(?:ever)?) (.+?) (deals combat damage to a player or (?:planeswalker|battle)"
        r"|attacks alone|attacks(?=, (?:he|she) deals )), (.+)", text, re.I,
    )
    if subject and SourceReferenceSpec(card_name).matches(subject[2]):
        body = re.sub(r"^(?:he|she) (?=gets |deals )", "it ", subject[4], flags=re.I)
        return f"{subject[1]} this creature {subject[3]}, {body}"
    result = re.fullmatch(
        r"((?:At the beginning of each end step, if you gained life this turn|"
        r"Whenever another nontoken creature you control enters), untap |"
        r"Whenever you cast a spell, add \{[WUBRGC]\} and put a \+1/\+1 counter on )(.+?)\.", text, re.I,
    )
    if result and SourceReferenceSpec(card_name).matches(result[2]):
        return result[1] + "this creature."
    return text


def normalized_source_result_body(body: str) -> str | None:
    """Bind only a complete source-led result, never new-object anaphora."""
    if re.fullmatch(r"It becomes prepared\.?", body, re.I):
        return "This creature becomes prepared."
    if re.fullmatch(r"(?:it|he|she) explores\.?", body, re.I):
        if explore_templates.single_explore_effect_template("This creature explores.") is None:
            return None
        return "This creature explores."
    if re.fullmatch(r"Switch its power and toughness until end of turn\.?", body, re.I):
        return "Switch this creature's power and toughness until end of turn."
    attach = re.fullmatch(
        r"(?P<prefix>Attach (?:up to one )?target Equipment(?: you control| an opponent controls)? to )(?:it|him|her)\.?",
        body.strip(), re.I,
    )
    if attach is not None:
        return f"{attach['prefix']}this creature."
    if re.search(r'\b(?:target|create|choose|another|that)\b',body,re.I):return None
    if not (re.match(r'(?:it|him|her) (?:gets|gains|deals)\b',body,re.I)
            or re.fullmatch(r'(?:Tap|Untap) (?:it|him|her)\.',body,re.I)
            or re.fullmatch(r'(?:Tap|Untap) (?:it|him|her) and (?:(?:it|him|her) gets [+-]\d+/[+-]\d+ until end of turn|you gain [1-9]\d* life)\.',body,re.I)
            or re.fullmatch(r'(?:(?:you may )?put .+? counter(?:s)? on|double the number of .+? counters on) (?:it|him|her)\.',body,re.I)):
        return None
    return re.sub(r'\b(?:it|him|her)\b','this creature',body,flags=re.I)


def source_untap_counter_result(body, card_name, effect_template):
    from ..rules.tap_state_capability_shapes import is_source_untap_counter_sequence
    from .closed_effect_programs import closed_effect_program_template

    def compile_source_clause(clause):
        source_clause = normalized_source_result_body(clause) or clause
        untap = re.fullmatch(r"Untap (.+?)[.]", source_clause, re.I)
        if untap and card_name and SourceReferenceSpec(card_name).matches(untap[1]):
            source_clause = "Untap this permanent."
        return pin_source_result_incarnation(effect_template(source_clause, card_name=card_name))

    sequence = closed_effect_program_template(body, compile_component=compile_source_clause)
    if sequence is not None and is_source_untap_counter_sequence(sequence.effects, sequence.target_schema):
        return sequence.compiled()
    return None


def pin_source_result_incarnation(compiled):
    template,effects,schema,mechanics=compiled
    pinned=tuple({**effect,'card':'$source.zone_object'} if effect.get('card')=='$source' else effect for effect in effects)
    return template,pinned,schema,mechanics


_BLOCK_RESTRICTION = r"can't be blocked (?:this turn(?: except by .+?)?|by .+? this turn)"
_SOURCE_DECLARATION_FOLLOWUP = re.compile(
    rf"(?P<subject>.+?) (?P<change>(?:gets|gains|becomes) .+?) until end of turn and (?P<rule>{_BLOCK_RESTRICTION})\.",
    re.I,
)
_SOURCE_DECLARATION_SCRY = re.compile(
    rf"(?P<subject>.+?) (?P<rule>{_BLOCK_RESTRICTION}) and (?:you )?(?P<scry>scry [1-9]\d*)\.",
    re.I,
)
_SOURCE_DECLARATION_SENTENCE = re.compile(rf"(?P<subject>.+?) (?P<rule>{_BLOCK_RESTRICTION})\.", re.I)
_DECLARATION_OPERATION = 'grant_declaration_restriction_until_end_of_turn'


def _source_declaration_clauses(body, *, card_name, allow_pronoun):
    from .closed_effect_programs import _sentence_partition

    def refers_to_source(subject):
        return (source_self_permanent_type(subject) is not None
                or bool(card_name) and SourceReferenceSpec(card_name).matches(subject))

    for pattern in (_SOURCE_DECLARATION_FOLLOWUP, _SOURCE_DECLARATION_SCRY):
        match = pattern.fullmatch(body)
        if match is None:
            continue
        subject = match['subject']
        if not refers_to_source(subject):
            if not allow_pronoun or subject.casefold() not in {'it', 'him', 'her'}:
                return None
            subject = 'This creature'
        rule = f"This creature {match['rule']}."
        if pattern is _SOURCE_DECLARATION_SCRY:
            return rule, match['scry'].capitalize() + '.', True
        return f"{subject} {match['change']} until end of turn.", rule, False
    if (parts := _sentence_partition(body)) is not None:
        match = _SOURCE_DECLARATION_SENTENCE.fullmatch(parts[-1])
        if match is not None and match['subject'].casefold() in {'it', 'him', 'her'}:
            return ' '.join(parts[:-1]), f"This creature {match['rule']}.", False
    return None


def source_declaration_sequence(body, *, card_name, compile_effect, allow_pronoun=False):
    """Keep a source blocker rule and its independently closed companion in order."""
    if "can't be blocked" not in body.casefold():
        return None
    if (clauses := _source_declaration_clauses(body, card_name=card_name, allow_pronoun=allow_pronoun)) is None:
        return None
    first, last, scry = clauses
    compiled = compile_effect(f"{first} {last}", card_name=card_name)
    if compiled[0] is None or compiled[2] is not None or len(compiled[1]) != 2:
        return None
    declaration, companion = compiled[1] if scry else reversed(compiled[1])
    if declaration.get('op') != _DECLARATION_OPERATION or declaration.get('card') not in {'$source', '$source.zone_object'}:
        return None
    if scry:
        if companion.get('op') != 'scry' or companion.get('player') != '$controller':
            return None
    elif (companion.get('op') not in {'apply_source_characteristics_until_end_of_turn', 'place_counters'}
          or companion.get('card') not in {'$source', '$source.zone_object'}):
        return None
    return pin_source_result_incarnation(compiled)


__all__ = ["source_self_contextual_effect_template"]
