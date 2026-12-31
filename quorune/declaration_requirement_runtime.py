from __future__ import annotations

"""Runtime projection of typed declaration requirement fragments."""

from typing import Any, Mapping, Sequence

from .ability_fragments import declaration_requirement_specs
from .combat_constraints import DeclarationRequirement
from .model import CardInstance
from .combat_entry_activations import encore_attack_requirement


def _other_player_requirement(
    attacker: CardInstance,
    active_seats: Sequence[str],
    *,
    excluded: str,
    requirement_id: str,
    name: str,
) -> DeclarationRequirement:
    # Only players satisfy this preference. Legality and optional attack
    # costs stay in the declaration solver, including when no player fits.
    return DeclarationRequirement(
        requirement_id=requirement_id,
        kind="choose_option_in",
        variable=attacker.ref,
        options=tuple(seat for seat in active_seats if seat not in {attacker.controller, excluded}),
        label=f"{name} attacks a player other than {excluded} if able.",
    )


def typed_attacker_requirements(
    host: Any,
    attacker: CardInstance,
    *,
    active_seats: Sequence[str],
    error_type: type[Exception],
    goading_players: Sequence[str] | None = None,
) -> list[DeclarationRequirement]:
    """Return attack requirements, including designations independent of abilities."""

    from .rules.chosen_attack_turn import chosen_attack_turn_requirements
    from .rules.etb_each_opponent_effect import controlled_attack_each_combat_requirements
    from .semantic_runtime.static_control_04_runtime import random_opponent_attack_requirements
    result = list(chosen_attack_turn_requirements(host.state, attacker))
    result.extend(controlled_attack_each_combat_requirements(host, attacker))
    result.extend(random_opponent_attack_requirements(host, attacker, active_seats=active_seats))
    from .rules.temporary_attack_requirements import current_combat_token_attack_requirement
    requirement = current_combat_token_attack_requirement(host, attacker)
    if requirement is not None:
        result.append(requirement)
    from .rules.bound_static_declarations import bound_declaration_requirements
    from .continuous_effect_state import active_resolution_declaration_rule_effects
    from .declaration_fragments import DeclarationRequirementTemplate
    from .maximum_hand_size import collect_game_rule_effects

    has_live_requirement = any(
        entry.kind == "resolution_declaration_rule"
        and isinstance(entry.spec.restriction, DeclarationRequirementTemplate)
        and entry.spec.live_query is not None
        for entry in collect_game_rule_effects(host.state.continuous_effects or ())
    )
    query_row = host._public_object_query_result(attacker) if has_live_requirement else None
    matched = sorted(active_resolution_declaration_rule_effects(host.state, attacker, query_row=query_row),
                     key=lambda effect: (effect.timestamp, effect.effect_id))
    intrinsic=tuple(enumerate(
        declaration_requirement_specs(
            host._effective_ability_fragments(attacker, error_type=error_type)
        )
    ))
    resolved = tuple((f"resolved:{effect.effect_id}", effect.restriction) for effect in matched
                     if isinstance(effect.restriction, DeclarationRequirementTemplate) and effect.controlled_source is None)
    for effect in matched:
        if (effect.live_query is None or not isinstance(effect.restriction, DeclarationRequirementTemplate)
                or effect.expires_on_next_turn_of is None):
            continue
        excluded = effect.expires_on_next_turn_of
        result.append(_other_player_requirement(
            attacker, active_seats, excluded=excluded,
            requirement_id=f"attack:{attacker.ref}:other-player:{effect.effect_id}",
            name=host.display_name(attacker.object_id),
        ))
    for index, requirement in (*intrinsic,*bound_declaration_requirements(host,attacker,error_type=error_type),*resolved):
        if requirement.kind == "attack_specific_player" and requirement.defender in active_seats:
            result.append(DeclarationRequirement(
                requirement_id=f"attack:{attacker.ref}:specific-player:{index}",
                kind="choose_option", variable=attacker.ref, option=requirement.defender,
                label=f"{host.display_name(attacker.object_id)} attacks {requirement.defender} this combat if able.",
            ))
        if requirement.kind != "attack_each_combat":
            continue
        result.append(
            DeclarationRequirement(
                requirement_id=f"attack:{attacker.ref}:each-combat:{index}",
                kind="choose",
                variable=attacker.ref,
                label=(
                    f"{host.display_name(attacker.object_id)} attacks this "
                    "combat if able."
                ),
            )
        )
    encore_opponent = encore_attack_requirement(attacker)
    from .rules.enchanted_player_requirements import enchanted_player_attacker_requirements
    result.extend(enchanted_player_attacker_requirements(host,attacker,error_type=error_type))
    if encore_opponent in active_seats:
        result.append(
            DeclarationRequirement(
                requirement_id=(
                    f"attack:{attacker.ref}:encore:{encore_opponent}"
                ),
                kind="choose_option",
                variable=attacker.ref,
                option=encore_opponent,
                label=(
                    f"{host.display_name(attacker.object_id)} attacks "
                    f"{encore_opponent} this combat if able."
                ),
            )
        )
    if goading_players is None:
        # CR 701.15b. Direct queries need the same timed and attached
        # designations as the engine's precomputed declaration snapshot.
        from .semantic_runtime.combat_metadata import active_goading_players

        goading_players = active_goading_players(host, attacker)
    for goader in goading_players:
        name = host.display_name(attacker.object_id)
        result.extend((
            DeclarationRequirement(
                requirement_id=f"attack:{attacker.ref}:goad:{goader}:attack",
                kind="choose",
                variable=attacker.ref,
                label=f"{name} attacks this combat if able because {goader} goaded it.",
            ),
            _other_player_requirement(
                attacker, active_seats, excluded=goader, name=name,
                requirement_id=f"attack:{attacker.ref}:goad:{goader}:other",
            ),
        ))
    return result


def typed_blocker_requirements(
    host: Any,
    blockers_by_ref: Mapping[str, CardInstance],
    *,
    error_type: type[Exception],
    domains: Mapping[str, Sequence[str]] | None = None,
) -> list[DeclarationRequirement]:
    from .rules.opponent_block_control import required_blockers
    from .rules.source_block_pairs import active_required_block_pairs
    result: list[DeclarationRequirement] = required_blockers(host,blockers_by_ref,domains or {})
    for effect_id, attacker_ref, blocker_ref in active_required_block_pairs(host.state):
        if blocker_ref in blockers_by_ref:
            result.append(DeclarationRequirement(
                requirement_id=f"block:{blocker_ref}:{attacker_ref}:pair:{effect_id}",
                kind="choose_option", variable=blocker_ref, option=attacker_ref,
                label="This creature blocks the designated attacker this turn if able.",
            ))
    for requirement in host.state.combat.blocking_requirements:
        attacker=host.state.cards.get(requirement.attacker.object_id)
        if (attacker is None or attacker.zone != 'battlefield' or attacker.phased_out
                or attacker.logical_object_id != requirement.attacker.logical_object_id
                or attacker.object_id not in host.state.combat.attackers):
            continue
        if requirement.blocker is None:
            result.append(DeclarationRequirement(
                requirement_id=requirement.requirement_id, kind='option_used', option=attacker.ref,
                label='This attacker must be blocked this combat if able.',
            ))
            continue
        blocker=host.state.cards.get(requirement.blocker.object_id)
        if (blocker is None or blocker.zone!='battlefield'
                or blocker.logical_object_id!=requirement.blocker.logical_object_id or blocker.phased_out
                or blocker.ref not in blockers_by_ref):continue
        result.append(DeclarationRequirement(requirement_id=requirement.requirement_id,kind='choose_option',
            variable=blocker.ref,option=attacker.ref,label='This creature blocks the required attacker this combat if able.'))
    from .rules.block_capacity import active_resolved_block_capacity_rules
    for blocker_ref, blocker in blockers_by_ref.items():
        attacking_options = () if domains is None else domains.get(blocker_ref, ())
        if attacking_options:
            result.extend(
                DeclarationRequirement(
                    requirement_id=f"block:{blocker_ref}:{attacker_ref}:required:{rule.effect_id}",
                    kind="choose_option", variable=blocker_ref, option=attacker_ref,
                    label="This creature blocks each attacking creature if able.",
                )
                for rule in active_resolved_block_capacity_rules(host, blocker) if rule.require_each_attacker
                for attacker_ref in attacking_options
            )
        fragments = host._effective_ability_fragments(
            blocker,
            error_type=error_type,
        )
        from .rules.bound_static_declarations import bound_declaration_requirements
        from .continuous_effect_state import active_resolution_declaration_rule_effects
        from .declaration_fragments import DeclarationRequirementTemplate
        resolved = ((f"resolved:{rule.effect_id}", rule.restriction)
                    for rule in active_resolution_declaration_rule_effects(host.state, blocker)
                    if isinstance(rule.restriction, DeclarationRequirementTemplate))
        for index, requirement in (*enumerate(declaration_requirement_specs(fragments)),
                *bound_declaration_requirements(host,blocker,error_type=error_type), *resolved):
            if requirement.kind == "block_each_combat":
                result.append(
                    DeclarationRequirement(
                        requirement_id=(
                            f"block:{blocker_ref}:each-combat:{index}"
                        ),
                        kind="choose",
                        variable=blocker_ref,
                        label=(
                            f"{host.display_name(blocker.object_id)} blocks "
                            "this combat if able."
                        ),
                    )
                )
    return result


def typed_attacker_block_requirements(
    host: Any,
    attacker: CardInstance,
    domains: Mapping[str, Sequence[str]],
    blockers_by_ref: Mapping[str, CardInstance],
    *,
    error_type: type[Exception],
) -> list[DeclarationRequirement]:
    result: list[DeclarationRequirement] = []
    from .rules.all_blocker_requirements import current_attacker_block_requirements
    for index, requirement in current_attacker_block_requirements(host,attacker,error_type=error_type):
        if requirement.kind == "must_be_blocked":
            result.append(
                DeclarationRequirement(
                    requirement_id=f"block:{attacker.ref}:if-able:{index}",
                    kind="option_used",
                    option=attacker.ref,
                    label=(
                        f"{host.display_name(attacker.object_id)} must be "
                        "blocked if able."
                    ),
                )
            )
            continue
        if requirement.kind != "all_able_blockers":
            continue
        for blocker_ref, legal in domains.items():
            if attacker.ref not in legal:
                continue
            blocker = blockers_by_ref[blocker_ref]
            result.append(
                DeclarationRequirement(
                    requirement_id=(
                        f"block:{blocker_ref}:{attacker.ref}:all:{index}"
                    ),
                    kind="choose_option",
                    variable=blocker_ref,
                    option=attacker.ref,
                    label=(
                        f"{host.display_name(blocker.object_id)} blocks "
                        f"{host.display_name(attacker.object_id)} if able."
                    ),
                )
            )
    from .semantic_runtime.combat_triggers_12_runtime import nacatl_exact_one_blocker_requirement

    exact_one = nacatl_exact_one_blocker_requirement(host, attacker)
    if exact_one is not None:
        result.append(exact_one)
    return result


__all__ = [
    "typed_attacker_requirements",
    "typed_attacker_block_requirements",
    "typed_blocker_requirements",
]
