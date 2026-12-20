"""P2 auto-discovered face handlers for the 4 modal external Suspend cards.

The other 14 external Suspend cards are declaratively wired in
``quorune/compiler/p2_wire_specs/kw.json``. These 4 modal cards stay here to
preserve exact baseline residual IDs (pre-existing ``append_residual`` collision
behavior) pending a dedicated cleanup pass.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.suspend_external import (
    SUSPEND_EXT_TIME_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler


@dataclass(frozen=True, slots=True)
class _SuspendExtSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    prefix: str


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _make_handler(
    face_name: str,
    specs_by_prefix: Sequence[_SuspendExtSpec],
):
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
                    (s for s in specs_by_prefix if line.startswith(_norm(s.prefix))),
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
                            kind="dependency_contract",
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


_TIME_MANIP_CARDS: dict[str, tuple[_SuspendExtSpec, ...]] = {
    "Fury Charm": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 3},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm modal header requires external Suspend time-counter manipulation",
            prefix="Choose one",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-m1-v1",
            effect={"op": "destroy", "target": "artifact"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm mode 1",
            prefix="• Destroy target artifact.",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-m2-v1",
            effect={"op": "pump_and_grant", "power": 1, "toughness": 1, "keyword": "trample"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm mode 2",
            prefix="• Target creature gets +1/+1 and gains trample",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-m3-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": -2, "target": "permanent_or_suspended"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm mode 3 removes two time counters",
            prefix="• Remove two time counters from target permanent or suspended card.",
        ),
    ),
    "Dust of Moments": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-dust-of-moments-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Dust of Moments modal header",
            prefix="Choose one",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-dust-of-moments-m1-v1",
            effect={"op": "kw2_suspend_adjust_all_time_counters", "delta": -2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Dust of Moments mode 1 removes two time counters from each",
            prefix="• Remove two time counters from each permanent and each suspended card.",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-dust-of-moments-m2-v1",
            effect={"op": "kw2_suspend_adjust_all_time_counters", "delta": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Dust of Moments mode 2 puts two time counters on each",
            prefix="• Put two time counters on each permanent with a time counter on it and each suspended card.",
        ),
    ),
    "Timecrafting": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-timecrafting-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timecrafting modal header",
            prefix="Choose one",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-timecrafting-m1-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": "-X"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timecrafting mode 1 removes X time counters",
            prefix="• Remove X time counters from target permanent or suspended card.",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-timecrafting-m2-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": "+X"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timecrafting mode 2 puts X time counters",
            prefix="• Put X time counters on target permanent with a time counter on it or suspended card.",
        ),
    ),
    "Timebender": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.turned_face_up",
            template_id="kw2-suspend-timebender-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timebender turn-face-up modal trigger",
            prefix="When this creature is turned face up, choose one",
        ),
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.turned_face_up",
            template_id="kw2-suspend-timebender-m1-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": -2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timebender mode 1 removes two time counters",
            prefix="• Remove two time counters from target permanent or suspended card.",
        ),
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.turned_face_up",
            template_id="kw2-suspend-timebender-m2-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timebender mode 2 puts two time counters",
            prefix="• Put two time counters on target permanent with a time counter on it or suspended card.",
        ),
    ),
}


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = tuple(
    P2FaceHandler(
        face_names=frozenset({name}),
        compile_fn=_make_handler(name, specs),
        source="p2_wire_kw2_suspend",
        required_capabilities=SUSPEND_EXT_TIME_DEPS,
    )
    for name, specs in _TIME_MANIP_CARDS.items()
)
