from __future__ import annotations

"""Bind source-bound typed instructions before generic stack resolution."""

from collections.abc import Mapping

from .. import regeneration
from ..rules.combat_damage_linked_exile_play import GRANT_LINKED_NORMAL_PLAY_OP, apply_linked_play_after_exile
from .context import SemanticNodeError


RESOLUTION_SUSPENDED = object()


def prepare_resolution_instruction(host, item, effects, *, index, instruction_pointer, destination, note):
    from .executor import prepare_stack_resolution_effect

    effect = effects[index]
    if effect.get("op") == GRANT_LINKED_NORMAL_PLAY_OP:
        apply_linked_play_after_exile(host, effect)
        return None
    pointer = instruction_pointer + index
    try:
        return prepare_stack_resolution_effect(host, item, effect, instruction_pointer=pointer)
    except StackPreparationChoiceRequired as required:
        required.issue(host, item, remaining=effects[index + 1:], destination=destination,
                       note=note, instruction_pointer=pointer)
        return RESOLUTION_SUSPENDED


class StackPreparationChoiceRequired(Exception):
    """A source-bound preparation is paused before committing its current batch."""

    def __init__(self, required, effect):
        super().__init__(str(required))
        self.required = required
        self.effect = effect

    def issue(self, host, item, *, remaining, destination, note, instruction_pointer):
        from ..aura.decisions import issue_aura_entry_choice
        from ..aura.model import AuraEntryChoiceRequired
        from ..composition_order_model import CompositionOrderChoiceRequired
        from ..composition_ordering import issue_composition_order_choice
        from ..replacement_decisions import issue_replacement_order_choice
        from ..rules.batched_entry_choices import BatchEntryChoiceRequired
        from ..semantic_choices.linked_mass_entry_choices import entry_choice_effect

        if isinstance(self.required, BatchEntryChoiceRequired):
            host._begin_registered_semantic_choice(
                item=item, effect=entry_choice_effect(self.required, self.effect, instruction_pointer),
                remaining=remaining, destination=destination, note=note, instruction_pointer=instruction_pointer,
            )
            return
        if isinstance(self.required, CompositionOrderChoiceRequired):
            issue_composition_order_choice(
                host, item, self.required, self.effect, remaining, destination, note, instruction_pointer,
            )
            return
        issue_choice = (issue_aura_entry_choice if isinstance(self.required, AuraEntryChoiceRequired)
                        else issue_replacement_order_choice)
        issue_choice(
            host, item=item, effect=self.effect, remaining=remaining, destination=destination,
            note=note, instruction_pointer=instruction_pointer, required=self.required,
        )


def _bind_opponent_draw_result(host, item, raw_effect):
    from ..drawing.transaction import begin_opponent_draw, opponent_draw_reward
    from ..rules.opponent_draw_result import is_closed_opponent_draw_program, opponent_draw_effects

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    opening, closing = opponent_draw_effects()
    if (
        program is None or program.trust_level != "trusted" or not is_closed_opponent_draw_program(program)
        or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
        or item.targets or type(raw_effect.get("schema_version")) is not int or raw_effect not in (opening, closing)
    ):
        raise ValueError("The distinct opponent draw result lost its original resolving spell")
    return begin_opponent_draw(item) if raw_effect == opening else opponent_draw_reward(item)


def _prepare_marker_and_emblem_effect(host, item, raw_effect, instruction_pointer):
    if "upkeep_skip_choice" in raw_effect:
        from .scheduled_turn_skip import prepare_upkeep_skip

        return True, prepare_upkeep_skip(host, item, raw_effect, instruction_pointer)
    if raw_effect.get("op") == "offer_optional_effect":
        from ..rules.attack_trigger_copy import ENTRY_EVENT, resolved_entry_copy

        if item.context.get("event") == ENTRY_EVENT:
            try:
                return True, resolved_entry_copy(host, item, raw_effect)
            except (KeyError, TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
    from ..emblem_program_model import (
        EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD,
        each_opponent_upkeep_damage_emblem_spec,
        uses_each_opponent_upkeep_damage_emblem,
    )

    from ..rules.suspended_time_triggers import MARKER as TIME_REMOVAL, remove_one_time_counter

    if TIME_REMOVAL in raw_effect:
        remove_one_time_counter(host, item, raw_effect)
        return True, None
    if uses_each_opponent_upkeep_damage_emblem(raw_effect):
        try:
            each_opponent_upkeep_damage_emblem_spec(raw_effect, materialized=False)
            from ..team import TeamLedger

            ledger = TeamLedger.read(host.state)
            recipients = [
                seat for seat in host.active_seats
                if seat != item.controller and ledger.are_opponents(item.controller, seat)
            ]
            return True, {**raw_effect, "recipients": recipients}
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.descendants_fury import MARKER_FIELD as DF_MARKER, prepare_descendants_fury

    if DF_MARKER in raw_effect:
        return True, prepare_descendants_fury(host, item, raw_effect, instruction_pointer=instruction_pointer)
    from ..rules.kinetic_ooze import MARKER_FIELD as KO_MARKER, execute_kinetic_ooze_etb

    if KO_MARKER in raw_effect:
        return True, execute_kinetic_ooze_etb(host, item, raw_effect, instruction_pointer=instruction_pointer)
    from ..rules.lazav_dimir_mastermind import MARKER_FIELD as LAZAV_MARKER, prepare_lazav_copy

    if LAZAV_MARKER in raw_effect:
        return True, prepare_lazav_copy(host, item, raw_effect, instruction_pointer=instruction_pointer)
    from ..rules.thousand_moons_smithy import (
        MARKER_BARRACKS as BARRACKS_MARKER,
        MARKER_ETB as SMITHY_ETB_MARKER,
        MARKER_MAIN as SMITHY_MAIN_MARKER,
        execute_barracks_gnome_trigger,
        execute_smithy_etb,
        execute_smithy_tap_five_transform,
    )

    if SMITHY_ETB_MARKER in raw_effect:
        return True, execute_smithy_etb(host, item, raw_effect, instruction_pointer=instruction_pointer)
    if SMITHY_MAIN_MARKER in raw_effect:
        return True, execute_smithy_tap_five_transform(host, item, raw_effect, instruction_pointer=instruction_pointer)
    if BARRACKS_MARKER in raw_effect:
        execute_barracks_gnome_trigger(host, item, raw_effect, instruction_pointer=instruction_pointer)
        return True, None
    return None


def _prepare_event_and_announced_effect(host, item, raw_effect, instruction_pointer):
    from ..rules.event_player_result_shapes import DEATHTOUCH_COMBAT_POISON_FIELD, bind_deathtouch_combat_poison

    if DEATHTOUCH_COMBAT_POISON_FIELD in raw_effect:
        try:
            return True, bind_deathtouch_combat_poison(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.optional_death_exile_return import bind as bind_death_exile_return, uses_result as uses_death_exile_return

    if uses_death_exile_return(raw_effect):
        try:
            return True, bind_death_exile_return(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.event_damage_sources import LEGENDARY_ATTACK_TOKEN_FIELD, bind_legendary_equipped_attack_tokens

    if LEGENDARY_ATTACK_TOKEN_FIELD in raw_effect:
        try:
            return True, bind_legendary_equipped_attack_tokens(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.tyvar_elf_emblem import FIELD as ELF_EMBLEM_FIELD, bind as bind_elf_emblem

    if ELF_EMBLEM_FIELD in raw_effect:
        try:
            return True, bind_elf_emblem(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.borg_assimilation import OPERATION as BORG_ASSIMILATION,bind as bind_borg_assimilation
    if raw_effect.get('op')==BORG_ASSIMILATION:
        try:return True,bind_borg_assimilation(host,item,raw_effect)
        except (KeyError,TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.announced_damage_draw import CAPABILITY as ANNOUNCED_DAMAGE_DRAW, bind as bind_announced_damage_draw
    semantic_key = getattr(item, "semantic_key", None)
    program = host.semantics.get(semantic_key) if semantic_key else None
    if program is not None and ANNOUNCED_DAMAGE_DRAW in program.capability_dependencies:
        try:
            from ..replacement.immutable import FrozenMap

            if (instruction_pointer >= len(program.effects)
                    or FrozenMap(program.effects[instruction_pointer]) != FrozenMap(raw_effect)):
                raise ValueError("Announced X damage or draw resumed at another instruction")
            return True, bind_announced_damage_draw(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.kicker_sac_land_prevention import FIELD as KSLP_FIELD, execute_kicked_divided_prevention

    if KSLP_FIELD in raw_effect:
        try:
            execute_kicked_divided_prevention(host, item, raw_effect)
            return True, None
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    return None


def _linked_life_token(host, item, raw_effect):
    from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name
    from ..rules.entry_pay_life_counters import linked_program_dependencies, linked_token_effect

    amount = item.context.get("linked_entry_life")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (type(amount) is not int or amount < 0 or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.targets or item.modes
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not linked_program_dependencies(program) or raw_effect != linked_token_effect()
            or type(raw_effect.get("linked_entry_life")) is not int or type(raw_effect.get("quantity")) is not int):
        raise SemanticNodeError("Malformed linked entry token activation")
    subtypes = "Phyrexian Minion"
    return {"op": "create_token", "controller": item.controller, "quantity": 1,
            "name": fixed_ordinary_token_name(subtypes),
            "characteristics": fixed_creature_token_characteristics(
                ("Creature",), subtypes, ["B"], str(amount), str(amount),
            )}


def _prepare_op_bound_effect(host, item, raw_effect):
    if "linked_entry_life" in raw_effect:
        return True, _linked_life_token(host, item, raw_effect)
    from ..rules.sorcerer_class_cast_damage import OPERATION as SORCERER_CLASS_DAMAGE, bind as bind_sorcerer_class_damage
    from ..rules.discarded_creature_zombie_copy import (
        OPERATION as DISCARD_ZOMBIE, COPY_OPERATION as DISCARD_ZOMBIE_COPY,
        bind as bind_discard_zombie, bind_copy as bind_discard_zombie_copy,
    )
    from ..rules.mixed_owner_library_choice import OPERATION as MIXED_OWNER_LIBRARY, bind as bind_mixed_owner_library
    from ..rules.postcombat_damage_life_draw import OPERATION as POSTCOMBAT_DAMAGE_LIFE_DRAW, bind as bind_postcombat_damage_life_draw
    from ..rules import combat_damage_zones, cast_random_damage, paired_damage_loss
    from ..rules.karazikar_attacks import OPERATION as PAIRED_ATTACK_RESULT, bind as bind_paired_attack_result
    from ..rules.contract_aura_token import OPERATION as CONTRACT_ATTACK, bind as bind_contract_attack
    from ..rules.damage_discard_sacrifice import OPERATION as DAMAGE_DISCARD_SACRIFICE, bind as bind_damage_discard_sacrifice
    from ..rules.mixed_target_ordered_results import OPERATION as MIXED_RESULT, bind as bind_mixed_result
    from ..rules.player_graveyard_selected_shuffle import OPERATION as PLAYER_GRAVEYARD_SHUFFLE, bind as bind_player_graveyard_shuffle
    from ..rules.player_turn_life_repeat import OPERATION as PLAYER_TURN_LIFE, bind as bind_player_turn_life
    from ..rules.dragon_attack_hand_entry import OPERATION as DRAGON_ATTACK_DRAW, bind as bind_dragon_attack_draw
    from ..rules.saga_treasure_sacrifice import OPERATION as SAGA_TREASURE_SACRIFICE, bind as bind_saga_treasure_sacrifice
    from ..rules.sacrificed_source_inheritance import OPERATION as SACRIFICED_SOURCE, bind as bind_sacrificed_source
    from ..rules.sacrifice_return_monarch import OP as OWNER_RETURN, bind as bind_owner_return
    from ..rules.verse_counter_upkeep_enchantment import ACTIVATED_OPERATION as VERSE_SACRIFICE_OP, bind_verse_counter_sacrifice
    from ..rules.next_loyalty_ability_copy import RESOLVE_OPERATION as NEXT_LOYALTY_COPY_RESOLVE, bind_resolve_next_loyalty_copy
    from ..rules.attack_return_linked_exile import OPERATION as ATTACK_RETURN_LINKED_EXILE_OP, bind_attack_return_linked_exile
    from ..rules.etb_counter_on_convoke_payers import OPERATION as ETB_CONVOKE_PAYERS_OP, bind_etb_counter_on_convoke_payers
    from ..rules.etb_grouped_target_counters import OPERATION as ETB_GROUPED_COUNTERS_OP, bind_etb_grouped_target_counters
    from ..rules.etb_divided_damage_per_controller_power import (
        OPERATION as ETB_DIVIDED_DAMAGE_OP,
        bind_etb_divided_damage_per_controller_power,
    )
    from ..rules.variable_kicker_effects import (
        OP_ETB_COUNTERS as VAR_KICKER_ETB_COUNTERS_OP,
        OP_ETB_TOKENS as VAR_KICKER_ETB_TOKENS_OP,
        VARIABLE_KICKER_ENTRY_FIELD as VAR_KICKER_ENTRY_FIELD,
    )

    def _bind_var_kicker_entry(_host, item, raw_effect):
        receipt = (getattr(item, "context", None) or {}).get(VAR_KICKER_ENTRY_FIELD)
        if receipt is None:
            raise ValueError("Missing sealed variable kicker entry receipt")
        return {**raw_effect, VAR_KICKER_ENTRY_FIELD: receipt}

    binding = {
        SORCERER_CLASS_DAMAGE: bind_sorcerer_class_damage,
        DISCARD_ZOMBIE: bind_discard_zombie,
        DISCARD_ZOMBIE_COPY: bind_discard_zombie_copy,
        MIXED_OWNER_LIBRARY: bind_mixed_owner_library,
        POSTCOMBAT_DAMAGE_LIFE_DRAW: bind_postcombat_damage_life_draw,
        paired_damage_loss.OPERATION: paired_damage_loss.bind,
        combat_damage_zones.OPERATION: combat_damage_zones.bind,
        cast_random_damage.OPERATION: cast_random_damage.bind,
        PAIRED_ATTACK_RESULT: bind_paired_attack_result,
        CONTRACT_ATTACK: bind_contract_attack,
        DAMAGE_DISCARD_SACRIFICE: bind_damage_discard_sacrifice,
        MIXED_RESULT: bind_mixed_result,
        PLAYER_GRAVEYARD_SHUFFLE: bind_player_graveyard_shuffle,
        PLAYER_TURN_LIFE: bind_player_turn_life,
        DRAGON_ATTACK_DRAW: bind_dragon_attack_draw,
        SAGA_TREASURE_SACRIFICE: bind_saga_treasure_sacrifice,
        SACRIFICED_SOURCE: bind_sacrificed_source,
        OWNER_RETURN: bind_owner_return,
        VERSE_SACRIFICE_OP: bind_verse_counter_sacrifice,
        NEXT_LOYALTY_COPY_RESOLVE: bind_resolve_next_loyalty_copy,
        ATTACK_RETURN_LINKED_EXILE_OP: bind_attack_return_linked_exile,
        ETB_CONVOKE_PAYERS_OP: bind_etb_counter_on_convoke_payers,
        ETB_GROUPED_COUNTERS_OP: bind_etb_grouped_target_counters,
        ETB_DIVIDED_DAMAGE_OP: bind_etb_divided_damage_per_controller_power,
        VAR_KICKER_ETB_COUNTERS_OP: _bind_var_kicker_entry,
        VAR_KICKER_ETB_TOKENS_OP: _bind_var_kicker_entry,
    }.get(raw_effect.get("op"))
    if binding is not None:
        try:
            return True, binding(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    return None


def _prepare_combat_and_entry_effect(host, item, raw_effect):
    from ..rules.attack_batches import OTHER_ATTACK_DRAW_FIELD, bind_other_attack_draw
    from ..rules.per_opponent_attacking_tokens import DECLARED_DEFENDER_TOKEN_FIELD, bind_declared_defender_token
    from ..rules.attacker_declared_defender_token import (
        FIELD as ATTACKER_DECLARED_DEFENDER_FIELD,
        bind_token as bind_attacker_declared_defender_token,
    )
    from ..rules.qualified_library_cast import bind_spent_colors_library_cast, is_spent_colors_library_cast
    from ..rules.linked_exile_copy import bind_announced_linked_exile_copy, uses_announced_linked_exile_copy

    if is_spent_colors_library_cast(raw_effect):
        return True, bind_spent_colors_library_cast(host, item, raw_effect)
    if raw_effect.get("op") == "choose_objects" and uses_announced_linked_exile_copy(raw_effect):
        return True, bind_announced_linked_exile_copy(host, item, raw_effect)

    if DECLARED_DEFENDER_TOKEN_FIELD in raw_effect:
        try:
            return True, bind_declared_defender_token(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if ATTACKER_DECLARED_DEFENDER_FIELD in raw_effect:
        try:
            return True, bind_attacker_declared_defender_token(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if OTHER_ATTACK_DRAW_FIELD in raw_effect:
        try:
            return True, bind_other_attack_draw(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.qualified_destruction import (
        bind_combat_damaged_controller_destruction, is_combat_damaged_controller_destruction_set,
    )

    if is_combat_damaged_controller_destruction_set(raw_effect.get("set")):
        try:
            return True, bind_combat_damaged_controller_destruction(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.commander_entry_counter_riders import FIELD as COMMANDER_COUNTER_RIDERS, bind_commander_entry_counter_riders

    if COMMANDER_COUNTER_RIDERS in raw_effect:
        try:
            return True, bind_commander_entry_counter_riders(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if regeneration.is_controlled_creature_regeneration(raw_effect):
        return True, regeneration.bind_controlled_creature_regeneration(host, item, raw_effect)
    from ..rules.event_damage_sources import (
        COMBAT_DEALER_TOUGHNESS_FIELD, EQUIPPED_ATTACK_POWER_FIELD,
        bind_combat_dealer_toughness_life, bind_equipped_attack_power_damage,
    )

    if EQUIPPED_ATTACK_POWER_FIELD in raw_effect:
        try:
            return True, bind_equipped_attack_power_damage(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    if COMBAT_DEALER_TOUGHNESS_FIELD in raw_effect:
        try:
            return True, bind_combat_dealer_toughness_life(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.landfall_plains_return import uses_landfall_damage_mana

    if uses_landfall_damage_mana(raw_effect):
        from ..rules.entry_type_return import bind_landfall_damage_mana

        try:
            return True, bind_landfall_damage_mana(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    return None


def _prepare_source_bound_effect(host, item, raw_effect, instruction_pointer):
    prepared = _prepare_marker_and_emblem_effect(host, item, raw_effect, instruction_pointer)
    if prepared is not None:
        return prepared
    prepared = _prepare_event_and_announced_effect(host, item, raw_effect, instruction_pointer)
    if prepared is not None:
        return prepared
    prepared = _prepare_op_bound_effect(host, item, raw_effect)
    if prepared is not None:
        return prepared
    prepared = _prepare_combat_and_entry_effect(host, item, raw_effect)
    if prepared is not None:
        return prepared
    return False, None



def _prepare_cast_and_discard_instruction(host, item, raw_effect):
    from ..rules.cast_hand_refill import FIELD as CAST_HAND_REFILL, bind_refill
    from ..rules.matching_discard_counter import FIELD as MATCHING_DISCARD_COUNTER, bind_counter
    from ..rules.controller_end_step_hand_refill import FIELD as END_STEP_REFILL, bind_refill as bind_end_step_refill
    from ..rules.controller_step_hand_refill import UPKEEP_HAND_REFILL
    from ..cast_event_amounts import CAST_LOCKED_RESULT_FIELD
    from ..rules.casting.spell_context import bind_cast_locked_result
    from ..rules.snow_mana_search_life import FIELD as SNOW_SEARCH_LIFE, bind as bind_snow_search_life

    try:
        if raw_effect.get("op") == "offer_optional_counter_placement":
            from ..counter_placement_event_model import PLACEMENT_COPY_FIELD
            if PLACEMENT_COPY_FIELD in (raw_effect.get("effect") or {}):
                from ..counter_placement_events import bind_placement_copy
                return True, bind_placement_copy(host, item, raw_effect)
        if "source_time_reward" in raw_effect:
            from ..rules.source_time_reward import bind
            return True, bind(host, item, raw_effect)
        if SNOW_SEARCH_LIFE in raw_effect:
            return True, bind_snow_search_life(host, item, raw_effect)
        if CAST_LOCKED_RESULT_FIELD in raw_effect:
            return True, bind_cast_locked_result(host, item, raw_effect)
        if CAST_HAND_REFILL in raw_effect:
            return True, bind_refill(host, item, raw_effect)
        if END_STEP_REFILL in raw_effect:
            return True, bind_end_step_refill(host, item, raw_effect)
        if UPKEEP_HAND_REFILL.field in raw_effect:
            return True, UPKEEP_HAND_REFILL.bind_refill(host, item, raw_effect)
        if MATCHING_DISCARD_COUNTER in raw_effect:
            return True, bind_counter(host, item, raw_effect)
    except (ValueError, TypeError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return None


def _prepare_rolled_resolution(host, item, raw_effect, instruction_pointer):
    from ..rules.equipped_attack_die import DRAW_FIELD, ROLL_FIELD as EQUIPPED_ROLL_FIELD, bind_equipped_attack_die

    if EQUIPPED_ROLL_FIELD in raw_effect or DRAW_FIELD in raw_effect:
        try:
            return True, bind_equipped_attack_die(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.die_roll_draw import ROLL_FIELD, bind_die_draw
    from ..rules.targeted_attack_die_copy import (
        ROLL_OPERATION, bind_targeted_attack_die_copy, is_repeat_offer, is_rolled_attacking_copy,
        validate_attacking_copy,
    )

    if raw_effect.get("op") == ROLL_OPERATION:
        try:
            return True, bind_targeted_attack_die_copy(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if is_rolled_attacking_copy(raw_effect):
        try:
            validate_attacking_copy(raw_effect, item.controller)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return True, dict(raw_effect)
    if is_repeat_offer(raw_effect):
        # The repeat already carries its bound, opaque copiable values.
        return True, dict(raw_effect)

    if ROLL_FIELD in raw_effect:
        try:
            return True, bind_die_draw(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.die_roll_token_count import bind_die_token_count, uses_die_token_count

    if uses_die_token_count(raw_effect.get("quantity")):
        try:
            return True, bind_die_token_count(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.rolled_graveyard_reanimation import bind_die_graveyard_reanimation, uses_die_graveyard_reanimation

    if uses_die_graveyard_reanimation(raw_effect):
        try:
            return True, bind_die_graveyard_reanimation(host, item, raw_effect,
                                                       instruction_pointer=instruction_pointer)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..reflexive_trigger_model import ROLLED_COMBAT_COUNTER_FIELD
    from ..rules.rolled_combat_counters import CHILD_FIELD as ROLLED_COUNTER_RESULT, bind_counter_die, bind_rolled_counters

    try:
        if ROLLED_COMBAT_COUNTER_FIELD in raw_effect:
            return True, bind_counter_die(host, item, raw_effect, instruction_pointer=instruction_pointer)
        if ROLLED_COUNTER_RESULT in raw_effect:
            return True, bind_rolled_counters(host, item, raw_effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return False, None


def _prepare_immediate_source_bound(host, item, raw_effect, instruction_pointer):
    from ..rules.sectors import SectorInstruction

    if raw_effect.get("op") == SectorInstruction.BLOCK.value:
        from ..semantic_choices.model import SemanticChoiceError
        from ..semantic_choices.sector_selection import resolve_sector_block

        if instruction_pointer != 0:
            raise SemanticNodeError("Sector restriction must be the sole activation instruction")
        try:
            resolve_sector_block(host, item, raw_effect, actor=item.controller)
        except (SemanticChoiceError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return True, None

    from ..extra_combat_model import uses_equipped_first_combat
    from ..rules.event_optional_draw_shapes import EVENT_OPTIONAL_DRAW_FIELD, TABLE_DRAW_LIFE_PHASE, TABLE_DRAW_LIFE_VERSION
    from ..rules.first_multicolored_cast_draw import FIELD as FIRST_MULTICOLORED_DRAW, bind_first_multicolored_draw

    if FIRST_MULTICOLORED_DRAW in raw_effect:
        try:
            return True, bind_first_multicolored_draw(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.cast_spell_all_colors_bonus import (
        FIELD as CAST_SPELL_ALL_COLORS_BONUS,
        bind_cast_spell_all_colors_token,
    )
    if CAST_SPELL_ALL_COLORS_BONUS in raw_effect:
        try:
            return True, bind_cast_spell_all_colors_token(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    if raw_effect.get(EVENT_OPTIONAL_DRAW_FIELD) == TABLE_DRAW_LIFE_VERSION or TABLE_DRAW_LIFE_PHASE in raw_effect:
        from ..drawing.transaction import prepare_selected_draw_life_resolution

        try:
            return True, prepare_selected_draw_life_resolution(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    if uses_equipped_first_combat(raw_effect):
        return True, dict(raw_effect)
    return None


def _prepare_ordered_quantity(host, item, raw_effect, instruction_pointer):
    from ..rules.communicator_attack import FIELD as COMMUNICATOR_HOSTS, bind_attack_instruction
    from ..rules.first_main_charge_removal_mana import FIELD as CHARGE_MANA, bind_first_main_charge_mana
    from ..rules.linked_return_subtype_draw import FIELD as SUBTYPE_DRAW, bind_linked_subtype_draw
    from ..rules.enchanted_player_graveyard_mill import FIELD as AURA_MILL, bind_enchanted_player_graveyard_mill
    from ..rules.revolt_destruction import FIELD as REVOLT_DESTRUCTION, bind_revolt_mana_value_destruction
    from ..rules.source_power_legendary_search import FIELD as SOURCE_POWER_SEARCH, bind_source_power_legendary_search
    from ..rules.counter_power_tax import FIELD as COUNTER_POWER_TAX, prepared_power_tax_counter_step
    from ..rules.black_devotion_library_search import BOUND_FIELD, bind_black_devotion_search
    from ..rules.controlled_land_mana_value_search import (
        FIELD as CONTROLLED_LAND_CAP, bind_controlled_land_mana_value_search,
    )

    try:
        if COMMUNICATOR_HOSTS in raw_effect:
            return True, bind_attack_instruction(host, item, raw_effect, instruction_pointer=instruction_pointer)
        if CHARGE_MANA in raw_effect:
            return True, bind_first_main_charge_mana(host, item, raw_effect)
        if SUBTYPE_DRAW in raw_effect:
            return True, bind_linked_subtype_draw(host, item, raw_effect)
        if AURA_MILL in raw_effect:
            return True, bind_enchanted_player_graveyard_mill(host, item, raw_effect)
        if REVOLT_DESTRUCTION in raw_effect:
            return True, bind_revolt_mana_value_destruction(host, item, raw_effect)
        if SOURCE_POWER_SEARCH in raw_effect:
            return True, bind_source_power_legendary_search(host, item, raw_effect, instruction_pointer=instruction_pointer)
        if COUNTER_POWER_TAX in raw_effect:
            return True, prepared_power_tax_counter_step(host, item, raw_effect, instruction_pointer=instruction_pointer)
        if BOUND_FIELD in raw_effect:
            return True, bind_black_devotion_search(host, item, raw_effect, instruction_pointer=instruction_pointer)
        if CONTROLLED_LAND_CAP in raw_effect:
            return True, bind_controlled_land_mana_value_search(
                host, item, raw_effect, instruction_pointer=instruction_pointer,
            )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return False, None


def _resolve_attraction_spell(host, item, raw_effect, pointer):
    """Use only a current, closed controller spell and the private turn setup."""
    from ..compiler.attraction_templates import checked_attraction_action
    from ..turn_counter_coordination import MainActionPlan, MainActionSetup

    action = checked_attraction_action(raw_effect)
    state = host.state
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (type(pointer) is not int or pointer != 0
            or item.kind not in {"spell", "spell_copy"} or item.targets or item.modes
            or item.context.get("currently_resolving") is not True
            or not state.stack or state.stack[-1] is not item
            or program is None or program.key != item.semantic_key
            or not host.semantic_program_is_current_trusted(program)
            or (program.event, program.active_zone) != ("resolve", "stack")
            or program.requires_arbiter or program.handlers or program.event_condition is not None
            or program.cost_schema is not None or program.target_schema is not None
            or len(program.effects) != 1 or checked_attraction_action(program.effects[0]) is not action):
        raise ValueError("Attraction instruction lost its resolving spell")
    setup = getattr(host, "main_action_setup", None)
    if type(setup) is not MainActionSetup or setup.game_id != state.game_id:
        raise ValueError("Missing or incompatible private Attraction setup")
    # Explicit visits roll even without a controlled Attraction. Only reuse the
    # plan's binding check, never its conditional precombat visit or Saga work.
    plan = MainActionPlan(item.controller, state.turn_sequence, state.phase_index, setup)
    plan._table().resolve(host, item, action, pointer=pointer)


def _lost_quantity_target(item, effect):
    """An illegal target supplies no quantity, even to an independent recipient."""
    if getattr(item, "context", {}).get("targets_revalidated") is not True:
        return False
    from ..target_player_query_amount_model import (
        TARGET_PLAYER_QUERY_AMOUNT_KIND, TargetPlayerQueryAmountSpec,
    )

    lost = False
    for field in ("quantity", "amount", "delta"):
        raw = effect.get(field)
        if not isinstance(raw, Mapping) or raw.get("kind") != TARGET_PLAYER_QUERY_AMOUNT_KIND:
            continue
        try:
            spec = TargetPlayerQueryAmountSpec.from_dict(raw)
            index = spec.target_index if spec.target_ref is None else int(spec.target_ref.rsplit(".", 1)[1])
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if index >= len(item.targets):
            raise SemanticNodeError("Target quantity has no original target slot")
        if item.targets[index] is None:
            lost = True
    return lost


def individual_resolution_subjects(effect):
    """Validate the individual-processing contract before asking for relative order."""
    from ..errors import GameRuleError
    from ..selection.apnap import AffectedActionSubject, MultiObjectProcessingMode, declare_action_processing

    if declare_action_processing(effect).mode is not MultiObjectProcessingMode.INDIVIDUAL or "subjects" not in effect:
        return None
    raw_subjects = effect["subjects"]
    if not isinstance(raw_subjects, (list, tuple)):
        raise GameRuleError("Individual action processing subjects must be a sequence")
    return tuple(
        entry if isinstance(entry, AffectedActionSubject) else AffectedActionSubject.from_dict(entry)
        for entry in raw_subjects
    )


def _prepare_die_resolution(host, item, raw_effect, instruction_pointer):
    """Resolve a die-table instruction, retaining any suspended batch continuation."""
    from ..rules.die_damage_table import (
        SPARED_OUTCOME_FIELD, TABLE_FIELD, bind_die_damage_spared_outcome, bind_die_damage_table,
    )

    if TABLE_FIELD in raw_effect:
        return True, bind_die_damage_table(host, item, raw_effect, instruction_pointer=instruction_pointer)
    if SPARED_OUTCOME_FIELD in raw_effect:
        return True, bind_die_damage_spared_outcome(host, item, raw_effect)
    from ..rules.laezels_acrobatics import (
        DELAYED_CONTEXT as ACROBATICS_DELAYED, MARKER_FIELD as ACROBATICS_MARKER,
        acrobatics_composition_effect, acrobatics_replacement_effect, bind_laezels_acrobatics,
        bind_laezels_delayed_return,
    )
    delayed_acrobatics = item.context.get(ACROBATICS_DELAYED) is True
    if ACROBATICS_MARKER in raw_effect or delayed_acrobatics:
        from ..aura.model import AuraEntryChoiceRequired
        from ..composition_order_model import CompositionOrderChoiceRequired
        from ..replacement.ordering import ReplacementChoiceRequired
        from ..rules.batched_entry_choices import BatchEntryChoiceRequired

        try:
            if delayed_acrobatics:
                bind_laezels_delayed_return(host, item, raw_effect)
                return True, None
            return True, bind_laezels_acrobatics(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except ReplacementChoiceRequired as required:
            effect = (raw_effect if delayed_acrobatics else
                      acrobatics_replacement_effect(item, raw_effect, instruction_pointer=instruction_pointer))
            raise StackPreparationChoiceRequired(required, effect) from required
        except (AuraEntryChoiceRequired, BatchEntryChoiceRequired) as required:
            raise StackPreparationChoiceRequired(required, raw_effect) from required
        except CompositionOrderChoiceRequired as required:
            effect = acrobatics_composition_effect(item, raw_effect, instruction_pointer=instruction_pointer)
            raise StackPreparationChoiceRequired(required, effect) from required
    return None


def _prepare_staged_and_triggered_effect(host, item, raw_effect, instruction_pointer):
    try:
        prepared = _prepare_die_resolution(host, item, raw_effect, instruction_pointer)
        if prepared is not None:
            return prepared
        from ..rules import exile_count_reveal
        if exile_count_reveal.IMMEDIATE_FIELD in raw_effect or raw_effect.get("op") == exile_count_reveal.ENTRY:
            from ..composition_order_model import CompositionOrderChoiceRequired
            from ..replacement.ordering import ReplacementChoiceRequired
            try:
                return True, exile_count_reveal.prepare_immediate(
                    host, item, raw_effect, instruction_pointer=instruction_pointer,
                )
            except (ReplacementChoiceRequired, CompositionOrderChoiceRequired) as required:
                raise StackPreparationChoiceRequired(required, raw_effect) from required
        from ..rules.command_the_dreadhorde import MARKER_FIELD as DREADHORDE_MARKER, execute_command_the_dreadhorde
        if DREADHORDE_MARKER in raw_effect:
            return True, execute_command_the_dreadhorde(host, item, raw_effect, instruction_pointer=instruction_pointer)
        from ..rules.hostile_negotiations import OPERATION as HN_OP, resolve_hostile_negotiations_exile
        if raw_effect.get("op") == HN_OP and raw_effect.get("stage") == "start" and "pile_1" not in raw_effect:
            source_object_id = item.source_object_id or item.card_object_id or item.stack_id or None
            source_card = host.state.cards.get(source_object_id) if source_object_id else None
            ctx_logical = item.context.get("source_logical_object_id")
            source_logical_object_id = (
                ctx_logical
                if isinstance(ctx_logical, str) and ctx_logical
                else (source_card.logical_object_id if source_card is not None else source_object_id)
            )
            instruction_id = f"{item.stack_id}:{instruction_pointer}" if item.stack_id else f"inst:{instruction_pointer}"
            p1, p2 = resolve_hostile_negotiations_exile(
                host,
                controller=item.controller,
                pile_size=int(raw_effect.get("pile_size", 3)),
                source_object_id=source_object_id,
                source_logical_object_id=source_logical_object_id,
                instruction_id=instruction_id,
            )
            return True, {**raw_effect, "player": item.controller, "controller": item.controller, "pile_1": p1, "pile_2": p2}
        if raw_effect.get("op") == HN_OP and raw_effect.get("face_up_pile") in ("pile_1", "pile_2"):
            from ..zone_object_state import reveal_exiled_card

            revealed_refs = set(raw_effect.get(raw_effect["face_up_pile"]) or ())
            for card in host.state.cards.values():
                if card.zone == "exile" and card.ref in revealed_refs and card.face_down:
                    reveal_exiled_card(card, viewers=host.active_seats)
        from ..rules.chefs_kiss import MARKER_FIELD as CK_MARKER, execute_chefs_kiss
        if CK_MARKER in raw_effect:
            return True, execute_chefs_kiss(host, item, raw_effect, instruction_pointer=instruction_pointer)
        from ..rules.zoyowas_justice import MARKER_FIELD as ZJ_MARKER, execute_zoyowas_justice
        if ZJ_MARKER in raw_effect:
            return True, execute_zoyowas_justice(host, item, raw_effect, instruction_pointer=instruction_pointer)
        from ..rules.modal_selection import PLAYER_PAIR_FIELD, bind_player_pair_instruction
        if PLAYER_PAIR_FIELD in raw_effect:
            return True, bind_player_pair_instruction(host, item, raw_effect)
        from ..rules.balor import MARKER_FIELD as BALOR_MARKER, execute_balor_mode
        if BALOR_MARKER in raw_effect:
            return True, execute_balor_mode(host, item, raw_effect, instruction_pointer=instruction_pointer)
        from ..rules.mishra_claimed_by_gix import MARKER_FIELD as MISHRA_MARKER, execute_mishra_attack_trigger
        if MISHRA_MARKER in raw_effect:
            return True, execute_mishra_attack_trigger(host, item, raw_effect, instruction_pointer=instruction_pointer)
        from ..rules.redoubled_stormsinger import (
            DUE_FIELD as STORMSINGER_DUE,
            MARKER_FIELD as STORMSINGER_MARKER,
            execute_stormsinger_attack_trigger,
        )
        if STORMSINGER_MARKER in raw_effect or STORMSINGER_DUE in raw_effect:
            return True, execute_stormsinger_attack_trigger(host, item, raw_effect, instruction_pointer=instruction_pointer)
        from ..rules.wand_of_wonder import MARKER_FIELD as WOW_MARKER, execute_wand_of_wonder
        if WOW_MARKER in raw_effect:
            return True, execute_wand_of_wonder(host, item, raw_effect, instruction_pointer=instruction_pointer)
        from ..rules.murmurs_from_beyond import OPERATION as MFB_OP, reveal_top_cards
        if raw_effect.get("op") == MFB_OP and raw_effect.get("stage") == "start" and "revealed" not in raw_effect:
            revealed = reveal_top_cards(
                host, controller=item.controller, count=int(raw_effect.get("count", 3)),
            )
            return True, {**raw_effect, "player": item.controller, "controller": item.controller, "revealed": revealed}
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return None


def _prepare_upkeep_and_rad_effect(host, item, raw_effect):
    from ..rules.attached_copy_payment import uses_attached_copy_payment

    if uses_attached_copy_payment(raw_effect):
        from ..token_copy_references import bind_attached_copy_payment

        try:
            return True, bind_attached_copy_payment(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.upkeep_game_win import SHARED_ARTIFACT_NAME_WIN_FIELD, bind_shared_artifact_name_win

    if SHARED_ARTIFACT_NAME_WIN_FIELD in raw_effect:
        try:
            return True, bind_shared_artifact_name_win(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.upkeep_game_win import COLLECTIVE_RESOLUTION_WIN_FIELD, bind_collective_resolution_win

    if COLLECTIVE_RESOLUTION_WIN_FIELD in raw_effect:
        try:
            return True, bind_collective_resolution_win(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.upkeep_dungeon_creature_untap import FIELD as DUNGEON_UNTAP, bind_upkeep_dungeon_untap

    if DUNGEON_UNTAP in raw_effect:
        try:
            return True, bind_upkeep_dungeon_untap(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.upkeep_power_counter_balance import bind_upkeep_power_counter_balance, has_upkeep_power_counter_effect

    if has_upkeep_power_counter_effect(raw_effect):
        try:
            return True, bind_upkeep_power_counter_balance(host, item, raw_effect)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rad_counters import bind_rad_instruction, is_rad_instruction
    from ..rules.controlled_creature_counter_tokens import COUNT_FIELD, bind_controlled_creature_counter_tokens

    if COUNT_FIELD in raw_effect:
        try:
            return True, bind_controlled_creature_counter_tokens(host, item, raw_effect)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc

    if is_rad_instruction(raw_effect):
        return True, bind_rad_instruction(host, item, raw_effect)
    return None


def _prepare_draw_and_combat_followup(host, item, raw_effect, instruction_pointer):
    from ..rules.opponent_draw_result import OPPONENT_DRAW_RESULT_FIELD

    if OPPONENT_DRAW_RESULT_FIELD in raw_effect:
        try:
            return True, _bind_opponent_draw_result(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.selected_discard_draw import SELECTED_DISCARD_DRAW_FIELD, bind_selected_discard_draw

    if raw_effect.get("op") == "draw" and SELECTED_DISCARD_DRAW_FIELD in raw_effect:
        try:
            return True, bind_selected_discard_draw(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD, bind_watched_combat_draw

    if WATCHED_COMBAT_DRAW_FIELD in raw_effect:
        try:
            return True, bind_watched_combat_draw(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.other_attacker_token_modes import bind_other_attacker_token_result, uses_other_attacker_token_result

    if uses_other_attacker_token_result(raw_effect):
        try:
            return True, bind_other_attacker_token_result(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.controlled_combat_monarch import CONTROLLED_COMBAT_MONARCH_FIELD, bind_controlled_combat_monarch

    if CONTROLLED_COMBAT_MONARCH_FIELD in raw_effect:
        try:
            return True, bind_controlled_combat_monarch(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.controlled_combat_tokens import COMBAT_TOKEN_FIELD, bind_controlled_combat_token

    if COMBAT_TOKEN_FIELD in raw_effect:
        try:
            return True, bind_controlled_combat_token(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.opponent_draw_followup import DISTINCT_DRAW_PHASE

    if DISTINCT_DRAW_PHASE in raw_effect:
        from ..drawing.transaction import prepare_distinct_draw_followup

        try:
            return True, prepare_distinct_draw_followup(host, item, raw_effect, instruction_pointer)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    return None


def prepare_source_bound_resolution(host, item, raw_effect, instruction_pointer):
    """Resolve typed source-bound instructions before generic resolution binding."""
    from ..compiler.attraction_templates import ATTRACTION_OPERATION

    if type(instruction_pointer) is not int or instruction_pointer < 0:
        raise SemanticNodeError("A source query requires an exact instruction position")
    from ..reveal_until_library_selection_model import uses_grouped_assimilation
    if uses_grouped_assimilation(raw_effect):
        from ..semantic_choices.reveal_until_library_selection import prepare_grouped_assimilation

        try:
            return True, prepare_grouped_assimilation(host, item, raw_effect, instruction_pointer)
        except (KeyError, ValueError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if raw_effect.get("op") == "return_transformed" and "craft_exile_identity" in item.context:
        # A resumed instruction must not return a later incarnation via $source.
        from ..stack_resolution import paid_craft_source

        if (item.kind != "activated_ability" or item.context.get("resolving_craft") is not True
                or instruction_pointer != 0 or raw_effect != {"op": "return_transformed", "card": "$source"}):
            raise SemanticNodeError("Craft return lost its paid source instruction")
        source = paid_craft_source(host, item)
        if source is None:
            item.context.pop("resolving_craft")
            return True, None
        return True, {"op": "return_transformed", "card": source.ref}
    from ..rules.owner_library_position_shapes import owner_library_entry_declined

    if owner_library_entry_declined(host, item, raw_effect):
        if instruction_pointer != 0:
            raise SemanticNodeError("Owner placement requires its original entry instruction")
        return True, None
    if _lost_quantity_target(item, raw_effect):
        return True, None

    if raw_effect.get("op") in ("store_dice", "reroll_stored_dice"):
        from ..rules.stored_dice import prepare_linked_roll
        from ..rules.retained_die_roll import BoundaryRequired

        try:
            return True, prepare_linked_roll(host, item, raw_effect, instruction_pointer)
        except BoundaryRequired:
            raise
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    if raw_effect.get("op") == ATTRACTION_OPERATION:
        try:
            _resolve_attraction_spell(host, item, raw_effect, instruction_pointer)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return True, None
    from ..rules import equipped_death_reveal

    if equipped_death_reveal.uses_instruction(raw_effect):
        try:
            return True, equipped_death_reveal.bind(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.sacrifice_source_power import FIELD as SACRIFICE_SOURCE_POWER, bind_sacrifice_source_power_counters

    if SACRIFICE_SOURCE_POWER in raw_effect:
        try:
            return True, bind_sacrifice_source_power_counters(
                host, item, raw_effect, instruction_pointer=instruction_pointer,
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules import chosen_opponent_hand_surplus

    if chosen_opponent_hand_surplus.uses_instruction(raw_effect):
        try:
            return True, chosen_opponent_hand_surplus.bind(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    immediate = _prepare_immediate_source_bound(host, item, raw_effect, instruction_pointer)
    if immediate is not None:
        return immediate
    from ..linked_exile_activation_model import LINKED_SELF_ACTIVATION_FIELD
    from ..rules.linked_exile_activations import bind_self_linked_activation_exile

    if LINKED_SELF_ACTIVATION_FIELD in raw_effect:
        try:
            return True, bind_self_linked_activation_exile(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.controller_public_counter_amount import bind_controller_public_counter_count, uses_controller_public_counter_count

    if uses_controller_public_counter_count(raw_effect.get("amount")):
        try:
            return True, bind_controller_public_counter_count(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    cast_or_discard = _prepare_cast_and_discard_instruction(host, item, raw_effect)
    if cast_or_discard is not None:
        return cast_or_discard
    from ..rules.conditional_artifact_results import uses_artifact_target_branch

    if uses_artifact_target_branch(raw_effect):
        from ..selection.target_query import target_identity_matches_snapshot

        target = host._semantic_value(raw_effect["condition_target"], item)
        snapshot = item.context.get("target_snapshots", {}).get(target, {})
        if (not isinstance(target, str) or snapshot.get("object_id") is None
                or snapshot.get("zone_change_counter") is None
                or not target_identity_matches_snapshot(host, target, snapshot)):
            return True, None
    prepared = _prepare_staged_and_triggered_effect(host, item, raw_effect, instruction_pointer)
    if prepared is not None:
        return prepared
    prepared = _prepare_upkeep_and_rad_effect(host, item, raw_effect)
    if prepared is not None:
        return prepared
    prepared = _prepare_draw_and_combat_followup(host, item, raw_effect, instruction_pointer)
    if prepared is not None:
        return prepared
    return _prepare_faction_or_fixed_source_result(host, instruction_pointer, item, raw_effect)


def _prepare_faction_or_fixed_source_result(host, instruction_pointer, item, raw_effect):
    from ..rules.faction_trigger_model import FACTION_RESULT_FIELD

    if FACTION_RESULT_FIELD in raw_effect:
        from ..rules.faction_trigger_results import prepare_faction_derived_effect

        try:
            return True, prepare_faction_derived_effect(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    prepared, result = _prepare_rolled_resolution(host, item, raw_effect, instruction_pointer)
    if prepared:
        return prepared, result
    prepared, result = _prepare_ordered_quantity(host, item, raw_effect, instruction_pointer)
    if prepared:
        return prepared, result
    from ..rules.ordered_source_owner_hand_entry import FIELD as OWNER_DRAW_LAND_FIELD, bind_original_owner_draw_land
    from ..rules.die_roll_library_depth import FIELD as DIE_DEPTH_FIELD, bind_die_library_depth

    try:
        if OWNER_DRAW_LAND_FIELD in raw_effect:
            return True, bind_original_owner_draw_land(host, item, raw_effect)
        if DIE_DEPTH_FIELD in raw_effect:
            return True, bind_die_library_depth(host, item, raw_effect, instruction_pointer=instruction_pointer)
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    from ..stack_target_change_model import POWER_ADJUSTED_RETARGET_ROLL

    if POWER_ADJUSTED_RETARGET_ROLL in raw_effect:
        from ..rules.stack_target_change_roll import bind_power_adjusted_retarget_roll

        try:
            return True, bind_power_adjusted_retarget_roll(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    return _prepare_source_bound_effect(host, item, raw_effect, instruction_pointer)
