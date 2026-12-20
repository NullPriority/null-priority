"""P2 auto-discovered face handlers for KW2 Crew, Storm, and Goad stragglers.

Strictly disjoint from all existing ``p2_wire_*.py`` modules:
- ``Luxurious Locomotive`` (CR 702.122a: ``Crew 1. Activate only once each turn.``)
- ``Prismari, the Inspiration`` (CR 702.40a: static instant/sorcery Storm grant)
- ``Storm, Force of Nature`` (CR 702.40a: combat-damage next-spell Storm grant)
- ``Sifa Grent`` (CR 701.15a/b: ``Goad up to two target creatures.``)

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
    CREW_ONCE_EACH_TURN_DEPS,
    GOAD_MULTI_TARGET_UP_TO_DEPS,
    STORM_GRANTED_DEPS,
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
                        lowerable=not blocked,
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
        face_names=frozenset({"Luxurious Locomotive"}),
        compile_fn=_make_handler(
            "Luxurious Locomotive",
            (
                _MscWireSpec(
                    kind="activated_ability",
                    active_zone="battlefield",
                    event="activate",
                    template_id="kw2-crew-once-each-turn-v1",
                    effect={"op": "crew", "threshold": 1, "once_each_turn": True},
                    mechanics=("crew",),
                    dependencies=CREW_ONCE_EACH_TURN_DEPS,
                    reason="Luxurious Locomotive Crew 1 once-each-turn activation",
                    prefix="Crew 1. Activate only once each turn.",
                    blocked_residual_kind="unsupported_crew_cost",
                ),
            ),
        ),
        source="p2_wire_kw2_msc",
        required_capabilities=CREW_ONCE_EACH_TURN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Prismari, the Inspiration"}),
        compile_fn=_make_handler(
            "Prismari, the Inspiration",
            (
                _MscWireSpec(
                    kind="static_ability",
                    active_zone="battlefield",
                    event="spell.cast",
                    template_id="kw2-storm-static-grant-v1",
                    effect={"op": "grant_storm", "scope": "instant_and_sorcery_spells_you_cast"},
                    mechanics=("storm",),
                    dependencies=STORM_GRANTED_DEPS,
                    reason="Prismari, the Inspiration grants storm to instant and sorcery spells you cast",
                    prefix="Instant and sorcery spells you cast have storm.",
                ),
            ),
        ),
        source="p2_wire_kw2_msc",
        required_capabilities=STORM_GRANTED_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Storm, Force of Nature"}),
        compile_fn=_make_handler(
            "Storm, Force of Nature",
            (
                _MscWireSpec(
                    kind="triggered_ability",
                    active_zone="battlefield",
                    event="damage.dealt",
                    template_id="kw2-storm-next-spell-grant-v1",
                    effect={"op": "grant_next_spell_storm", "scope": "instant_or_sorcery"},
                    mechanics=("storm",),
                    dependencies=STORM_GRANTED_DEPS,
                    reason="Storm, Force of Nature grants storm to your next instant or sorcery spell this turn",
                    prefix="Ceaseless Tempest — Whenever Storm deals combat damage to a player,",
                ),
            ),
        ),
        source="p2_wire_kw2_msc",
        required_capabilities=STORM_GRANTED_DEPS,
    ),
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
