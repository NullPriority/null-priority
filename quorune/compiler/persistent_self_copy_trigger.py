from __future__ import annotations

"""Compile triggers that copy the source permanent or change its copiable values."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..replacement.face_status_copy import upkeep_refacing_condition
from ..rules.persistent_self_copy_trigger import (
    PERSISTENT_SELF_COPY_TRIGGER_DEPENDENCIES, PERSISTENT_SELF_COPY_TRIGGER_TEMPLATE,
    NAMED_DINOSAUR_SELF_COPY_TEMPLATE, named_dinosaur_self_copy_condition, named_dinosaur_self_copy_dependencies,
    named_dinosaur_self_copy_effect, named_dinosaur_self_copy_target,
    self_copy_upkeep_effect, self_copy_upkeep_target,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_pattern
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC


def copy_trigger_node(*, printed_card_types, **scope):
    from .attack_trigger_copy_nodes import attack_trigger_copy_node
    from .commander_cast_copy_nodes import cast_source_copy_node

    return (
        attack_trigger_copy_node(**scope)
        or cast_source_copy_node(printed_card_types=printed_card_types, **scope)
        or _nontoken_entry_pair_node(printed_card_types=printed_card_types, **scope)
        or _persistent_self_copy_trigger_node(**scope)
    )


def _nontoken_entry_pair_node(*, printed_card_types, node_id, line, material_line, span,
                              source_name, capability_registry, capability_profile, residuals):
    if "creature" not in {kind.casefold() for kind in printed_card_types}:
        return None
    if not re.fullmatch(
        r"When this creature enters, if it isn['’]t a token, create two tokens that are copies of it\.",
        " ".join(material_line.split()), re.IGNORECASE,
    ):
        return None

    from ..rules import nontoken_entry_copy as pair

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=pair.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter.self", event_condition=dict(pair.CONDITION),
        reason="Nontoken entry copies require the entering object's identity and copiable values",
        template_id=pair.TEMPLATE, effects=(pair.effect(),),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
        mechanics=("cr-603-handling-triggered-abilities", "cr-111-tokens", "cr-707-copying-objects",
                   pair.MECHANIC),
    )


def _persistent_self_copy_trigger_node(*, node_id, line, material_line, span,
                                      source_name, capability_registry, capability_profile, residuals):
    named = native.named_dinosaur_self_copy_name(material_line)
    if named is not None:
        dependencies = named_dinosaur_self_copy_dependencies()
        event, condition, target, effect, template = (
            "creature.attacks", named_dinosaur_self_copy_condition(), named_dinosaur_self_copy_target(),
            named_dinosaur_self_copy_effect(named), NAMED_DINOSAUR_SELF_COPY_TEMPLATE,
        )
    else:
        dependencies = PERSISTENT_SELF_COPY_TRIGGER_DEPENDENCIES
        event, condition, target, effect, template = (
            "step.begin", upkeep_refacing_condition(), self_copy_upkeep_target(),
            self_copy_upkeep_effect(), PERSISTENT_SELF_COPY_TRIGGER_TEMPLATE,
        )
    source = SourceReferenceSpec(source_name).regex_pattern
    receiver = rf"(?:{source}|{source_self_permanent_pattern()})"
    if named is None and not re.fullmatch(
        rf"At the beginning of your upkeep, you may have {receiver} become a copy of another target creature, "
        r"except it has this ability\.",
        material_line.strip(), re.IGNORECASE,
    ):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=event,
        reason="Persistent self-copy requires its exact trigger and copiable ability grant",
        template_id=template, effects=(effect,), event_condition=condition, target_schema=target,
        mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets", "cr-707-copying-objects",
                   FIXED_OPTIONAL_EFFECT_MECHANIC),
    )
