from __future__ import annotations

"""A fixed source-local graveyard redirection, without paid-cost inference."""

from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.source_references import SourceReferenceSpec
from ..self_graveyard_exile_model import SELF_GRAVEYARD_EXILE_CAPABILITY, self_graveyard_exile_descriptor
from .static_runtime_nodes import runtime_handler_node


def self_graveyard_exile_node(*, source_name, node_id, line, material_line, span,
        capability_registry, capability_profile, residuals):
    from ..self_graveyard_exile_model import (
        SELF_DEATH_LIBRARY_DEPENDENCIES, SELF_GRAVEYARD_SHUFFLE_DEPENDENCIES,
        self_death_library_descriptor, self_graveyard_shuffle_descriptor,
    )

    death_library = re.fullmatch(
        r"If (?P<source>.+?) would die, put it on (?:the )?(?P<position>top|bottom) of its owner's library instead\.",
        material_line.replace("’", "'"), re.I,
    )
    if death_library is not None and (
        death_library["source"].casefold() in {"this creature", "this permanent"}
        or SourceReferenceSpec(source_name).matches(death_library["source"])
    ):
        position = death_library["position"].casefold()
        return runtime_handler_node(node_id=node_id, line=line, span=span,
            compiled=(f"fixed-source-death-owner-library-{position}-v1", self_death_library_descriptor(position),
                      SELF_DEATH_LIBRARY_DEPENDENCIES),
            kind="replacement_effect", event="zone.change", active_zone="all",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Self death library placement requires the current complete admitted replacement",
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    shuffle = re.fullmatch(
        r"If (?P<source>.+?) would be put into a graveyard from anywhere, "
        r"reveal (?P<revealed>.+?) and shuffle it into its owner's library instead\.",
        material_line.replace("’", "'"), re.I,
    )
    if (shuffle is not None and SourceReferenceSpec(source_name).matches(shuffle["source"])
            and SourceReferenceSpec(source_name).matches(shuffle["revealed"])):
        return runtime_handler_node(node_id=node_id, line=line, span=span,
            compiled=("fixed-source-graveyard-owner-shuffle-v1", self_graveyard_shuffle_descriptor(),
                      SELF_GRAVEYARD_SHUFFLE_DEPENDENCIES),
            kind="replacement_effect", event="zone.change", active_zone="all",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason="Owner shuffle requires the current complete admitted self replacement",
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    match = re.fullmatch(r'If (?P<source>.+?) would be put into a graveyard from anywhere, exile it instead\.',
        material_line, re.I)
    if match is None:
        return None
    if (match['source'].casefold() not in {'this card', 'this creature', 'this artifact', 'this enchantment', 'this permanent'}
            and not SourceReferenceSpec(source_name).matches(match['source'])):
        return None
    return runtime_handler_node(node_id=node_id, line=line, span=span,
        compiled=('fixed-source-graveyard-exile-v1', self_graveyard_exile_descriptor(),
            (SELF_GRAVEYARD_EXILE_CAPABILITY,)), kind='replacement_effect', event='zone.change', active_zone='all',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason='Source-local exile requires the current complete admitted ability',
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
