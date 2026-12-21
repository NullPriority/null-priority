"""Lower exact Khans and Dragons branches on a face with the paired entry choice."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_designations import KHANS_DRAGONS_FACTIONS
from ..rules.citadel_siege import CITADEL_SIEGE_ORACLE_PAIR, citadel_siege_branch
from ..rules.khans_dragons_faction import FACTION_COVERAGE, khans_dragons_branch, palace_siege_branch
from ..rules.frontier_siege import (
    FRONTIER_SIEGE_DRAGONS_LINE,
    FRONTIER_SIEGE_KHANS_LINE,
    frontier_siege_branch,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_ENTRY = "as this enchantment enters, choose khans or dragons."

_LOWERED_PAIRS = {
    (
        "• khans — at the beginning of your upkeep, exile the top card of your library. "
        "until end of turn, you may play that card.",
        "• dragons — whenever a creature you control leaves the battlefield, "
        "this enchantment deals 1 damage to any target.",
    ): khans_dragons_branch,
    (
        "• khans — at the beginning of your upkeep, "
        "return target creature card from your graveyard to your hand.",
        "• dragons — at the beginning of your upkeep, "
        "each opponent loses 2 life and you gain 2 life.",
    ): palace_siege_branch,
    CITADEL_SIEGE_ORACLE_PAIR: citadel_siege_branch,
    (
        FRONTIER_SIEGE_KHANS_LINE,
        FRONTIER_SIEGE_DRAGONS_LINE,
    ): frontier_siege_branch,
}


def khans_dragons_face_compiler(fallback, source):
    if not source or source[0] != _ENTRY:
        return fallback
    from _quorune_rules_native import native_matches_khans_dragons_pair

    if not native_matches_khans_dragons_pair(source):
        return fallback
    branch = _LOWERED_PAIRS.get((source[1], source[2]))
    if branch is None:
        # Monastery Siege matches the native
        # Khans/Dragons entry pair, but fail closed until their remaining
        # branch runtime contracts exist.
        return fallback
    choices = dict(zip(source[1:], KHANS_DRAGONS_FACTIONS, strict=True))
    return paired_trigger_compiler(fallback, choices, branch, FACTION_COVERAGE)


def paired_trigger_compiler(fallback, choices, branch, coverage):

    def compile_ability(**fields):
        line = fields["line"]
        faction = choices.get(" ".join(line.casefold().split()))
        if faction is None:
            return fallback(**fields)
        event, template, condition, effects, targets, mechanics, required = branch(faction)
        gate = explicit_capabilities_gate(required, capability_registry=fields["capability_registry"],
                                          capability_profile=fields["capability_profile"])
        span = fields["span"]
        blocked = (append_residual(
            fields["residuals"], kind="dependency_contract", text=line, span=span,
            reason="The faction trigger requires the entry choice and its full result", blockers=gate.blockers,
        ),) if gate.blockers else ()
        closure = gate.closure
        return OracleNode(
            node_id=fields["node_id"], kind="triggered_ability", text=line, span=span,
            active_zone="battlefield", event=event, event_condition=condition, effects=effects,
            target_schema=targets, lowerable=True, exact=not blocked, template_id=template,
            mechanics=("cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger", *mechanics),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, coverage), residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

    return compile_ability
