from __future__ import annotations

"""Closed controller-designation grammar for the monarch variant."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping


MONARCH_MECHANIC = "cr-725-the-monarch"


@dataclass(frozen=True, slots=True)
class FixedMonarchTemplate:
    template_id: str = "become-monarch-controller-v1"

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        return (
            self.template_id,
            ({"op": "become_monarch", "player": "$controller"},),
            None,
            (MONARCH_MECHANIC,),
        )


def fixed_monarch_effect_template(text: str) -> FixedMonarchTemplate | None:
    """Lower only the mandatory controller-becomes-monarch instruction."""

    if re.fullmatch(
        r"you become the monarch\.?",
        text.strip(),
        re.IGNORECASE,
    ) is None:
        return None
    return FixedMonarchTemplate()


__all__ = [
    "MONARCH_MECHANIC",
    "FixedMonarchTemplate",
    "fixed_monarch_effect_template",
    "compile_fight_monarch_face",
]


def intervening_monarch_node(*, node_id, line, material_line, span, capability_registry,
                             capability_profile, residuals):
    """Keep announcement, current monarch and the declared attacker in separate roles."""
    from ..rules import monarch_conditions as monarch
    from .gated_node import build_gated_triggered_node

    clause = " ".join(material_line.split()).casefold()
    if clause == (
        "at the beginning of your end step, if there is no monarch, target opponent becomes the monarch."
    ):
        descriptor = monarch.end_step_descriptor()
    elif clause == (
        "whenever a creature attacks one of your opponents, if that player is the monarch, "
        "that creature gets +1/+1 and gains trample until end of turn."
    ):
        descriptor = monarch.attack_descriptor()
    else:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, runtime_coverage=monarch.COVERAGE,
        reason="Monarch conditions need both occurrence and resolution checks with the original subject.",
        **descriptor,
    )


def activated_sacrifice_return_monarch(ability, text, *, public_timing):
    from .activated_costs import activated_ability_cost
    from ..rules.sacrifice_return_monarch import MECHANIC, instruction, valid_price

    if (text != "You may sacrifice a creature. If you do, return that card to the battlefield under its "
                 "owner's control with three +1/+1 counters on it and you become the monarch."
            or public_timing is not None or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.zones != ("battlefield",)
            or not valid_price(activated_ability_cost(ability))):
        return None
    return "sacrifice-return-owner-entry-monarch-v1", (instruction(),), None, (MECHANIC,)


def compile_fight_monarch_face(*, face_id, face_name, oracle_text, material_rows, residuals,
                               capability_registry, capability_profile, **_unused):
    """Compose a prepared fight and a delayed death condition on the opponent slot."""
    if len(material_rows) != 1:
        return None
    _, text, span = material_rows[0]
    match = re.fullmatch(
        r"(?P<fight>Put a \+1/\+1 counter on target creature you control\. "
        r"Then it fights target creature an opponent controls\.) "
        r"When the creature an opponent controls dies this turn, if you control your commander, "
        r"you become the monarch\.", " ".join(text.split()), re.I,
    )
    if not match:
        return None
    from ..rules.monarch_transition import (
        FIGHT_MONARCH_TEMPLATE, fight_monarch_dependencies, watch_opposing_creature,
    )
    from .creature_power_damage_templates import fixed_creature_power_damage_effect_template
    from .gated_node import build_gated_spell_node
    from .ir_model import OracleFaceIR

    fight = fixed_creature_power_damage_effect_template(match["fight"], card_name=face_name)
    if fight is None:
        return None
    from ..targets import OPPOSING_CONTROLLER_RELATION

    # An opponent excludes a teammate even when the caster does not control that creature.
    fighter, rival = fight.target_schema["groups"]
    schema = {**fight.target_schema, "groups": [fighter, {**rival, "controller_relation": OPPOSING_CONTROLLER_RELATION}]}
    effects = (*fight.effects, watch_opposing_creature())
    dependencies = fight_monarch_dependencies(effects, schema)
    if not dependencies:
        return None
    node = build_gated_spell_node(
        node_id=f"{face_id}:n1", line=oracle_text, span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        template_id=FIGHT_MONARCH_TEMPLATE, dependencies=dependencies,
        effects=effects, target_schema=schema,
        mechanics=(*fight.mechanics, "cr-603-handling-triggered-abilities", MONARCH_MECHANIC),
        reason="A prepared fight needs a same-turn death watch and a commander check at both trigger and resolution.",
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text,
                        nodes=(node,), residuals=tuple(residuals))


def monarch_entry_or_attached_attack_node(*, node_id, line, material_line, span, card_name,
                                          capability_registry, capability_profile, residuals):
    """Bind the intervening vacancy separately from a monarch attacked at declaration."""
    if "monarch" not in material_line.casefold():
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules import monarch_capability_shapes as owner
    from ..rules.source_references import SourceReferenceSpec
    from .gated_node import build_gated_triggered_node

    text = " ".join(material_line.split())
    common = dict(node_id=node_id, line=line, span=span, residuals=residuals,
                  capability_registry=capability_registry, capability_profile=capability_profile)
    entry = re.fullmatch(r"When (.+?) enters, if there is no monarch, you become the monarch\.", text, re.I)
    if entry and card_name and SourceReferenceSpec(card_name).matches(entry[1]):
        from ..rules.monarch_conditions import no_monarch_leaf

        _, effects, _, mechanics = FixedMonarchTemplate().compiled()
        return build_gated_triggered_node(
            **common, event="permanent.enter.self", template_id=owner.UNCLAIMED_ENTRY_TEMPLATE,
            dependencies=owner.UNCLAIMED_ENTRY_DEPENDENCIES, event_condition=no_monarch_leaf(),
            effects=effects, mechanics=("cr-603-handling-triggered-abilities", *mechanics),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
            reason="The monarch designation requires an unclaimed title at entry and resolution",
        )
    if text.casefold() != ("whenever equipped creature attacks the monarch, "
                           "destroy target tapped nonland permanent that player controls."):
        return None
    return build_gated_triggered_node(
        **common, event="creature.attacks", template_id=owner.EQUIPPED_MONARCH_TEMPLATE,
        dependencies=owner.equipped_monarch_dependencies(), event_condition=owner.equipped_monarch_condition(),
        effects=({"op": "destroy", "card": "$target.0"},), target_schema=owner.monarch_target(),
        mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets", "destroy"),
        reason="The declaring equipped creature must directly attack the monarch and retain that player's target",
    )
