"""Pair a controlled nontoken death exile with an optional finality upkeep return."""
from hashlib import sha256

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from ..rules.linked_death_upkeep import (
    DEATH_CONDITION, DEATH_DEPENDENCIES, RETURN_DEPENDENCIES, UPKEEP_CONDITION, instruction,
    GRAVEYARD_COMBAT_VERSION, GRAVEYARD_TARGET, GRAVEYARD_EXILE_DEPENDENCIES,
    SOURCE_COMBAT_DAMAGE, COMBAT_RETURN_DEPENDENCIES, VERSION,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual

_DEATH = re.compile(r"Whenever a nontoken creature you control dies, exile it\.", re.I)


def linked_death_upkeep_compiler(fallback, *, material_rows, card_name, permanent, graveyard_pair_only=False):
    if not permanent:
        return fallback
    from ..rules import linked_death_cast as cast

    death = [span.line for _, text, span in material_rows if text.casefold() == cast.DEATH.casefold()]
    activation = [span.line for _, text, span in material_rows
                  if text.casefold() == f"{cast.PRICE}: {cast.BODY}".casefold()]
    if not graveyard_pair_only and len(death) == len(activation) == 1:
        def compile_death(**values):
            from .draw_templates import trigger_ability_word_material_line

            span = values["span"]
            if span.line != death[0]:
                return fallback(**values)
            material = trigger_ability_word_material_line(values.get("material_line") or values["line"])
            if material.casefold() != cast.DEATH.casefold():
                return fallback(**values)
            gate = explicit_capabilities_gate(cast.DEPS, capability_registry=values["capability_registry"],
                                              capability_profile=values["capability_profile"])
            closure = gate.closure
            blocked = gate.blockers or (() if closure and closure.trusted else (f"capability:{cast.CAPABILITY}",))
            residuals = (append_residual(
                values["residuals"], kind="dependency_contract", text=values["line"], span=span,
                reason="Controlled subtype death exile requires the linked cast and zone-change owners",
                blockers=blocked,
            ),) if blocked else ()
            return OracleNode(
                node_id=values["node_id"], kind="triggered_ability", text=values["line"], span=span,
                active_zone="battlefield", event="creature.dies", event_condition=cast.CONDITION,
                lowerable=True, exact=not blocked, residual_ids=residuals,
                template_id="controlled-subtype-linked-death-exile-v1",
                effects=(cast.instruction("exile"),), runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change"),
                capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
            )

        return compile_death
    source = SourceReferenceSpec(card_name).regex_pattern
    upkeep = re.compile(
        rf"At the beginning of your upkeep, you may put a creature card exiled with (?:this artifact|{source}) "
        r"onto the battlefield under your control with a finality counter on it\.", re.I,
    )
    exiles = [span.line for _, text, span in material_rows if _DEATH.fullmatch(text)]
    returns = [span.line for _, text, span in material_rows if upkeep.fullmatch(text)]
    if not graveyard_pair_only and len(exiles) == len(returns) == 1:
        version = VERSION
        recipes = {
            exiles[0]: ("creature.dies", DEATH_CONDITION, DEATH_DEPENDENCIES, "exile", None),
            returns[0]: ("step.begin", UPKEEP_CONDITION, RETURN_DEPENDENCIES, "choose", None),
        }
    else:
        exile_graveyard = re.compile(r"When this Vehicle enters, exile target player['’]s graveyard\.", re.I)
        combat_return = re.compile(
            r"Whenever this Vehicle deals combat damage to a player, you may put a creature card exiled with "
            r"this Vehicle onto the battlefield under your control\.", re.I,
        )
        exiles = [span.line for _, text, span in material_rows if exile_graveyard.fullmatch(text)]
        returns = [span.line for _, text, span in material_rows if combat_return.fullmatch(text)]
        if len(exiles) != 1 or len(returns) != 1:
            return fallback
        version = GRAVEYARD_COMBAT_VERSION
        recipes = {
            exiles[0]: ("permanent.enter.self", None, GRAVEYARD_EXILE_DEPENDENCIES, "exile", GRAVEYARD_TARGET),
            returns[0]: ("damage.dealt", SOURCE_COMBAT_DAMAGE, COMBAT_RETURN_DEPENDENCIES, "choose", None),
        }
    exile, = exiles
    returning, = returns
    pair = LINKED_ABILITY_BINDING_PREFIX + sha256(f"{card_name}:{exile}:{returning}".encode()).hexdigest()[:24]

    def compile_trigger(**values):
        span = values["span"]
        recipe = recipes.get(span.line)
        if recipe is None:
            return fallback(**values)
        event, condition, capabilities, phase, targets = recipe
        if version == GRAVEYARD_COMBAT_VERSION:
            source_pattern = exile_graveyard if phase == "exile" else combat_return
            if not source_pattern.fullmatch(values.get("material_line") or values["line"]):
                return fallback(**values)
        gate = explicit_capabilities_gate(capabilities, capability_registry=values["capability_registry"],
                                          capability_profile=values["capability_profile"])
        closure = gate.closure
        line = values["line"]
        blocked = (append_residual(values["residuals"], kind="dependency_contract", text=line, span=span,
            reason="The linked death and upkeep trigger requires its original exile source and controlled entry",
            blockers=gate.blockers),) if gate.blockers else ()
        return OracleNode(node_id=values["node_id"], kind="triggered_ability", text=line, span=span,
            active_zone="battlefield", event=event, event_condition=condition, lowerable=True, exact=not blocked,
            template_id=(f"linked-death-upkeep-{phase}-v18" if version == VERSION
                         else f"linked-graveyard-combat-{phase}-v19"),
            effects=(instruction(pair, phase, version=version),), target_schema=targets,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), mechanics=("cr-603-handling-triggered-abilities",),
            residual_ids=blocked, capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None)

    return compile_trigger
