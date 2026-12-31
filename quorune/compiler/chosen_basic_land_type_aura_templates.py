from __future__ import annotations

"""Neutral compiler templates for chosen-basic-land-type Auras."""

from dataclasses import replace
from typing import Any

from ..rules.chosen_basic_land_type_aura import (
    CONTINUOUS_HANDLER_ID,
    CONTINUOUS_TEMPLATE_ID,
    DEPENDENCIES,
    ENTRY_HANDLER_ID,
    ENTRY_TEMPLATE_ID,
    HANDLER_IDS,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .descriptor_template_common import descriptor_envelope
from .ir_model import append_residual


_HANDLERS = frozenset(HANDLER_IDS)
_CONTINUOUS_PATTERN = re.compile(
    r"Enchanted land is the chosen type\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def basic_land_type_aura_entry_handler(
    text: str,
    *,
    source_name: str = "this Aura",
) -> tuple[str, dict[str, Any], tuple[str, ...]] | None:
    """Compile 'As <this Aura> enters, choose a basic land type.'

    Strictly fails closed on additional payment/tapped clauses, missing 'basic',
    optional wording, multiple choices, non-Aura self references, or trailing text.
    """
    if type(text) is not str or type(source_name) is not str or not source_name.strip():
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    source = (
        rf"(?:{SourceReferenceSpec(source_name).regex_pattern}|"
        r"this (?:Aura|enchantment|permanent))"
    )
    pattern = rf"As {source} enters, choose a basic land type\."
    if re.fullmatch(pattern, normalized, re.IGNORECASE) is None:
        return None
    return (
        ENTRY_TEMPLATE_ID,
        descriptor_envelope(
            ENTRY_HANDLER_ID,
            "zone.change",
            designation="basic_land_type",
            requires_complete_card_program=True,
        ),
        DEPENDENCIES,
    )


def enchanted_chosen_basic_land_type_handler(
    text: str,
) -> tuple[str, dict[str, Any], tuple[str, ...]] | None:
    """Compile 'Enchanted land is the chosen type.'

    Strictly fails closed on additive land-type wording ('in addition to its
    other types'), non-land subjects ('Enchanted permanent'), self-land wording
    ('This land'), global subjects, fixed subtypes, or trailing clauses.
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _CONTINUOUS_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        CONTINUOUS_TEMPLATE_ID,
        descriptor_envelope(
            CONTINUOUS_HANDLER_ID,
            "characteristics.evaluate",
            requires_complete_card_program=True,
        ),
        DEPENDENCIES,
    )


def scope_chosen_basic_land_type_aura_pair(face: Any) -> Any:
    """Require one exact same-face entry choice paired with its enchanted-land setter."""
    components = [
        (node, descriptor["handler_id"])
        for node in face.nodes
        for descriptor in node.handlers
        if descriptor.get("handler_id") in _HANDLERS
    ]
    if not components or (
        len(components) == len(_HANDLERS)
        and {handler for _, handler in components} == _HANDLERS
    ):
        return face
    residuals = list(face.residuals)
    rejected: dict[str, Any] = {}
    for node, _ in components:
        if node.node_id not in rejected:
            residual = append_residual(
                residuals,
                kind="entry_designation",
                text=node.text,
                span=node.span,
                reason=(
                    "Basic land type selection and enchanted-land setting require "
                    "their exact same-face pair"
                ),
                blockers=("linked chosen basic land type aura",),
            )
            rejected[node.node_id] = replace(
                node,
                exact=False,
                lowerable=False,
                event="unresolved",
                handlers=(),
                residual_ids=(*node.residual_ids, residual),
                capability_dependencies=(),
                capability_closure=(),
                capability_profile=None,
                capability_fingerprint=None,
            )
    return replace(
        face,
        residuals=tuple(residuals),
        nodes=tuple(rejected.get(node.node_id, node) for node in face.nodes),
    )


__all__ = [
    "basic_land_type_aura_entry_handler",
    "enchanted_chosen_basic_land_type_handler",
    "scope_chosen_basic_land_type_aura_pair",
]
