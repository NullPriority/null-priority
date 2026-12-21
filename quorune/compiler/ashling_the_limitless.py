"""Compiler finalization for Ashling, the Limitless."""

from __future__ import annotations

from ..rules.ashling_the_limitless import (
    ASHLING_NAME,
    CAPABILITY_GRANT,
    CAPABILITY_TRIGGER,
    DEPENDENCIES,
    MECHANIC,
    trigger_effect_spec,
    trigger_event_condition,
)
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_GRANT_RE = re.compile(
    r"Elemental permanent spells you cast from your hand gain evoke \{4\} as you cast them\."
    r"(?:\s*\(If you cast a spell for its evoke cost, it's sacrificed when it enters\.\))?",
    re.I,
)

_TRIGGER_RE = re.compile(
    r"Whenever you sacrifice a nontoken Elemental, create a token that's a copy of it\. "
    r"The token gains haste until end of turn\. "
    r"At the beginning of your next end step, sacrifice it unless you pay \{W\}\{U\}\{B\}\{R\}\{G\}\.",
    re.I,
)


def compile_ashling_the_limitless_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ASHLING_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        line0 = " ".join(material_line_for(nodes[0].text).split())
        line1 = " ".join(material_line_for(nodes[1].text).split())
        if not _GRANT_RE.fullmatch(line0) or not _TRIGGER_RE.fullmatch(line1):
            updated.append(face)
            continue

        residuals = []
        grant_gate = explicit_capabilities_gate(
            (CAPABILITY_GRANT, "casting.evoke.fixed_mana"),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        trigger_gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )

        span0 = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
        text0 = face.oracle_text[span0.start:span0.end]
        blocked0 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text0,
                span=span0,
                reason="Ashling, the Limitless requires granted evoke {4} for Elemental permanents cast from hand.",
                blockers=grant_gate.blockers,
            ),
        ) if grant_gate.blockers else ()
        closure0 = grant_gate.closure
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from ..semantic_runtime.battlefield_evoke_grants import BattlefieldEvokeGrantHandler

        grant = BattlefieldEvokeGrantHandler()
        grant_node = OracleNode(
            node_id=f"{face.face_id}:n1",
            kind="static_ability",
            text=text0,
            span=span0,
            active_zone="battlefield",
            event=grant.event,
            lowerable=True,
            exact=not blocked0,
            template_id="ashling-the-limitless-evoke-grant-v1",
            handlers=(grant.descriptor(),),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=(
                MECHANIC,
                "evoke",
                "cr-702-74-evoke",
                "cr-601-2-casting-spells",
            ),
            residual_ids=blocked0,
            capability_dependencies=grant_gate.capabilities,
            capability_closure=closure0.reachable if closure0 else (),
            capability_profile=closure0.profile if closure0 else None,
            capability_fingerprint=closure0.fingerprint if closure0 else None,
        )

        span1 = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text1 = face.oracle_text[span1.start:span1.end]
        blocked1 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text1,
                span=span1,
                reason="Ashling, the Limitless requires nontoken Elemental sacrifice token-copy with haste and delayed {W}{U}{B}{R}{G} sacrifice-unless-pay.",
                blockers=trigger_gate.blockers,
            ),
        ) if trigger_gate.blockers else ()
        closure1 = trigger_gate.closure
        trigger_node = OracleNode(
            node_id=f"{face.face_id}:n2",
            kind="triggered_ability",
            text=text1,
            span=span1,
            active_zone="battlefield",
            event="permanent.sacrificed",
            event_condition=trigger_event_condition(),
            lowerable=True,
            exact=not blocked1,
            template_id="ashling-the-limitless-sacrifice-copy-v1",
            effects=(trigger_effect_spec(),),
            mechanics=(
                MECHANIC,
                "cr-603-handling-triggered-abilities",
                "cr-603-7-delayed-triggered-abilities",
                "cr-707-2-copyable-values",
            ),
            residual_ids=blocked1,
            capability_dependencies=trigger_gate.capabilities,
            capability_closure=closure1.reachable if closure1 else (),
            capability_profile=closure1.profile if closure1 else None,
            capability_fingerprint=closure1.fingerprint if closure1 else None,
        )

        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(grant_node, trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
