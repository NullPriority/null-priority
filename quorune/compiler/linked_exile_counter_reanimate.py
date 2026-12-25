"""Pair beginning-of-combat graveyard exile with counter-put linked reanimation (Emperor of Bones)."""

from __future__ import annotations

from dataclasses import replace
import re

from ..rules.linked_exile_counter_reanimate import (
    EXILE_CONDITION,
    EXILE_DEPENDENCIES,
    EXILE_EVENT,
    EXILE_TARGET_SCHEMA,
    EXILE_TEMPLATE,
    REANIMATE_CONDITION,
    REANIMATE_DEPENDENCIES,
    REANIMATE_EVENT,
    REANIMATE_TEMPLATE,
    exile_instruction,
    reanimate_instruction,
)
from .capability_gate_helpers import replace_with_gate
from .dependency_gate import explicit_capabilities_gate


_EXILE_CLAUSE = re.compile(
    r"at the beginning of combat on your turn, exile up to one target card from a graveyard\.",
    re.IGNORECASE,
)
_REANIMATE_CLAUSE = re.compile(
    r"whenever one or more \+1/\+1 counters are put on this creature, "
    r"put a creature card exiled with this creature onto the battlefield under your control "
    r"with a finality counter on it\. it gains haste\. sacrifice it at the beginning of the next end step\.",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    return " ".join(text.replace("’", "'").split())


def compile_linked_exile_counter_reanimate_faces(
    faces, *, material_line_for, capability_registry, capability_profile,
):
    updated_faces = []
    for face in faces:
        exile_idx = None
        reanimate_idx = None
        for idx, node in enumerate(face.nodes):
            text = _norm(material_line_for(node.text))
            if (
                node.kind == "triggered_ability"
                and node.exact
                and node.event == EXILE_EVENT
                and node.event_condition == EXILE_CONDITION
                and _EXILE_CLAUSE.fullmatch(text) is not None
            ):
                exile_idx = idx
            elif (
                node.kind == "triggered_ability"
                and not node.exact
                and node.event == REANIMATE_EVENT
                and node.event_condition == REANIMATE_CONDITION
                and _REANIMATE_CLAUSE.fullmatch(text) is not None
            ):
                reanimate_idx = idx
        if exile_idx is None or reanimate_idx is None:
            updated_faces.append(face)
            continue

        exile_gate = explicit_capabilities_gate(
            EXILE_DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
        )
        reanimate_gate = explicit_capabilities_gate(
            REANIMATE_DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
        )
        residuals = list(face.residuals)
        exile_node = face.nodes[exile_idx]
        reanimate_node = face.nodes[reanimate_idx]
        nodes = list(face.nodes)
        nodes[exile_idx] = replace_with_gate(
            exile_node,
            exile_gate,
            residuals,
            reason="Linked combat graveyard exile requires exile, link recording, and target revalidation ownership",
            drop_existing_residuals=False,
            clear_closure_on_block=False,
            merge_runtime_coverage=False,
            effects=(exile_instruction(),),
            target_schema=EXILE_TARGET_SCHEMA,
            template_id=EXILE_TEMPLATE,
            mechanics=("cr-603-handling-triggered-abilities", "cr-607-linked-abilities", "cr-115-targets"),
        )
        nodes[reanimate_idx] = replace_with_gate(
            reanimate_node,
            reanimate_gate,
            residuals,
            reason="Linked counter-put reanimation requires linked exile, finality counter, haste, and delayed sacrifice ownership",
            drop_existing_residuals=False,
            clear_closure_on_block=False,
            merge_runtime_coverage=False,
            effects=(reanimate_instruction(),),
            target_schema=None,
            template_id=REANIMATE_TEMPLATE,
            mechanics=(
                "cr-603-handling-triggered-abilities",
                "cr-607-linked-abilities",
                "cr-122-counters",
                "cr-702-10-haste",
                "cr-701-17-sacrifice",
            ),
        )
        # Drop the old residual replaced by the newly exact reanimate node (if any).
        dropped_ids = set(reanimate_node.residual_ids) if nodes[reanimate_idx].exact else set()
        if dropped_ids:
            residuals = [r for r in residuals if r.residual_id not in dropped_ids]
        updated_faces.append(replace(face, nodes=tuple(nodes), residuals=tuple(residuals)))
    return tuple(updated_faces)
