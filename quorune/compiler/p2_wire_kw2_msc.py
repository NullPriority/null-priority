"""P2 auto-discovered face handler for KW2 Goad straggler (``Sifa Grent``).

``Luxurious Locomotive``, ``Prismari, the Inspiration``, and ``Storm, Force of Nature``
are declaratively wired in ``quorune/compiler/p2_wire_specs/kw.json``. ``Sifa Grent``
stays here to preserve exact baseline residual ID ordering (``r2``).

Intentionally omits:
- ``Crackling Spellslinger`` (already in ``p2_wire_sa_71.py``)
- ``Lux Artillery`` and ``Solar Array`` (already exact in ``p2_wire_sa_44.py``)
- ``Gift of Doom`` and ``Skirk Volcanist`` (``test_nonmana_morph.py:75`` pins sacrifice Morph as negative)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.kw2_msc_helpers import (
    GOAD_MULTI_TARGET_UP_TO_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler


@dataclass(frozen=True, slots=True)
class _MscWireSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    prefix: str
    blocked_residual_kind: str = "dependency_contract"


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _make_handler(face_name: str, specs: Sequence[_MscWireSpec]):
    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        out: list[OracleFaceIR] = []
        for face in faces:
            if face.face_name != face_name:
                out.append(face)
                continue
            residuals = list(face.residuals)
            new_nodes: list[OracleNode] = []
            changed = False
            for node in face.nodes:
                if not node.residual_ids:
                    new_nodes.append(node)
                    continue
                line = _norm(material_line_for(node.text))
                spec = next(
                    (s for s in specs if line.startswith(_norm(s.prefix))),
                    None,
                )
                if spec is None:
                    new_nodes.append(node)
                    continue
                changed = True
                old_ids = set(node.residual_ids)
                residuals = [r for r in residuals if r.residual_id not in old_ids]
                gate = explicit_capabilities_gate(
                    spec.dependencies,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
                closure = gate.closure
                span = SourceSpan(node.span.start, node.span.end, node.span.line)
                text = face.oracle_text[span.start:span.end]
                blocked = (
                    (
                        append_residual(
                            residuals,
                            kind=spec.blocked_residual_kind,
                            text=text,
                            span=span,
                            reason=spec.reason,
                            blockers=gate.blockers,
                        ),
                    )
                    if gate.blockers
                    else ()
                )
                new_nodes.append(
                    OracleNode(
                        node_id=node.node_id,
                        kind=spec.kind,
                        text=text,
                        span=span,
                        active_zone=spec.active_zone,
                        event=spec.event,
                        lowerable=True,
                        exact=not blocked,
                        template_id=spec.template_id,
                        cost=node.cost,
                        effects=(dict(spec.effect),),
                        mechanics=spec.mechanics,
                        residual_ids=blocked,
                        capability_dependencies=gate.capabilities,
                        capability_closure=closure.reachable if closure else (),
                        capability_profile=closure.profile if closure else None,
                        capability_fingerprint=closure.fingerprint if closure else None,
                    )
                )
            if not changed:
                out.append(face)
                continue
            out.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=tuple(new_nodes),
                    residuals=tuple(residuals),
                )
            )
        return tuple(out)

    return _compile


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Sifa Grent"}),
        compile_fn=_make_handler(
            "Sifa Grent",
            (
                _MscWireSpec(
                    kind="activated_ability",
                    active_zone="battlefield",
                    event="activate",
                    template_id="kw2-goad-up-to-two-v1",
                    effect={"op": "goad_up_to", "max_targets": 2},
                    mechanics=("fixed-goad",),
                    dependencies=GOAD_MULTI_TARGET_UP_TO_DEPS,
                    reason="Sifa Grent +1 loyalty ability goads up to two target creatures",
                    prefix="+1: Goad up to two target creatures.",
                ),
            ),
        ),
        source="p2_wire_kw2_msc",
        required_capabilities=GOAD_MULTI_TARGET_UP_TO_DEPS,
    ),
)
