"""Opponent-wide combat requirement to attack the controller or a planeswalker they control."""

from ..combat_constraints import DeclarationRequirement
from ..team import TeamLedger

CAPABILITY = "combat.requirement.opponent_must_attack_controller_or_planeswalker"
TEMPLATE = "opponent-must-attack-controller-or-planeswalker-v1"
EVENT = "combat.declaration.requirement"
EFFECT = {"op": "opponent_must_attack_controller_or_planeswalker", "version": 1}
DEPENDENCIES = (CAPABILITY, "combat.declaration.typed_components")
_TEXT = "each opponent must attack you or a planeswalker you control with at least one creature each combat if able."


def matches_opponent_must_attack_line(material_line: str) -> bool:
    return " ".join(material_line.casefold().replace("’", "'").split()) == _TEXT


def opponent_must_attack_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_opponent_must_attack_line(material_line):
        return None
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual

    gate = explicit_capabilities_gate(
        DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason="Opponent-wide attack requirement depends on untrusted capability contracts",
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="static_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event=EVENT,
        lowerable=True,
        exact=not blocked,
        template_id=TEMPLATE,
        effects=(dict(EFFECT),),
        target_schema=None,
        mechanics=("cr-508-declare-attackers-step",),
        runtime_coverage=(),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _source_has_requirement(host, card) -> bool:
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return False
    oracle_id = getattr(card, "oracle_id", None)
    if not oracle_id:
        record = host.card_record(card) if hasattr(host, "card_record") else None
        oracle_id = getattr(record, "oracle_id", None)
    if not oracle_id:
        return False
    for program in semantics.programs_for_oracle(oracle_id):
        if (program.event == EVENT
                and program.active_zone == "battlefield"
                and CAPABILITY in program.capability_dependencies
                and host.semantic_program_is_current_trusted(program)):
            return True
    return False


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
    allowed_options = {opt for options in domains.values() for opt in options}
    result: list[object] = []
    sources = sorted(
        (card for card in host.state.cards.values() if card.zone == "battlefield" and not card.phased_out),
        key=lambda card: card.ref,
    )
    for source in sources:
        controller = source.controller
        if controller not in active_seats or not _source_has_requirement(host, source):
            continue
        if not any(ledger.are_opponents(controller, seat) for seat in attacking_seats):
            continue
        planeswalkers = sorted(
            card.ref for card in host.state.cards.values()
            if card.zone == "battlefield" and not card.phased_out and card.controller == controller
            and "planeswalker" in host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
        )
        options = tuple(opt for opt in (controller, *planeswalkers) if opt in allowed_options)
        if not options:
            continue
        result.append(
            DeclarationRequirement(
                requirement_id=f"opponent-must-attack:{source.logical_object_id}:{controller}",
                kind="option_used_in",
                options=options,
                label=(
                    f"Attack {controller} or a planeswalker {controller} controls "
                    "with at least one creature each combat if able."
                ),
            )
        )
    result.extend(wt_groups)
    return tuple(result)
