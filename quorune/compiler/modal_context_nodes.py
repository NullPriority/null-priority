from __future__ import annotations

"""Composition owner for typed modal trigger and activation blocks."""

from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping, Sequence

from ..event_counter_reference import attached_attack_counter_context_matches
from ..rules.optional_saga_death_returns import bind_optional_saga_death_scope
from .event_counter_results import entry_event_counter_result
from .ir_model import OracleNode, OracleResidual, SourceSpan
from .modal_templates import fixed_nonrepeating_modal_template
from .captured_counter_keyword_mode import captured_counter_keyword_mode


_MODAL_BODY_SENTINEL = "__quorune_fixed_nonrepeating_modal_body__"
_SORCERY_TIMING_SUFFIX = " Activate only as a sorcery."
NodeCompiler = Callable[..., OracleNode | None]


@dataclass(frozen=True, slots=True)
class FixedModalContextBlocks:
    """Precompiled modal rows with source-order residual insertion."""

    nodes: Mapping[int, tuple[tuple[OracleNode, ...], tuple[OracleResidual, ...]]]
    consumed_rows: frozenset[int]

    def append_to(
        self,
        row_index: int,
        *,
        nodes: list[OracleNode],
        residuals: list[OracleResidual],
    ) -> bool:
        if row_index in self.consumed_rows:
            return True
        result = self.nodes.get(row_index)
        if result is None:
            return False
        (node, *granted_children), block_residuals = result
        residual_offset = len(residuals)
        remapped_ids = tuple(
            f"r{residual_offset + int(residual_id[1:])}"
            for residual_id in node.residual_ids
        )
        residuals.extend(
            replace(
                residual,
                residual_id=f"r{residual_offset + index}",
            )
            for index, residual in enumerate(block_residuals, 1)
        )
        nodes.append(replace(node, residual_ids=remapped_ids))
        nodes.extend(granted_children)
        return True


def _modal_block_end(
    material_rows: Sequence[tuple[str, str, SourceSpan]],
    start: int,
) -> int:
    end = start + 1
    while (
        end < len(material_rows)
        and material_rows[end][1].startswith("• ")
    ):
        end += 1
    return end


def _equipped_attack_binding(header: str, *, card_name: str):
    if not header.casefold().startswith(("whenever equipped creature attacks,", "when equipped creature attacks,")):
        return None
    from .fixed_counter_trigger_nodes import fixed_counter_trigger_binding

    binding = fixed_counter_trigger_binding(header, card_name=card_name)
    if binding is None or not attached_attack_counter_context_matches(
        event=binding.event.value, active_zone=binding.active_zone,
        event_condition=binding.event_condition,
    ):
        return None
    return binding


def _controlled_combat_recipient_branch(header, body):
    if not header.casefold().startswith("whenever a creature you control deals combat damage to a player, choose one "):
        return None
    from ..combat_damage_library_exile import combat_damage_color_cast_exile_effect
    from ..goad_instruction import GOAD_MECHANIC
    from ..rules.combat_damage_library_access import combat_damage_recipient_goad
    from .impulse_access_templates import IMPULSE_ACCESS_MECHANIC_ID

    printed = " ".join(body.casefold().replace("\u2019", "'").split())
    if printed == "goad target creature that player controls.":
        effect, target = combat_damage_recipient_goad()
        return "combat-damage-recipient-goad-v1", (effect,), target, (GOAD_MECHANIC, "cr-115-targets")
    if printed == (
        "exile the top card of that player's library. until end of turn, you may cast that card "
        "and you may spend mana as though it were mana of any color to cast that spell."
    ):
        return ("combat-damage-recipient-color-cast-v1", (combat_damage_color_cast_exile_effect(),),
                None, (IMPULSE_ACCESS_MECHANIC_ID,))
    return None


def _bind_combat_recipient_modes(node, target_schema):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.combat_damage_library_access import (
        combat_damage_recipient_modal_schema_is_exact, controlled_combat_damage_player_condition,
        uses_combat_damage_recipient_modes,
    )

    if node is None or not uses_combat_damage_recipient_modes(target_schema):
        return node
    condition = controlled_combat_damage_player_condition(node.event_condition)
    if (node.event != "damage.dealt" or node.active_zone != "battlefield"
            or condition is None or not combat_damage_recipient_modal_schema_is_exact(target_schema)):
        return None
    return replace(
        node, event_condition=condition,
        runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE))),
    )


def _bind_distinct_graveyard_mode_occurrence(node, target_schema):
    """Use the committed before-zone occurrence for the versioned graveyard modal."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.event_subscriptions import GRAVEYARD_DEPARTURE_LOOKBACK_EVENT
    from ..rules.modal_selection import uses_distinct_turn_graveyard_modes

    if node is None or not uses_distinct_turn_graveyard_modes(target_schema):
        return node
    if node.event != "card.leave_graveyard" or "one_or_more_event_batch" not in node.runtime_coverage:
        return None
    return replace(
        node, event=GRAVEYARD_DEPARTURE_LOOKBACK_EVENT,
        runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE))),
    )


def _bind_bounded_counter_removal_modes(node, target_schema):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.chosen_counter_removal import bounded_counter_removal_modes_match, uses_bounded_counter_removal

    if node is None or not uses_bounded_counter_removal(target_schema):
        return node
    if not bounded_counter_removal_modes_match(
        event=node.event, active_zone=node.active_zone,
        event_condition=node.event_condition, target_schema=target_schema,
    ):
        return None
    return replace(node, runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE))))


def _reflexive_modal_attack_node(
    *, node_id, rows, oracle_text, card_name, effect_template,
    capability_registry, capability_profile,
):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
    from ..reflexive_trigger_model import (
        MODAL_REFLEXIVE_PROGRAM_VERSION, REFLEXIVE_PAYMENT_MECHANIC, ReflexiveTriggerProgram,
    )
    from ..rules.reflexive_payment_shapes import reflexive_payment_node_capabilities
    from .dependency_gate import explicit_capabilities_gate
    from .fixed_effect_payment_templates import fixed_effect_payment_spec
    from .ir_model import OracleNode, OracleResidual
    from .source_self_effect_templates import pin_source_result_incarnation

    header = " ".join(rows[0][1].replace("’", "'").split())
    if header.casefold() != "whenever you attack, you may sacrifice another creature. when you do, choose two —":
        return None
    payment = fixed_effect_payment_spec("sacrifice another creature")
    if payment is None or payment.kind != "sacrifice":
        return None
    synthetic_rows = ((rows[0][0], "Choose two —", rows[0][2]), *rows[1:])

    def compile_branch(body: str):
        return pin_source_result_incarnation(effect_template(body, card_name=card_name))

    modal = fixed_nonrepeating_modal_template(synthetic_rows, compile_effect=compile_branch)
    if modal is None or modal.minimum_modes != 2 or modal.maximum_modes != 2:
        return None
    _template, _modal_effects, modal_schema, modal_mechanics = modal.compiled()
    child = ReflexiveTriggerProgram(
        effects=(),
        target_schema=modal_schema,
        mechanic_ids=modal_mechanics,
        schema_version=MODAL_REFLEXIVE_PROGRAM_VERSION,
    )
    payment_effect = {
        "op": "offer_optional_mana_payment",
        "schema_version": 4,
        "player": "$controller",
        "payment": payment.to_dict(),
        "reflexive_program": child.to_dict(),
    }
    outer_mechanics = tuple(dict.fromkeys((
        "cr-603-handling-triggered-abilities",
        "trigger-event-normalized-public-action",
        FIXED_EFFECT_PAYMENT_MECHANIC,
        REFLEXIVE_PAYMENT_MECHANIC,
        *modal_mechanics,
    )))
    required = reflexive_payment_node_capabilities(
        effects=(payment_effect,),
        target_schema=None,
        mechanic_ids=outer_mechanics,
    )
    if not required:
        return None
    deps = tuple(sorted({*required, "trigger.effect.fixed_event", "trigger.event.normalized_public_action"}))
    gate = explicit_capabilities_gate(
        deps, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    span = SourceSpan(rows[0][2].start, rows[-1][2].end, rows[0][2].line)
    block_text = oracle_text[span.start : span.end]
    residuals = (
        (OracleResidual(
            residual_id="r1",
            kind="dependency_contract",
            text=block_text,
            span=span,
            material=True,
            reason="reflexive modal attack trigger depends on untrusted rules dependencies",
            blockers=gate.blockers,
        ),)
        if gate.blockers
        else ()
    )
    node = OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=block_text,
        span=span,
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        effects=(payment_effect,),
        target_schema=None,
        lowerable=True,
        exact=not residuals,
        template_id="reflexive-sacrifice-another-choose-two-attack-v1",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"),
        mechanics=outer_mechanics,
        residual_ids=tuple(r.residual_id for r in residuals),
        **gate.node_capabilities(),
    )
    return (node,), residuals


def _tapped_land_entry_modal_node(*, node_id, rows, oracle_text, capability_registry, capability_profile):
    from ..native_rules import native
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.entry_permanent_results import (
        TAPPED_LAND_ENTRY_MODAL_TEMPLATE, tapped_land_entry_modal_condition,
        tapped_land_entry_modal_dependencies, tapped_land_entry_modal_schema,
    )
    from .gated_node import build_gated_triggered_node

    text_rows = [" ".join(row[1].split()) for row in rows]
    if len(text_rows) != 3 or not native.native_tapped_land_entry_modal_text(*text_rows):
        return None
    span = SourceSpan(rows[0][2].start, rows[-1][2].end, rows[0][2].line)
    text = oracle_text[span.start:span.end]
    residuals: list[OracleResidual] = []
    node = build_gated_triggered_node(
        node_id=node_id, line=text, span=span,
        dependencies=tapped_land_entry_modal_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
        event="permanent.enter", event_condition=tapped_land_entry_modal_condition(),
        reason="Tapped land entry modes require the committed land and both original tap-state branches",
        template_id=TAPPED_LAND_ENTRY_MODAL_TEMPLATE, target_schema=tapped_land_entry_modal_schema(),
        mechanics=("fixed-nonrepeating-modal", "fixed-entry-permanent-result",
                   "tap-and-untap", "cr-115-targets", "cr-603-handling-triggered-abilities"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )
    return (node,), tuple(residuals)


def _attack_or_opponent_spell_target_modal_node(*, node_id, rows, oracle_text, capability_registry, capability_profile):
    from ..native_rules import native
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..fixed_top_exile import CHOSEN_IMPULSE_MECHANIC
    from ..rules.target_announcements import (
        ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_TEMPLATE, attack_or_opponent_spell_target_modal_condition,
        attack_or_opponent_spell_target_modal_dependencies, attack_or_opponent_spell_target_modal_schema,
    )
    from .gated_node import build_gated_triggered_node

    text_rows = [" ".join(row[1].split()) for row in rows]
    if len(text_rows) != 3 or not native.native_attack_or_opponent_spell_target_modal_text(*text_rows):
        return None
    span = SourceSpan(rows[0][2].start, rows[-1][2].end, rows[0][2].line)
    text = oracle_text[span.start:span.end]
    residuals: list[OracleResidual] = []
    node = build_gated_triggered_node(
        node_id=node_id, line=text, span=span,
        dependencies=attack_or_opponent_spell_target_modal_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
        event="creature.attacks", event_condition=attack_or_opponent_spell_target_modal_condition(),
        reason="Both announcement events require the exact damage and chosen exile modes",
        template_id=ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_TEMPLATE,
        target_schema=attack_or_opponent_spell_target_modal_schema(),
        mechanics=("fixed-nonrepeating-modal", "cr-120-damage", CHOSEN_IMPULSE_MECHANIC,
                   "cr-603-handling-triggered-abilities"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription"),
    )
    return (node,), tuple(residuals)


def _sole_player_attack_modes(node_id, rows, oracle_text, capability_registry, capability_profile):
    if len(rows) != 3 or tuple(" ".join(row[1].split()).replace("’", "'").casefold() for row in rows) != (
        "whenever a creature you control attacks a player, if no other creatures are attacking that player, choose one —",
        "• standoff — it gains double strike until end of turn.",
        "• ghost — it can't be blocked this turn.",
    ):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.attack_batches import sole_player_attack_condition
    from ..rules.attack_event_results import (
        PLAYER_ATTACK_MODE_COVERAGE, PLAYER_ATTACK_MODE_TEMPLATE, player_attack_mode_capabilities, player_attack_modes,
    )
    from .gated_node import build_gated_triggered_node

    schema = player_attack_modes()
    branches = (mechanic for mode in schema["modes"].values() for mechanic in mode["mechanics"])
    span = SourceSpan(rows[0][2].start, rows[-1][2].end, rows[0][2].line)
    residuals: list[OracleResidual] = []
    node = build_gated_triggered_node(
        node_id=node_id, line=oracle_text[span.start:span.end], span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        template_id=PLAYER_ATTACK_MODE_TEMPLATE, dependencies=player_attack_mode_capabilities(schema),
        event="creature.attacks", event_condition=sole_player_attack_condition(), target_schema=schema,
        mechanics=tuple(dict.fromkeys(("fixed-nonrepeating-modal", "cr-603-handling-triggered-abilities",
                                      "fixed-typed-event-effect-trigger", "trigger-event-normalized-public-action",
                                      *branches))),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", PLAYER_ATTACK_MODE_COVERAGE),
        reason="Player attack modes require a sole declared attacker, an intervening check and both temporary results",
    )
    return (node,), tuple(residuals)


def _dragon_damage_modes(node_id, rows, oracle_text, capability_registry, capability_profile):
    if len(rows) != 4 or tuple(" ".join(row[1].split()).replace("’", "'") for row in rows) != (
        "Whenever one or more Dragons you control deal combat damage to an opponent, "
        "choose one that hasn't been chosen this turn —",
        "• Destroy target artifact that opponent controls.",
        "• This creature deals 4 damage to each other opponent.",
        "• Exile the top card of your library. You may play it this turn.",
    ):
        return None
    from ..rules.controlled_subtype_damage_batch import COMBAT_EVENT, opposing_subtype_combat_condition
    from ..rules.p2_b39 import DRAGON_MODES_DEPENDENCIES, DRAGON_MODES_MECHANIC, dragon_combat_modes
    from .gated_node import build_gated_triggered_node

    span = SourceSpan(rows[0][2].start, rows[-1][2].end, rows[0][2].line)
    residuals = []
    node = build_gated_triggered_node(
        node_id=node_id, line=oracle_text[span.start:span.end], span=span, dependencies=DRAGON_MODES_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=COMBAT_EVENT, event_condition=opposing_subtype_combat_condition("dragon"),
        reason="Grouped Dragon hits require three distinct modes and the original damaged opponent.",
        template_id="controlled-dragon-combat-damage-modes-v1", effects=(), target_schema=dragon_combat_modes(),
        mechanics=("fixed-nonrepeating-modal", DRAGON_MODES_MECHANIC, "cr-115-targets",
                   "destroy-permanent", "cr-120-damage", "fixed-impulse-access"),
    )
    return (node,), tuple(residuals)


def _combat_player_pair_modes(node_id, rows, oracle_text, capability_registry, capability_profile):
    from .modal_templates import combat_player_pair_template
    from .gated_node import build_gated_triggered_node
    from ..rules.modal_selection import PLAYER_PAIR_DEPENDENCIES, PLAYER_PAIR_TEMPLATE, player_pair_condition

    schema = combat_player_pair_template(tuple(row[1] for row in rows))
    if schema is None:
        return None
    span = SourceSpan(rows[0][2].start, rows[-1][2].end, rows[0][2].line)
    residuals = []
    branches = (mechanic for mode in schema["modes"].values() for mechanic in mode["mechanics"])
    node = build_gated_triggered_node(
        node_id=node_id, line=oracle_text[span.start:span.end], span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        template_id=PLAYER_PAIR_TEMPLATE, dependencies=PLAYER_PAIR_DEPENDENCIES,
        event="step.begin", event_condition=player_pair_condition(), target_schema=schema,
        mechanics=tuple(dict.fromkeys(("fixed-nonrepeating-modal", "cr-603-handling-triggered-abilities",
                                      "fixed-typed-event-effect-trigger", "trigger-event-normalized-public-action",
                                      *branches))),
        reason="Beginning-of-combat modes require a decline or two distinct player targets and all three results.",
    )
    return (node,), tuple(residuals)


def _specialized_modal_trigger_node(
    *,
    node_id: str,
    rows: Sequence[tuple[str, str, SourceSpan]],
    oracle_text: str,
    card_name: str,
    capability_registry: Any,
    capability_profile: str,
    effect_template: Any,
) -> tuple[tuple[OracleNode, ...], tuple[OracleResidual, ...]] | None:
    """Match complete trigger blocks before composing a header with individual modes."""
    if pair := _combat_player_pair_modes(node_id, rows, oracle_text, capability_registry, capability_profile):
        return pair
    if attack := _sole_player_attack_modes(node_id, rows, oracle_text, capability_registry, capability_profile):
        return attack
    if dragon := _dragon_damage_modes(node_id, rows, oracle_text, capability_registry, capability_profile):
        return dragon
    if reflexive_attack := _reflexive_modal_attack_node(
        node_id=node_id, rows=rows, oracle_text=oracle_text, card_name=card_name,
        effect_template=effect_template,
        capability_registry=capability_registry, capability_profile=capability_profile,
    ):
        return reflexive_attack

    if tapped_land := _tapped_land_entry_modal_node(
        node_id=node_id, rows=rows, oracle_text=oracle_text,
        capability_registry=capability_registry, capability_profile=capability_profile,
    ):
        return tapped_land

    return _attack_or_opponent_spell_target_modal_node(
        node_id=node_id, rows=rows, oracle_text=oracle_text,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )


def _context_node(
    *,
    node_id: str,
    oracle_id: str,
    face_id: str,
    rows: Sequence[tuple[str, str, SourceSpan]],
    oracle_text: str,
    card_name: str,
    type_line: str,
    keywords: Sequence[str],
    trusted_mechanics: frozenset[str],
    capability_registry: Any,
    capability_profile: str,
    effect_template: Any,
    activated_or_event_node: NodeCompiler,
    trigger_node: NodeCompiler,
) -> tuple[tuple[OracleNode, ...], tuple[OracleResidual, ...]] | None:
    if trigger := _specialized_modal_trigger_node(
        node_id=node_id,
        rows=rows,
        oracle_text=oracle_text,
        card_name=card_name,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        effect_template=effect_template,
    ):
        return trigger

    from .temporary_quoted_ability_nodes import temporary_land_mana_mode_nodes
    from .modal_token_branches import other_attacker_token_mode
    from .attack_event_results import vehicle_attack_first_strike_mode
    from ..rules.other_attacker_token_modes import MECHANIC as OTHER_ATTACKERS_MECHANIC, validate_other_attacker_modal_schema

    binding = _equipped_attack_binding(rows[0][1], card_name=card_name)
    mode_rows = iter(rows[1:])
    granted_children: list[OracleNode] = []
    role_children: tuple[OracleNode, ...] = ()
    self_entry_modes = " ".join(rows[0][1].casefold().split()) in {
        "when this creature enters, choose one —", "when this creature enters, choose one -",
    }

    def compile_mode(body: str):
        nonlocal role_children
        line, _material, span = next(mode_rows)
        if self_entry_modes and not role_children and capability_registry is not None:
            from .role_token_nodes import compiled_role_creation, role_creation_parts, role_definition_children

            parsed = role_creation_parts(body)
            if parsed is not None and parsed[2] is not None and parsed[2].get("count") == 1:
                role, target_ref, target_schema = parsed
                definition = role_definition_children(
                    role=role, oracle_id=oracle_id, face_id=face_id, node_id=node_id,
                    line=line, span=span, capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
                if definition is not None:
                    fragments, role_children = definition
                    return compiled_role_creation(role, target_ref, target_schema, fragments)
        if vehicle := vehicle_attack_first_strike_mode(rows[0][1], body):
            return vehicle
        if attackers := other_attacker_token_mode(rows[0][1], body):
            return attackers
        if combat := _controlled_combat_recipient_branch(rows[0][1], body):
            return combat
        from ..rules.ertai_entry_modes import mode_template as ertai_mode
        expected=f'when {card_name} enters, choose up to one —'.casefold()
        if ' '.join(rows[0][1].split()).casefold()==expected and (entry_mode:=ertai_mode(body)) is not None:
            return entry_mode
        ordinary = effect_template(body, card_name=card_name)
        if ordinary[0] is not None:
            return ordinary
        captured = captured_counter_keyword_mode(rows[0][1], body, card_name=card_name)
        if captured is not None:
            return captured
        if binding is not None:
            counter = entry_event_counter_result(
                binding, body, effect_template=effect_template, card_name=card_name,
            )
            if counter is not None:
                return counter[0]
        grant = temporary_land_mana_mode_nodes(body=body, line=line, span=span, oracle_id=oracle_id,
            face_id=face_id, compile_inner=activated_or_event_node, effect_template=effect_template,
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile)
        if grant is None:
            return ordinary
        compiled, child = grant
        granted_children.append(child)
        return compiled

    header_line, header_material, header_span = rows[0]
    timing = ""
    modal_rows = rows
    if header_material.casefold().endswith(": choose one." + _SORCERY_TIMING_SUFFIX.casefold()):
        timing = header_material[-len(_SORCERY_TIMING_SUFFIX):]
        prefix = header_material[:-len("Choose one.") - len(timing)]
        modal_rows = ((header_line, prefix + "Choose one —", header_span), *rows[1:])
    modal = fixed_nonrepeating_modal_template(
        modal_rows,
        compile_effect=compile_mode,
    )
    if modal is None or not modal.context_prefix:
        return None
    template, effects, target_schema, mechanics = bind_optional_saga_death_scope(modal, card_name).compiled()
    if OTHER_ATTACKERS_MECHANIC in mechanics:
        try:
            validate_other_attacker_modal_schema(target_schema)
        except (TypeError, ValueError):
            return None

    modal_effect_template = _modal_context_effect_template(
        template, effects, target_schema, mechanics, effect_template,
    )
    synthetic_line = f"{modal.context_prefix}{_MODAL_BODY_SENTINEL}{timing}"
    span = SourceSpan(rows[0][2].start, rows[-1][2].end, rows[0][2].line)
    scratch_residuals: list[OracleResidual] = []
    node = activated_or_event_node(
        node_id=node_id,
        line=synthetic_line,
        material_line=synthetic_line,
        span=span,
        card_name=card_name,
        type_line=type_line,
        keywords=keywords,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=scratch_residuals,
        effect_template=modal_effect_template,
    )
    if node is None and not timing:
        node = trigger_node(
            node_id=node_id,
            line=synthetic_line,
            span=span,
            card_name=card_name,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=scratch_residuals,
            effect_template=modal_effect_template,
        )
    return _finish_modal_context_node(
        node=node, target_schema=target_schema, mechanics=mechanics, timing=timing,
        role_children=role_children, capability_registry=capability_registry, capability_profile=capability_profile,
        modal=modal, oracle_text=oracle_text, span=span, granted_children=granted_children,
        scratch_residuals=scratch_residuals, OTHER_ATTACKERS_MECHANIC=OTHER_ATTACKERS_MECHANIC,
    )


def _modal_context_effect_template(template, effects, target_schema, mechanics, effect_template):
    def compile_effect(body: str, **kwargs: Any):
        if body == _MODAL_BODY_SENTINEL:
            return template, effects, target_schema, mechanics
        return effect_template(body, **kwargs)

    return compile_effect


def _finish_modal_context_node(*, node, target_schema, mechanics, timing, role_children, capability_registry,
        capability_profile, modal, oracle_text, span, granted_children, scratch_residuals, OTHER_ATTACKERS_MECHANIC):
    node = _bind_combat_recipient_modes(node, target_schema)
    node = _bind_distinct_graveyard_mode_occurrence(node, target_schema)
    node = _bind_bounded_counter_removal_modes(node, target_schema)
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if node is not None and OTHER_ATTACKERS_MECHANIC in mechanics:
        node = replace(node, runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE))))
    from ..rules.ertai_entry_modes import FIELD as ERTAI_FIELD
    from ..rules.effect_shape_walkers import contains_nested_key
    if node is not None and contains_nested_key(target_schema,ERTAI_FIELD):
        node=replace(node,runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage,CURRENT_ABILITY_FRAGMENT_COVERAGE))))
    if node is None or not node.lowerable or (timing and node.event != "activate"):
        return None
    if role_children:
        if (node.event, node.active_zone) != ("permanent.enter.self", "battlefield"):
            return None
        dependencies = tuple(sorted({*node.capability_dependencies, *(
            cap for child in role_children for cap in child.capability_dependencies
        )}))
        closure = capability_registry.closure(dependencies, profile=capability_profile)
        if not closure.trusted:
            return None
        node = replace(node, capability_dependencies=dependencies, capability_closure=closure.reachable,
                       capability_profile=closure.profile, capability_fingerprint=closure.fingerprint)
    if modal.minimum_modes == 0:
        from ..rules.modal_selection import optional_trigger_mode_context_dependencies

        if not optional_trigger_mode_context_dependencies(
            target_schema, event=node.event, active_zone=node.active_zone, event_condition=node.event_condition,
        ):
            return None
    from ..rules.modal_selection import distinct_turn_trigger_context_matches, has_distinct_turn_trigger_modes

    if has_distinct_turn_trigger_modes(target_schema) and not distinct_turn_trigger_context_matches(
        event=node.event, active_zone=node.active_zone, event_condition=node.event_condition, schema=target_schema,
    ):
        return None
    block_text = oracle_text[span.start : span.end]
    return (
        (replace(node, text=block_text, span=span), *granted_children, *role_children),
        tuple(
            replace(residual, text=block_text, span=span)
            for residual in scratch_residuals
        ),
    )


def fixed_nonrepeating_modal_context_blocks(
    *,
    material_rows: Sequence[tuple[str, str, SourceSpan]],
    oracle_id: str,
    face_id: str,
    oracle_text: str,
    card_name: str,
    type_line: str,
    keywords: Sequence[str],
    trusted_mechanics: frozenset[str],
    capability_registry: Any,
    capability_profile: str,
    effect_template: Any,
    activated_or_event_node: NodeCompiler,
    trigger_node: NodeCompiler,
) -> FixedModalContextBlocks:
    """Compile every disjoint header-plus-bullet modal context block."""

    nodes: dict[int, tuple[tuple[OracleNode, ...], tuple[OracleResidual, ...]]] = {}
    consumed_rows: set[int] = set()
    for start in range(len(material_rows)):
        if start in consumed_rows:
            continue
        end = _modal_block_end(material_rows, start)
        if end - start < 3:
            continue
        result = _context_node(
            node_id=f"{face_id}:n{start + 1}",
            oracle_id=oracle_id,
            face_id=face_id,
            rows=material_rows[start:end],
            oracle_text=oracle_text,
            card_name=card_name,
            type_line=type_line,
            keywords=keywords,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            effect_template=effect_template,
            activated_or_event_node=activated_or_event_node,
            trigger_node=trigger_node,
        )
        if result is None:
            continue
        nodes[start] = result
        consumed_rows.update(range(start + 1, end))
    return FixedModalContextBlocks(nodes, frozenset(consumed_rows))


__all__ = [
    "FixedModalContextBlocks",
    "fixed_nonrepeating_modal_context_blocks",
]
