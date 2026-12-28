"""One attack per opponent if able, optionally against a specified defending side."""

from ..combat_constraints import DeclarationRequirement
from ..team import TeamLedger
from .rdup_6_common import (
    combat_attack_requirement_node,
    matches_normalized_rule_line,
    source_has_trusted_battlefield_capability,
)

CAPABILITY = "combat.requirement.opponent_must_attack_controller_or_planeswalker"
TEMPLATE = "opponent-must-attack-controller-or-planeswalker-v1"
EVENT = "combat.declaration.requirement"
EFFECT = {"op": "opponent_must_attack_controller_or_planeswalker", "version": 1}
DEPENDENCIES = (CAPABILITY, "combat.declaration.typed_components")
_TEXT = "each opponent must attack you or a planeswalker you control with at least one creature each combat if able."
ANY_DEFENDER_TEXT = "each opponent must attack with at least one creature each combat if able."
ANY_DEFENDER_TEMPLATE = "opponent-must-attack-any-defender-v1"
ANY_DEFENDER_EFFECT = {"op": "opponent_must_attack_any_defender", "version": 1}
ANY_DEFENDER_DEPENDENCIES = ("combat.declaration.typed_components",)


def matches_opponent_must_attack_line(material_line: str) -> bool:
    return matches_normalized_rule_line(material_line, _TEXT)


def opponent_must_attack_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    from ..compiler.oracle_source_text import without_ability_word_label

    body = without_ability_word_label(material_line)
    any_defender = body is not None and matches_normalized_rule_line(body, ANY_DEFENDER_TEXT)
    return combat_attack_requirement_node(
        node_id=node_id,
        line=line,
        material_line=body if any_defender else material_line,
        span=span,
        expected_text=ANY_DEFENDER_TEXT if any_defender else _TEXT,
        dependencies=ANY_DEFENDER_DEPENDENCIES if any_defender else DEPENDENCIES,
        reason="Opponent-wide attack requirement depends on untrusted capability contracts",
        template_id=ANY_DEFENDER_TEMPLATE if any_defender else TEMPLATE,
        event=EVENT,
        effect=ANY_DEFENDER_EFFECT if any_defender else EFFECT,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )


def opponent_must_attack_player_requirements(
    host, attacking_seats, *, domains, active_seats,
) -> tuple[DeclarationRequirement, ...]:
    if not domains:
        return ()
    from .wars_toll_attack_rule import wars_toll_attack_groups

    wt_groups = wars_toll_attack_groups(
        host, attacking_seats, domains=domains, active_seats=active_seats,
    )
    ledger = TeamLedger.read(host.state)
    result: list[object] = []
    sources = sorted(
        (card for card in host.state.cards.values() if card.zone == "battlefield" and not card.phased_out),
        key=lambda card: card.ref,
    )
    for source in sources:
        controller = source.controller
        if controller not in active_seats:
            continue
        if not any(ledger.are_opponents(controller, seat) for seat in attacking_seats):
            continue
        directed = source_has_trusted_battlefield_capability(host, source, event=EVENT, capability=CAPABILITY)
        unrestricted = source_has_trusted_battlefield_capability(
            host, source, event=EVENT, capability=ANY_DEFENDER_DEPENDENCIES[0], template=ANY_DEFENDER_TEMPLATE,
        )
        if not (directed or unrestricted):
            continue
        planeswalkers = sorted(
            card.ref for card in host.state.cards.values()
            if card.zone == "battlefield" and not card.phased_out and card.controller == controller
            and "planeswalker" in host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
        ) if directed else ()
        # A shared declaration still owes one attack per opposing player.
        for seat in attacking_seats:
            if not ledger.are_opponents(controller, seat):
                continue
            variables = (tuple(sorted(domains)) if len(attacking_seats) == 1 else
                         tuple(card.ref for card in sources if card.controller == seat and card.ref in domains))
            allowed = {option for ref in variables for option in domains[ref]}
            if unrestricted and allowed:
                result.append(DeclarationRequirement(
                    requirement_id=f"opponent-must-attack-any:{source.logical_object_id}:{controller}:{seat}",
                    kind="option_used_in", options=tuple(sorted(allowed)),
                    variables=variables if len(attacking_seats) > 1 else (),
                    label=f"{seat} must attack with at least one creature if able.",
                ))
            if not directed:
                continue
            options = tuple(opt for opt in (controller, *planeswalkers) if opt in allowed)
            if options:
                result.append(DeclarationRequirement(
                    requirement_id=f"opponent-must-attack:{source.logical_object_id}:{controller}:{seat}",
                    kind="option_used_in", options=options,
                    variables=variables if len(attacking_seats) > 1 else (),
                    label=f"{seat} must attack {controller} or a planeswalker they control with at least one creature if able.",
                ))
    result.extend(wt_groups)
    return tuple(result)
