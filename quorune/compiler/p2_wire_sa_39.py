"""P2 face handler registrations for Stage A ``sa-39``.

``Heroes in a Half Shell`` and ``Irma, Part-Time Mutant`` migrated declaratively to
``quorune/compiler/p2_wire_specs/final.json`` with 0 IR diffs.

``Leonardo, the Balance`` and ``Mole Module`` remain in Python to preserve exact
``residual_id`` / ``semantic_hash`` parity: ``_compile_residual_node_face`` drops
the replaced node's residual before calling ``append_residual`` (allocating ``r1`` /
``r2``), whereas ``rewrite_residual_nodes`` appends before dropping (allocating ``r3``).

``Krang, the All-Powerful`` and ``Raphael, the Muscle`` are intentionally NOT registered here
because all of their nodes are already lowered by existing templates under ``commander_duel``.
"""

from __future__ import annotations

from ..rules.p2_sa_39 import (
    LEONARDO_DEPENDENCIES,
    LEONARDO_NAME,
    MOLE_MODULE_DEPENDENCIES,
    MOLE_MODULE_NAME,
    compile_leonardo_faces,
    compile_mole_module_faces,
)
from .p2_face_registry import P2FaceHandler

P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({LEONARDO_NAME}),
        compile_fn=compile_leonardo_faces,
        source="p2_wire_sa_39",
        required_capabilities=LEONARDO_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MOLE_MODULE_NAME}),
        compile_fn=compile_mole_module_faces,
        source="p2_wire_sa_39",
        required_capabilities=MOLE_MODULE_DEPENDENCIES,
    ),
)

__all__ = ["P2_FACE_HANDLERS"]
