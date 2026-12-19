"""P2 face handler registrations for Stage A ``sa-39``.

``Krang, the All-Powerful`` and ``Raphael, the Muscle`` are intentionally NOT registered here
because all of their nodes are already lowered by existing templates under ``commander_duel``.
"""

from __future__ import annotations

from ..rules.p2_sa_39 import (
    HEROES_DEPENDENCIES,
    HEROES_NAME,
    IRMA_DEPENDENCIES,
    IRMA_NAME,
    LEONARDO_DEPENDENCIES,
    LEONARDO_NAME,
    MOLE_MODULE_DEPENDENCIES,
    MOLE_MODULE_NAME,
    compile_heroes_faces,
    compile_irma_faces,
    compile_leonardo_faces,
    compile_mole_module_faces,
)
from .p2_face_registry import P2FaceHandler

P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({HEROES_NAME}),
        compile_fn=compile_heroes_faces,
        source="p2_wire_sa_39",
        required_capabilities=HEROES_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({IRMA_NAME}),
        compile_fn=compile_irma_faces,
        source="p2_wire_sa_39",
        required_capabilities=IRMA_DEPENDENCIES,
    ),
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
