from __future__ import annotations

from . import regex_working_set as re

from dataclasses import dataclass
from typing import Any, Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..characteristic_fragments import CHOSEN_COLOR_DEFINITION_TEMPLATE
from ..rules.eminence_subtype_costs import compiler_component as eminence_component
from .activation_restriction_templates import (
    static_activation_restriction_handler,
)
from .activation_cost_modifier_templates import activation_cost_modifier_handler
from .targeted_spell_costs import self_target_reduction_template
from .action_permission_templates import (
    mulligan_redraw_permission_handler, opening_hand_battlefield_permission_handler,
    static_action_permission_handler,
)
from .opening_hand_reveal_templates import opening_hand_reveal_permission_handler
from .entry_designation_templates import entry_designation_handler, chosen_characteristics_handler
from .casting_activation_metadata_templates import (
    static_loyalty_cost_modifier_handler,
    static_self_zone_cast_permission_handler,
)
from .cast_cost_modifier_templates import (
    self_spell_cost_reduction_handler,
    static_fixed_spell_cost_reduction_handler,
)
from .static_cast_rule_templates import static_cast_rule_handler
from .combat_metadata_templates import attached_goad_handler, static_goad_prohibition_handler
from .fixed_characteristic_settings import fixed_characteristic_setting_handler
from .qualified_attached_settings import attached_characteristics_handler
from .continuous_templates import (
    basic_land_type_addition_handler,
    conditional_self_keyword_handler,
    dynamic_self_power_toughness_handler,
    fixed_query_characteristic_grant_handler,
    fixed_query_keyword_grant_handler,
    fixed_power_toughness_anthem_handler,
)
from .otherwise_characteristic_templates import composed_public_state_characteristics_handler
from .declaration_nodes import fixed_static_declaration_grant_handler
from .query_characteristic_templates import (
    query_power_toughness_definition_handler,
    query_self_characteristics_handler,
)
from .counter_replacement_templates import (
    static_counter_quantity_replacement_handler,
)
from .counter_maximum_templates import static_counter_maximum_handler
from .damage_templates import static_damage_handler
from .draw_templates import (
    static_draw_reveal_handler,
    static_draw_result_handler,
    static_draw_restriction_handler,
)
from .entry_state_templates import static_entry_state_handler
from .fixed_self_entry_counter_templates import (
    dynamic_self_entry_counter_handler,
    fixed_self_entry_counter_handler,
)
from ..entry_state_conditions import FIXED_ENTRY_CONDITION_HANDLER_ID
from .life_templates import static_life_handler
from .token_templates import static_additional_token_replacement_handler
from .trigger_participation_templates import static_trigger_multiplier_handler
from .library_search_rule_templates import fixed_library_search_rule_handler
from .untap_step_templates import static_turn_step_skip_handler, static_untap_step_handler
from .zone_templates import static_zone_destination_replacement_handler


@dataclass(frozen=True, slots=True)
class StaticRuntimeTemplate:
    compiled: tuple[
        str,
        Mapping[str, Any] | tuple[Mapping[str, Any], ...],
        str | tuple[str, ...],
    ]
    kind: str
    event: str
    dependency_reason: str
    active_zone: str = "battlefield"
    runtime_coverage: tuple[str, ...] = ()
    mechanics: tuple[str, ...] = ()


def _zone_destination_template(compiled):
    from ..graveyard_exile_model import DIRECT_TOKEN_HANDLER, GRAVEYARD_EXILE_HANDLER
    from ..rules.zone_replacement_token_trigger import HANDLER as token_trigger_handler

    current = compiled[1].get('handler_id') in (GRAVEYARD_EXILE_HANDLER, token_trigger_handler, DIRECT_TOKEN_HANDLER)
    return StaticRuntimeTemplate(compiled=compiled,kind='replacement_effect',event='zone.change',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,) if current else (),
        dependency_reason='Generic destination replacement depends on an untrusted rules capability')


def _trigger_multiplier_template(text: str,source_name=None) -> StaticRuntimeTemplate | None:
    compiled = static_trigger_multiplier_handler(text,source_name=source_name)
    if compiled is None:
        return None
    return StaticRuntimeTemplate(
        compiled=compiled,
        kind="static_ability",
        event=compiled[1]["event"],
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,) if compiled[1]["event"] != "continuous" else (),
        dependency_reason=(
            "generic trigger multiplication depends on an untrusted "
            "rules capability"
        ),
    )


def _counter_maximum_template(
    text: str,
    *,
    source_name: str | None,
    source_is_class: bool,
) -> StaticRuntimeTemplate | None:
    if source_name is None or source_is_class:
        return None
    compiled = static_counter_maximum_handler(
        text,
        source_name=source_name,
    )
    if compiled is None:
        return None
    return StaticRuntimeTemplate(
        compiled=compiled,
        kind="static_ability",
        event="continuous",
        dependency_reason=(
            "fixed self counter maximums depend on an untrusted "
            "state-based-action capability"
        ),
    )


def _draw_template(text: str) -> StaticRuntimeTemplate | None:
    draw_reveal = static_draw_reveal_handler(text)
    if draw_reveal is not None:
        return StaticRuntimeTemplate(
            compiled=draw_reveal,
            kind="static_ability",
            event="draw.reveal_as_drawn",
            dependency_reason=(
                "generic draw reveal depends on an untrusted rules capability"
            ),
        )
    draw_restriction = static_draw_restriction_handler(text)
    if draw_restriction is not None:
        return StaticRuntimeTemplate(
            compiled=draw_restriction,
            kind="static_ability",
            event="draw.permission",
            dependency_reason=(
                "generic draw restriction depends on an untrusted rules "
                "capability"
            ),
        )
    from .draw_exile_play_templates import draw_exile_play_replacement_template

    draw_result = static_draw_result_handler(text) or draw_exile_play_replacement_template(text)
    if draw_result is None:
        return None
    from ..drawing.step_exemption import (
        DRAW_STEP_EXEMPT_DISCARD_HANDLER_ID,
        DRAW_STEP_EXEMPT_MULTIPLIER_HANDLER_ID,
        DRAW_STEP_EXEMPT_REDIRECT_HANDLER_ID,
    )

    from ..semantic_runtime.draw_replacements import (
        EMPTY_HAND_DRAW_MULTIPLIER_HANDLER_ID, LIBRARY_CHOICE_DRAW_HANDLERS,
    )
    from ..semantic_runtime.draw_empty_library_win import HANDLER_ID as EMPTY_LIBRARY_WIN_HANDLER_ID
    from ..semantic_runtime.draw_exile_play import (
        HANDLER_ID as DRAW_EXILE_PLAY_HANDLER_ID,
        LINKED_DRAW_EXILE_PLAY_HANDLER_ID, OPPOSING_DRAW_HANDLER_ID,
    )

    current_draw_handlers = {
        DRAW_STEP_EXEMPT_DISCARD_HANDLER_ID,
        DRAW_STEP_EXEMPT_MULTIPLIER_HANDLER_ID,
        DRAW_STEP_EXEMPT_REDIRECT_HANDLER_ID,
        EMPTY_HAND_DRAW_MULTIPLIER_HANDLER_ID,
        DRAW_EXILE_PLAY_HANDLER_ID,
        LINKED_DRAW_EXILE_PLAY_HANDLER_ID, OPPOSING_DRAW_HANDLER_ID,
        EMPTY_LIBRARY_WIN_HANDLER_ID,
        *LIBRARY_CHOICE_DRAW_HANDLERS,
    }
    return StaticRuntimeTemplate(
        compiled=draw_result,
        kind="replacement_effect",
        event="draw",
        runtime_coverage=(
            (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
            if draw_result[1]["handler_id"] in current_draw_handlers else ()
        ),
        dependency_reason=(
            "generic result-draw replacement depends on an untrusted rules "
            "capability"
        ),
    )


def _global_alternative_template(text):
    from .blitz_grant_templates import battlefield_blitz_handler
    from .spell_payment_grant_templates import spell_payment_grant_handler

    blitz = battlefield_blitz_handler(text)
    if blitz is not None:
        return StaticRuntimeTemplate(
            compiled=blitz, kind="static_ability", event=blitz[1]["event"],
            active_zone="battlefield", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Battlefield Blitz requires a current static ability and the shared casting lifecycle",
        )
    payment = spell_payment_grant_handler(text)
    if payment is not None:
        return StaticRuntimeTemplate(compiled=payment, kind="static_ability", event=payment[1]["event"],
            active_zone="battlefield", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Spell payment grants require a complete current source and the shared payment owner")
    from .global_alternative_cost_templates import fixed_global_alternative_cost_handler
    from .turn_cast_grants import turn_cast_grant_handler
    compiled=turn_cast_grant_handler(text) or fixed_global_alternative_cost_handler(text)
    if compiled is None:return None
    return StaticRuntimeTemplate(compiled=compiled,kind='static_ability',event='cast.cost',
        active_zone='battlefield',runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason='Battlefield alternative mana costs require a complete current source and existing cast payment owners')


def _step_participation_runtime_template(
    text: str, *, source_name: str | None,
) -> StaticRuntimeTemplate | None:
    if source_name is None:
        return None
    from .conditional_untap_templates import conditional_untap_step_handler
    from .untap_selection_templates import fixed_untap_selection_limit_handler

    rule = (
        static_turn_step_skip_handler(text)
        or fixed_untap_selection_limit_handler(text, source_name=source_name)
        or static_untap_step_handler(text, source_name=source_name)
        or conditional_untap_step_handler(text, source_name=source_name)
    )
    if rule is None:
        return None
    event = rule[1]["event"]
    reason = "generic untap-step participation" if event == "untap.step" else "static step skip"
    return StaticRuntimeTemplate(
        compiled=rule,
        kind="static_ability",
        event=event,
        dependency_reason=f"{reason} requires its closed typed runtime capability",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )


def _source_cost_and_permission_template(
    text: str,
    *,
    source_name: str | None,
) -> StaticRuntimeTemplate | None:
    static_cast_rule = static_cast_rule_handler(
        text,
        source_name=source_name or "",
    )
    from ..cast_cost_modifiers import SPELL_MANA_FLOOR_TEMPLATE
    from .chosen_name_cast_costs import chosen_name_spell_cost_handler
    from .chosen_type_cast_costs import CHOSEN_TYPE_CAST_COST_TEMPLATE, chosen_type_spell_cost_handler
    from .targeted_spell_costs import targeted_spell_cost_template
    from ..semantic_runtime.chosen_name_cast_costs import CHOSEN_NAME_CAST_COST_TEMPLATE
    spell_cost_reduction = (targeted_spell_cost_template(text,source_name=source_name or 'source')
        or chosen_type_spell_cost_handler(text)
        or chosen_name_spell_cost_handler(text)
        or static_fixed_spell_cost_reduction_handler(text, source_name=source_name or 'source'))
    if spell_cost_reduction is not None:
        template_id = spell_cost_reduction[0]
        return StaticRuntimeTemplate(
            compiled=spell_cost_reduction,
            kind="static_ability",
            event="cast.cost.modify",
            dependency_reason=(
                "fixed spell-cost modifiers require their closed typed "
                "runtime capability"
            ),
            runtime_coverage=(
                "static_ability",
                *(
                    (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
                    if template_id in {"public-fixed-spell-cost-modifier-v1", "public-conditional-spell-cost-modifier-v1", "targeted-fixed-spell-cost-v1", "optional-life-colored-reduction-v1", "black-to-phyrexian-life-v1", CHOSEN_TYPE_CAST_COST_TEMPLATE, CHOSEN_NAME_CAST_COST_TEMPLATE, SPELL_MANA_FLOOR_TEMPLATE}
                    else ()
                ),
            ),
        )
    if static_cast_rule is not None:
        return StaticRuntimeTemplate(
            compiled=static_cast_rule,
            kind="static_ability",
            event="cast.static.rule",
            dependency_reason=(
                "fixed public casting rules require their typed legality "
                "capability"
            ),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        )
    activation_rule = (static_activation_restriction_handler(text)
        or activation_cost_modifier_handler(text, source_name=source_name or ''))
    if activation_rule is not None:
        return StaticRuntimeTemplate(
            compiled=activation_rule,
            kind="static_ability",
            event=activation_rule[1]['event'],
            dependency_reason=(
                "generic activation rule requires its closed typed "
                "runtime capability"
            ),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        )
    action_permission = (opening_hand_reveal_permission_handler(text,source_name=source_name)
        or opening_hand_battlefield_permission_handler(text,source_name=source_name)
        or mulligan_redraw_permission_handler(text, source_name=source_name)
        or fixed_library_search_rule_handler(text)
        or static_action_permission_handler(text, source_name=source_name))
    if action_permission is not None:
        opening_hand=action_permission[0] in {'opening-hand-battlefield-permission-v1','opening-hand-reveal-permission-v1','opening-hand-luck-permission-v1','mulligan-redraw-permission-v1'}
        return StaticRuntimeTemplate(
            compiled=action_permission,
            kind="static_ability",
            event="action.permission",
            dependency_reason=(
                "generic controller action permission requires its closed "
                "typed runtime capability"
            ),
            active_zone='hand' if opening_hand else 'battlefield',
            runtime_coverage=() if opening_hand else (CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        )
    return None


def _source_permanent_participation_template(
    text: str,
    *,
    source_name: str | None,
) -> StaticRuntimeTemplate | None:
    if global_alternative := _global_alternative_template(text):
        return global_alternative
    from .battlefield_cascade_grants import battlefield_cascade_grant_handler

    cascade_grant = battlefield_cascade_grant_handler(text)
    if cascade_grant is not None:
        return StaticRuntimeTemplate(compiled=cascade_grant, kind="static_ability", event=cascade_grant[1]["event"],
            active_zone="battlefield", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Battlefield Cascade requires a current static ability and the shared cast trigger")
    goad_prohibition = static_goad_prohibition_handler(text)
    if goad_prohibition is not None:
        return StaticRuntimeTemplate(
            compiled=goad_prohibition,
            kind="static_ability",
            event="combat.goad.prohibition",
            dependency_reason=(
                "controller-creature goad prohibition requires its closed "
                "typed runtime capability"
            ),
        )
    self_zone_cast = static_self_zone_cast_permission_handler(text, source_name=source_name or 'source')
    if self_zone_cast is not None:
        return StaticRuntimeTemplate(
            compiled=self_zone_cast,
            kind="static_ability",
            event="cast.zone.permission",
            active_zone='all' if self_zone_cast[1].get('requires_complete_card_program') is True else 'graveyard',
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,) if self_zone_cast[1].get('requires_complete_card_program') is True else (),
            dependency_reason=(
                "self-zone casting permission requires its closed typed "
                "runtime capability"
            ),
        )
    eminence = eminence_component(text, card_name=source_name or 'source')
    if eminence is not None:
        return StaticRuntimeTemplate(compiled=eminence,kind='static_ability',event='cast.cost.modify',active_zone='all',
            runtime_coverage=('static_ability',CURRENT_ABILITY_FRAGMENT_COVERAGE),
            dependency_reason='Command-or-battlefield cost reduction requires its original current source and spell subtype.')
    loyalty_cost_modifier = static_loyalty_cost_modifier_handler(text)
    if loyalty_cost_modifier is not None:
        return StaticRuntimeTemplate(
            compiled=loyalty_cost_modifier,
            kind="static_ability",
            event="activation.cost.modify",
            dependency_reason=(
                "loyalty-cost modification detection requires its closed "
                "typed runtime capability"
            ),
        )
    if cost_or_permission := _source_cost_and_permission_template(text, source_name=source_name):
        return cost_or_permission
    if participation := _step_participation_runtime_template(text, source_name=source_name):
        return participation
    entry_state = static_entry_state_handler(
        text,
        source_name=source_name or "",
    )
    if entry_state is None:
        return None
    relation = (
        "affected_object"
        if entry_state[1].get("handler_id")
        == FIXED_ENTRY_CONDITION_HANDLER_ID
        else str(entry_state[1]["source_relation"])
    )
    return StaticRuntimeTemplate(
        compiled=entry_state,
        kind="replacement_effect",
        event="zone.change",
        active_zone="all" if relation == "affected_object" else "battlefield",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            "generic battlefield-entry state depends on an untrusted "
            "rules capability"
        ),
    )


def _query_definition_static_runtime_template(
    text: str,
    *,
    source_name: str | None,
    source_is_class: bool,
) -> StaticRuntimeTemplate | None:
    if source_name is None or source_is_class:
        return None
    compiled = query_power_toughness_definition_handler(
        text,
        source_name=source_name,
    )
    if compiled is None:
        return None
    return StaticRuntimeTemplate(
        compiled=compiled,
        kind="static_ability",
        event="continuous",
        active_zone="all",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,) if compiled[0] == CHOSEN_COLOR_DEFINITION_TEMPLATE else (),
        dependency_reason=(
            "query-derived characteristic definitions require their "
            "cycle-safe all-zone capability"
        ),
    )


def _static_declaration_runtime_template(
    text: str,
    *,
    source_name: str | None,
) -> StaticRuntimeTemplate | None:
    from .all_blocker_requirements import static_all_blocker_requirement_handler
    declaration_grant = static_all_blocker_requirement_handler(text,source_name=source_name or 'source') or fixed_static_declaration_grant_handler(
        text,
        source_name=source_name or "source",
    )
    if declaration_grant is not None:
        return StaticRuntimeTemplate(
            compiled=declaration_grant,
            kind="static_ability",
            event="characteristics.evaluate",
            dependency_reason=(
                "queried declaration rules require their continuous ability "
                "grant and combat declaration capabilities"
            ),
        )
    return None


def _basic_land_type_runtime_template(text):
    from .basic_type_setting_templates import fixed_basic_type_setting_handler
    from .basic_type_addition_templates import scoped_basic_type_addition_handler
    compiled = fixed_basic_type_setting_handler(text) or scoped_basic_type_addition_handler(text)
    if compiled is not None:
        return StaticRuntimeTemplate(compiled=compiled,kind='static_ability',
            event='characteristics.evaluate',runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason='Fixed basic type changes require their layer-four, ability and intrinsic-mana owners')
    legacy = basic_land_type_addition_handler(text)
    if legacy is not None:
        return StaticRuntimeTemplate(compiled=legacy,kind='static_ability',
            event='characteristics.evaluate',
            dependency_reason='Basic land type addition requires its existing continuous capability')
    return None


def _self_characteristic_runtime_template(text: str, *, source_name: str) -> StaticRuntimeTemplate | None:
    from .all_colors_definitions import (
        all_colors_definition_handler, all_nonbasic_land_types_handler, fixed_creature_subtypes_definition_handler,
    )

    land_types = all_nonbasic_land_types_handler(text)
    if land_types is not None:
        return StaticRuntimeTemplate(compiled=land_types, kind="static_ability", event="continuous", active_zone="all",
            runtime_coverage=("layer_4_all_nonbasic_land_types",),
            dependency_reason="All nonbasic land types require the all-zone subtype definition owner")
    if fixed_types := fixed_creature_subtypes_definition_handler(text, source_name=source_name):
        return StaticRuntimeTemplate(
            compiled=fixed_types, kind="static_ability", event="continuous", active_zone="all",
            runtime_coverage=("layer_4_fixed_creature_subtypes_definition",),
            dependency_reason="Fixed creature subtypes require the all-zone subtype definition owner",
        )
    definition=all_colors_definition_handler(text,source_name=source_name)
    if definition is not None:
        return StaticRuntimeTemplate(compiled=definition,kind='static_ability',event='continuous',active_zone='all',
            runtime_coverage=('layer_5_all_colors_characteristic',),dependency_reason='All-colors source definitions require their all-zone typed color owner')
    from .cross_zone_type_addition_templates import off_battlefield_self_creature_handler
    off_battlefield = off_battlefield_self_creature_handler(text, source_name=source_name)
    if off_battlefield is not None:
        return StaticRuntimeTemplate(
            compiled=off_battlefield,
            kind="static_ability",
            event="continuous",
            active_zone="all",
            runtime_coverage=("source_scoped_off_battlefield_creature",),
            dependency_reason="Off-battlefield creature characteristics require their typed layer and casting owners",
        )
    return None


def _combat_counterpart_lifelink_runtime_template(text: str) -> StaticRuntimeTemplate | None:
    if text.casefold().rstrip(".") != "creatures blocking or blocked by this creature have lifelink":
        return None
    from ..semantic_runtime.combat_metadata import CombatCounterpartLifelinkHandler

    handler = CombatCounterpartLifelinkHandler()
    return StaticRuntimeTemplate(
        compiled=("continuous-block-counterpart-lifelink-v1",
                  {"handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event},
                  handler.capability_dependencies),
        kind="static_ability", event=handler.event, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason="Live combat counterparts require the canonical block relation and lifelink",
    )


def _conditional_keyword_components(text: str, *, source_name: str):
    from .conditional_granted_ability_templates import (
        conditional_typed_keyword_handler,
        turn_source_enchantment_creature_keyword_handler,
    )

    return (
        turn_source_enchantment_creature_keyword_handler(text, source_name=source_name)
        or conditional_typed_keyword_handler(text, source_name=source_name)
        or conditional_self_keyword_handler(text, source_name=source_name)
    )


def _attacking_count_bushido_runtime_template(text, *, source_name):
    from .ability_keyword_fragments import attacking_creature_count_bushido_handler

    keyword = attacking_creature_count_bushido_handler(text, source_name=source_name)
    if keyword is None:
        return None
    return StaticRuntimeTemplate(
        compiled=keyword, kind="static_ability", event="continuous",
        dependency_reason="Dynamic Bushido requires the typed combat keyword owner",
    )


def _class_turn_equipped_creature_keywords():
    from dataclasses import replace
    from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
    from .continuous_templates import fixed_public_state_characteristics_handler

    compiled = fixed_public_state_characteristics_handler(
        "During your turn, creatures you control have double strike and haste.", source_name="Class",
    )
    if compiled is None:
        return None
    _, descriptor, capabilities = compiled
    target = descriptor["target"]
    query = ObjectQuerySpec.from_dict(target["predicate"])
    equipped_query = replace(query, state_predicate=PermanentStatePredicateSpec(equipped=True))
    return (
        "class-turn-equipped-creature-keywords-v1",
        {**descriptor, "target": {**target, "predicate": equipped_query.to_dict()}},
        capabilities,
    )


def _keyword_grant_runtime_template(text, *, source_is_class: bool):
    from .attached_ability_templates import fixed_query_keywords_and_color_protection_handler
    from .conditional_color_grants import controller_creature_color_keyword_handler
    from ..riot import riot_grant_handler_descriptor
    from ..semantic_runtime.riot_grants import NontokenRiotGrantHandler, OtherSpiderRiotGrantHandler
    from ..semantic_runtime.conditional_flash import OwnedOffBattlefieldFlashHandler, owned_flash_descriptor

    stripped_text = re.sub(r"^[A-Z][A-Za-z' -]+\s+[—–-]\s+", "", text.strip())
    normalized = " ".join(stripped_text.casefold().replace("’", "'").split()).removesuffix(".")
    if not source_is_class and normalized == "creatures you control that entered this turn have double strike":
        from dataclasses import replace
        from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec

        compiled_base = fixed_query_keyword_grant_handler("Creatures you control have double strike.")
        if compiled_base is not None:
            _, descriptor, capabilities = compiled_base
            condition = descriptor["condition"]
            query = ObjectQuerySpec.from_dict(condition["predicate"])
            entered_query = replace(query, state_predicate=PermanentStatePredicateSpec(entered_this_turn=True))
            return StaticRuntimeTemplate(
                compiled=(
                    "entered-this-turn-creature-double-strike-v1",
                    {**descriptor, "condition": {**condition, "predicate": entered_query.to_dict()}},
                    (*capabilities, "state_query.permanent.public_state_predicate"),
                ),
                kind="static_ability", event="characteristics.evaluate",
                runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                dependency_reason="Entered-this-turn Double Strike requires the live continuous-effect query owner",
            )
    normalized = " ".join(text.casefold().replace("’", "'").split()).removesuffix(".")
    if not source_is_class and normalized == "creature cards you own that aren't on the battlefield have flash":
        handler = OwnedOffBattlefieldFlashHandler()
        return StaticRuntimeTemplate(
            compiled=("owned-off-battlefield-creature-flash-v1", owned_flash_descriptor(), handler.capability_dependencies),
            kind="static_ability", event=handler.event, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Off-battlefield Flash requires live owner-relative layer-six characteristics",
        )

    if not source_is_class and normalized.endswith(" have riot"):
        from ..native_rules import native
        fixed_riot_grant_scope = native.fixed_riot_grant_scope

        scope = fixed_riot_grant_scope(normalized)
        if scope is not None:
            spider = scope == "other-spider"
            handler = OtherSpiderRiotGrantHandler() if spider else NontokenRiotGrantHandler()
            return StaticRuntimeTemplate(
                compiled=(f"controlled-{scope}-riot-grant-v1", riot_grant_handler_descriptor(spider), handler.capability_dependencies),
                kind="static_ability", event=handler.event, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                dependency_reason="Granted Riot requires its live recipient query and native entry owner",
            )

    granted_read_ahead = re.fullmatch(r"Sagas you control have read ahead[.]?(?: \([^()]*\))?", text, re.I)
    if granted_read_ahead and not source_is_class:
        from ..read_ahead import GRANTED_READ_AHEAD_CAPABILITY, controlled_saga_read_ahead_grant

        compiled = ("continuous-controlled-saga-read-ahead-v1", controlled_saga_read_ahead_grant(),
                    ("continuous.ability.fixed_query_keyword_grant", GRANTED_READ_AHEAD_CAPABILITY))
    elif source_is_class:
        from ..native_rules import native

        if native.is_class_turn_equipped_creature_keywords_text(text):
            compiled = _class_turn_equipped_creature_keywords()
            return StaticRuntimeTemplate(
                compiled=compiled, kind="static_ability", event="characteristics.evaluate",
                dependency_reason="Class combat keywords require live turn and Equipment membership",
            ) if compiled is not None else None
        if native.native_class_controller_haste_text(text):
            compiled = fixed_query_keyword_grant_handler(text)
            return StaticRuntimeTemplate(
                compiled=("class-controlled-creature-haste-v1", *compiled[1:]),
                kind="static_ability", event="characteristics.evaluate",
                dependency_reason="Class level three grants haste to its current controlled creatures",
            ) if compiled is not None else None
        if " ".join(text.casefold().split()).removesuffix(".") != "permanents you control with counters on them have ward {1}":
            return None
        compiled = fixed_query_keyword_grant_handler(text)
        if compiled is None:
            return None
        compiled = ("class-controlled-countered-permanent-ward-v1", *compiled[1:])
    else:
        compiled = (
            controller_creature_color_keyword_handler(text)
            or fixed_query_keywords_and_color_protection_handler(text)
            or fixed_query_keyword_grant_handler(text, allow_disjoint_negative=True)
        )
    if compiled is None:
        return None
    return StaticRuntimeTemplate(
        compiled=compiled,
        kind="static_ability",
        event="characteristics.evaluate",
        dependency_reason="generic controlled keyword grants require their closed continuous-effect capability",
    )


def _self_experience_ward_runtime_template(text: str, *, source_name: str) -> StaticRuntimeTemplate | None:
    from ..rules.source_references import SourceReferenceSpec
    from ..semantic_runtime.ward_experience_fragment import WARD_EXPERIENCE_STATIC_DESCRIPTOR, WardExperienceStaticGrantHandler
    from .ward_cost_templates import fixed_ward_spec

    matched = re.fullmatch(r"(?P<subject>.+?) has (?P<ward>ward .+)", " ".join(text.split()), re.I)
    if matched is None:
        return None
    subject = matched["subject"]
    if subject.casefold() not in {"this creature", "this permanent"} and not SourceReferenceSpec(source_name).matches(subject):
        return None
    spec = fixed_ward_spec(matched["ward"])
    if spec is None or not spec.experience_cost:
        return None
    return StaticRuntimeTemplate(
        compiled=("self-experience-ward-static-v1", dict(WARD_EXPERIENCE_STATIC_DESCRIPTOR),
                  WardExperienceStaticGrantHandler().capability_dependencies),
        kind="static_ability", event="characteristics.evaluate",
        dependency_reason="Self-granted Ward requires its original source and experience price",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )


def _continuous_static_runtime_template(
    text: str,
    *,
    source_name: str | None,
    source_is_class: bool,
) -> StaticRuntimeTemplate | None:
    if not source_is_class and re.fullmatch(
        r'(?:lands with the chosen name have|each land with the chosen name has) "\{t\}: add \{c\}\."[.]?',
        text.strip(), re.I,
    ):
        from ..replacement.immutable import thaw_value
        from ..rules.resolved_land_name import GRANT_TEMPLATE
        from ..semantic_runtime.chosen_name_land_mana import ChosenNameLandManaHandler, DESCRIPTOR

        return StaticRuntimeTemplate(
            compiled=(GRANT_TEMPLATE, thaw_value(DESCRIPTOR), ChosenNameLandManaHandler().capability_dependencies),
            kind="static_ability",
            event="characteristics.evaluate", dependency_reason="Chosen-name mana requires its exact land ownership",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        )
    if source_name is not None and not source_is_class:
        definition = (_self_characteristic_runtime_template(text, source_name=source_name)
                      or _attacking_count_bushido_runtime_template(text, source_name=source_name)
                      or _self_experience_ward_runtime_template(text, source_name=source_name))
        if definition is not None:
            return definition
    from .keyword_prohibition_templates import opponent_keyword_prohibition_handler
    prohibition = None if source_is_class else opponent_keyword_prohibition_handler(text)
    if prohibition is not None:
        return StaticRuntimeTemplate(compiled=prohibition, kind='static_ability', event='characteristics.evaluate',
            dependency_reason='Fixed keyword denial requires its prohibition and keyword gameplay owners',
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,))
    """Select one closed continuous-characteristic production."""

    declaration_grant = _static_declaration_runtime_template(
        text,
        source_name=source_name,
    )
    if declaration_grant is not None:
        return declaration_grant

    setting = _constant_static_characteristic_template(text, source_name=source_name, source_is_class=source_is_class)
    if setting is not None:
        return setting
    basic_land_type = _basic_land_type_runtime_template(text)
    if basic_land_type is not None:
        return basic_land_type
    characteristic_grant = (
        None
        if source_is_class
        else fixed_query_characteristic_grant_handler(text)
    )
    if characteristic_grant is not None:
        return StaticRuntimeTemplate(
            compiled=characteristic_grant,
            kind="static_ability",
            event="characteristics.evaluate",
            dependency_reason=(
                "generic controlled characteristic grants require their "
                "closed continuous-effect capabilities"
            ),
        )
    if keyword_grant := _keyword_grant_runtime_template(text, source_is_class=source_is_class):
        return keyword_grant
    query_definition = _query_definition_static_runtime_template(
        text,
        source_name=source_name,
        source_is_class=source_is_class,
    )
    if query_definition is not None:
        return query_definition
    if source_name is not None:
        query_characteristics = (
            None
            if source_is_class
            else query_self_characteristics_handler(
                text,
                source_name=source_name,
            )
        )
        if query_characteristics is not None:
            from ..characteristic_fragments import CONTROLLER_TURN_LIFE_LOSS_MODIFIER_TEMPLATE

            return StaticRuntimeTemplate(
                compiled=query_characteristics,
                kind="static_ability",
                event="continuous",
                runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,)
                    if query_characteristics[0] == CONTROLLER_TURN_LIFE_LOSS_MODIFIER_TEMPLATE else (),
                dependency_reason=(
                    "typed public quantities require their cycle-safe "
                    "characteristic capability"
                ),
            )
        fixed_public_state = (
            None
            if source_is_class
            else composed_public_state_characteristics_handler(
                text,
                source_name=source_name,
            )
        )
        if fixed_public_state is not None:
            return StaticRuntimeTemplate(
                compiled=fixed_public_state,
                kind="static_ability",
                event="characteristics.evaluate",
                dependency_reason=(
                    "fixed public-state characteristics require their closed "
                    "continuous-effect capability"
                ),
            )
        conditional_keyword = _conditional_keyword_components(text, source_name=source_name)
        if conditional_keyword is not None:
            return StaticRuntimeTemplate(
                compiled=conditional_keyword,
                kind="static_ability",
                event=conditional_keyword[1][0]['event'] if isinstance(conditional_keyword[1], tuple) else conditional_keyword[1]['event'],
                dependency_reason=(
                    "generic conditional characteristics require their closed "
                    "typed capability"
                ),
            )
        dynamic_power_toughness = dynamic_self_power_toughness_handler(
            text,
            source_name=source_name,
        )
        if dynamic_power_toughness is not None:
            return StaticRuntimeTemplate(
                compiled=dynamic_power_toughness,
                kind="static_ability",
                event="continuous",
                dependency_reason=(
                    "generic count-derived characteristics require their "
                    "closed typed capability"
                ),
            )
    fixed_anthem = fixed_power_toughness_anthem_handler(text, source_name=source_name or "source")
    if fixed_anthem is None:
        return None
    return StaticRuntimeTemplate(
        compiled=fixed_anthem,
        kind="static_ability",
        event="characteristics.evaluate",
        dependency_reason=(
            "generic fixed anthem depends on an untrusted continuous-effect "
            "capability"
        ),
    )


def _constant_static_characteristic_template(text, *, source_name, source_is_class):
    from .fixed_characteristic_settings import nonowner_creature_modifier_handler
    from ..semantic_runtime.global_color_setting import GlobalColorlessHandler

    clause = " ".join(text.casefold().replace("’", "'").split()).removesuffix(".")
    if not source_is_class and clause == "all cards that aren't on the battlefield, spells, and permanents are colorless":
        owner = GlobalColorlessHandler()
        return StaticRuntimeTemplate(
            compiled=("global-colorless-cards-spells-permanents-v1", owner.descriptor(), owner.capability_dependencies),
            kind="static_ability", event=owner.event, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="The global color setting requires live layer-five characteristics in each zone",
        )
    modifier = None if source_is_class else nonowner_creature_modifier_handler(text)
    if modifier is not None:
        return StaticRuntimeTemplate(compiled=modifier, kind='static_ability', event='characteristics.evaluate',
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason='Nonowner creature modifiers require the shared layer and owner query capabilities')
    from .cross_zone_type_addition_templates import cross_zone_type_addition_handler
    cross_zone = None if source_is_class else cross_zone_type_addition_handler(text)
    if cross_zone is not None:
        return StaticRuntimeTemplate(compiled=cross_zone, kind="static_ability", event="characteristics.evaluate",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Cross-zone type additions require the complete source and shared type-layer owner")
    from .soulbond_templates import paired_characteristics_handler
    paired = paired_characteristics_handler(text, source_name=source_name or 'source')
    if paired is not None:
        return StaticRuntimeTemplate(compiled=paired, kind='static_ability', event='characteristics.evaluate',
            dependency_reason='Paired grants require trusted pairing and independently closed modifier capabilities')
    from .attached_control_templates import attached_control_handler
    control = attached_control_handler(text)
    if control is not None:
        return StaticRuntimeTemplate(compiled=control, kind="static_ability", event="characteristics.evaluate",
            dependency_reason="Static attached control requires its typed layer-two capability")
    attached = attached_characteristics_handler(text, source_name=source_name or "source")
    if attached is not None:
        return StaticRuntimeTemplate(compiled=attached, kind="static_ability", event="characteristics.evaluate",
            dependency_reason="Generic attached characteristics require a trusted continuous-effect capability")
    goad = None if source_is_class else attached_goad_handler(text, source_name=source_name or "source")
    if goad is not None:
        return StaticRuntimeTemplate(
            compiled=goad, kind="static_ability", event="characteristics.evaluate",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Attached goad requires its current static ability and declaration owners",
        )
    setting = None if source_is_class else fixed_characteristic_setting_handler(text, source_name=source_name)
    if setting is not None:
        return StaticRuntimeTemplate(compiled=setting, kind="static_ability", event="characteristics.evaluate",
            dependency_reason="Fixed public characteristic settings require closed layer and subject capabilities")
    return None


def _self_entry_counter_runtime_template(
    text: str,
    *,
    source_name: str | None,
    source_is_class: bool,
) -> StaticRuntimeTemplate | None:
    if source_name is None or source_is_class:
        return None
    from .fixed_self_entry_counter_templates import fixed_keyword_counter_entry_choice_handler
    from ..keyword_counters import KeywordCounterEntryChoiceSpec
    choice = fixed_keyword_counter_entry_choice_handler(text, source_name=source_name)
    fixed = choice or fixed_self_entry_counter_handler(text, source_name=source_name)
    if fixed is not None:
        return StaticRuntimeTemplate(
            compiled=fixed,
            kind="replacement_effect",
            event="zone.change",
            active_zone="all",
            mechanics=KeywordCounterEntryChoiceSpec.from_descriptor(choice[1]).mechanics if choice else (),
            dependency_reason=(
                "generic fixed self-entry counters depend on the canonical "
                "zone and counter replacement owners"
            ),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        )
    dynamic = dynamic_self_entry_counter_handler(text, source_name=source_name)
    if dynamic is None:
        return None
    return StaticRuntimeTemplate(
        compiled=dynamic,
        kind="replacement_effect",
        event="zone.change",
        active_zone="all",
        dependency_reason=(
            "dynamic self-entry counters depend on frozen public facts and "
            "the canonical zone and counter replacement owners"
        ),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )


def _graveyard_static_template(text: str, *, source_name: str | None, source_is_class: bool):
    from .conditional_granted_ability_templates import graveyard_static_characteristics_handler
    graveyard = None if source_is_class else graveyard_static_characteristics_handler(text, source_name=source_name or 'source')
    return None if graveyard is None else StaticRuntimeTemplate(
        compiled=graveyard, kind='static_ability', event='characteristics.evaluate', active_zone='graveyard',
        dependency_reason='Explicit graveyard grants require source-zone and live query capabilities')


def _chosen_static_template(text: str, *, source_name: str | None, source_is_class: bool):
    chosen = None if source_is_class else chosen_characteristics_handler(text, source_name=source_name or "source")
    return None if chosen is None else StaticRuntimeTemplate(
        compiled=chosen, kind='static_ability', event='characteristics.evaluate',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason='Chosen-value characteristics require the retained public entry designation owner')


def _static_damage_runtime_template(
    text: str,
    *,
    source_name: str | None,
    source_damageable: bool | None,
    source_permanent: bool,
    source_is_class: bool,
) -> StaticRuntimeTemplate | None:
    """Assemble closed damage handlers and their current-ability contract."""
    from ..entry_designations import LINKED_PLAYER_DAMAGE_HANDLER_ID
    from ..rules.damage_capability_shapes import (
        CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER, HALF_DAMAGE_PREVENTION_HANDLER, NONCOMBAT_PREVENTION_LIFE_GAIN_HANDLER,
    )
    from .counter_prevention_templates import fixed_counter_prevention_handler
    from .damage_templates import (
        CLASS_NONCOMBAT_OPPONENT_DAMAGE_TEMPLATE,
        CONTROLLED_SOURCE_TRIPLE_TEMPLATE,
        is_class_noncombat_opponent_damage,
    )

    if source_permanent and not source_is_class and " ".join(text.split()).casefold() == (
        "if a source you control would deal damage to an opponent, prevent that damage and each opponent mills that many cards."
    ):
        from ..semantic_runtime.damage_replacements import MILL_PREVENTION_DEPENDENCIES, opponents_mill_prevention_descriptor

        return StaticRuntimeTemplate(
            compiled=("source-controller-opponents-prevention-mill-v1", opponents_mill_prevention_descriptor(),
                      MILL_PREVENTION_DEPENDENCIES),
            kind="prevention_effect", event="damage",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Controlled-source opponent prevention mills each opponent by the incoming amount, even for unpreventable damage",
        )
    if source_permanent and not source_is_class and " ".join(text.split()).casefold() == (
        "if damage would be dealt to you, prevent that damage and mill twice that many cards."
    ):
        from ..semantic_runtime.damage_replacements import MILL_PREVENTION_DEPENDENCIES, mill_prevention_descriptor

        return StaticRuntimeTemplate(
            compiled=("controller-prevention-double-mill-v1", mill_prevention_descriptor(),
                      MILL_PREVENTION_DEPENDENCIES),
            kind="prevention_effect", event="damage",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Controller prevention mills twice the incoming amount, even for unpreventable damage",
        )
    if source_permanent and not source_is_class and re.fullmatch(
        r"If a source would deal damage to you, prevent that damage and put an incarnation counter on this enchantment\.",
        text.strip(), re.I,
    ):
        from ..semantic_runtime.damage_replacements import (
            STATIC_INCARNATION_PREVENTION_CAPABILITY, static_incarnation_prevention_descriptor,
        )

        return StaticRuntimeTemplate(
            compiled=("static-source-incarnation-prevention-v1", static_incarnation_prevention_descriptor(),
                      STATIC_INCARNATION_PREVENTION_CAPABILITY),
            kind="prevention_effect", event="damage",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Static prevention requires its original source and immediate incarnation counter result",
        )
    static_damage = (fixed_counter_prevention_handler(text, source_name=source_name or '')
                     if source_permanent and not source_is_class else None)
    static_damage = static_damage or static_damage_handler(text, card_name=source_name)
    if static_damage is None:
        return None
    from ..rules.prevention_component_shapes import OTHER_CREATURE_COUNTER_PREVENTION_HANDLER

    if ((source_is_class or not source_permanent)
            and static_damage[1]["handler_id"] == OTHER_CREATURE_COUNTER_PREVENTION_HANDLER):
        return None
    if source_is_class and source_permanent and is_class_noncombat_opponent_damage(static_damage):
        static_damage = (CLASS_NONCOMBAT_OPPONENT_DAMAGE_TEMPLATE, *static_damage[1:])
    elif (
        (source_is_class or not source_permanent)
        and (static_damage[0] == CONTROLLED_SOURCE_TRIPLE_TEMPLATE
             or static_damage[1]["handler_id"] in {
                 "replacement.damage.quantity.v2", "prevention.damage.fixed.untapped.v3",
                 NONCOMBAT_PREVENTION_LIFE_GAIN_HANDLER, CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER,
                 HALF_DAMAGE_PREVENTION_HANDLER, LINKED_PLAYER_DAMAGE_HANDLER_ID,
             })
    ):
        return None
    if (
        static_damage[1]["handler_id"]
        == "replacement.damage.redirect-to-source.v1"
        and source_damageable is False
    ):
        # Damage can be redirected only to an object that can receive damage.
        # Keeping this type check at compilation prevents a future artifact or
        # enchantment with superficially similar wording from being promoted
        # to a trusted program that can only fail at runtime.
        return None
    return StaticRuntimeTemplate(
        compiled=static_damage,
        kind=(
            "prevention_effect"
            if static_damage[1]["handler_id"].startswith("prevention.")
            else "replacement_effect"
        ),
        event=static_damage[1]["event"],
        dependency_reason=(
            "generic damage replacement depends on an untrusted rules "
            "capability"
        ),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )



def _conditional_stack_cascade_template(text, *, source_name):
    from .battlefield_cascade_grants import conditional_stack_cascade_handler

    compiled = conditional_stack_cascade_handler(text, source_name=source_name)
    if compiled is None:
        return None
    return StaticRuntimeTemplate(
        compiled=compiled, kind="static_ability", event=compiled[1]["event"],
        active_zone="stack", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason="Conditional self Cascade requires the typed stack characteristic and cast trigger",
    )


def _permanent_static_runtime_template(text, *, source_name, source_is_class, capability_profile):
    from ..rules.plot_cost_reduction import EVENT as PLOT_COST_EVENT, compiled_plot_cost_reduction

    if not source_is_class and (plot_price := compiled_plot_cost_reduction(text)):
        return StaticRuntimeTemplate(
            compiled=plot_price, kind="static_ability", event=PLOT_COST_EVENT,
            active_zone="battlefield", runtime_coverage=("static_ability", CURRENT_ABILITY_FRAGMENT_COVERAGE),
            dependency_reason="Plot price reduction requires its current controller and original special action",
        )
    from .experience_results import experience_static_modifier

    if source_name is not None and not source_is_class:
        experience = experience_static_modifier(text, source_name=source_name)
        if experience is not None:
            return StaticRuntimeTemplate(
                compiled=experience, kind="static_ability", event="characteristics.evaluate",
                dependency_reason="The exact experience modifier requires its current-controller layer owner",
                runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            )
    if re.fullmatch(r"Creature cards in graveyards and libraries can't enter the battlefield\.?", text.strip(), re.I):
        from ..semantic_runtime.entry_admission import (
            ENTRY_ADMISSION_CAPABILITY, ENTRY_ADMISSION_EVENT, creature_card_entry_prohibition_descriptor,
        )

        return StaticRuntimeTemplate(
            compiled=("creature-card-origin-entry-prohibition-v1", creature_card_entry_prohibition_descriptor(),
                      ENTRY_ADMISSION_CAPABILITY),
            kind="static_ability", event=ENTRY_ADMISSION_EVENT,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Creature-card entry prohibition requires the original zone admission owner",
        )
    """Select native static and replacement components for a permanent source."""
    from ..native_rules import native

    if native.AttachmentReassignment.attached_face_up_prohibition_text(text):
        from ..semantic_runtime.face_up_admission import (
            FACE_UP_ADMISSION_CAPABILITY, FACE_UP_ADMISSION_EVENT, attached_face_up_prohibition_descriptor,
        )

        return StaticRuntimeTemplate(
            compiled=("attached-face-up-prohibition-v1", attached_face_up_prohibition_descriptor(),
                      FACE_UP_ADMISSION_CAPABILITY),
            kind="static_ability", event=FACE_UP_ADMISSION_EVENT,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Face-up prohibition requires the exact current Aura attachment",
        )
    from .target_requirement_templates import flagbearer_target_requirement_template

    requirement = flagbearer_target_requirement_template(text)
    if requirement is not None:
        return StaticRuntimeTemplate(
            compiled=requirement, kind="static_ability", event=requirement[1]["event"],
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Flagbearer requires the shared cast and activation target-choice owner.",
        )
    counterpart = None if source_is_class else _combat_counterpart_lifelink_runtime_template(text)
    if counterpart is not None:
        return counterpart
    graveyard = _graveyard_static_template(text, source_name=source_name, source_is_class=source_is_class)
    if graveyard is not None:
        return graveyard
    designation = None if source_is_class else entry_designation_handler(text, source_name=source_name or "source")
    if designation is not None:
        return StaticRuntimeTemplate(compiled=designation, kind="replacement_effect", event="zone.change", active_zone="all", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), dependency_reason="Intrinsic entry designation requires the public replacement-choice owner")
    entry_counter = _self_entry_counter_runtime_template(
        text,
        source_name=source_name,
        source_is_class=source_is_class,
    )
    if entry_counter is not None:
        return entry_counter
    participation = _source_permanent_participation_template(
        text,
        source_name=source_name,
    )
    if participation is not None:
        return participation
    counter_maximum = _counter_maximum_template(
        text,
        source_name=source_name,
        source_is_class=source_is_class,
    )
    if counter_maximum is not None:
        return counter_maximum
    trigger_multiplier = _trigger_multiplier_template(text,source_name)
    if trigger_multiplier is not None:
        return trigger_multiplier
    from .venture_templates import fixed_venture_limit_template

    venture_limit = fixed_venture_limit_template(text)
    if venture_limit is not None:
        return StaticRuntimeTemplate(
            compiled=venture_limit, kind="static_ability", event="characteristics.evaluate",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Venture limits require current static components and turn history",
        )
    counter_quantity = static_counter_quantity_replacement_handler(
        text, source_is_class=source_is_class, capability_profile=capability_profile,
        source_name=source_name,
    )
    if counter_quantity is not None:
        return StaticRuntimeTemplate(
            compiled=counter_quantity,
            kind="replacement_effect",
            event="counter.place",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,)
                if source_is_class or counter_quantity[0] == "static-self-counter-plus-one-v2" else (),
            dependency_reason=(
                "generic counter-quantity replacement depends on an "
                "untrusted rules capability"
            ),
        )
    additional_token = static_additional_token_replacement_handler(text)
    if additional_token is not None:
        from ..semantic_runtime.token_replacements import MATCH_PENDING_ADDITIONAL_TOKEN_HANDLER_ID

        return StaticRuntimeTemplate(
            compiled=additional_token,
            kind="replacement_effect",
            event="token.create",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,)
                if additional_token[1]["handler_id"] == MATCH_PENDING_ADDITIONAL_TOKEN_HANDLER_ID else (),
            dependency_reason=(
                "generic additional-token replacement depends on an "
                "untrusted rules capability"
            ),
        )
    zone_replacement = static_zone_destination_replacement_handler(text)
    if zone_replacement is not None:
        return _zone_destination_template(zone_replacement)
    draw = _draw_template(text)
    if draw is not None:
        return draw
    return None


def static_runtime_template(
    text: str,
    *,
    source_name: str | None = None,
    source_damageable: bool | None = None,
    source_permanent: bool = True,
    source_is_class: bool = False,
    capability_profile: str | None = None,
) -> StaticRuntimeTemplate | None:
    """Select one closed static runtime production for an Oracle line."""

    if source_name is not None and not source_is_class:
        if cascade := _conditional_stack_cascade_template(text, source_name=source_name):
            return cascade

    self_spell_reduction = self_target_reduction_template(text) or self_spell_cost_reduction_handler(text)
    if self_spell_reduction is not None:
        return StaticRuntimeTemplate(
            compiled=self_spell_reduction,
            kind="static_ability",
            event="cast.cost.modify",
            active_zone="all",
            dependency_reason=(
                "self spell-cost reductions require their closed public-query "
                "capability"
            ),
            runtime_coverage=("self_cast_cost_reduction",),
        )

    if source_permanent and " ".join(text.casefold().split()) == (
        "if you would copy a spell one or more times, instead copy it that many times plus an additional time. "
        "you may choose new targets for the additional copy."
    ):
        from ..rules.additional_spell_copy import ADDITIONAL_SPELL_COPY_CAPABILITY, additional_spell_copy_descriptor
        from ..replacement.spell_copy_occurrence import COPY_EVENT

        return StaticRuntimeTemplate(
            compiled=("additional-spell-copy-v1", additional_spell_copy_descriptor(), ADDITIONAL_SPELL_COPY_CAPABILITY),
            kind="replacement_effect", event=COPY_EVENT, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Spell-copy replacement requires its event and copy-target owners",
        )

    if source_permanent:
        permanent = _permanent_static_runtime_template(
            text, source_name=source_name, source_is_class=source_is_class, capability_profile=capability_profile,
        )
        if permanent is not None:
            return permanent

    chosen = _chosen_static_template(text, source_name=source_name, source_is_class=source_is_class)
    if chosen is not None:
        return chosen
    continuous = _continuous_static_runtime_template(
        text,
        source_name=source_name,
        source_is_class=source_is_class,
    )
    if continuous is not None:
        return continuous
    if source_permanent and (mill_amount := re.fullmatch(
        r"If an opponent would mill one or more cards, they mill "
        r"(?P<quantity>that many cards plus four|twice that many cards) instead\.",
        text.strip(), re.I,
    )):
        from ..semantic_runtime.mill_replacements import (
            MILL_AMOUNT_CAPABILITY, MILL_AMOUNT_EVENT, mill_amount_descriptor,
        )

        operation = "double" if mill_amount["quantity"].casefold() == "twice that many cards" else "add_four"
        return StaticRuntimeTemplate(
            compiled=(f"opposing-mill-{operation.replace('_', '-')}-v1", mill_amount_descriptor(operation),
                      MILL_AMOUNT_CAPABILITY),
            kind="replacement_effect", event=MILL_AMOUNT_EVENT,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Mill amount replacement requires its positive instruction and affected-player ordering",
        )
    static_life = static_life_handler(text)
    if static_life is not None:
        from ..semantic_runtime.life_replacements import (
            LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID, OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID,
        )

        return StaticRuntimeTemplate(
            compiled=static_life,
            kind="replacement_effect",
            event="life.change",
            runtime_coverage=(
                (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
                if static_life[1]["handler_id"] in {LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID, OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID} else ()
            ),
            dependency_reason=(
                "generic life-change replacement depends on an untrusted "
                "rules capability"
            ),
        )
    return _static_damage_runtime_template(
        text, source_name=source_name, source_damageable=source_damageable,
        source_permanent=source_permanent, source_is_class=source_is_class,
    )
