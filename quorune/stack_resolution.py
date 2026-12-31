from __future__ import annotations

import copy
from contextlib import nullcontext
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from .ability_resolution_ordinal import (
    ABILITY_RESOLVED_HISTORY, is_ability_resolution_ordinal, is_triggered_ability_resolution_ordinal,
    is_second_ability_scry_replacement, is_second_ability_counter_replacement, validate_ability_resolution_ordinal,
)
from .aura import aura_resolution_move_kwargs
from .cast_lifecycles import (
    complete_fixed_cast_lifecycle_resolution,
    fixed_cast_lifecycle_resolution_destination,
)
from .cast_face_offers import omen_resolution_binding
from .stack_resolution_authority_model import (
    INTRINSIC_COUNTER_PROHIBITION_TEMPLATE,
    INTRINSIC_EMPTY_SPELL_ADMISSION,
    stack_resolution_authority_version,
)
from .errors import GameRuleError, StateInvariantError
from .evoke import paid_evoke_annotation
from .model import CardInstance, StackItem
from .rules.casting.face_queries import prospective_cast_record
from .rules.spell_self_exile import (
    SELF_BOTTOM, SELF_SHUFFLE, spell_self_bottom_runtime_dependencies, spell_self_shuffle_runtime_dependencies,
)
from .semantic_runtime.zone_replacements import PreparedZoneChange
from .stack_counter import current_intrinsic_counter_prohibitions, oracle_has_intrinsic_counter_prohibition
from .combat_entry_activations import cleanup_ninjutsu_reveal
from .effect_runtime.hand_inspection import cleanup_stack_cost_hand_reveals


_COPY_TERM = "copy"


def physical_stack_record(host: Any, item: StackItem, *, physical_card: Any = None):
    """Bind provenance to the announced physical card, including a detached source."""
    from .entry_copy import copiable_oracle_id

    card = host.state.cards.get(item.card_object_id or '')
    detached=card is None and physical_card is not None
    if detached:
        if physical_card.object_id!=item.card_object_id:
            raise StateInvariantError('Captured physical spell source belongs to another object')
        card=physical_card
    from .face_down_characteristics_model import face_down_characteristics_mode
    from .token_copy_value_model import token_copy_value_mode
    if (card is not None and item.kind=='spell_copy'
            and (face_down_characteristics_mode(host)==1 or token_copy_value_mode(host)==1)
            and card.oracle_id.startswith('custom-copy:')):return None
    if card is not None and copiable_oracle_id(card) != card.oracle_id:
        return host.card_db.by_oracle_id(card.oracle_id)
    return host.card_record(card if detached else item.card_object_id)


class GenericStackResolutionQuery(Protocol):
    state: Any
    semantics: Any

    def card_record(self, object_id: str | CardInstance) -> Any: ...

    def _trusted_generic_spell(self, record: Any) -> bool: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


class StackResolutionCompletionHost(Protocol):
    state: Any
    semantics: Any

    def move_card(
        self,
        object_id: str,
        destination: str,
        **kwargs: Any,
    ) -> CardInstance: ...

    def shuffle_library(
        self, seat: str, *, reason: str, actor: str | None = None, shuffling_player: str | None = None,
    ) -> None: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


def paid_craft_source(host, item):
    """A cost identifies the exile incarnation, irrespective of current characteristics."""
    identity = item.context.get("craft_exile_identity")
    if type(identity) is not str or not identity.strip():
        raise GameRuleError("Invalid craft exile identity")
    source = host.state.cards.get(item.source_object_id)
    if (source is not None and source.zone == "exile" and source.object_id == item.source_object_id
            and source.logical_object_id == identity and not source.is_token):
        return source
    return None


def prepare_resolving_stack_effects(host, item, effects):
    """Capture per-instruction subjects before any resolving effect moves them."""
    from .rules.gift_card_spells import prepare_gift_card_resolution
    from .rules.gift_occurrence import dispatch_resolving_spell_gift
    from .rules.main_phase_creature_cohort import prepare_creature_cohort_addendum
    from .target_permanent_shuffle_reveal_model import bind_target_permanent_shuffle_reveal_owner

    from .gift_card_model import GIFT_CARD_PROMISE_FIELD

    if "delayed_trigger_ref" in item.context:
        from .trigger_processing import validate_delayed_receipt

        validate_delayed_receipt(host.state, item)

    permanent_gift_item = False
    if item.kind in {"spell", "spell_copy"}:
        # A compiled subscription cannot double as the resolving spell program.
        program = host.semantics.get(item.semantic_key)
        if (program is not None and getattr(program, "oracle_id", None)
                and (program.event != "resolve" or program.active_zone != "stack")
                and effects and "dynamic_effects" not in item.context):
            raise GameRuleError("A spell requires its own stack resolution program")
        if (GIFT_CARD_PROMISE_FIELD in item.context
                and (getattr(item, "default_destination", None) == "battlefield" or item.context.get("copy_permanent_spell"))):
            from .rules.casting.gift_card_costs import permanent_gift_promise_for_stack_item

            try:
                permanent_gift_promise = permanent_gift_promise_for_stack_item(host, item)
            except (TypeError, ValueError) as exc:
                raise GameRuleError(str(exc)) from exc
            if permanent_gift_promise is None:
                raise GameRuleError("Permanent Gift requires an entry trigger, not inline delivery")
            permanent_gift_item = True

    if "craft_materials" in item.context or "craft_exile_identity" in item.context:
        from .zone_object_state import live_craft_materials

        if (item.kind != "activated_ability" or "craft_exile_identity" not in item.context
                or "craft_materials" not in item.context
                or list(effects) != [{"op": "return_transformed", "card": "$source"}]):
            raise GameRuleError("Invalid craft return program or receipt")
        source = paid_craft_source(host, item)
        if source is None:
            item.context.pop("resolving_craft", None)
            effects = []
        else:
            live_craft_materials(host.state, source, item.context["craft_materials"])
            item.context["resolving_craft"] = True

    prepared = bind_ability_resolution_ordinals(host, item, effects)
    prepared = bind_target_permanent_shuffle_reveal_owner(host, item, prepared)
    try:
        if not permanent_gift_item:
            prepared = prepare_gift_card_resolution(host, item, prepared)
        prepared = prepare_creature_cohort_addendum(host, item, prepared)
        if not permanent_gift_item:
            dispatch_resolving_spell_gift(host, item)
        return prepared
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def bind_ability_resolution_ordinals(host, item, effects):
    """Seal the ordinal after the normal stack target checks."""
    from .rules.third_resolved_source_trigger import ordinary_third_source_counter

    prepared = [dict(effect) for effect in effects]
    from .rules.magecraft_rummage_ordinal import bind_magecraft_result
    from .rules.token_entry_resolution_ordinal import bind_token_entry_ordinal
    from .rules.landfall_resolution_ordinal import bind_landfall_ordinal
    from .rules.opponent_upkeep_impulse_draw_replacement import bind_opponent_upkeep_impulse_draw_replacement
    from .rules.noncreature_cast_collection_sacrifice import bind_noncreature_cast_collection_sacrifice
    from .rules.draw_step_exile_land_or_free_cast import bind_draw_step_exile_land_or_free_cast
    from .rules.linked_exile_counter_reanimate import (
        bind_counter_put_linked_exile_reanimate,
        bind_linked_combat_graveyard_exile,
    )
    from .rules.attached_attack_power_unblockable import bind_attached_attack_power_unblockable
    from .rules.attack_event_results import bind_player_attack_restriction
    from .rules.tap_enchanted_unattach_equipment import bind_tap_enchanted_unattach_equipment
    from .rules.end_step_total_toughness import bind_end_step_total_toughness

    token_entry = bind_token_entry_ordinal(host, item, prepared, _preview_ability_resolution_ordinal)
    if token_entry is not None:
        return token_entry
    landfall = bind_landfall_ordinal(host, item, prepared, _preview_ability_resolution_ordinal)
    if landfall is not None:
        return landfall
    urabrask_draw = bind_opponent_upkeep_impulse_draw_replacement(host, item, prepared)
    if urabrask_draw is not None:
        return urabrask_draw
    levy_collect = bind_noncreature_cast_collection_sacrifice(host, item, prepared)
    if levy_collect is not None:
        return levy_collect
    omen_step = bind_draw_step_exile_land_or_free_cast(host, item, prepared)
    if omen_step is not None:
        return omen_step
    linked_exile = bind_linked_combat_graveyard_exile(host, item, prepared)
    if linked_exile is not None:
        return linked_exile
    linked_reanimate = bind_counter_put_linked_exile_reanimate(host, item, prepared)
    if linked_reanimate is not None:
        return linked_reanimate
    player_attack = bind_player_attack_restriction(host, item, prepared)
    if player_attack is not None:
        return player_attack
    attached_unblockable = bind_attached_attack_power_unblockable(host, item, prepared)
    if attached_unblockable is not None:
        return attached_unblockable
    tap_unattach = bind_tap_enchanted_unattach_equipment(host, item, prepared)
    if tap_unattach is not None:
        return tap_unattach
    betor = bind_end_step_total_toughness(host, item, prepared)
    if betor is not None:
        return betor

    magecraft = bind_magecraft_result(host,item,prepared,_preview_ability_resolution_ordinal)
    if magecraft is not None:
        return magecraft
    ordinary_counter = ordinary_third_source_counter(host, item, prepared)
    if ordinary_counter is not None:
        return ordinary_counter
    found = [index for index, effect in enumerate(prepared) if is_ability_resolution_ordinal(effect)]
    if not found:
        return prepared
    instruction = prepared[found[0]]
    counter_replacement = is_second_ability_counter_replacement(instruction)
    prefix_count = 0 if is_second_ability_scry_replacement(instruction) or counter_replacement else 1
    if len(prepared) != prefix_count + 1 or found != [prefix_count]:
        raise GameRuleError("An ability-resolution result requires its exact instruction sequence")
    expected_kind = "triggered_ability" if is_triggered_ability_resolution_ordinal(instruction) else "activated_ability"
    if item.kind not in {expected_kind, expected_kind + "_copy"}:
        raise GameRuleError("An ability-resolution result requires its exact stack ability kind")
    try:
        validate_ability_resolution_ordinal(instruction)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    instruction["resolution_ordinal"] = _preview_ability_resolution_ordinal(host, item)
    return prepared


@dataclass(frozen=True, slots=True)
class _ResolutionOrdinal:
    incarnation: str
    program: str
    number: int


def _next_resolution_ordinal(host, item) -> _ResolutionOrdinal:
    if ("copied_from_stack" in item.context
            or getattr(item, "kind", "") in {"triggered_ability_copy", "activated_ability_copy"}):
        from .trigger_processing import _require_copy_parent

        _require_copy_parent(item)
    incarnation = item.context.get("source_logical_object_id")
    key = item.semantic_key
    history = host.state.turn_history
    if (history is None or type(history.schema_version) is not int or history.schema_version != 1
            or type(history.turn_sequence) is not int or type(host.state.turn_sequence) is not int
            or history.turn_sequence != host.state.turn_sequence
            or item.context.get("targets_revalidated") is not True
            or any(type(value) is not str or not value for value in (incarnation, key))):
        raise GameRuleError("An ability-resolution result requires current history and its source ability identity")
    prior = sum(
        event.object_incarnation == incarnation and event.target == key
        for event in host._current_turn_history(ABILITY_RESOLVED_HISTORY)
    )
    return _ResolutionOrdinal(incarnation, key, prior + 1)


_PENDING_ORDINAL = "pending_resolution_ordinal"


def _preview_ability_resolution_ordinal(host, item):
    # A choice may suspend execution. A pending decision belongs to this
    # stack incarnation only and must not count as a completed resolution.
    result = _next_resolution_ordinal(host, item)
    receipt = [item.ref, result.incarnation, result.program, host.state.turn_sequence, result.number]
    pending = item.context.setdefault(_PENDING_ORDINAL, receipt)
    if (type(pending) is not list or pending != receipt
            or any(type(old) is not type(new) for old, new in zip(pending, receipt))):
        raise GameRuleError("The pending ability resolution changed identity")
    return result.number


def _record_ability_resolution_ordinal(host, item):
    result = _next_resolution_ordinal(host, item)
    host._record_turn_history(
        ABILITY_RESOLVED_HISTORY, actor=item.controller, object_incarnation=result.incarnation,
        target=result.program, target_kind="ability_program",
    )
    return result.number


def _finish_pending_ordinal(host, item):
    if _PENDING_ORDINAL not in item.context:
        return
    from .rules.landfall_resolution_ordinal import pending_landfall_ordinal
    from .rules.magecraft_rummage_ordinal import FIELD as magecraft
    from .rules.token_entry_resolution_ordinal import FIELD as token_entry

    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"activated_ability", "activated_ability_copy", "triggered_ability", "triggered_ability_copy"}
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not (any(is_ability_resolution_ordinal(e) or magecraft in e or token_entry in e
                        for e in program.effects) or pending_landfall_ordinal(item, program))):
        raise GameRuleError("A pending ability count requires its trusted ordinal program")
    _preview_ability_resolution_ordinal(host, item)
    _record_ability_resolution_ordinal(host, item)
    del item.context[_PENDING_ORDINAL]


@dataclass(frozen=True, slots=True)
class EmptyStackResolution:
    destination: str | None
    note: str
    provenance: str


def _has_intrinsic_empty_admission(program: Any) -> bool:
    from .card_programs.admission import CompleteCardProgramAdmission

    admission = program.provenance.get(INTRINSIC_EMPTY_SPELL_ADMISSION)
    if (
        not isinstance(admission, Mapping)
        or program.provenance.get("template_id") != INTRINSIC_COUNTER_PROHIBITION_TEMPLATE
        or program.requires_arbiter or program.effects or program.handlers
        or any(value is not None for value in (
            program.target_schema, program.cost_schema, program.event_condition, program.destination,
        ))
    ):
        return False
    try:
        return CompleteCardProgramAdmission.from_dict(admission).admitted
    except (TypeError, ValueError):
        return False


def _intrinsic_empty_spell_provenance(host: GenericStackResolutionQuery, item: StackItem, record: Any) -> str | None:
    version = stack_resolution_authority_version(getattr(host.state, "stack_resolution_authority_version", None))
    if version is None:
        if oracle_has_intrinsic_counter_prohibition(
            host.semantics, str(record.oracle_id), current_trusted=host.semantic_program_is_current_trusted,
        ):
            return "trusted_intrinsic_counter_prohibition_spell"
        return None
    if (
        record.layout != "normal" or record.faces or not (record.is_instant or record.is_sorcery)
        or item.chosen_face is not None or item.targets
        or item.semantic_key != f"{record.oracle_id}:spell:front"
    ):
        return None
    declarations = current_intrinsic_counter_prohibitions(
        host.semantics, str(record.oracle_id), current_trusted=host.semantic_program_is_current_trusted,
    )
    if any(_has_intrinsic_empty_admission(program) for program in declarations):
        return "trusted_intrinsic_empty_spell"
    return None


def arbiter_resolution_effects(raw: Any) -> list[dict[str, Any]]:
    """Validate the raw arbiter effects before registration or resolution."""
    from .library_search_model import EMPTY_SHARED_COLOR_SEARCH_FIELD
    from .next_turn_attack_restriction_model import ATTACK_RESTRICTION_OPERATION
    from .counter_bound_attack_model import COUNTER_BOUND_ATTACK_OPERATION
    from .rules.amass_capability_shapes import CAST_AMASS_FIELD, CAST_AMASS_RECEIPT
    from .rules.counter_marked_keep import KEEP_COUNTER_FIELD
    from .rules.ring_capability_shapes import RING_COLOR_SEARCH_FIELD
    from .target_combat_damage_multiplier_model import MULTIPLIER_OPERATION
    from .extra_combat_model import uses_other_creature_extra_combat, uses_targeted_main_combat
    from .creature_power_damage_model import uses_trample_bite
    from .rules.announced_x_damage_sets import SCALED_ANNOUNCED_TARGET_DAMAGE_FIELD
    from .announced_damage import ALLOCATED_DAMAGE_RIDERS_FIELD
    from .rules.secret_number_choices import OPERATION as PRIVATE_NUMBER_OPERATION
    from .rules.recruit import OPERATION as RECRUIT_OPERATION
    from .rules.announced_permanent_reveal import OPERATION as ANNOUNCED_REVEAL_OPERATION
    from .rules.artifact_mana_tap_control import FIELD as ARTIFACT_MANA_TAP_CONTROL
    from .rules.discarded_card_exile import DISCARD_PLAY_VERSION
    from .rules.effect_shape_walkers import contains_nested_key, nested_effects
    from .target_land_type_model import is_controlled_land_type_choice
    from .resolution_characteristic_model import ALL_CREATURE_ABILITY_LOSS_VERSION, CHARACTERISTIC_OPERATION
    from .rules.permanent_resolution_choices import CONTROLLED_CREATURE_PROTECTION_FIELD, SPARE_PERMANENT_FIELD
    from .rules.qualified_library_cast import is_spent_colors_library_cast
    from .rules.linked_exile_copy import uses_announced_linked_exile_copy
    from .chosen_attack_turn_model import (
        CHOOSE as CHOSEN_ATTACK_CHOICE, COMMIT as CHOSEN_ATTACK_COMMIT, DESTROY as CHOSEN_ATTACK_DESTROY,
    )
    from .rules.apnap_counter_attack_truce import COMMIT as COUNTER_TRUCE_COMMIT, FIELD as COUNTER_TRUCE_FIELD
    from .rules.death_controller_opponents import uses_attacking_death_branch
    from .rules.event_optional_draw_shapes import (
        ACCEPTED_TOKEN_CREATORS_FIELD, EVENT_OPTIONAL_DRAW_FIELD, TABLE_DRAW_ATTACK_RESTRICTION_VERSION,
        TABLE_DRAW_LIFE_PHASE, TABLE_DRAW_LIFE_VERSION, TEMPTING_DRAW_TOKEN_VERSION,
    )
    from .rules.opponent_draw_followup import DISTINCT_DRAW_OBSERVER
    from .rules.target_entry_draw import uses_target_entry_draw
    from .rules.targeted_return_spell_copy import LAND_PAYMENT_FIELD, RETURN_TARGET_FIELD
    from .rules.temporary_target_interactions import CHOSEN_CARD_TYPE_PROTECTION_FIELD
    from .damage_modifier_state import (
        SOURCE_NEXT_INSTANCE_BATCH_FIELD, SOURCE_NEXT_INSTANCE_WITHOUT_AFTERMATH_VERSION,
    )

    effects = [dict(effect) for effect in raw or ()]
    if uses_attacking_death_branch(effects):
        raise GameRuleError("Attacking death branches require the original registered trigger")
    for effect in nested_effects(effects):
        if effect["op"].casefold() in {"store_dice", "reroll_stored_dice"}:
            raise GameRuleError("Linked dice require their original trigger program")
        if CAST_AMASS_FIELD in effect or CAST_AMASS_RECEIPT in effect:
            raise GameRuleError("Cast-amount Amass requires its registered committed cast")
        if effect["op"] == MULTIPLIER_OPERATION and effect.get("schema_version") == 3:
            raise GameRuleError("Received damage multiplication requires its committed original combat trigger")
        if RING_COLOR_SEARCH_FIELD in effect or (
            isinstance(effect.get("selector"), Mapping) and EMPTY_SHARED_COLOR_SEARCH_FIELD in effect["selector"]
        ):
            raise GameRuleError("The legendary-color search requires its original registered Ring spell")
        if uses_announced_linked_exile_copy(effect):
            raise GameRuleError("The linked paid-X copy requires its registered activation")
        if is_spent_colors_library_cast(effect):
            raise GameRuleError("The paid-color library search requires its registered spell")
        if effect["op"].casefold() in (CHOSEN_ATTACK_CHOICE, CHOSEN_ATTACK_COMMIT, CHOSEN_ATTACK_DESTROY):
            raise GameRuleError("This resolution requires the original chosen-attacker activation")
        if is_controlled_land_type_choice(effect):
            raise GameRuleError("Controlled land type choice requires its registered sacrifice activation")
        if (effect["op"].startswith("$")
                or EVENT_OPTIONAL_DRAW_FIELD in effect and type(effect[EVENT_OPTIONAL_DRAW_FIELD]) is not int):
            raise GameRuleError("Raw effect operations and optional draw versions must be literal")
        if KEEP_COUNTER_FIELD in effect or effect["op"] == COUNTER_BOUND_ATTACK_OPERATION:
            raise GameRuleError("Counter-marked retention requires server-issued choices")
        if uses_targeted_main_combat(effect):
            raise GameRuleError("Targeted additional combat requires its registered spell")
        if uses_other_creature_extra_combat(effect):
            raise GameRuleError("The extra combat requires its committed linked Exert trigger")
        if uses_trample_bite(effect):
            raise GameRuleError("Creature-power excess damage requires the originating two-target spell")
        if ALLOCATED_DAMAGE_RIDERS_FIELD in effect:
            raise GameRuleError("Committed damage riders require the original allocated spell")
        from .rules import controlled_creature_damage

        if controlled_creature_damage.FIELD in effect:
            raise GameRuleError("Controlled creature damage requires the original targeted spell")
        if SCALED_ANNOUNCED_TARGET_DAMAGE_FIELD in effect:
            raise GameRuleError("Equal announced-X damage requires the original announced spell targets")
        if (effect["op"] == ATTACK_RESTRICTION_OPERATION
                or ACCEPTED_TOKEN_CREATORS_FIELD in effect
                or TABLE_DRAW_LIFE_PHASE in effect
                or effect.get(EVENT_OPTIONAL_DRAW_FIELD) in (
                    TABLE_DRAW_ATTACK_RESTRICTION_VERSION, TABLE_DRAW_LIFE_VERSION, TEMPTING_DRAW_TOKEN_VERSION,
                )
                or (isinstance(effect.get(DISTINCT_DRAW_OBSERVER), Mapping)
                    and effect[DISTINCT_DRAW_OBSERVER].get("schema_version") == 2)
                or uses_target_entry_draw(effect)):
            raise GameRuleError("This resolution requires server-issued optional draw choices")
        if LAND_PAYMENT_FIELD in effect or RETURN_TARGET_FIELD in effect:
            raise GameRuleError("A return and copy resolution requires a bound card program")
        if effect["op"].casefold() == RECRUIT_OPERATION:
            raise GameRuleError("Recruit requires its registered self-entry occurrence")
        if effect["op"] == PRIVATE_NUMBER_OPERATION:
            raise GameRuleError("Secret numbers require an exact registered spell instruction")
        from .rules.cast_x_nonland import OPERATION as CAST_X_NONLAND
        if effect["op"] in (ANNOUNCED_REVEAL_OPERATION, CAST_X_NONLAND):
            raise GameRuleError("An announced permanent reveal requires its exact registered stack instruction")
        if ARTIFACT_MANA_TAP_CONTROL in effect:
            raise GameRuleError("Mana-tap artifact control requires a bound card program")
        if DISCARD_PLAY_VERSION in effect:
            raise GameRuleError("Discarded-card play requires a bound card program")
        if effect["op"] == COUNTER_TRUCE_COMMIT or COUNTER_TRUCE_FIELD in effect:
            raise GameRuleError("This resolution requires server-issued APNAP counter choices")
        if (CONTROLLED_CREATURE_PROTECTION_FIELD in effect
                or effect["op"] == CHARACTERISTIC_OPERATION
                and effect.get("schema_version") == ALL_CREATURE_ABILITY_LOSS_VERSION):
            raise GameRuleError("This creature effect requires its registered spell")
        if effect.get(SOURCE_NEXT_INSTANCE_BATCH_FIELD) == SOURCE_NEXT_INSTANCE_WITHOUT_AFTERMATH_VERSION:
            raise GameRuleError("Ordered source next-instance prevention requires its original targeted spell")
    if contains_nested_key(effects, SPARE_PERMANENT_FIELD):
        raise GameRuleError("This choice before destruction requires its registered spell")
    if contains_nested_key(effects, CHOSEN_CARD_TYPE_PROTECTION_FIELD):
        raise GameRuleError("Chosen card-type protection requires its registered tap activation")
    return effects


def arbiter_resolution_program_key(
    host: GenericStackResolutionQuery, item: StackItem, *, action: str, requested_key: Any,
) -> str | None:
    """Identify the registered program, if any, used by a scoped arbiter action."""
    if action == "register_and_resolve":
        return str(requested_key or item.semantic_key or "")
    key = item.semantic_key
    version = stack_resolution_authority_version(getattr(host.state, "stack_resolution_authority_version", None))
    if (
        version is not None and action == "resolve" and key
        and not key.startswith("builtin:") and host.semantics.get(key) is None
    ):
        # The accepted arbiter command and its continuation own these effects.
        return None
    return key


def trusted_generic_empty_resolution(
    host: GenericStackResolutionQuery,
    item: StackItem,
    program: Any,
    *, physical_card: Any = None,
) -> EmptyStackResolution | None:
    """Plan an empty resolution only for an exact spell without an effect program."""

    if program is not None:
        return None
    provenance: str | None = None
    if item.kind == "spell" and item.card_object_id:
        record = physical_stack_record(host, item, physical_card=physical_card)
        from .face_down_characteristics_model import face_down_characteristics_mode
        if face_down_characteristics_mode(host)==1:
            card=host.state.cards.get(item.card_object_id)
            if card is not None and card.face_down:
                from .compiled_morph import current_face_down_spell_is_trusted
                if not current_face_down_spell_is_trusted(host,item,card):return None
                return EmptyStackResolution(item.default_destination,
                    'Trusted exact spell resolved with no executable resolution effects','trusted_generic_face_down_spell')
        face=next((f for f in record.faces if f.get('name')==item.chosen_face),None) if record is not None and record.faces else None
        if record is not None:record=prospective_cast_record(record,face)
        if record and host._trusted_generic_spell(record):
            provenance = "trusted_generic_permanent_spell"
        elif record:
            provenance = _intrinsic_empty_spell_provenance(host, item, record)
    elif item.kind == "spell_copy":
        if item.context.get("copy_permanent_spell"):
            provenance = "trusted_generic_permanent_spell_copy"
    if provenance is None:
        return None
    return EmptyStackResolution(
        destination=item.default_destination,
        note="Trusted exact spell resolved with no executable resolution effects",
        provenance=provenance,
    )


def _printed_shuffle_owner(host: StackResolutionCompletionHost, item: StackItem, destination: str | None) -> str | None:
    if (item.kind not in {"spell", "spell_copy"} or item.semantic_key is None
            or destination not in {None, SELF_SHUFFLE.destination}):
        return None
    program = host.semantics.get(item.semantic_key)
    if program is None or SELF_SHUFFLE.mechanic not in program.coverage:
        return None
    required = spell_self_shuffle_runtime_dependencies(program)
    if (not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)):
        raise StateInvariantError("Resolving self shuffle requires its trusted program")
    card = host.state.cards.get(item.card_object_id)
    if card is None:
        raise StateInvariantError("Resolving self shuffle requires its original or copied spell object")
    return card.owner


def _printed_library_position(host, item, destination):
    if (item.kind not in {"spell", "spell_copy"} or item.semantic_key is None
            or destination not in {None, SELF_BOTTOM.destination}):
        return None
    program = host.semantics.get(item.semantic_key)
    if program is None or SELF_BOTTOM.mechanic not in program.coverage:
        return None
    required = spell_self_bottom_runtime_dependencies(program)
    if (not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)):
        raise StateInvariantError("Resolving spell placement requires its trusted program")
    return "bottom"


def live_resolution_item(host, stack_ref: str) -> StackItem:
    """Resolve a continuation without assuming its parent is topmost."""
    if type(stack_ref) is not str or not stack_ref:
        raise StateInvariantError("Resolution requires a named stack item")
    matches = [entry for entry in host.state.stack if entry.ref == stack_ref]
    if not matches:
        raise StateInvariantError("The semantic choice's stack object no longer exists")
    if len(matches) != 1:
        raise StateInvariantError("Resolution requires the unique live stack item")
    item = matches[0]
    require_unique_stack_identity(host.state.stack, item)
    return item


def require_unique_stack_identity(stack, item: StackItem) -> None:
    """Both public references and stable IDs address a single occurrence."""
    stable = getattr(item, "stack_id", None)
    for other in stack:
        if other is item:
            continue
        aliases = (other.ref, getattr(other, "stack_id", None))
        if item.ref in aliases or (stable and stable in aliases):
            raise StateInvariantError("Resolution requires the unique live stack item")
    # Only one spell may claim the physical card whose eligible effects
    # the zone transition carries to the resulting permanent.
    if getattr(item, "kind", None) in {"spell", "spell_copy"} and item.card_object_id and any(
        other is not item and getattr(other, "kind", None) in {"spell", "spell_copy"}
        and other.card_object_id == item.card_object_id
        for other in stack
    ):
        raise StateInvariantError("Multiple spells claim the same physical object")


def require_live_resolution_item(host, item):
    """A resolving parent can be below its children, but never aliased."""
    if live_resolution_item(host, getattr(item, "ref", None)) is not item:
        raise StateInvariantError("Resolution requires the unique live stack item")


def _validate_copy_faces(card, item):
    """Check both physical faces before completion can publish any history."""
    from .defined_token_faces import (
        DEFINED_TOKEN_ACTIVE_FACE_FIELD as active, DEFINED_TOKEN_FACES_FIELD as faces,
        DEFINED_TOKEN_IDENTITY_FIELD as identity, DefinedTransformingToken,
        defined_token_creation_identity,
    )

    values = item.context.get("copy_permanent_characteristics", {})
    annotations = card.annotations if card is not None else {}
    if not isinstance(values, Mapping):
        raise GameRuleError("Invalid permanent spell copy characteristics")
    if faces not in values and active not in values and identity not in annotations:
        return
    try:
        expected = defined_token_creation_identity(values)[identity]
        definition = DefinedTransformingToken.from_dict(expected)
        if (annotations.get(identity) != expected
                or definition.current_face(card.active_face) != definition.current_face(values.get(active))):
            raise ValueError("Physical spell copy identity or orientation changed")
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Permanent spell copy lost its physical faces") from exc


def _finish_craft_return(host, item):
    """Only the immediate successor of the paid exile object inherits materials."""
    if "resolving_craft" in item.context:
        if (item.context["resolving_craft"] is not True
                or "craft_materials" not in item.context or "craft_exile_identity" not in item.context):
            raise GameRuleError("Invalid resolving craft receipt")
        from .zone_object_state import live_craft_materials

        source = host.state.cards.get(item.source_object_id)
        if (source is not None and source.object_id == item.source_object_id
                and source.zone == "battlefield" and source.active_face
                and not source.is_token and type(source.zone_change_counter) is int and source.zone_change_counter > 0
                and item.context["craft_exile_identity"] == f"{source.object_id}@{source.zone_change_counter - 1}"):
            source.annotations["craft_materials"] = live_craft_materials(
                host.state, source, item.context["craft_materials"]
            )
        del item.context["resolving_craft"]


def complete_stack_resolution(host: StackResolutionCompletionHost,*,item: StackItem,
        destination: str | None,prepared_replacement: PreparedZoneChange | None) -> None:
    # A cast during resolution can leave a child above this item. Check
    # ownership before recording ordinals or scheduling any delayed effect.
    require_live_resolution_item(host, item)
    from .trigger_processing import validate_delayed_receipt

    validate_delayed_receipt(host.state, item)
    if item.context.get("copy_permanent_spell"):
        _validate_copy_faces(host.state.cards.get(item.card_object_id), item)
    from .stack_resolution_inputs import observe_stack_resolution
    observe_stack_resolution(host, item, host.state.cards.get(item.card_object_id))
    from .rules.entry_cast_information import resolving_entry_cast_information
    from .rules.ravenous import resolving_ravenous_entry
    from .rules.paid_alternative_cast_facts import resolving_paid_alternative_entry
    from .rules.etb_if_madness_paid_return_gy import resolving_madness_paid_entry
    from .rules.variable_kicker_effects import resolving_variable_kicker_entry
    from .rules.paradigm import schedule_paradigm_resolution
    schedule_paradigm_resolution(host, item)
    from .rules.third_resolved_source_trigger import complete_third_source_trigger

    complete_third_source_trigger(host, item, record_ordinal=_record_ability_resolution_ordinal)
    _finish_craft_return(host, item)
    shuffle_owner = _printed_shuffle_owner(host, item, destination)
    library_position = _printed_library_position(host, item, destination)
    with resolving_entry_cast_information(host,item),resolving_ravenous_entry(host,item),resolving_paid_alternative_entry(host,item),resolving_madness_paid_entry(host,item),resolving_variable_kicker_entry(host,item):
        _complete_stack_resolution(host, item=item, destination=destination,
            prepared_replacement=prepared_replacement, library_position=library_position)
        if shuffle_owner is not None:
            host.shuffle_library(shuffle_owner, reason="Resolving spell shuffled into library",
                                 actor=item.controller, shuffling_player=item.controller)
        from .spell_resolution_names import finish_spell_resolution_names
        finish_spell_resolution_names(host, item)
    from .saga_progression import dispatch_resolved_final_saga_chapter

    dispatch_resolved_final_saga_chapter(host, item)
    from .crew import dispatch_resolved_crew

    dispatch_resolved_crew(host, item)
    from .mentor import dispatch_resolved_mentor

    dispatch_resolved_mentor(host, item)
    from .attack_counter_triggers import (
        TRAINING_PLACED_COUNTERS_FIELD,
        dispatch_resolved_training,
    )

    training_placed = item.context.pop(TRAINING_PLACED_COUNTERS_FIELD, 0)
    dispatch_resolved_training(
        host, item, placed_plus_one_counters=training_placed
    )
    _finish_pending_ordinal(host, item)
    FirebendingResolved.observe(host, item)
    # CR 608.2p. A counter or a failed intervening condition bypasses
    # completion. Neither an ordinal nor a departure by itself is a success.
    dispatch_resolution_completed(host, item)


def dispatch_resolution_completed(host, item):
    """Single success boundary for ordinary resolution, merges and planeswalking."""
    ResolutionCompleted(item.ref, item.kind, item.controller).dispatch(host)


FIREBENDING_RESOLVED_EVENT = "player.firebends"


@dataclass(frozen=True, slots=True)
class FirebendingResolved:
    player: str
    stack_id: str

    @classmethod
    def observe(cls, host, item):
        # CR 702.189b. Inspect the original ability, never the amount
        # remaining after binding, replacement or a zero-power resolution.
        if item.kind not in ("triggered_ability", "triggered_ability_copy"):
            return
        registry = getattr(host, "semantics", None)
        listeners = getattr(registry, "programs_for_event", None)
        if not listeners or not listeners(FIREBENDING_RESOLVED_EVENT):
            return
        program = registry.get(item.semantic_key) if item.semantic_key else None
        if (program is None or program.event != "creature.attacks"
                or "trigger.keyword.firebending.fixed" not in program.capability_dependencies
                or len(program.effects) != 1):
            return
        from .rules.source_power_firebending import (
            source_power_firebending_dependencies, uses_source_power_firebending,
        )
        effect = program.effects[0]
        if uses_source_power_firebending(effect):
            required = source_power_firebending_dependencies(program)
            if not required or not set(required).issubset(program.capability_dependencies):
                return
        else:
            from .compiler.keyword_event_effect_nodes import FixedKeywordEventEffectSpec
            amount = effect.get("amount")
            if type(amount) is not int or not 1 <= amount <= 20:
                return
            spec = FixedKeywordEventEffectSpec("firebending", amount)
            if effect != spec.effects[0] or program.event_condition != spec.event_condition:
                return
        occurrence = cls(item.controller, item.stack_id)
        host._dispatch_semantic_event(
            FIREBENDING_RESOLVED_EVENT,
            {"player": occurrence.player, "stack_id": occurrence.stack_id},
            sources=host._semantic_event_sources(zones={"battlefield"}),
        )


@dataclass(frozen=True, slots=True)
class ResolutionCompleted:
    stack_ref: str
    kind: str
    controller: str

    def dispatch(self, host):
        registry = getattr(host, "semantics", None)
        subscriptions = getattr(registry, "programs_for_event", None)
        if subscriptions is None or not subscriptions("stack.resolved"):
            return
        host._dispatch_semantic_event(
            "stack.resolved",
            {"stack_ref": self.stack_ref, "stack_kind": self.kind, "player": self.controller},
            sources=host._semantic_event_sources(zones={"battlefield"}),
        )


def _finish_refused_permanent_entry(
    host: StackResolutionCompletionHost,
    card: CardInstance,
    stack_identity: str,
    *,
    spell_copy: bool = False,
) -> None:
    """CR 608.3e–f. Only retry an unchanged stack incarnation."""
    if (
        host.state.cards.get(card.object_id) is not card
        or card.zone != "stack"
        or card.logical_object_id != stack_identity
    ):
        return
    if spell_copy:
        # The provisional token conversion never took effect.
        card.object_kind = "spell_copy"
        card.is_token = False
    host.move_card(
        card.object_id,
        "graveyard",
        controller=card.owner,
        reason="permanent spell could not enter the battlefield",
        log=False,
        semantic_events=True,
    )


def _attach_permanent_gift_promise(
    host: StackResolutionCompletionHost,
    item: StackItem,
    card: CardInstance,
) -> tuple[str, Any]:
    """Validate and annotate a permanent Gift promise before battlefield entry."""
    from .gift_card_model import GIFT_CARD_PROMISE_FIELD

    if GIFT_CARD_PROMISE_FIELD not in item.context:
        return GIFT_CARD_PROMISE_FIELD, None
    from .rules.casting.gift_card_costs import permanent_gift_promise_for_stack_item

    try:
        permanent_gift_promise = permanent_gift_promise_for_stack_item(host, item)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if permanent_gift_promise is None:
        raise GameRuleError("Permanent Gift requires an entry trigger, not inline delivery")
    if permanent_gift_promise.recipient is not None:
        card.annotations[GIFT_CARD_PROMISE_FIELD] = permanent_gift_promise.to_dict()
    return GIFT_CARD_PROMISE_FIELD, permanent_gift_promise


def _complete_permanent_spell_copy_resolution(
    host: StackResolutionCompletionHost,
    *,
    item: StackItem,
    prepared_replacement: PreparedZoneChange | None,
    resolving_spell_control: Any,
) -> None:
    """Finish moving a resolving permanent spell copy onto the battlefield."""
    if not item.card_object_id:
        raise StateInvariantError(
            "A permanent spell copy requires a copy object"
        )
    card = host.state.cards[item.card_object_id]
    if not card.is_spell_copy or card.zone != "stack":
        raise StateInvariantError(
            "Permanent spell-copy object left the stack early"
        )
    characteristics = copy.deepcopy(
        dict(item.context.get("copy_permanent_characteristics", {}))
    )
    card.printed_name = str(
        item.context.get("copy_permanent_name")
        or item.label.removesuffix(" " + _COPY_TERM)
    )
    card.annotations["copy_overrides"] = characteristics
    stack_identity = card.logical_object_id
    # CR 608.3f/707.10f: this same spell-copy object becomes a token
    # permanent. It is not a newly created token.
    gift_field, permanent_gift_promise = _attach_permanent_gift_promise(host, item, card)
    card.object_kind = "token"
    card.is_token = True
    with resolving_spell_control(host.state, item):
        host.move_card(
            card.object_id,
            "battlefield",
            controller=item.controller,
            putting_player=item.controller,
            **aura_resolution_move_kwargs(item),
            prepared_replacement=prepared_replacement,
            reason="permanent spell copy resolved",
            log=False,
            semantic_events=True,
        )
    _finish_refused_permanent_entry(host, card, stack_identity, spell_copy=True)
    if (permanent_gift_promise is not None and permanent_gift_promise.recipient is not None
            and card.zone != "battlefield"):
        card.annotations.pop(gift_field, None)


def _complete_card_spell_resolution(
    host: StackResolutionCompletionHost,
    *,
    item: StackItem,
    card: CardInstance,
    destination: str | None,
    prepared_replacement: PreparedZoneChange | None,
    library_position: str | None,
    resolving_spell_control: Any,
) -> None:
    """Finish moving a resolving physical spell card to its final zone."""
    resolved_logical_object_id = card.logical_object_id
    applied_replacement_effect_ids = (
        prepared_replacement.event.applied_effects
        if prepared_replacement is not None
        and prepared_replacement.event is not None
        else ()
    )
    evoked = paid_evoke_annotation(item.context)
    if evoked is not None:
        card.annotations["evoked"] = evoked
    from .rules.casting.blitz import granted_blitz_stack_grant_applies

    granted_blitz_cleanup = granted_blitz_stack_grant_applies(host, item, card)
    final_destination = fixed_cast_lifecycle_resolution_destination(
        item, destination, replacement_prepared=prepared_replacement is not None,
    ) or "graveyard"
    gift_field, permanent_gift_promise = (
        _attach_permanent_gift_promise(host, item, card)
        if final_destination == "battlefield"
        else (None, None)
    )
    with (resolving_spell_control(host.state, item) if final_destination == "battlefield" else nullcontext()):
        from .semantic_runtime.draw_library_reverse_river_runtime import try_exile_spell_for_river_songs_diary
        from .rules.opponent_turn_spell_suspend import try_exile_resolving_spell_with_suspend
        imprinted = (
            final_destination == "graveyard"
            and (
                try_exile_spell_for_river_songs_diary(host, item=item, card=card)
                or try_exile_resolving_spell_with_suspend(host, item=item, card=card)
            )
        )
        if not imprinted:
            host.move_card(
                card.object_id,
                final_destination,
                controller=item.controller,
                **({"putting_player": item.controller} if final_destination == "battlefield" else {}),
                **({"position": library_position} if library_position is not None and final_destination == "library" else {}),
                enter_face=item.chosen_face if final_destination == 'battlefield' else None,
                tapped=(
                    True
                    if isinstance(
                        item.context.get("fixed_cast_lifecycle"), dict
                    )
                    and item.context["fixed_cast_lifecycle"].get("kind")
                    == "sneak"
                    else None
                ),
                **{**aura_resolution_move_kwargs(item),
                    **({'aura_target_ref': item.context['copied_entry_aura_target']}
                        if 'copied_entry_aura_target' in item.context else {})},
                prepared_replacement=prepared_replacement,
                reason="spell resolved",
                log=False,
                semantic_events=True,
            )
    if final_destination == "battlefield":
        _finish_refused_permanent_entry(host, card, resolved_logical_object_id)
    complete_fixed_cast_lifecycle_resolution(
        host,
        item=item,
        card=card,
        resolved_logical_object_id=resolved_logical_object_id,
        applied_replacement_effect_ids=applied_replacement_effect_ids,
        granted_blitz_cleanup=granted_blitz_cleanup,
    )
    from .rules.death_exile_life_grant import finalize_death_exile_life_entry
    finalize_death_exile_life_entry(host, card, stack_ref=item.ref)
    from .adventure import complete_adventure_resolution
    complete_adventure_resolution(item,card)
    if final_destination == "library" and omen_resolution_binding(item) is not None:
        host.shuffle_library(card.owner, reason="Omen resolved", actor=item.controller,
                             shuffling_player=item.controller)
    if evoked and card.zone != "battlefield":
        card.annotations.pop("evoked", None)
    if (permanent_gift_promise is not None and permanent_gift_promise.recipient is not None
            and card.zone != "battlefield"):
        card.annotations.pop(gift_field, None)


def _complete_stack_resolution(
    host: StackResolutionCompletionHost,
    *,
    item: StackItem,
    destination: str | None,
    prepared_replacement: PreparedZoneChange | None,
    library_position: str | None = None,
) -> None:
    """Commit the final physical stack-object transition once choices end."""

    from .control_effects import resolving_spell_control

    item.context.pop("currently_resolving", None)
    if item.card_object_id:
        from .zone_object_state import mark_resolving_cast_facts
        from .beheld_exile_state import mark_resolving_beheld_exile
        from .rules.attack_return_linked_exile import mark_resolving_delve_exile

        mark_resolving_cast_facts(host.state.cards[item.card_object_id], item)
        mark_resolving_beheld_exile(host, host.state.cards[item.card_object_id], item)
        mark_resolving_delve_exile(host, host.state.cards[item.card_object_id], item)
        from .rules.etb_counter_on_convoke_payers import mark_resolving_convoke_payers
        mark_resolving_convoke_payers(host, host.state.cards[item.card_object_id], item)
    from .rules.event_spell_copy import pin_event_spell_copy_departure
    pin_event_spell_copy_departure(host,item)
    host.state.stack.remove(item)
    cleanup_ninjutsu_reveal(host, item)
    cleanup_stack_cost_hand_reveals(host,item)
    if item.context.get("copy_permanent_spell"):
        _complete_permanent_spell_copy_resolution(
            host,
            item=item,
            prepared_replacement=prepared_replacement,
            resolving_spell_control=resolving_spell_control,
        )
        return
    if not item.card_object_id:
        return
    card = host.state.cards[item.card_object_id]
    if card.zone != "stack":
        return
    _complete_card_spell_resolution(
        host,
        item=item,
        card=card,
        destination=destination,
        prepared_replacement=prepared_replacement,
        library_position=library_position,
        resolving_spell_control=resolving_spell_control,
    )


def shared_resolve_item_source_identity(
    host: Any,
    item: Any,
    *,
    scan_by_ref: bool = False,
    context_ref_key: str = "source_ref",
    require_label: str | None = None,
) -> tuple[str, str, str]:
    """Resolve ``(object_id, logical_object_id, card_ref)`` for a stack item."""
    ctx = getattr(item, "context", None)
    ctx_map = ctx if isinstance(ctx, Mapping) else {}
    source_oid = getattr(item, "source_object_id", None)
    if scan_by_ref:
        source_oid = source_oid or getattr(item, "card_object_id", None)
        if type(source_oid) is not str or not source_oid:
            source_ref = ctx_map.get("source")
            if isinstance(source_ref, str) and source_ref:
                found = next((c for c in host.state.cards.values() if c.ref == source_ref), None)
                if found is not None:
                    source_oid = found.object_id
        if require_label and (type(source_oid) is not str or not source_oid):
            raise ValueError(f"{require_label} requires source object identity")
    else:
        source_oid = str(source_oid or "")
    card = host.state.cards.get(source_oid) if source_oid else None
    if scan_by_ref:
        logical = (
            getattr(item, "source_logical_object_id", None)
            or ctx_map.get("source_logical_object_id")
            or (card.logical_object_id if card is not None else None)
        )
        ref = card.ref if card is not None else (ctx_map.get("source") or source_oid)
        if require_label and (type(logical) is not str or not logical):
            raise ValueError(f"{require_label} requires source logical identity")
        return source_oid, logical, str(ref)
    source_logical = str(ctx_map.get("source_logical_object_id") or "")
    source_ref = str(ctx_map.get(context_ref_key) or "")
    if card is not None:
        if not source_logical:
            source_logical = str(card.logical_object_id or "")
        if not source_ref:
            source_ref = str(card.ref or "")
    return source_oid, source_logical, source_ref


def shared_find_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    *,
    error_cls: type[Exception],
    error_message: str | None = None,
    top_only: bool = False,
    require_currently_resolving: bool = True,
    allowed_kinds: frozenset[str] | None = None,
    per_field_errors: bool = False,
) -> Any:
    """Find and validate a resolving stack item on ``sink.state.stack``."""
    stack = sink.state.stack
    if top_only:
        item = stack[-1] if stack else None
        if (
            item is None
            or item.ref != stack_ref
            or item.controller != actor
            or (allowed_kinds is not None and item.kind not in allowed_kinds)
            or (
                require_currently_resolving
                and item.context.get("currently_resolving") is not True
            )
        ):
            raise error_cls(error_message or f"Expected resolving stack item {stack_ref!r}")
        return item
    for item in reversed(stack):
        if item.ref == stack_ref:
            if per_field_errors:
                if item.controller != actor:
                    raise error_cls("Stack item controller does not match actor")
                if allowed_kinds is not None and item.kind not in allowed_kinds:
                    raise error_cls(f"Unexpected stack item kind {item.kind!r}")
                return item
            if item.controller != actor or (
                require_currently_resolving
                and item.context.get("currently_resolving") is not True
            ):
                raise error_cls(error_message or f"Expected resolving stack item {stack_ref!r}")
            return item
    raise error_cls(
        error_message
        or (
            f"Resolving stack item {stack_ref!r} not found"
            if per_field_errors
            else f"Expected resolving stack item {stack_ref!r}"
        )
    )


__all__ = [
    "arbiter_resolution_effects",
    "arbiter_resolution_program_key",
    "complete_stack_resolution",
    "EmptyStackResolution",
    "GenericStackResolutionQuery",
    "shared_find_resolving_item",
    "shared_resolve_item_source_identity",
    "StackResolutionCompletionHost",
    "trusted_generic_empty_resolution",
]
