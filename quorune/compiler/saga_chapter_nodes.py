from __future__ import annotations

"""Typed ordinary Saga chapter programs over the existing lore owner."""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..read_ahead import SagaChapterLine, saga_chapter_line
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.capabilities import CapabilityRegistry
from .dependency_gate import DependencyGate, dependency_gate, explicit_capabilities_gate
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual
from .saga_printed_cost_search import printed_mana_cost_artifact_search_template
from .source_tap_duration import controlled_saga_untap_restraint_template
from .phasing_nodes import controlled_saga_phase_out_template
from .oracle_source_text import without_ability_word_label


def _goad_and_hand_count_chapter(parsed):
    from ..goad_instruction import (
        HAND_COUNT_UNBLOCKABLE_MECHANIC, WATCHED_COMBAT_DRAW_MECHANIC,
        hand_count_unblockable_effect, hand_count_unblockable_schema,
        watched_combat_draw_effect, watched_combat_draw_schema,
    )

    body = parsed.body.casefold()
    if parsed.chapters == (1, 2) and body == (
        "for each opponent, tap up to one target creature that player controls. goad those creatures. "
        "until your next turn, whenever any of those creatures deals combat damage to a player, draw a card."
    ):
        return ("saga-goad-watched-combat-draw-v1", (watched_combat_draw_effect(),),
                watched_combat_draw_schema(), (WATCHED_COMBAT_DRAW_MECHANIC,))
    if parsed.chapters == (3,) and body == (
        "target creature you control gets +1/+1 until end of turn for each card in your hand and can't be blocked this turn."
    ):
        return ("saga-hand-count-and-unblockable-v1", (hand_count_unblockable_effect(),),
                hand_count_unblockable_schema(), (HAND_COUNT_UNBLOCKABLE_MECHANIC,))
    return None


SAGA_CHAPTER_TRIGGER_MECHANIC = "trigger-event-saga-chapter"
_LINKED_ASSIMILATION_TEMPLATE = "linked-assimilation-chapter-v1"

def _source_controlled_block_chapter(body):
    if body.casefold() != (
        "up to one target creature can't block for as long as you control this saga. the ring tempts you."
    ):
        return None
    from ..ring_model import RING_MECHANIC
    from ..rules.temporary_declaration_restrictions import (
        SOURCE_CONTROLLED_BLOCK_MECHANIC, source_controlled_block_effects, source_controlled_block_target_schema,
    )

    return ("source-controlled-block-ring-v1", source_controlled_block_effects(),
            source_controlled_block_target_schema(), (SOURCE_CONTROLLED_BLOCK_MECHANIC, RING_MECHANIC))


CompiledEffectTemplate = tuple[
    str | None,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
]
EffectCompiler = Callable[..., CompiledEffectTemplate]


def _announced_three_counter_chapter(body):
    if " ".join(body.casefold().split()) != (
        "distribute three +1/+1 counters among one, two, or three target creatures you control."
    ):
        return None
    from ..announced_counter_allocation import (
        ANNOUNCED_COUNTER_MECHANIC, announced_counter_effect, announced_counter_target_schema,
    )
    from ..rules.counter_target_set_shapes import QUANTIFIED_COUNTER_MECHANIC

    return (
        "announced-three-counter-targets-v1", (announced_counter_effect(),), announced_counter_target_schema(),
        ("cr-122-counters", "cr-115-targets", QUANTIFIED_COUNTER_MECHANIC, ANNOUNCED_COUNTER_MECHANIC),
    )


def _same_turn_noncreature_keyword(body):
    from ..event_spell_copy_model import SAME_TURN_CAST_KEYWORD_MECHANIC, same_turn_cast_keyword_effect

    if body.casefold() != (
        "whenever you cast a noncreature spell this turn, target creature you control gains double strike until end of turn."
    ):
        return None
    return "same-turn-noncreature-cast-keyword-v1", (same_turn_cast_keyword_effect(),), None, (
        SAME_TURN_CAST_KEYWORD_MECHANIC,
    )


def _same_turn_cast_counter(body):
    from ..event_spell_copy_model import SAME_TURN_CAST_COUNTER_MECHANIC, same_turn_cast_counter_effect

    if body.casefold() != (
        "whenever you cast a spell this turn, put a +1/+1 counter on target creature you control."
    ):
        return None
    return "same-turn-spell-cast-counter-v1", (same_turn_cast_counter_effect(),), None, (
        SAME_TURN_CAST_COUNTER_MECHANIC,
    )


# This parser emits a shape for recognition, not a runnable movement.
# Only the capability-checked face handler supplies the typed move.
_ATTACHMENT_ENTRY_RECOGNITION = "vault-101-aura-or-equipment-entry-v1"


def _vault_101_aura_or_equipment(body):
    from ..rules.vault_101_birthday_party import (
        CAPABILITY,
        MECHANIC,
        chapter_effect,
        matches_chapter_body,
    )

    if not matches_chapter_body(body):
        return None
    return (
        (_ATTACHMENT_ENTRY_RECOGNITION, (chapter_effect(),), None, (MECHANIC,)),
        (),
        (CAPABILITY, "attachment.action.controlled_aura_or_equipment", "attachment.aura.simple_object"),
    )


def _opponent_land_tap_and_front_return_chapter(line, *, card_name, declared_chapters):
    from ..rules.linked_exile_return_shapes import (
        saga_opponent_land_tap_return_capabilities, saga_opponent_land_tap_return_effects,
    )
    from ..rules.source_references import SourceReferenceSpec
    from . import regex_working_set as re

    printed = saga_chapter_line(line)
    if printed is None or printed.chapters != (3,) or declared_chapters != (1, 2, 3):
        return None
    body = without_ability_word_label(printed.body)
    if body is None:
        return None
    match = re.fullmatch(
        r"Tap all lands your opponents control\. Exile (?P<source>.+?), "
        r"then return it to the battlefield \(front face up\)\.",
        body, re.IGNORECASE,
    )
    if match is None or not SourceReferenceSpec(card_name).matches(match["source"]):
        return None
    effects = saga_opponent_land_tap_return_effects()
    required = saga_opponent_land_tap_return_capabilities(effects, None)
    if not required:
        return None
    return ("saga-opponent-land-tap-front-return-v1", effects, None, ()), required


def _next_creature_cast_entry_chapter(body):
    from ..next_creature_cast_entry_model import CAPABILITY, schedule_next_creature_entry_effect

    text = without_ability_word_label(body) or body
    if text.strip().removesuffix(".").casefold() != (
        "when you next cast a creature spell this turn, that creature enters with an additional +1/+1 counter on it"
    ):
        return None
    result = ("saga-next-creature-cast-entry-v1", (schedule_next_creature_entry_effect(),), None, ())
    return result, (), (CAPABILITY,)


def _graveyard_creatures_and_front_return_chapter(line, *, card_name, declared_chapters):
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from ..rules.linked_exile_return_shapes import (
        saga_graveyard_creatures_return_capabilities, saga_graveyard_creatures_return_effects,
    )
    from . import regex_working_set as re

    parsed = saga_chapter_line(line)
    if parsed is None or parsed.chapters != (3,) or declared_chapters != (1, 2, 3):
        return None
    match = re.fullmatch(
        r"Put all creature cards from all graveyards onto the battlefield under your control\. "
        r"Exile (?P<source>.+?), then return it to the battlefield \(front face up\)\.",
        without_ability_word_label(parsed.body) or parsed.body, re.IGNORECASE,
    )
    if match is None or not (
        source_self_permanent_type(match["source"]) == "enchantment"
        or SourceReferenceSpec(card_name).matches(match["source"])
    ):
        return None
    effects = saga_graveyard_creatures_return_effects()
    required = saga_graveyard_creatures_return_capabilities(effects, None)
    return (("saga-graveyard-creatures-front-return-v1", effects, None, ()), required) if required else None


def _budgeted_graveyard_creatures_and_front_return_chapter(line, *, card_name, declared_chapters):
    from ..native_rules import native
    from ..rules.linked_exile_return_shapes import (
        saga_budgeted_graveyard_creatures_return, saga_budgeted_graveyard_return_capabilities,
    )
    from ..rules.source_references import SourceReferenceSpec

    parsed = saga_chapter_line(line)
    if parsed is None or parsed.chapters != (3,) or declared_chapters != (1, 2, 3):
        return None
    source = native.native_saga_budgeted_graveyard_return_source(without_ability_word_label(parsed.body) or parsed.body)
    if source is None or not SourceReferenceSpec(card_name).matches(source):
        return None
    effects, target = saga_budgeted_graveyard_creatures_return()
    required = saga_budgeted_graveyard_return_capabilities(effects, target)
    return (("saga-budgeted-graveyard-creatures-front-return-v1", effects, target, ()), required) if required else None


def _opponent_token_chapter(body):
    """Recognize the closed per-opponent scope supported by the token result."""
    from ..semantic_runtime.tokens_counters_04_runtime import (
        VAULT_11_CH1_CAPABILITY, VAULT_11_CH1_DEPS, VAULT_11_CH1_OP, VAULT_11_CH1_TEMPLATE_ID,
    )

    if " ".join(body.split()) != "For each opponent, you create a 1/1 white Human Soldier creature token.":
        return None
    effect = {
        "op": VAULT_11_CH1_OP,
        "p2_b2_03_version": 1,
        "name": "Human Soldier",
        "characteristics": {
            "type_line": "Token Creature — Human Soldier",
            "colors": ["W"],
            "power": "1",
            "toughness": "1",
            "keywords": [],
        },
    }
    return (
        (VAULT_11_CH1_TEMPLATE_ID, (effect,), None, ("cr-111-tokens", "fixed-token-per-opponent")),
        (VAULT_11_CH1_CAPABILITY, *VAULT_11_CH1_DEPS),
    )


def _special_chapter_body(
    parsed: SagaChapterLine,
    *,
    line: str,
    card_name: str,
    printed_saga: bool,
    declared: tuple[int, ...],
    chapter_set_closed: bool,
    grant: tuple[CompiledEffectTemplate, tuple[OracleNode, ...], tuple[str, ...]] | None,
) -> tuple[CompiledEffectTemplate | None, tuple[OracleNode, ...], tuple[str, ...]]:
    """Choose a closed chapter-specific body before the generic effect compiler."""
    prepared = _same_turn_noncreature_keyword(parsed.body) if printed_saga and parsed.chapters == (3,) else None
    children = ()
    grant_dependencies = ()
    if prepared is None and printed_saga and chapter_set_closed:
        from ..rules.ascent_of_the_worthy import ascent_chapter_template

        ascent = ascent_chapter_template(parsed.chapters, parsed.body)
        if ascent is not None:
            prepared, grant_dependencies = ascent
    if prepared is None and printed_saga and chapter_set_closed and grant is None:
        settlement = _opponent_land_tap_and_front_return_chapter(
            line, card_name=card_name, declared_chapters=declared,
        ) or _graveyard_creatures_and_front_return_chapter(
            line, card_name=card_name, declared_chapters=declared,
        ) or _budgeted_graveyard_creatures_and_front_return_chapter(
            line, card_name=card_name, declared_chapters=declared,
        )
        if settlement is not None:
            prepared, grant_dependencies = settlement
    if prepared is None and printed_saga and chapter_set_closed and parsed.chapters == (1,):
        from ..rules.yojimbo_target import template as mixed_tapped_exile_template
        prepared = mixed_tapped_exile_template(parsed.body)
        if prepared is None and declared == (1, 2, 3) and (token := _opponent_token_chapter(parsed.body)):
            prepared, grant_dependencies = token
    if prepared is None and printed_saga and chapter_set_closed and parsed.chapters in {(1,), (2, 3)}:
        from ..semantic_runtime.bounce_exile_04_runtime import narfi_chapter_template
        narfi = narfi_chapter_template(parsed.chapters, parsed.body)
        if narfi is not None:
            prepared, children, grant_dependencies = narfi
    if prepared is None and printed_saga and chapter_set_closed and parsed.chapters == (2, 3):
        from .protected_attack_payment_templates import next_turn_attack_payment_template

        prepared = next_turn_attack_payment_template(parsed.body, card_name=card_name) or _same_turn_cast_counter(parsed.body)
        if prepared is None:
            vault_101 = _vault_101_aura_or_equipment(parsed.body)
            if vault_101 is not None:
                prepared, children, grant_dependencies = vault_101
            else:
                from ..semantic_runtime.tokens_counters_04_runtime import (
                    VAULT_11_VOTE_BODY,
                    VAULT_11_VOTE_CAPABILITY,
                    VAULT_11_VOTE_DEPS,
                    VAULT_11_VOTE_OP,
                )
                if " ".join(parsed.body.split()) == VAULT_11_VOTE_BODY:
                    prepared = (
                        "p2-b2-03-vault-11-secret-vote-v1",
                        ({"op": VAULT_11_VOTE_OP, "p2_b2_03_version": 1},),
                        None,
                        ("p2-b2-03",),
                    )
                    children = ()
                    grant_dependencies = (VAULT_11_VOTE_CAPABILITY, *VAULT_11_VOTE_DEPS)
    if prepared is None and printed_saga and chapter_set_closed and parsed.chapters == (4,):
        from ..native_rules import native
        from ..ring_model import RING_MECHANIC
        from ..rules.opponent_power_treasure import template as opponent_power_treasure_template
        from ..rules.targeted_control_set import (
            TARGETED_CONTROL_SET_MECHANICS, saga_control_and_ring_effects, targeted_control_set_schema,
            targeted_control_set_node_capabilities,
        )

        if declared == (1, 2, 3, 4) and native.OutcomeTemplates.saga_control_each_opponent_ring_text(parsed.body):
            effects = saga_control_and_ring_effects()
            schema = targeted_control_set_schema(per_opponent=True)
            required = targeted_control_set_node_capabilities(effects=effects, target_schema=schema)
            if required:
                prepared = (
                    "saga-opponents-control-and-ring-v1", effects, schema,
                    (*TARGETED_CONTROL_SET_MECHANICS, "fixed-per-player-target-set", RING_MECHANIC),
                )
                grant_dependencies = (*required, "counter.producer.saga_lore", "trigger.placement.apnap")
        else:
            prepared = opponent_power_treasure_template(parsed.body)
    if prepared is None and printed_saga and parsed.chapters == (1,):
        prepared = _source_controlled_block_chapter(parsed.body)
    if grant is not None and printed_saga and chapter_set_closed:
        prepared, children, grant_dependencies = grant
    if prepared is None and printed_saga and parsed.chapters == (1, 2):
        from .conditional_exile_templates import saga_chapter_per_player_nonsaga_exile

        prepared = (
            controlled_saga_untap_restraint_template(parsed.body)
            or controlled_saga_phase_out_template(parsed.body)
            or saga_chapter_per_player_nonsaga_exile(parsed.body)
        )
    if prepared is None and printed_saga and chapter_set_closed and parsed.chapters == (2,) and parsed.body == (
        "Each player gains control of all permanents they own."
    ):
        from ..owner_control_model import OWNER_CONTROL_CAPABILITY, OWNER_CONTROL_OPERATION

        restore = {"op": OWNER_CONTROL_OPERATION, "scope": "permanents", "source": "$source", "schema_version": 1}
        prepared = ("saga-owner-permanent-control-v1", (restore,), None, ())
        grant_dependencies = (OWNER_CONTROL_CAPABILITY, "continuous.control.fixed_resolution")
    if prepared is None and printed_saga and chapter_set_closed:
        next_creature = _next_creature_cast_entry_chapter(parsed.body)
        if next_creature is not None:
            return next_creature
        prepared = (printed_mana_cost_artifact_search_template(parsed.body)
                    or _announced_three_counter_chapter(parsed.body))
    return prepared, children, grant_dependencies


def _opponent_token_or_exile_chapter(parsed):
    if parsed.chapters == (2,) and parsed.body == (
        "For each opponent, you create a 2/2 colorless Robot Villain artifact creature token."
    ):
        from ..rules.saga_chapter_grants import (
            OPPONENT_TOKEN_TEMPLATE, opponent_token_capabilities, opponent_token_instruction,
        )

        return (OPPONENT_TOKEN_TEMPLATE, opponent_token_instruction(), None,
                ("public-query-effect-amount", "cr-111-tokens"), opponent_token_capabilities())
    from ..rules.p2_sa_09 import SINS_OF_THE_FATHER_CAPABILITY

    shared = (SINS_OF_THE_FATHER_CAPABILITY, "counter.producer.saga_lore", "trigger.placement.apnap")
    if parsed.chapters == (2,) and parsed.body == (
        "For each opponent, you create a 2/1 red Klingon Warrior creature token with haste."
    ):
        from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
        from ..query_effect_amount_model import PublicQueryAmountSpec, PUBLIC_QUERY_AMOUNT_CAPABILITY
        from ..rules.token_creation_capability_shapes import fixed_token_creation_node_capabilities
        from .token_templates import fixed_token_creation_effect_template

        definition = fixed_token_creation_effect_template(parsed.body.removeprefix("For each opponent, "))
        if definition is None:
            return None
        token_caps = fixed_token_creation_node_capabilities(
            effects=(definition.effect,), target_schema=None, mechanic_ids=set(definition.mechanics),
        )
        if not token_caps:
            return None
        quantity = PublicQueryAmountSpec(CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_OPPONENT_COUNT, schema_version=2,
        ))
        return ("sins-of-the-father-chapter-2-v1", {**definition.effect, "quantity": quantity.to_dict()},
                None, ("public-query-effect-amount", *definition.mechanics),
                (*shared, *token_caps, PUBLIC_QUERY_AMOUNT_CAPABILITY, "quantity_expression.public_player_count"))
    if parsed.chapters == (3,) and parsed.body == (
        "Exile target player's graveyard. Each opponent loses life equal to the number of creature cards exiled this way."
    ):
        from ..rules.public_exile_result_model import PublicExileFollowup, PUBLIC_EXILE_RESULT_MECHANIC
        from ..rules.public_zone_move_capability_shapes import fixed_public_zone_move_set_node_capabilities
        from .public_zone_move_templates import _graveyard_set_template

        movement = _graveyard_set_template("Exile target player's graveyard.")
        followup = PublicExileFollowup.creature_card_opponent_loss()
        followup.validate_move(movement.spec)
        effect = {"op": "move_public_zone_set", "source": "$source", "set": movement.spec.to_dict(),
                  "followup": followup.to_dict()}
        mechanics = ("fixed-public-zone-move", "fixed-public-zone-move-set", "exile", "cr-115-targets",
                     PUBLIC_EXILE_RESULT_MECHANIC)
        required = fixed_public_zone_move_set_node_capabilities(
            effects=(effect,), target_schema=movement.target_schema, mechanic_ids=mechanics,
        )
        if not required:
            return None
        return ("sins-of-the-father-chapter-3-v1", effect, movement.target_schema, mechanics,
                (*shared, *required, "zone.change.destination_replacement"))
    return None


def _repeated_chapter_instructions(parsed, *, printed_saga, chapter_set_closed, declared, node_id,
                                   line, span, capability_registry, capability_profile, residuals):
    """Bind each chapter threshold, including repeated printed instructions."""
    if printed_saga and chapter_set_closed and declared == (1, 2, 3):
        if result := _opponent_token_or_exile_chapter(parsed):
            from .gated_node import build_gated_triggered_node

            template, effect, target, mechanics, dependencies = result
            return (build_gated_triggered_node(
                node_id=node_id, line=line, span=span, dependencies=dependencies,
                capability_registry=capability_registry, capability_profile=capability_profile,
                residuals=residuals, event=f"saga.chapter.{parsed.chapters[0]}",
                reason="This chapter needs the complete token or committed graveyard result.",
                template_id=template, effects=(effect,), target_schema=target,
                mechanics=(SAGA_CHAPTER_TRIGGER_MECHANIC, "cr-714-sagas", *mechanics),
                runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "saga_chapter_dispatch", "apnap_trigger_placement"),
            ),)
    if printed_saga and chapter_set_closed and declared == (1, 2, 3, 4) and (
        parsed.chapters == (1, 2, 3) and parsed.body == (
            "Exile cards from the top of your library until you exile a legendary card. "
            "You may play that card for as long as this Saga remains on the battlefield. "
            "Put the rest of those exiled cards on the bottom of your library in a random order."
        ) or parsed.chapters == (4,) and parsed.body == (
            "Choose up to three Doctors. You may exile all other creatures. If you do, this Saga deals 13 damage to you."
        )
    ):
        from ..semantic_runtime.tokens_counters_01_runtime import (
            DAY_OF_DOCTOR_CH123_CAPABILITY, DAY_OF_DOCTOR_CH123_OP, DAY_OF_DOCTOR_CH123_RUNTIME_DEPS,
            DAY_OF_DOCTOR_CH123_TEMPLATE_ID, DAY_OF_DOCTOR_CH4_CAPABILITY, DAY_OF_DOCTOR_CH4_OP,
            DAY_OF_DOCTOR_CH4_RUNTIME_DEPS, DAY_OF_DOCTOR_CH4_TEMPLATE_ID,
        )
        from .gated_node import build_gated_triggered_node

        final = parsed.chapters == (4,)
        dependencies = ((DAY_OF_DOCTOR_CH4_CAPABILITY, *DAY_OF_DOCTOR_CH4_RUNTIME_DEPS)
                        if final else (DAY_OF_DOCTOR_CH123_CAPABILITY, *DAY_OF_DOCTOR_CH123_RUNTIME_DEPS))
        return tuple(build_gated_triggered_node(
            node_id=node_id if index == 0 else f"{node_id}:chapter:{chapter}",
            line=line, span=span, dependencies=dependencies, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals, event=f"saga.chapter.{chapter}",
            reason="A Saga chapter requires the complete original exile and play permission or Doctor choice.",
            template_id=DAY_OF_DOCTOR_CH4_TEMPLATE_ID if final else DAY_OF_DOCTOR_CH123_TEMPLATE_ID,
            effects=({"op": DAY_OF_DOCTOR_CH4_OP if final else DAY_OF_DOCTOR_CH123_OP, "p2_b2_17_version": 1},),
            mechanics=(SAGA_CHAPTER_TRIGGER_MECHANIC, "cr-714-sagas", "cr-406-exile",
                       "cr-120-damage" if final else "cr-610-3-duration"),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "saga_chapter_dispatch", "apnap_trigger_placement"),
        ) for index, chapter in enumerate(parsed.chapters))
    if (printed_saga and chapter_set_closed and parsed.chapters == (2, 3)
            and parsed.body == "For each non-Saga permanent, choose a counter on it. "
            "You may put an additional counter of that kind on that permanent."):
        from ..semantic_runtime.tokens_counters_06_runtime import (
            CAVES_CH23_CAPABILITY, CAVES_CH23_OP, CAVES_CH23_RUNTIME_DEPS, CAVES_CH23_TEMPLATE_ID,
        )
        from .gated_node import build_gated_triggered_node

        return tuple(build_gated_triggered_node(
            node_id=node_id if index == 0 else f"{node_id}:chapter:{chapter}",
            line=line, span=span, dependencies=(CAVES_CH23_CAPABILITY, *CAVES_CH23_RUNTIME_DEPS),
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event=f"saga.chapter.{chapter}",
            reason="The chapter requires a separate optional counter choice for each non-Saga permanent.",
            template_id=CAVES_CH23_TEMPLATE_ID, effects=({"op": CAVES_CH23_OP, "p2_b2_28_version": 1},),
            mechanics=(SAGA_CHAPTER_TRIGGER_MECHANIC, "cr-714-sagas", "cr-122-counters"),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "saga_chapter_dispatch", "apnap_trigger_placement"),
        ) for index, chapter in enumerate(parsed.chapters))
    if printed_saga and chapter_set_closed:
        from .partner_reference_triggers_templates import saga_reveal_partner_chapter_nodes

        if srp_nodes := saga_reveal_partner_chapter_nodes(
            node_id_prefix=node_id,
            line=line,
            material_line=line,
            span=span,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        ):
            return srp_nodes
    return None


def _resolve_chapter_template(parsed, *, line, card_name, printed_saga, declared, chapter_set_closed,
                              grant, effect_template):
    prepared, children, grant_dependencies = _special_chapter_body(
        parsed, line=line, card_name=card_name, printed_saga=printed_saga,
        declared=declared, chapter_set_closed=chapter_set_closed, grant=grant,
    )
    chapter_body = without_ability_word_label(parsed.body) or parsed.body
    if printed_saga and chapter_body.casefold().startswith("this saga "):
        chapter_body = f"{card_name} {chapter_body[len('this saga '):]}"
    template, effects, target_schema, mechanics = prepared or effect_template(
        chapter_body,
        card_name=card_name,
    )
    if prepared is None and printed_saga and chapter_set_closed:
        bounded = _goad_and_hand_count_chapter(parsed)
        if bounded is not None:
            template, effects, target_schema, mechanics = bounded
        else:
            from ..rules.legend_of_yangchen import yangchen_chapter_template
            from ..rules.summon_brynhildr import brynhildr_chapter_template
            from ..semantic_runtime.modal_spells_01_runtime import (
                DAY_OF_THE_MOON_CAPABILITY,
                DAY_OF_THE_MOON_RUNTIME_DEPS,
                day_of_the_moon_chapter_template,
            )
            if yangchen := yangchen_chapter_template(chapter_body):
                template, effects, target_schema, mechanics = yangchen
            elif brynhildr := brynhildr_chapter_template(chapter_body):
                template, effects, target_schema, mechanics = brynhildr
            elif day_of_the_moon := day_of_the_moon_chapter_template(chapter_body):
                template, effects, target_schema, mechanics = day_of_the_moon
                grant_dependencies = (*grant_dependencies, DAY_OF_THE_MOON_CAPABILITY, *DAY_OF_THE_MOON_RUNTIME_DEPS)
    return template, effects, target_schema, mechanics, children, grant_dependencies


def ordinary_saga_chapter_nodes(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str,
    printed_subtypes: Sequence[str],
    declared_chapters: Sequence[int],
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    effect_template: EffectCompiler,
    grant: tuple[CompiledEffectTemplate, tuple[OracleNode, ...], tuple[str, ...]] | None = None,
) -> tuple[OracleNode, ...] | None:
    """Lower one ordinary printed chapter into one node per event threshold."""

    parsed = saga_chapter_line(material_line)
    if parsed is None:
        return None
    printed_saga = "saga" in {value.casefold() for value in printed_subtypes}
    declared = tuple(declared_chapters)
    chapter_set_closed = bool(declared) and set(parsed.chapters).issubset(declared)
    repeated = _repeated_chapter_instructions(
        parsed, printed_saga=printed_saga, chapter_set_closed=chapter_set_closed, declared=declared,
        node_id=node_id, line=line, span=span, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if repeated is not None:
        return repeated
    if printed_saga and declared == (1, 2, 3) and grant is None:
        grant = _assimilation_chapter(parsed, node_id, span)
    template, effects, target_schema, mechanics, children, grant_dependencies = _resolve_chapter_template(
        parsed, line=line, card_name=card_name, printed_saga=printed_saga, declared=declared,
        chapter_set_closed=chapter_set_closed, grant=grant, effect_template=effect_template,
    )
    recognized = printed_saga and chapter_set_closed and template is not None
    dependencies = (
        "cr-603-handling-triggered-abilities",
        SAGA_CHAPTER_TRIGGER_MECHANIC,
        *mechanics,
    )
    extra_trusted_mechs: set[str] = set()
    if recognized:
        from ..rules.keyword_counter_choice import (
            REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC,
            reanimation_keyword_counter_choice_node_capabilities,
        )
        from ..rules.eot_subtype_combat_damage import (
            MECHANIC as EOT_SUBTYPE_COMBAT_DAMAGE_MECHANIC,
            eot_subtype_combat_damage_node_capabilities,
        )
        if REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC in mechanics:
            if kcc_caps := reanimation_keyword_counter_choice_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=set(mechanics),
            ):
                grant_dependencies = (*grant_dependencies, *kcc_caps)
                extra_trusted_mechs.update(m for m in mechanics if m in {
                    "cr-115-targets", "fixed-target-reanimation", REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC,
                })
        if EOT_SUBTYPE_COMBAT_DAMAGE_MECHANIC in mechanics:
            if eot_caps := eot_subtype_combat_damage_node_capabilities(effects, target_schema):
                grant_dependencies = (*grant_dependencies, *eot_caps)
                extra_trusted_mechs.update(m for m in mechanics if m in {
                    "cr-120-damage", EOT_SUBTYPE_COMBAT_DAMAGE_MECHANIC,
                })
    gate = dependency_gate(
        mechanics=dependencies if recognized else (),
        effects=effects if recognized else (),
        target_schema=target_schema if recognized else None,
        trusted_mechanics=(frozenset(trusted_mechanics) | extra_trusted_mechs) if extra_trusted_mechs else trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=grant_dependencies,
    )
    if capability_registry is None and template == _LINKED_ASSIMILATION_TEMPLATE:
        # The ordinary no-registry fallback checks mechanics only. These chapters
        # additionally require the explicit linked owner, even with trusted mechanics.
        required = explicit_capabilities_gate(
            grant_dependencies, capability_registry=None, capability_profile=capability_profile,
        )
        gate = DependencyGate(
            blockers=(*gate.blockers, *required.blockers), capabilities=required.capabilities,
        )
    if not recognized:
        blocker = (
            "ordinary Saga chapter requires a printed Saga with contiguous "
            "declared chapter symbols and an independently exact body"
        )
        residual_id = append_residual(
            residuals,
            kind="saga_chapter",
            text=line,
            span=span,
            reason=blocker,
            blockers=(
                "ordinary Saga chapter event binding",
                "exact typed chapter effect body",
            ),
        )
        return (
            OracleNode(
                node_id=node_id,
                kind="triggered_ability",
                text=line,
                span=span,
                active_zone="battlefield",
                event="unresolved",
                lowerable=False,
                exact=False,
                residual_ids=(residual_id,),
            ),
        )
    residual_ids = (
        gate.blocked_residuals(
            residuals,
            text=line,
            span=span,
            reason="Saga chapter depends on untrusted typed capabilities",
        )
    )
    triggers = tuple(
        OracleNode(
            node_id=(
                node_id
                if index == 0
                else f"{node_id}:chapter:{chapter}"
            ),
            kind="triggered_ability",
            text=line,
            span=span,
            active_zone="battlefield",
            event=f"saga.chapter.{chapter}",
            lowerable=template != _ATTACHMENT_ENTRY_RECOGNITION,
            exact=not gate.blockers,
            template_id=f"ordinary-saga-chapter-{chapter}-v1",
            effects=effects,
            target_schema=target_schema,
            mechanics=dependencies,
            residual_ids=residual_ids,
            **gate.node_capabilities(closure_is_not_none=True),
            runtime_coverage=(
                CURRENT_ABILITY_FRAGMENT_COVERAGE,
                "saga_chapter_dispatch",
                "apnap_trigger_placement",
            ),
        )
        for index, chapter in enumerate(parsed.chapters)
    )
    return (*triggers, *children)


def _assimilation_chapter(parsed: SagaChapterLine, node_id: str, span: SourceSpan):
    """Only the I/III pair needs a link. II uses the ordinary snapshot anthem."""
    if parsed.chapters == (1,) and parsed.body == "Assimilate target nonartifact creature an opponent controls.":
        chapter = 1
    elif parsed.chapters == (3,) and parsed.body == (
        "Exile the Borg assimilated with this Saga, then return it to the battlefield under its owner's control."
    ):
        chapter = 3
    else:
        return None
    from ..rules import linked_assimilation_chapters as linked

    face, separator, _ = node_id.rpartition(":n")
    first_line = span.line - chapter + 1
    if not face or not separator or first_line < 1:
        return None
    binding = linked.chapter_pair(face, first_line)
    template = (
        _LINKED_ASSIMILATION_TEMPLATE, (linked.instruction(chapter, binding),),
        linked.target_schema() if chapter == 1 else None, (),
    )
    return template, (), linked.dependencies(chapter)


__all__ = [
    "SAGA_CHAPTER_TRIGGER_MECHANIC",
    "ordinary_saga_chapter_nodes",
]
