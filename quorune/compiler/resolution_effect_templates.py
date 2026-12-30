from __future__ import annotations
from .fixed_hand_putback_templates import fixed_draw_hand_putback_template
from .hand_library_redraw_templates import hand_library_redraw_template
from ..random_discard import random_discard_effect_template
from .counter_resolution_effect_templates import counter_resolution_effect_template
from ..rules.targeted_greatest_mana_sacrifice import template as targeted_greatest_mana_template
from .public_quantity_mana_effects import public_quantity_mana_effect_template
from .fixed_resolution_mana import fixed_resolution_mana_effect_template
from .extra_turn_templates import fixed_extra_turn_effect_template
from .scheduled_turn_skip_templates import scheduled_turn_skip_effect_template
from .tap_state_templates import (
    restrict_controller_lands_after_fixed_effect_template,
    fixed_combat_prevention_attackers_untap_template, next_player_untap_effect_template,
    target_combat_prevention_two_untaps_template,
)
from .whole_hand_discard_templates import (
    optional_whole_hand_redraw_template, whole_hand_discard_effect_template,
    whole_hand_discard_draw_sequence_template, whole_hand_discard_public_draw_sequence,
)
from .discard_result_templates import discard_result_draw_template
from .day_night_nodes import fixed_day_night_designation_template
from .next_spell_cost_templates import next_spell_cost_reduction_template
from .hand_entry_templates import fixed_draw_then_hand_entry_template, fixed_private_hand_entry_followup_template
from .attacking_card_entry_templates import fixed_attacking_card_entry_template
from .defender_permission_templates import temporary_defender_permission_template
from .as_unblocked_templates import temporary_as_unblocked_template
from .toughness_assignment_templates import temporary_toughness_assignment_template
from .connive_templates import fixed_connive_effect_template
from .endure_templates import fixed_endure_effect_template
from .earthbend_templates import earthbend_effect_template
from .blight_templates import fixed_blight_effect_template
from .goad_templates import fixed_goad_effect_template
from .detain_templates import fixed_detain_effect_template, fixed_direct_action_prohibition_template
from .suspect_templates import suspect_effect_template
from .block_capacity_templates import temporary_block_capacity_template

from typing import Sequence

from ..attachment_references import AttachmentReferenceKind
from .affected_player_discard_templates import (
    fixed_affected_player_discard_effect_template,
    fixed_affected_player_hand_exile_effect_template,
)
from . import affected_player_discard_templates as _discard
from .affected_player_sacrifice_templates import (
    any_number_sacrifice_template, committed_sacrifice_hand_entry_template,
    counted_sacrifice_damage_template, counted_sacrifice_token_template,
    fixed_affected_player_sacrifice_effect_template, keep_by_type_template, ordered_type_sacrifice_template,
    sacrifice_discard_fallback_template, target_sacrifice_toughness_template,
)
from .fixed_attachment_templates import (
    created_token_attachment_effect_template,
    fixed_source_attachment_effect_template,
    targeted_equipment_attachment_template,
)
from .fixed_control_templates import (
    fixed_control_effect_template, fixed_control_set_effect_template, permanent_control_exchange_template,
    fixed_two_controller_creature_transfer_template,
)
from .recipient_control_templates import recipient_control_effect_template
from .owner_control_templates import owner_control_effect_template
from .linked_exile_return_templates import linked_exile_return_effect_template
from .conditional_exile_templates import conditional_source_exile_template
from .amass_templates import fixed_amass_effect_template
from .bolster_templates import fixed_bolster_effect_template
from .counter_placement_templates import (
    fixed_player_counter_placement_effect_template,
    support_counter_placement_effect_template,
)
from .counter_removal_templates import (
    all_counter_removal_effect_template, all_opponent_counter_removal_template, all_permanent_counters_then_token_exile_template,
    fixed_counter_removal_effect_template,
)
from .counter_templates import (
    other_controller_ability_counter_effect_template, spell_targeting_counter_effect_template,
    targeted_counter_effect_template, targeted_controller_payment_template,
)
from .creature_power_damage_templates import (
    fixed_creature_power_damage_effect_template,
)
from .damage_templates import fixed_damage_effect_template
from .destruction_templates import destruction_effect_template
from .exile_templates import stack_spell_exile_template, targeted_exile_effect_template
from .fixed_target_effect_sequences import (
    fixed_source_characteristics_effect_template,
    fixed_target_characteristics_effect_template,
    fixed_target_effect_sequence_template,
    fixed_target_zone_object_keyword_sequence_template,
)
from .fixed_homogeneous_target_sets import (
    fixed_homogeneous_target_set_effect_template,
)
from .owner_library_position_templates import owner_library_position_template
from .keep_three_sacrifice_templates import keep_three_permanents_spell_template
from .fixed_owner_zone_move_templates import (
    fixed_owner_zone_move_effect_template,
)
from .fixed_source_effect_sequences import (
    fixed_source_effect_sequence_template,
)
from .fixed_counter_controller_effect_sequences import (
    fixed_counter_controller_effect_sequence_template,
)
from .proliferate_templates import single_proliferate_effect_template
from .reanimation_templates import fixed_target_reanimation_effect_template, fixed_target_reanimation_mana_value_loss_template
from .reanimation_entry_counter_templates import (
    fixed_reanimation_entry_counter_template,
    fixed_reanimation_keyword_counter_choice_template,
)
from .reanimation_followup_templates import fixed_reanimation_entry_subtype_template, fixed_reanimation_followup_template
from .public_zone_move_templates import public_zone_move_effect_template
from .return_to_hand_templates import (
    targeted_own_graveyard_return_to_hand_effect_template,
    targeted_public_graveyard_return_to_hand_effect_template,
    targeted_return_to_hand_effect_template,
)
from .self_counter_keyword_actions import (
    fixed_self_counter_keyword_action_template,
)
from .temporary_declaration_templates import (
    temporary_declaration_restriction_effect_template,
)
from .temporary_target_interactions import temporary_target_interaction_effect_template
from .source_keyword_choices import source_keyword_choice_template, target_keyword_choice_template
from .source_protection_choices import source_protection_choice_template
from .source_fixed_protection import each_color_protection_template, source_fixed_protection_template
from .fixed_target_color import fixed_target_color_template




_LAZY_IMPORTS__SOURCE_CONTEXT_RESOLUTION_TEMPLATE = None
_LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE = None
_LAZY_IMPORTS__SOURCE_REFERENCE_RESOLUTION_TEMPLATE = None
_LAZY_IMPORTS__REFERENCED_RESOLUTION_TEMPLATE = None
_LAZY_IMPORTS__TYPED_ZONE_AND_ACTION_EFFECT = None

def _attachment_or_zone_result(
    text: str,
    card_name: str,
    source_is_permanent: bool | None,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> CompiledEffectTemplate | None:
    from .attached_destruction import attached_destruction_template
    from .exile_templates import attached_exile_effect_template
    from .fixed_resolution_characteristics import (
        fixed_attached_keyword_effect_template, fixed_attached_stat_effect_template,
    )
    from .source_keyword_choices import attached_stat_choice_template

    attached_characteristic = (
        attached_stat_choice_template(text, source_attachment_relation=source_attachment_relation)
        or fixed_attached_stat_effect_template(text, source_attachment_relation=source_attachment_relation)
        or fixed_attached_keyword_effect_template(text, source_attachment_relation=source_attachment_relation)
    )
    if attached_characteristic is not None:
        return attached_characteristic
    if source_attachment_relation is AttachmentReferenceKind.EQUIPPED:
        from ..native_rules import native
        native_equipped_creature_phase_out_text = native.native_equipped_creature_phase_out_text

        if native_equipped_creature_phase_out_text(text):
            from ..phasing_model import PHASE_OUT_MECHANIC, equipped_creature_phase_out_effect

            return ("fixed-equipped-creature-phase-out-v1", (equipped_creature_phase_out_effect(),),
                    None, (PHASE_OUT_MECHANIC,))
    if text.strip().casefold().removesuffix(".") == (
        "gain control of target equipment, then create a 0/0 black phyrexian germ "
        "creature token and attach that equipment to it"
    ):
        from .fixed_attachment_templates import controlled_equipment_creation

        return controlled_equipment_creation()
    created_attachment = created_token_attachment_effect_template(
        text, source_attachment_relation=source_attachment_relation,
    )
    if created_attachment is not None:
        return created_attachment
    targeted_equipment = targeted_equipment_attachment_template(
        text, card_name=card_name, source_is_permanent=source_is_permanent,
    )
    if targeted_equipment is not None:
        return targeted_equipment
    template = (
        attached_exile_effect_template(text, source_attachment_relation=source_attachment_relation)
        or attached_destruction_template(text, source_attachment_relation=source_attachment_relation)
        or fixed_source_attachment_effect_template(text, source_attachment_relation=source_attachment_relation)
        or fixed_owner_zone_move_effect_template(
            text,
            card_name=card_name,
            source_is_permanent=source_is_permanent,
            source_attachment_relation=source_attachment_relation,
        )
        or fixed_creature_power_damage_effect_template(
            text,
            card_name=card_name,
            source_attachment_relation=source_attachment_relation,
        )
    )
    return template.compiled() if template is not None else None


from .creature_subtype_set_templates import creature_subtype_set_template
from .effect_template_result import CompiledEffectTemplate


def _budgeted_hand_graveyard_cast(text):
    normalized = " ".join(text.casefold().split()).replace("’", "'")
    if normalized != (
        "you may cast up to two instant and/or sorcery spells with total mana value 6 or less "
        "from your graveyard and/or hand without paying their mana costs. "
        "if those spells would be put into your graveyard, exile them instead."
    ):
        return None
    from ..resolving_cast_budget_model import MECHANIC, effect

    return "two-spell-six-value-hand-graveyard-cast-v1", (effect(),), None, (MECHANIC,)


def _other_controller_spell_counter_effect_template(text, *, source_is_permanent=None):
    from types import SimpleNamespace
    from . import regex_working_set as re
    from ..stack_counter import other_controller_spell_counter_schema
    del source_is_permanent
    if re.fullmatch(r"Counter target spell you don['\u2019]t control\.?", text.strip(), re.I) is None:
        return None
    result = (
        "counter-target-opponent-spell-v1",
        ({"op": "counter_stack_target", "stack": "$target.0"},),
        other_controller_spell_counter_schema(),
        ("counter", "cr-115-targets"),
    )
    return SimpleNamespace(compiled=lambda: result)


def _counter_opponent_spells_effect_template(text, *, source_is_permanent=None):
    from types import SimpleNamespace
    from . import regex_working_set as re
    from ..stack_counter import COUNTER_OPPONENT_SPELLS_OPERATION
    del source_is_permanent
    if re.fullmatch(r"Counter each spell you don['\u2019]t control\.?", text.strip(), re.I) is None:
        return None
    result = (
        "counter-each-opponent-spell-v1",
        ({"op": COUNTER_OPPONENT_SPELLS_OPERATION, "schema_version": 1, "player": "$controller"},),
        None,
        ("counter",),
    )
    return SimpleNamespace(compiled=lambda: result)


_DIRECT_RESOLUTION_EFFECT_COMPILERS = (
    fixed_draw_hand_putback_template,
    hand_library_redraw_template,
    fixed_reanimation_entry_subtype_template,
    fixed_reanimation_followup_template,
    fixed_reanimation_keyword_counter_choice_template,
    fixed_reanimation_entry_counter_template,
    fixed_target_reanimation_mana_value_loss_template, fixed_target_reanimation_effect_template, public_zone_move_effect_template, temporary_target_interaction_effect_template,
    destruction_effect_template,
    targeted_exile_effect_template,
    targeted_return_to_hand_effect_template,
    targeted_own_graveyard_return_to_hand_effect_template,
    targeted_public_graveyard_return_to_hand_effect_template,
    other_controller_ability_counter_effect_template,
    _other_controller_spell_counter_effect_template,
    _counter_opponent_spells_effect_template,
    targeted_counter_effect_template,
    spell_targeting_counter_effect_template,
    targeted_controller_payment_template,
)


def _single_stack_target_change_template(text, *, source_is_permanent):
    from . import regex_working_set as re
    from ..stack_target_change_model import SingleStackTargetChangeSpec

    if source_is_permanent is not False:
        return None
    match = re.fullmatch(
        r"Change the target of target spell(?P<ability> or ability)? with a single target\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    spec = SingleStackTargetChangeSpec(bool(match["ability"]))
    return "mandatory-single-stack-target-change-v1", spec.effects, spec.target_schema, ("cr-115-targets",)


def _stack_target_change_mana_value_loss_template(text, *, source_is_permanent):
    from . import regex_working_set as re
    from ..stack_target_change_model import SingleStackTargetChangeSpec, stack_target_change_with_mana_value_loss_effects

    if source_is_permanent is not False or re.fullmatch(
        r"Change the target of target spell with a single target\. "
        r"You lose life equal to that spell['’]s mana value\.?",
        " ".join(text.split()), re.I,
    ) is None:
        return None
    return ("mandatory-stack-target-change-mana-value-loss-v1", stack_target_change_with_mana_value_loss_effects(),
            SingleStackTargetChangeSpec(False).target_schema, ("cr-115-targets",))


def _optional_stack_target_change_template(text, *, source_is_permanent):
    from . import regex_working_set as re
    from ..native_rules import native
    from ..stack_target_change_model import OptionalStackTargetChangeSpec, optional_instant_sorcery_retarget_and_copy

    if source_is_permanent is not False:
        return None
    if native.OutcomeTemplates.instant_sorcery_retarget_and_copy_text(text):
        effects, target_schema, mechanics = optional_instant_sorcery_retarget_and_copy()
        return "optional-instant-sorcery-retarget-and-copy-v1", effects, target_schema, mechanics
    match = re.fullmatch(
        r"You may choose new targets for target spell(?P<ability> or ability)?\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    spec = OptionalStackTargetChangeSpec(bool(match["ability"]))
    return "optional-stack-target-change-v1", spec.effects, spec.target_schema, ("cr-115-targets",)


def _stack_spell_control_template(text, *, source_is_permanent):
    from . import regex_working_set as re
    from ..stack_target_change_model import StackSpellControlSpec

    if source_is_permanent is not False:
        return None
    normalized = " ".join(text.strip().split())
    match = re.fullmatch(
        r"Gain control of target (?P<noncreature>noncreature )?spell\. You may choose new targets for it\.?"
        r"(?: \((?P<reminder>[^()]+)\))?",
        normalized, re.I,
    )
    if match is None:
        return None
    noncreature = bool(match["noncreature"])
    expected = ("If that spell is an artifact, enchantment, or planeswalker, the permanent enters under your control."
                if noncreature else "If that spell becomes a permanent, it enters under your control.")
    if match["reminder"] is not None and match["reminder"].casefold() != expected.casefold():
        return None
    spec = StackSpellControlSpec(noncreature)
    return "stack-spell-control-and-optional-targets-v1", spec.effects, spec.target_schema, ("cr-115-targets",)


def _stack_target_change_payment_template(text, *, source_is_permanent):
    from . import regex_working_set as re
    from ..stack_target_change_model import SingleStackTargetChangeSpec, stack_target_change_payment_effect

    if source_is_permanent is not False or re.fullmatch(
        r"Change the target of target spell with a single target unless that spell['’]s controller pays \{2\}\.?",
        text.strip(), re.I,
    ) is None:
        return None
    return ("stack-target-change-controller-payment-v1", (stack_target_change_payment_effect(),),
            SingleStackTargetChangeSpec(False).target_schema, ("cr-115-targets",))


def _forced_block_status_template(text: str) -> CompiledEffectTemplate | None:
    from . import regex_working_set as re
    from ..delayed_object_model import forced_block_status_effect, forced_block_status_target_schema

    if re.fullmatch(
        r"Target unblocked attacking creature becomes blocked[.]?"
        r"(?: \(This (?:spell|ability) works on creatures that can['’]t be blocked\.\))?",
        " ".join(text.strip().split()), re.I,
    ) is None:
        return None
    return ("fixed-attacker-becomes-blocked-v1", (forced_block_status_effect(),),
            forced_block_status_target_schema(), ("cr-115-targets",))


def _turn_damage_resolution_template(text, *, card_name, source_is_permanent):
    from .damage_permission_templates import turn_damage_prevention_template, turn_received_damage_watch_template
    from .eot_subtype_combat_damage_templates import eot_subtype_combat_damage_template
    from ..rules.combat_damage_controller_reflection import reflection_template

    return (
        reflection_template(text, source_is_permanent=source_is_permanent)
        or eot_subtype_combat_damage_template(text, source_is_permanent=source_is_permanent)
        or turn_received_damage_watch_template(text, source_is_permanent=source_is_permanent)
        or turn_damage_prevention_template(text, card_name=card_name, source_is_permanent=source_is_permanent)
    )


def _source_context_lazy_imports():
    global _LAZY_IMPORTS__SOURCE_CONTEXT_RESOLUTION_TEMPLATE
    if _LAZY_IMPORTS__SOURCE_CONTEXT_RESOLUTION_TEMPLATE is None:
        from .exile_distributed_copy import exile_distributed_copy_template
        from .coin_stack_control import coin_stack_control_template
        from .source_sacrifice_templates import fixed_source_sacrifice_template
        from ..rules.attachment_reassignment import attachment_reassignment_template
        from .hand_entry_collection_templates import private_hand_collection_template
        from ..rules.cast_history_token_copy import template as cast_history_token_copy_template
        from ..rules.squirrel_token_copy import template as squirrel_token_copy_template
        from ..rules.hand_graveyard_land_entry import template as hand_graveyard_land_template
        from .die_roll_draw_templates import controller_hand_count_draw_and_size_template
        from .monarch_exile import monarch_exile_pair
        from ..rules.graveyard_exchange_model import graveyard_exchange_effects
        from ..linked_exile_return_model import LINKED_EXILE_RETURN_MECHANIC
        _LAZY_IMPORTS__SOURCE_CONTEXT_RESOLUTION_TEMPLATE = (exile_distributed_copy_template, coin_stack_control_template, fixed_source_sacrifice_template, attachment_reassignment_template, private_hand_collection_template, cast_history_token_copy_template, squirrel_token_copy_template, hand_graveyard_land_template, controller_hand_count_draw_and_size_template, monarch_exile_pair, graveyard_exchange_effects, LINKED_EXILE_RETURN_MECHANIC)
    return _LAZY_IMPORTS__SOURCE_CONTEXT_RESOLUTION_TEMPLATE


def _source_context_followup_template(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None,
    source_card_types: Sequence[str],
    private_hand_collection_template,
    cast_history_token_copy_template,
    squirrel_token_copy_template,
    hand_graveyard_land_template,
    controller_hand_count_draw_and_size_template,
    monarch_exile_pair,
    graveyard_exchange_effects,
    LINKED_EXILE_RETURN_MECHANIC,
) -> CompiledEffectTemplate | None:
    collection = private_hand_collection_template(text)
    if collection is not None:
        return collection

    if cast_history_copy := cast_history_token_copy_template(text):
        return cast_history_copy

    if squirrel_copy := squirrel_token_copy_template(text):
        return squirrel_copy
    if hand_graveyard_entry := hand_graveyard_land_template(text):return hand_graveyard_entry
    hand_entry=(fixed_attacking_card_entry_template(text) or fixed_private_hand_entry_followup_template(text)
        or fixed_draw_then_hand_entry_template(text))
    if hand_entry is not None:return hand_entry
    next_cost=next_spell_cost_reduction_template(text,source_name=card_name,source_is_permanent=source_is_permanent)
    if next_cost is not None:return next_cost
    designation = fixed_day_night_designation_template(text)
    if designation is not None:return designation
    discard = (optional_whole_hand_redraw_template(text, source_name=card_name) or discard_result_draw_template(text)
               or random_discard_effect_template(text) or whole_hand_discard_effect_template(text)
               or whole_hand_discard_draw_sequence_template(text) or whole_hand_discard_public_draw_sequence(text, source_name=card_name))
    if discard is not None:
        return discard

    if hand_count := controller_hand_count_draw_and_size_template(text):
        return hand_count
    mana = fixed_resolution_mana_effect_template(text) or public_quantity_mana_effect_template(text, source_name=card_name)
    if mana is not None:
        return mana
    recipient=owner_control_effect_template(text) or recipient_control_effect_template(text,card_name=card_name,source_is_permanent=source_is_permanent)
    if recipient is not None:return recipient
    exchange = permanent_control_exchange_template(
        text, source_is_permanent=source_is_permanent, source_card_types=tuple(source_card_types),
    )
    if exchange is not None:
        return exchange
    if transfer := fixed_two_controller_creature_transfer_template(text):
        return transfer
    control = fixed_control_effect_template(
        text, card_name=card_name, source_is_permanent=source_is_permanent,
        source_card_types=tuple(source_card_types),
    ) or fixed_control_set_effect_template(text)
    if control is not None:
        return control.compiled()
    if source_is_permanent and text.strip().casefold() == (
        "exile target creature an opponent controls until an opponent becomes the monarch."
    ):
        return monarch_exile_pair()
    conditional=conditional_source_exile_template(text,card_name=card_name,source_is_permanent=source_is_permanent)
    if conditional is not None:return conditional.compiled()

    if source_is_permanent is False and " ".join(text.split()).casefold() == (
        "each player exiles all creature cards from their graveyard, then sacrifices all creatures "
        "they control, then puts all cards they exiled this way onto the battlefield."
    ):
        return ("graveyard-exile-sacrifice-return-v1", graveyard_exchange_effects(), None,
                (LINKED_EXILE_RETURN_MECHANIC,))
    return linked_exile_return_effect_template(text, card_name=card_name, source_is_permanent=source_is_permanent)


def _source_context_preamble_template(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None,
    exile_distributed_copy_template,
    coin_stack_control_template,
) -> CompiledEffectTemplate | None:
    if source_is_permanent is False and (distributed_copy := exile_distributed_copy_template(text)):
        return distributed_copy
    if source_is_permanent is False:
        from .per_player_query_life import corrupted_opponent_poison_threshold_life_template

        if corrupted_loss := corrupted_opponent_poison_threshold_life_template(text):
            return corrupted_loss
    if source_is_permanent:
        from ..rules.source_power_self_counters import self_power_counters_template

        if self_power := self_power_counters_template(text, source_is_permanent=source_is_permanent):
            return self_power
        from ..rules.opponent_damage_target import opponent_damage_target_template

        opposing_damage = opponent_damage_target_template(
            text, card_name=card_name, source_is_permanent=source_is_permanent,
        )
        if opposing_damage is not None:
            return opposing_damage
    forced = _forced_block_status_template(text)
    if forced is not None:
        return forced
    return (
        _single_stack_target_change_template(text, source_is_permanent=source_is_permanent)
        or _stack_target_change_mana_value_loss_template(text, source_is_permanent=source_is_permanent)
        or _optional_stack_target_change_template(text, source_is_permanent=source_is_permanent)
        or coin_stack_control_template(text, source_is_permanent=source_is_permanent)
        or _stack_spell_control_template(text, source_is_permanent=source_is_permanent)
        or _stack_target_change_payment_template(text, source_is_permanent=source_is_permanent)
        or stack_spell_exile_template(text, source_is_permanent=source_is_permanent)
    )


def _source_context_resolution_template(
    text: str, *, card_name: str, source_is_permanent: bool | None,
    source_card_types: Sequence[str],
) -> CompiledEffectTemplate | None:
    (
        exile_distributed_copy_template,
        coin_stack_control_template,
        fixed_source_sacrifice_template,
        attachment_reassignment_template,
        private_hand_collection_template,
        cast_history_token_copy_template,
        squirrel_token_copy_template,
        hand_graveyard_land_template,
        controller_hand_count_draw_and_size_template,
        monarch_exile_pair,
        graveyard_exchange_effects,
        LINKED_EXILE_RETURN_MECHANIC,
    ) = _source_context_lazy_imports()

    preamble = _source_context_preamble_template(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
        exile_distributed_copy_template=exile_distributed_copy_template,
        coin_stack_control_template=coin_stack_control_template,
    )
    if preamble is not None:
        return preamble
    turn_damage = _turn_damage_resolution_template(text, card_name=card_name, source_is_permanent=source_is_permanent)
    if turn_damage is not None:return turn_damage
    sacrifice = fixed_source_sacrifice_template(text, source_name=card_name,
        source_is_permanent=source_is_permanent)
    if sacrifice is not None:return sacrifice
    color = fixed_target_color_template(text)
    if color is not None:
        return color
    detain = fixed_detain_effect_template(text)
    if detain is not None:
        return detain
    action_prohibition = fixed_direct_action_prohibition_template(text)
    if action_prohibition is not None:
        return action_prohibition
    goad = fixed_goad_effect_template(text)
    if goad is not None:return goad

    if reassignment := attachment_reassignment_template(text):
        return reassignment
    connive = fixed_connive_effect_template(text, source_name=card_name, source_is_permanent=source_is_permanent)
    if connive is not None:return connive
    endure = fixed_endure_effect_template(text, source_name=card_name, source_is_permanent=source_is_permanent)
    if endure is not None:
        return endure
    if "earthbend" in text.casefold():
        earthbend = earthbend_effect_template(text, source_name=card_name)
        if earthbend is not None:
            return earthbend
    blight = fixed_blight_effect_template(text)
    if blight is not None:
        return blight
    turn_result = fixed_extra_turn_effect_template(text)
    if turn_result is not None:
        return turn_result
    scheduled_skip = scheduled_turn_skip_effect_template(text)
    if scheduled_skip is not None:
        return scheduled_skip
    from ..rules.target_spell_counter_protection import target_spell_counter_protection_template

    target_uncounterable = target_spell_counter_protection_template(text)
    if target_uncounterable is not None:
        return target_uncounterable
    untap_restriction = next_player_untap_effect_template(text)
    if untap_restriction is not None:
        return untap_restriction
    capacity = temporary_block_capacity_template(text, source_name=card_name,
        source_is_permanent=source_is_permanent, source_card_types=source_card_types)
    if capacity is not None:return capacity
    toughness=temporary_toughness_assignment_template(text)
    if toughness is not None:return toughness
    as_unblocked=temporary_as_unblocked_template(text,source_name=card_name,source_is_permanent=source_is_permanent,source_card_types=source_card_types)
    if as_unblocked is not None:return as_unblocked
    permission=temporary_defender_permission_template(text,source_name=card_name,source_is_permanent=source_is_permanent,source_card_types=tuple(source_card_types))
    if permission is not None:return permission
    return _source_context_followup_template(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
        source_card_types=source_card_types,
        private_hand_collection_template=private_hand_collection_template,
        cast_history_token_copy_template=cast_history_token_copy_template,
        squirrel_token_copy_template=squirrel_token_copy_template,
        hand_graveyard_land_template=hand_graveyard_land_template,
        controller_hand_count_draw_and_size_template=controller_hand_count_draw_and_size_template,
        monarch_exile_pair=monarch_exile_pair,
        graveyard_exchange_effects=graveyard_exchange_effects,
        LINKED_EXILE_RETURN_MECHANIC=LINKED_EXILE_RETURN_MECHANIC,
    )


def _source_independent_resolution_template(text: str) -> CompiledEffectTemplate | None:
    global _LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE
    if _LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE is None:
        from .direct_target import direct_permanent_target_spec
        from .ring_templates import fixed_ring_legendary_color_search_template
        from .permanent_protection_life import permanent_protection_then_life_template
        from .event_outcome_templates import fixed_target_player_loss_template
        from .main_phase_combat_templates import main_phase_combat_template
        from .apnap_library_reveals import apnap_library_reveal_round_template
        from .airbend_templates import (
            airbend_and_cast_restriction_template, airbend_modal_controlled_creature_template, airbend_nonland_draw_template,
        )
        from .library_search_templates import private_search_random_discard_effect_template
        from .player_life_exchange import player_life_exchange_template
        from .post_exchange_token import post_exchange_token_spell_template
        from .created_token_fights import created_token_fight_template
        from .temporary_self_copy_templates import temporary_copy_subject_template, temporary_creature_copy_set_template
        from .persistent_public_copy import persistent_public_copy_template
        from .entry_designation_templates import source_linked_designation_target_template
        from .bounded_hand_cast_templates import bounded_hand_cast_template
        from .subtype_transform_templates import fixed_subtype_transform_effect_template
        from .target_land_type_templates import fixed_target_land_type_template, target_land_type_choice_template
        from .graveyard_recycling_templates import graveyard_recycling_template
        from .search_allocation_templates import search_allocation_template
        from .conditional_search_templates import conditional_search_effect_template
        from .graveyard_copy_cast_templates import graveyard_copy_cast_template
        from . import targeted_graveyard_cast_templates as _targeted_graveyard_cast_templates
        from .reanimation_entry_counter_templates import conditional_reanimation_entry_counter_template
        from .conditional_target_preparation import fixed_target_color_result_template
        from . import fixed_top_order_templates as _fixed_top_order_templates
        from .temporary_player_rule_templates import temporary_player_rule_template
        from . import random_graveyard_returns as _random_graveyard_returns
        from .manifest_templates import manifest_effect_template
        from .cloak_templates import cloak_effect_template
        _LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE = (direct_permanent_target_spec, fixed_ring_legendary_color_search_template, permanent_protection_then_life_template, fixed_target_player_loss_template, main_phase_combat_template, apnap_library_reveal_round_template, airbend_and_cast_restriction_template, airbend_modal_controlled_creature_template, airbend_nonland_draw_template, private_search_random_discard_effect_template, player_life_exchange_template, post_exchange_token_spell_template, created_token_fight_template, temporary_copy_subject_template, temporary_creature_copy_set_template, persistent_public_copy_template, source_linked_designation_target_template, bounded_hand_cast_template, fixed_subtype_transform_effect_template, fixed_target_land_type_template, target_land_type_choice_template, graveyard_recycling_template, search_allocation_template, conditional_search_effect_template, graveyard_copy_cast_template, _targeted_graveyard_cast_templates, conditional_reanimation_entry_counter_template, fixed_target_color_result_template, _fixed_top_order_templates, temporary_player_rule_template, _random_graveyard_returns, manifest_effect_template, cloak_effect_template)
    (direct_permanent_target_spec, fixed_ring_legendary_color_search_template, permanent_protection_then_life_template, fixed_target_player_loss_template, main_phase_combat_template, apnap_library_reveal_round_template, airbend_and_cast_restriction_template, airbend_modal_controlled_creature_template, airbend_nonland_draw_template, private_search_random_discard_effect_template, player_life_exchange_template, post_exchange_token_spell_template, created_token_fight_template, temporary_copy_subject_template, temporary_creature_copy_set_template, persistent_public_copy_template, source_linked_designation_target_template, bounded_hand_cast_template, fixed_subtype_transform_effect_template, fixed_target_land_type_template, target_land_type_choice_template, graveyard_recycling_template, search_allocation_template, conditional_search_effect_template, graveyard_copy_cast_template, _targeted_graveyard_cast_templates, conditional_reanimation_entry_counter_template, fixed_target_color_result_template, _fixed_top_order_templates, temporary_player_rule_template, _random_graveyard_returns, manifest_effect_template, cloak_effect_template) = _LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE
    from .untargeted_untap_templates import fixed_land_untap_choice_template

    clause = " ".join(text.casefold().split()).removesuffix(".")
    for subject in ("target creature", "target permanent"):
        passive = clause == f"all damage dealt to {subject} is healed"
        if passive or clause == f"heal all damage dealt to {subject}":
            spec = direct_permanent_target_spec(subject)
            if spec is None:
                return None
            return ("fixed-target-heal-v1", ({"op": "heal", "target": "$target.0",
                                               "passive": passive},),
                    spec.to_target_schema(), ("cr-115-targets", "heal"))

    if ring_search := fixed_ring_legendary_color_search_template(text):
        return ring_search
    from .crew_nodes import self_vehicle_animation_template, targeted_vehicle_animation_template

    if self_animation := self_vehicle_animation_template(text):
        return self_animation
    if vehicle_animation := targeted_vehicle_animation_template(text):
        return vehicle_animation

    if protection := permanent_protection_then_life_template(text):
        return protection
    """Retain the precedence of leaves that do not inspect source context."""

    if lost_game := fixed_target_player_loss_template(text):
        return lost_game

    if extra_combat := main_phase_combat_template(text):
        return extra_combat

    if closed := (private_search_random_discard_effect_template(text)
                  or apnap_library_reveal_round_template(text)
                  or airbend_and_cast_restriction_template(text)
                  or airbend_nonland_draw_template(text)
                  or airbend_modal_controlled_creature_template(text)
                  or creature_subtype_set_template(text)
                  or post_exchange_token_spell_template(text)
                  or created_token_fight_template(text)
                  or player_life_exchange_template(text)
                  or all_permanent_counters_then_token_exile_template(text)
                  or all_opponent_counter_removal_template(text)
                  or fixed_combat_prevention_attackers_untap_template(text)
                  or restrict_controller_lands_after_fixed_effect_template(text)
                  or target_combat_prevention_two_untaps_template(text)):
        return closed

    if copy := (temporary_creature_copy_set_template(text) or temporary_copy_subject_template(text)
                or persistent_public_copy_template(text)):
        return copy
    if greatest_power := _greatest_power_target_template(text):
        return greatest_power
    if linked_target := source_linked_designation_target_template(text):
        return linked_target
    hand_cast = bounded_hand_cast_template(text)
    if hand_cast is not None:return hand_cast.compiled()
    transform = fixed_subtype_transform_effect_template(text)
    if transform is not None:return transform
    fixed = fixed_target_land_type_template(text)
    if fixed is not None:
        return fixed
    choice = target_land_type_choice_template(text)
    if choice is not None:return choice
    recycling = graveyard_recycling_template(text)
    if recycling is not None:return recycling.compiled()
    from ..semantic_runtime.random_hand_look import random_hand_look_delayed_draw_template
    random_hand = random_hand_look_delayed_draw_template(text)
    if random_hand is not None:return random_hand
    from ..semantic_runtime.turn_graveyard_loss import turn_graveyard_loss_template
    gy_loss = turn_graveyard_loss_template(text)
    if gy_loss is not None:return gy_loss
    from ..semantic_runtime.goad_draw_mana import goad_draw_add_red_template
    goad_red = goad_draw_add_red_template(text)
    if goad_red is not None:return goad_red
    from ..semantic_runtime.target_become_prepared import target_become_prepared_template
    prep = target_become_prepared_template(text)
    if prep is not None:return prep
    from ..semantic_runtime.multi_zone_artifact_copy import multi_zone_artifact_copy_template
    mz_copy = multi_zone_artifact_copy_template(text)
    if mz_copy is not None:return mz_copy
    allocation = search_allocation_template(text)
    if allocation is not None:return allocation
    conditional_search=conditional_search_effect_template(text,source_name='This source')
    if conditional_search is not None:return conditional_search


    if (target_color_result := fixed_target_color_result_template(text)) is not None:
        return target_color_result
    if (conditional_return := conditional_reanimation_entry_counter_template(text)) is not None:
        return conditional_return
    if (copy_cast := graveyard_copy_cast_template(text)) is not None:
        return copy_cast
    if (graveyard_cast := _targeted_graveyard_cast_templates.targeted_graveyard_cast_template(text)) is not None:
        return graveyard_cast
    untap = fixed_land_untap_choice_template(text)
    if untap is not None:return untap
    top_order=_fixed_top_order_templates.fixed_top_order_template(text)
    if top_order is not None:return top_order
    cast_restriction=temporary_player_rule_template(text)
    if cast_restriction is not None:return cast_restriction
    random_return=(
        _random_graveyard_returns.random_graveyard_return_template(text)
        or _random_graveyard_returns.random_graveyard_exile_cast_template(text)
    )
    if random_return is not None:return random_return
    manifest = manifest_effect_template(text) or cloak_effect_template(text)
    if manifest is not None:
        return manifest
    return None


def _distinct_sacrifice_template(text: str) -> CompiledEffectTemplate | None:
    from ..rules.distinct_sacrifices import DISTINCT_SACRIFICE_FIELD, DISTINCT_SACRIFICE_ROLES

    material = " ".join(text.split()).casefold().removesuffix(".")
    sacrifice = "sacrifice a creature, an artifact, and a land"
    if material not in {sacrifice, "discard a card and " + sacrifice}:
        return None
    before = None
    mechanics = ("sacrifice",)
    if material != sacrifice:
        _, effects, _, discard_mechanics = _discard.standalone_controller_discard_effect_template("Discard a card.")
        before, = effects
        mechanics = (*discard_mechanics, *mechanics)
    effect = {"op": "choose_objects", "player": "$controller",
              DISTINCT_SACRIFICE_FIELD: {"schema_version": 1, "roles": list(DISTINCT_SACRIFICE_ROLES), "before": before}}
    return "distinct-permanent-sacrifices-v1", (effect,), None, mechanics


def _opponent_greatest_power_destruction_template(text: str) -> CompiledEffectTemplate | None:
    printed = (
        "for each opponent, choose a creature with the greatest power among creatures "
        "that player controls. destroy those creatures."
    )
    if " ".join(text.casefold().split()) != printed:
        return None
    from ..rules.opponent_greatest_power_destruction import greatest_power_destruction_effect

    return "opponent-greatest-power-destruction-v1", (greatest_power_destruction_effect(),), None, ("destroy",)


def _opponent_greatest_power_exile_template(text: str) -> CompiledEffectTemplate | None:
    printed = "exile a creature with the greatest power among creatures target opponent controls."
    if " ".join(text.casefold().split()) != printed:
        return None
    from ..rules.opponent_greatest_power_exile import greatest_power_exile_effect, greatest_power_exile_target_schema

    return (
        "opponent-greatest-power-exile-v1", (greatest_power_exile_effect(),),
        greatest_power_exile_target_schema(), ("exile", "cr-115-targets"),
    )


def _affected_player_object_effect_template(text: str, *, card_name: str) -> CompiledEffectTemplate | None:
    if greatest_power_exile := _opponent_greatest_power_exile_template(text):
        return greatest_power_exile
    if distinct := _distinct_sacrifice_template(text):
        return distinct
    if destruction := _opponent_greatest_power_destruction_template(text):
        return destruction
    if 'life unless' in text.casefold():
        from .apnap_object_payment_templates import apnap_object_payment_template

        payment = apnap_object_payment_template(text)
        if payment is not None:
            return payment
    if keep_types := keep_by_type_template(text):
        return keep_types
    if ordered := ordered_type_sacrifice_template(text):
        return ordered
    if fallback := sacrifice_discard_fallback_template(text):
        return fallback
    if sacrifice_damage := counted_sacrifice_damage_template(text, card_name=card_name):
        return sacrifice_damage
    if sacrifice_entry := committed_sacrifice_hand_entry_template(text):
        return sacrifice_entry
    if arbitrary_sacrifice := any_number_sacrifice_template(text):
        return arbitrary_sacrifice
    if sacrifice_tokens := counted_sacrifice_token_template(text):
        return sacrifice_tokens
    if sacrifice_life := target_sacrifice_toughness_template(text):
        return sacrifice_life
    from .affected_player_sacrifice_templates import ordered_opponent_creature_sacrifice_template

    if ordered := ordered_opponent_creature_sacrifice_template(text):
        return ordered
    sacrifice = fixed_affected_player_sacrifice_effect_template(text)
    if sacrifice is not None:
        return sacrifice.compiled()
    controller_discard = _discard.standalone_controller_discard_effect_template(text)
    if controller_discard is not None:
        return controller_discard
    discard = fixed_affected_player_discard_effect_template(text)
    if discard is not None:
        return discard.compiled()
    return fixed_affected_player_hand_exile_effect_template(text)


def _temporary_characteristic_resolution_template(
    text: str, *, card_name: str, source_is_permanent: bool | None, source_card_types: Sequence[str],
) -> CompiledEffectTemplate | None:
    """Retain ordered source protection, keyword and source/target characteristic leaves."""
    if protection := each_color_protection_template(text):
        return protection
    protection_choice = source_protection_choice_template(text, source_is_permanent=source_is_permanent,
        source_card_types=tuple(source_card_types), source_name=card_name)
    if protection_choice is not None:
        return protection_choice
    from .untap_protection_choice_templates import untap_source_protection_choice_template

    untap_protection_choice = untap_source_protection_choice_template(
        text,
        source_is_permanent=source_is_permanent,
        source_card_types=tuple(source_card_types),
        source_name=card_name,
    )
    if untap_protection_choice is not None:
        return untap_protection_choice
    fixed_protection = source_fixed_protection_template(text, source_is_permanent=source_is_permanent,
        source_card_types=tuple(source_card_types), source_name=card_name)
    if fixed_protection is not None:
        return fixed_protection
    if "gains your choice of" in text.casefold() and (target_choice := target_keyword_choice_template(text)):
        return target_choice
    source_choice = source_keyword_choice_template(text, source_is_permanent=source_is_permanent,
        source_card_types=tuple(source_card_types), source_name=card_name)
    if source_choice is not None:
        return source_choice.compiled()
    fixed_source_characteristics = (
        fixed_source_characteristics_effect_template(
            text,
            source_is_permanent=source_is_permanent,
            source_card_types=tuple(source_card_types), source_name=card_name,
        )
    )
    if fixed_source_characteristics is not None:
        return fixed_source_characteristics.compiled()
    fixed_target_characteristics = (
        fixed_target_characteristics_effect_template(text)
    )
    if fixed_target_characteristics is not None:
        return fixed_target_characteristics.compiled()
    return None


def _fixed_phase_out_template(text, *, card_name, source_is_permanent):
    from . import regex_working_set as re
    from ..phasing_model import PHASE_OUT_MECHANIC, phase_out_effect
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from .direct_target import direct_permanent_target_spec

    normalized = " ".join(text.split())
    if normalized.casefold().rstrip(".") == "each creature target player controls phases out":
        from ..phasing_model import target_player_creature_phase_out_effect, target_player_creature_phase_out_schema

        return ("fixed-target-player-creatures-phase-out-v1", (target_player_creature_phase_out_effect(),),
                target_player_creature_phase_out_schema(), (PHASE_OUT_MECHANIC, "cr-115-targets"))
    if (source_is_permanent is False
            and normalized.casefold() == "put a +1/+1 counter on target creature. it phases out."):
        from ..rules.occurrence_object_results import counter_then_phase_out_effects

        target = direct_permanent_target_spec("target creature")
        return ("fixed-target-counter-then-phase-out-v1", counter_then_phase_out_effects(),
                target.to_target_schema(), ("cr-122-counters", "cr-115-targets", PHASE_OUT_MECHANIC))
    if source_is_permanent is True:
        source_pat = SourceReferenceSpec(card_name).regex_pattern
        if re.fullmatch(
            rf"Untap target creature you control\. It phases out until "
            rf"(?:this (?:artifact|creature|enchantment|permanent)|{source_pat}) leaves the battlefield\.",
            normalized, re.I,
        ):
            from ..replacement.immutable import thaw_value
            from ..rules.battlefield_phase_hold import (
                ACTIVATED_BATTLEFIELD_PHASE_HOLD_SCHEMA, BATTLEFIELD_PHASE_HOLD_MECHANIC,
                activated_battlefield_phase_hold_effects,
            )

            return ("activated-untap-phase-out-until-source-departs-v1",
                    activated_battlefield_phase_hold_effects(),
                    thaw_value(ACTIVATED_BATTLEFIELD_PHASE_HOLD_SCHEMA),
                    ("tap-and-untap", PHASE_OUT_MECHANIC, BATTLEFIELD_PHASE_HOLD_MECHANIC, "cr-115-targets"))
    match = re.fullmatch(r"(?P<subject>.+?) phases out\.?", normalized, re.I)
    if match is None:
        return None
    subject = match["subject"]
    if subject.casefold().replace("’", "'") in (
        "target permanent", "target creature", "target creature you control",
        "target creature you don't control", "target artifact, creature, or land",
    ):
        subject = subject.replace("’", "'")
        target = direct_permanent_target_spec(subject)
        if target is None:
            return None
        return ("fixed-target-phase-out-v1", (phase_out_effect(targeted=True),),
                target.to_target_schema(), (PHASE_OUT_MECHANIC, "cr-115-targets"))
    if source_is_permanent is True and (
        source_self_permanent_type(subject) is not None or SourceReferenceSpec(card_name).matches(subject)
    ):
        return ("fixed-source-phase-out-v1", (phase_out_effect(),), None, (PHASE_OUT_MECHANIC,))
    return None


def _greatest_power_target_template(text: str) -> CompiledEffectTemplate | None:
    from ..relative_power_target import GREATEST_CREATURE_POWER_PREDICATE

    printed = " ".join(text.casefold().split())
    bare_exile = "exile target creature with the greatest power among creatures on the battlefield."
    ties = " (if two or more creatures are tied for greatest power, target any one of them.)"
    alternatives = {
        bare_exile: "Exile target creature.",
        bare_exile + ties: "Exile target creature.",
        "put a +1/+1 counter on target creature you control with the greatest power.":
            "Put a +1/+1 counter on target creature you control.",
        "target creature you control with the greatest power gains flying, first strike, and lifelink until end of turn.":
            "Target creature you control gains flying, first strike, and lifelink until end of turn.",
    }
    underlying = alternatives.get(printed)
    if underlying is None:
        return None
    compiled = typed_resolution_effect_template(underlying, card_name="This source")
    if compiled is None:
        return None
    template, effects, target_schema, mechanics = compiled
    if target_schema is None:
        return None
    return (f"greatest-power-{template}", effects,
            {**target_schema, "predicate": GREATEST_CREATURE_POWER_PREDICATE}, mechanics)


def _source_reference_resolution_template(text, *, card_name, source_is_permanent, attachment):
    global _LAZY_IMPORTS__SOURCE_REFERENCE_RESOLUTION_TEMPLATE
    if _LAZY_IMPORTS__SOURCE_REFERENCE_RESOLUTION_TEMPLATE is None:
        from .controller_damage_redirection import controller_damage_redirection_template
        from ..rules.combat_prevention_draw import combat_prevention_draw_grant_template
        from .referenced_damage_templates import attachment_fixed_damage_template
        from .collective_source_damage_templates import collective_source_damage_spell_template
        from .source_directed_redirect import source_directed_redirect_template
        from ..rules.counter_marked_keep import keep_counter_effect
        from .secret_number_templates import secret_number_extremes_template
        _LAZY_IMPORTS__SOURCE_REFERENCE_RESOLUTION_TEMPLATE = (controller_damage_redirection_template, combat_prevention_draw_grant_template, attachment_fixed_damage_template, collective_source_damage_spell_template, source_directed_redirect_template, keep_counter_effect, secret_number_extremes_template)
    (controller_damage_redirection_template, combat_prevention_draw_grant_template, attachment_fixed_damage_template, collective_source_damage_spell_template, source_directed_redirect_template, keep_counter_effect, secret_number_extremes_template) = _LAZY_IMPORTS__SOURCE_REFERENCE_RESOLUTION_TEMPLATE
    from .optional_source_damage_templates import optional_source_damage_template
    from ..semantic_runtime.roll_d4_treasure_pass_right import roll_d4_treasures_pass_right_template

    if redirection := controller_damage_redirection_template(
        text, source_is_permanent=source_is_permanent, source_attachment_relation=attachment,
    ):
        return redirection
    if card_name and (purse := roll_d4_treasures_pass_right_template(text, source_name=card_name)) is not None:
        return purse
    from ..semantic_runtime.ghost_vacuum import ghost_vacuum_return_template
    if card_name and (gv := ghost_vacuum_return_template(text, source_name=card_name)) is not None:
        return gv

    combat_draw = combat_prevention_draw_grant_template(text)
    if combat_draw is not None:
        return combat_draw


    if (source_is_permanent is False and " ".join(text.casefold().split()) ==
            "each player puts a vow counter on a creature they control and sacrifices the rest. "
            "each of those creatures can't attack you or planeswalkers you control for as long as it has a vow counter on it."):
        return ("fixed-counter-marked-creature-retention-v1", (keep_counter_effect(),), None,
                ("fixed-affected-player-sacrifice", "sacrifice"))
    redirect = source_directed_redirect_template(text, source_name=card_name, source_is_permanent=source_is_permanent)
    if redirect is not None:
        return redirect
    return (
        optional_source_damage_template(text, card_name=card_name, source_is_permanent=source_is_permanent)
        or collective_source_damage_spell_template(text, card_name=card_name, source_is_permanent=source_is_permanent)
        or secret_number_extremes_template(text, card_name=card_name, source_is_permanent=source_is_permanent)
        or keep_three_permanents_spell_template(text, source_is_permanent=source_is_permanent)
        or attachment_fixed_damage_template(
            text, card_name=card_name, source_is_permanent=source_is_permanent, relation=attachment,
        )
    )


def _referenced_resolution_template(text, *, card_name, source_is_permanent, source_card_types,
                                    source_attachment_relation):
    global _LAZY_IMPORTS__REFERENCED_RESOLUTION_TEMPLATE
    if _LAZY_IMPORTS__REFERENCED_RESOLUTION_TEMPLATE is None:
        from ..rules.announced_damage_draw import template as announced_damage_draw_template
        from ..rules.attacker_cadet import activation_template as cadet_haste_template
        from ..rules.damage_discard_sacrifice import template as damage_discard_sacrifice_template
        from ..rules.dragon_attack_hand_entry import template as dragon_attack_hand_entry_template
        from ..rules.mixed_owner_library_choice import template as mixed_owner_library_template
        from ..rules.player_graveyard_selected_shuffle import template as player_graveyard_shuffle_template
        from ..rules.narset_discard_reflexive import template as narset_discard_template
        from ..rules.narset_loyalty_mana import template as narset_plus_template
        from ..rules.opponent_block_control import template as opponent_block_control_template
        from ..rules.optional_hand_plot import template as optional_hand_plot_template
        from ..rules.optional_saga_death_returns import template as optional_saga_return_template
        from ..rules.pirate_damage_control import template as pirate_damage_control_template
        from ..rules.player_turn_life_repeat import template as player_turn_life_template
        from ..rules.saga_treasure_sacrifice import template as saga_treasure_sacrifice_template
        from ..rules.shrine_reveal_entry import template as shrine_reveal_entry_template
        from ..rules.dack_fayden_helping_hand import template as dack_fayden_helping_hand_template
        from ..rules.aurora_awakener_vivid import template as aurora_awakener_vivid_template
        from ..rules.ultimatum_search import template as ultimatum_search_template
        from .mythos_keep_types import mythos_template
        from .scoped_target_colors import scoped_target_color_template
        _LAZY_IMPORTS__REFERENCED_RESOLUTION_TEMPLATE = (announced_damage_draw_template, cadet_haste_template, damage_discard_sacrifice_template, dragon_attack_hand_entry_template, mixed_owner_library_template, player_graveyard_shuffle_template, narset_discard_template, narset_plus_template, opponent_block_control_template, optional_hand_plot_template, optional_saga_return_template, pirate_damage_control_template, player_turn_life_template, saga_treasure_sacrifice_template, shrine_reveal_entry_template, dack_fayden_helping_hand_template, aurora_awakener_vivid_template, ultimatum_search_template, mythos_template, scoped_target_color_template)
    (announced_damage_draw_template, cadet_haste_template, damage_discard_sacrifice_template, dragon_attack_hand_entry_template, mixed_owner_library_template, player_graveyard_shuffle_template, narset_discard_template, narset_plus_template, opponent_block_control_template, optional_hand_plot_template, optional_saga_return_template, pirate_damage_control_template, player_turn_life_template, saga_treasure_sacrifice_template, shrine_reveal_entry_template, dack_fayden_helping_hand_template, aurora_awakener_vivid_template, ultimatum_search_template, mythos_template, scoped_target_color_template) = _LAZY_IMPORTS__REFERENCED_RESOLUTION_TEMPLATE

    referenced = (cadet_haste_template(text)
                  or (source_is_permanent is False and announced_damage_draw_template(text))
                  or (source_is_permanent and damage_discard_sacrifice_template(text, source_name=card_name))
                  or mixed_owner_library_template(text)
                  or pirate_damage_control_template(text) or player_turn_life_template(text)
                  or shrine_reveal_entry_template(text)
                  or dack_fayden_helping_hand_template(text)
                  or aurora_awakener_vivid_template(text)
                  or saga_treasure_sacrifice_template(text)
                  or optional_hand_plot_template(text) or dragon_attack_hand_entry_template(text)
                  or optional_saga_return_template(text)
                  or player_graveyard_shuffle_template(text)
                  or opponent_block_control_template(text) or mythos_template(text) or narset_plus_template(text)
                  or narset_discard_template(text) or ultimatum_search_template(text)
                  or targeted_greatest_mana_template(text) or _budgeted_hand_graveyard_cast(text)
                  or __import__("quorune.compiler.opponent_exile_greatest_mv_templates", fromlist=("opponent_exile_greatest_mv_template",)).opponent_exile_greatest_mv_template(text, source_is_permanent=source_is_permanent)
                  or __import__("quorune.compiler.reveal_hand_draw_per_match_templates", fromlist=("reveal_hand_draw_per_match_template",)).reveal_hand_draw_per_match_template(text, source_is_permanent=source_is_permanent)
                  or __import__("quorune.compiler.each_player_draw_up_to_or_gain_life_templates", fromlist=("each_player_draw_up_to_or_gain_life_template",)).each_player_draw_up_to_or_gain_life_template(text)
                  or __import__("quorune.compiler.tap_any_number_creatures_gain_life_templates", fromlist=("tap_any_number_creatures_gain_life_template",)).tap_any_number_creatures_gain_life_template(text, source_is_permanent=source_is_permanent)
                  or owner_library_position_template(text) or _source_reference_resolution_template(
                      text, card_name=card_name, source_is_permanent=source_is_permanent,
                      attachment=source_attachment_relation))
    if referenced is not None:
        return referenced

    return scoped_target_color_template(text, compile_leaf=lambda clause: typed_resolution_effect_template(
        clause, card_name=card_name, source_is_permanent=source_is_permanent, source_card_types=source_card_types,
        source_attachment_relation=source_attachment_relation,
    ))


def typed_resolution_effect_template(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None = None,
    source_card_types: Sequence[str] = (),
    source_attachment_relation: AttachmentReferenceKind | None = None,
) -> CompiledEffectTemplate | None:
    """Lower closed typed resolution-effect families."""
    if source_is_permanent is not True and "next end step" in text.casefold():
        from ..rules.combat_departure import template as combat_departure_template

        if departure := combat_departure_template(text):
            return departure.compiled()
    if source_is_permanent is False and ("gain suspend" in text or "becomes a Coward" in text
                                         or "shares a creature type with it" in text):
        from .time_travel import targeted_time_template
        if result := targeted_time_template(text, card_name):
            return result
    if text.startswith("Time travel"):
        from .time_travel import time_travel_template
        return time_travel_template(text)
    # These sentences describe one event. Sequential sentences must never
    # be collapsed into this instruction. Bind "you" only at resolution.
    result = {
        "the game is a draw.": "draw",
        "you simultaneously win and lose the game.": "controller_win_and_loss",
        "you win and lose the game simultaneously.": "controller_win_and_loss",
        "you simultaneously lose and win the game.": "controller_win_and_loss",
        "you lose and win the game simultaneously.": "controller_win_and_loss",
    }.get(text.casefold())
    if result is not None:
        return ("simultaneous-result-v1", ({"op": "simultaneous_result", "result": result},),
                None, ("cr-104-ending-the-game",))
    if source_is_permanent is False and card_name:
        from . import regex_working_set as re
        from ..rules.source_references import SourceReferenceSpec

        source_pattern = SourceReferenceSpec(card_name).regex_pattern
        if re.fullmatch(
            rf"{source_pattern} deals damage equal to the exiled card['’]s power "
            r"to each creature and each planeswalker\.?",
            text,
            re.IGNORECASE,
        ):
            from ..rules.paid_exile_creature_power import PAID_EXILE_POWER_TEMPLATE, corpse_explosion_effect

            return (PAID_EXILE_POWER_TEMPLATE, (corpse_explosion_effect(),), None, ("cr-120-damage",))
    if source_is_permanent is False and text.casefold().replace("’", "'") == (
        "tap target untapped creature you control. if you do, add an amount of {c} equal to that creature's mana value."
    ):
        return (
            "tap-target-creature-you-untapped-add-mana-value-v1",
            ({"op": "tap", "card": "$target.0", "if_tapped_add_colorless_mana_value": 1},),
            {
                "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                "types_any": ["creature"], "controller_relation": "you",
                "state_predicate": {
                    "entered_this_turn": False, "tapped": False,
                    "counter_name": None, "minimum_counter_count": None,
                },
            },
            ("tap-and-untap", "cr-115-targets"),
        )
    if source_is_permanent is False and text.casefold() in {
        "draw a card for each spell you've cast this turn from anywhere other than your hand.",
        "draw a card for each spell you’ve cast this turn from anywhere other than your hand.",
    }:
        from ..rules.nonhand_cast_draw import (
            NONHAND_CAST_DRAW_MECHANIC, NONHAND_CAST_DRAW_TEMPLATE, nonhand_cast_draw_effect,
        )

        return (
            NONHAND_CAST_DRAW_TEMPLATE,
            (nonhand_cast_draw_effect(),),
            None,
            (NONHAND_CAST_DRAW_MECHANIC, "cr-121-drawing-a-card"),
        )
    if source_is_permanent is False and text.casefold().endswith(("untap them.", "untap those creatures.")):
        from .fixed_public_characteristic_sets import controller_subtype_stat_untap_template

        equivalent = (text[:-len("untap those creatures.")] + "Untap them."
                      if text.casefold().endswith("untap those creatures.") else text)
        if untap := controller_subtype_stat_untap_template(equivalent, spell=True):
            return untap
    if source_is_permanent is False and "hexproof" in text.casefold():
        from ..native_rules import native
        TemporaryInteractionCompiler = native.TemporaryInteractionCompiler

        if TemporaryInteractionCompiler.controller_color_damage_protection_text(text):
            from ..rules.controller_color_damage_protection import MECHANICS, TEMPLATE, controller_color_damage_protection_effects

            return TEMPLATE, controller_color_damage_protection_effects(), None, MECHANICS
    if source_is_permanent is False and "revolt" in text.casefold():
        from ..native_rules import native
        DestructionCompiler = native.DestructionCompiler

        if DestructionCompiler.revolt_mana_value_destruction_text(text):
            from ..rules.revolt_destruction import TEMPLATE, revolt_destruction_effect, revolt_destruction_schema

            return TEMPLATE, (revolt_destruction_effect(),), revolt_destruction_schema(), ("destroy", "cr-115-targets")
    if source_is_permanent is False:
        from .attraction_templates import attraction_template

        if attraction := attraction_template(text):
            return attraction
        from .opponent_top_exile_templates import opponent_next_turn_top_exile_spell_template

        if exiled := opponent_next_turn_top_exile_spell_template(text):
            return exiled
    referenced = _referenced_resolution_template(
        text, card_name=card_name, source_is_permanent=source_is_permanent, source_card_types=source_card_types,
        source_attachment_relation=source_attachment_relation,
    )
    if referenced is not None:
        return referenced
    suspect = suspect_effect_template(text, source_is_permanent=source_is_permanent, source_attachment_relation=source_attachment_relation)
    if suspect is not None:
        return suspect
    return _typed_zone_and_action_effect(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
        source_card_types=source_card_types,
        source_attachment_relation=source_attachment_relation,
    )


def _typed_zone_and_action_effect(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None = None,
    source_card_types: Sequence[str] = (),
    source_attachment_relation: AttachmentReferenceKind | None = None,
) -> CompiledEffectTemplate | None:
    global _LAZY_IMPORTS__TYPED_ZONE_AND_ACTION_EFFECT
    if _LAZY_IMPORTS__TYPED_ZONE_AND_ACTION_EFFECT is None:
        from . import combat_removal_templates as _combat_removal_templates
        from .targeted_graveyard_exile_templates import targeted_graveyard_exile_template
        from .graveyard_return_choice_templates import graveyard_return_choice_template
        from .controlled_return_templates import controlled_return_template
        from .fixed_dual_damage_templates import fixed_dual_damage_template
        from .fixed_damage_roles import fixed_damage_role_template
        from .per_player_target_sets import per_player_target_set_template
        from .compound_target_sets import compound_target_set_effect_template
        _LAZY_IMPORTS__TYPED_ZONE_AND_ACTION_EFFECT = (targeted_graveyard_exile_template, graveyard_return_choice_template, _combat_removal_templates, controlled_return_template, fixed_dual_damage_template, fixed_damage_role_template, per_player_target_set_template, compound_target_set_effect_template)
    (targeted_graveyard_exile_template, graveyard_return_choice_template, _combat_removal_templates, controlled_return_template, fixed_dual_damage_template, fixed_damage_role_template, per_player_target_set_template, compound_target_set_effect_template) = _LAZY_IMPORTS__TYPED_ZONE_AND_ACTION_EFFECT
    combat_removal_effect_template = _combat_removal_templates.combat_removal_effect_template
    exile_choice = targeted_graveyard_exile_template(text)
    if exile_choice is not None:return exile_choice
    returned = graveyard_return_choice_template(text)
    if returned is not None:return returned
    combat_removal = combat_removal_effect_template(text)
    if combat_removal is not None:
        return combat_removal
    phase_out = _fixed_phase_out_template(text, card_name=card_name, source_is_permanent=source_is_permanent)
    if phase_out is not None:
        return phase_out
    independent = _source_independent_resolution_template(text)
    if independent is not None:
        return independent

    contextual = _source_context_resolution_template(text, card_name=card_name, source_is_permanent=source_is_permanent, source_card_types=source_card_types)
    if contextual is not None:
        return contextual

    fixed_counter_controller_sequence = (
        fixed_counter_controller_effect_sequence_template(
            text,
            card_name=card_name,
        )
    )
    if fixed_counter_controller_sequence is not None:
        return fixed_counter_controller_sequence.compiled()
    attachment = _attachment_or_zone_result(
        text, card_name, source_is_permanent, source_attachment_relation
    )
    if attachment is not None:
        return attachment
    controlled_return = controlled_return_template(text, source_is_permanent=source_is_permanent)
    if controlled_return is not None:
        return controlled_return
    roles=fixed_damage_role_template(text,card_name=card_name,source_is_permanent=source_is_permanent)
    if roles is not None:return roles
    dual_damage = fixed_dual_damage_template(text,card_name=card_name,source_is_permanent=source_is_permanent)
    if dual_damage is not None:return dual_damage.compiled()
    fixed_damage = fixed_damage_effect_template(text, card_name=card_name)
    if fixed_damage is not None:
        return fixed_damage.compiled()
    self_counter_action = fixed_self_counter_keyword_action_template(text)
    if self_counter_action is not None:
        return self_counter_action.compiled()
    proliferate = single_proliferate_effect_template(text)
    if proliferate is not None:
        return proliferate.compiled()
    bolster = fixed_bolster_effect_template(text)
    if bolster is not None:
        return bolster.compiled()
    amass = fixed_amass_effect_template(text)
    if amass is not None:
        return amass.compiled()
    if source_is_permanent is not None:
        support = support_counter_placement_effect_template(
            text,
            source_is_permanent=source_is_permanent,
        )
        if support is not None:
            return support.compiled()
    fixed_player_counter_placement = (
        fixed_player_counter_placement_effect_template(text)
    )
    if fixed_player_counter_placement is not None:
        return fixed_player_counter_placement.compiled()
    if (affected_object := _affected_player_object_effect_template(text, card_name=card_name)) is not None:
        return affected_object
    per_player=per_player_target_set_template(text)
    if per_player is not None:return per_player
    if compound := compound_target_set_effect_template(text):return compound
    fixed_homogeneous_target_set = (
        fixed_homogeneous_target_set_effect_template(text)
    )
    if fixed_homogeneous_target_set is not None:
        return fixed_homogeneous_target_set.compiled()
    counter_placement = counter_resolution_effect_template(text, card_name=card_name,
        source_is_permanent=source_is_permanent, source_attachment_relation=source_attachment_relation)
    if counter_placement is not None:
        return counter_placement
    all_counter_removal = all_counter_removal_effect_template(text)
    if all_counter_removal is not None:
        return all_counter_removal.compiled()
    fixed_counter_removal = fixed_counter_removal_effect_template(text)
    if fixed_counter_removal is not None:
        return fixed_counter_removal.compiled()
    characteristic = _temporary_characteristic_resolution_template(text,card_name=card_name,
        source_is_permanent=source_is_permanent,source_card_types=source_card_types)
    if characteristic is not None:return characteristic
    temporary_declaration_restriction = (
        temporary_declaration_restriction_effect_template(
            text,
            card_name=card_name,
            allow_source=source_is_permanent is True, source_attachment_relation=source_attachment_relation,
        )
    )
    if temporary_declaration_restriction is not None:
        return temporary_declaration_restriction.compiled()
    from .opponent_choose_lone_blocker_templates import opponent_choose_lone_blocker_template
    lone_blocker = opponent_choose_lone_blocker_template(text)
    if lone_blocker is not None:
        return lone_blocker
    from .search_opp_lib_onto_bf_templates import search_opp_lib_onto_bf_template
    opp_lib = search_opp_lib_onto_bf_template(text, source_is_permanent=source_is_permanent)
    if opp_lib is not None:
        return opp_lib
    from .search_lib_any_number_exile_templates import search_lib_any_number_exile_template
    lib_exile = search_lib_any_number_exile_template(text, source_is_permanent=source_is_permanent)
    if lib_exile is not None:
        return lib_exile
    return _fixed_source_and_target_sequences(card_name, source_is_permanent, text)


def _fixed_source_and_target_sequences(card_name, source_is_permanent, text):
    fixed_source_sequence = fixed_source_effect_sequence_template(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if fixed_source_sequence is not None:
        return fixed_source_sequence.compiled()
    fixed_zone_object_keyword_sequence = (
        fixed_target_zone_object_keyword_sequence_template(
            text,
            card_name=card_name,
        )
    )
    if fixed_zone_object_keyword_sequence is not None:
        return fixed_zone_object_keyword_sequence.compiled()
    fixed_target_sequence = fixed_target_effect_sequence_template(
        text,
        card_name=card_name,
    )
    if fixed_target_sequence is not None:
        return fixed_target_sequence.compiled()
    for compiler in _DIRECT_RESOLUTION_EFFECT_COMPILERS:
        compiled = compiler(text)
        if compiled is not None:
            return compiled.compiled()
    return None


__all__ = ["CompiledEffectTemplate", "typed_resolution_effect_template"]
