"""P2 auto-discovered face compiler handlers for CR 702.196a/b & CR 702.124n.

Lowers:
1. All 10 printed Beam me up sorceries' ``Beam me up [cost]`` nodes to
   ``beam-me-up-fixed-mana-v1`` gated by ``casting.beam_me_up.fixed_mana``
   (leaving any unrelated residual spell lines honestly residual).
2. ``Marooned`` (CR 702.196b) — lowers its static ``can't be beamed up`` clause
   while leaving unmodeled untap-step restriction honestly explicit in metadata.
3. ``Scotty, Miracle Worker`` (CR 702.196a/b) — lowers its main-phase graveyard
   Beam me up grant and self-exclusion ``can't be beamed up`` continuous effect.
4. ``Rose Noble`` (CR 702.124n) — lowers its Doctor / ``doctor's companion`` cast
   trigger using ``PartnerReferenceSpec``.
5. ``An Unearthly Child`` (CR 702.124n) — lowers its Saga chapter reveal clause
   using ``PartnerReferenceSpec`` for ``doctor's companion``.
6. ``Akroma, Vision of Ixidor`` (CR 702.124n) — annotates its combat trigger's
   unqualified ``partner`` ability reference using ``PartnerReferenceSpec(kind=None)``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.casting.beam_me_up import (
    BEAM_ME_UP_CAPABILITY_ID,
    BEAM_ME_UP_TEMPLATE_ID,
    CANT_BE_BEAMED_UP_TEMPLATE_ID,
    MAROONED_NAME,
    SCOTTY_GRANT_TEMPLATE_ID,
    SCOTTY_NAME,
    compile_beam_me_up,
    compile_cant_be_beamed_up_clause,
)
from ..commander_pairing import CommanderPairingKind
from ..rules.akroma_vision_of_ixidor import (
    AKROMA_COMBAT_PUMP_CAPABILITY_ID,
    AKROMA_COMBAT_PUMP_TEMPLATE_ID,
    AKROMA_COMBAT_PUMP_TRIGGER_TEXT_FRAGMENT,
    akroma_pump_descriptor,
)
from ..rules.partner_references import (
    AKROMA_IXIDOR_NAME,
    AN_UNEARTHLY_CHILD_NAME,
    PARTNER_REFERENCE_TEMPLATE_ID,
    ROSE_NOBLE_NAME,
    PartnerReferenceSpec,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .untap_step_templates import static_untap_step_handler

BEAM_ME_UP_CARDS = (
    "Adversary by Algorithm",
    "Boarding Action",
    "Energize",
    "Federation Resupply",
    "Final Frontier",
    "Open Communications",
    "Pattern Buffer Preservation",
    "Pure Energy",
    "There's Coffee in that Nebula",
    "Transporter Malfunction",
)

DOCTORS_COMPANION_CAP = "format.commander.pairing.doctors_companion"
PARTNER_CAP = "format.commander.pairing.partner"


def _prune_residuals_for_text(face: OracleFaceIR, lowered_texts: set[str]):
    return [r for r in face.residuals if r.text not in lowered_texts]


def _compile_beam_me_up_keyword_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (BEAM_ME_UP_CAPABILITY_ID,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name not in BEAM_ME_UP_CARDS:
            updated.append(face)
            continue
        lowered_texts: set[str] = set()
        residuals = list(face.residuals)
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            spec = compile_beam_me_up(node.text) or compile_beam_me_up(
                material_line_for(node.text)
            )
            if spec is None:
                new_nodes.append(node)
                continue
            changed = True
            lowered_texts.add(node.text)
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason=(
                            "Beam me up requires trusted capability "
                            f"{BEAM_ME_UP_CAPABILITY_ID!r} for profile {capability_profile!r}."
                        ),
                        blockers=gate.blockers,
                    ),
                )
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="keyword_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="graveyard",
                    event="cast.cost",
                    lowerable=True,
                    exact=not residual_ids,
                    template_id=BEAM_ME_UP_TEMPLATE_ID,
                    mechanics=("beam-me-up",),
                    handlers=(
                        {
                            "handler_id": BEAM_ME_UP_TEMPLATE_ID,
                            "schema_version": 1,
                            "event": "cast.cost",
                            "spec": spec.to_dict(),
                            "fingerprint": spec.fingerprint,
                        },
                    ),
                    residual_ids=residual_ids,
                    runtime_coverage=("beam_me_up_fixed_mana",),
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


def _compile_marooned_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (BEAM_ME_UP_CAPABILITY_ID,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MAROONED_NAME:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        lowered_texts: set[str] = set()
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            clause = compile_cant_be_beamed_up_clause(material_line_for(node.text))
            if clause is None:
                new_nodes.append(node)
                continue
            changed = True
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason=(
                            "Marooned 'can't be beamed up' requires trusted capability "
                            f"{BEAM_ME_UP_CAPABILITY_ID!r} for profile {capability_profile!r}."
                        ),
                        blockers=gate.blockers,
                    ),
                )
            has_untap_clause = "doesn't untap" in material_line_for(node.text).casefold()
            untap_handler = (
                static_untap_step_handler(
                    "Enchanted permanent doesn't untap during its controller's untap step.",
                    source_name=MAROONED_NAME,
                )
                if has_untap_clause
                else None
            )
            untap_lowered = untap_handler is not None
            if untap_lowered:
                lowered_texts.add(node.text)
            elif not has_untap_clause:
                lowered_texts.add(node.text)
            kept_residuals = (
                tuple(r for r in node.residual_ids)
                if (has_untap_clause and not untap_lowered)
                else ()
            )
            combined_residuals = (*kept_residuals, *residual_ids)
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="static_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="battlefield",
                    event="continuous",
                    lowerable=(not has_untap_clause) or untap_lowered,
                    exact=not combined_residuals,
                    template_id=CANT_BE_BEAMED_UP_TEMPLATE_ID,
                    mechanics=("beam-me-up", "cant-be-beamed-up"),
                    handlers=(
                        {
                            "handler_id": CANT_BE_BEAMED_UP_TEMPLATE_ID,
                            "schema_version": 1,
                            "event": "continuous",
                            "clause": clause,
                        },
                    ),
                    residual_ids=combined_residuals,
                    runtime_coverage=("cant_be_beamed_up_continuous",),
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
            if untap_handler is not None:
                untap_template, untap_descriptor, untap_caps = untap_handler
                untap_cap_tuple = (
                    (untap_caps,) if isinstance(untap_caps, str) else tuple(untap_caps)
                )
                untap_gate = explicit_capabilities_gate(
                    untap_cap_tuple,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
                untap_residuals: tuple[str, ...] = ()
                if untap_gate.blockers:
                    untap_residuals = (
                        append_residual(
                            residuals,
                            kind="dependency_contract",
                            text=node.text,
                            span=node.span,
                            reason=(
                                "Marooned untap restriction requires trusted capability "
                                f"{untap_cap_tuple!r} for profile {capability_profile!r}."
                            ),
                            blockers=untap_gate.blockers,
                        ),
                    )
                untap_closure = untap_gate.closure
                new_nodes.append(
                    OracleNode(
                        node_id=f"{node.node_id}:untap-step",
                        kind="static_ability",
                        text=node.text,
                        span=node.span,
                        active_zone="battlefield",
                        event=untap_descriptor["event"],
                        lowerable=True,
                        exact=not untap_residuals,
                        template_id=untap_template,
                        mechanics=("cr-502.3-untap-step",),
                        handlers=(untap_descriptor,),
                        residual_ids=untap_residuals,
                        runtime_coverage=("untap_step_static_participation",),
                        capability_dependencies=untap_gate.capabilities,
                        capability_closure=(
                            untap_closure.reachable if untap_closure is not None else ()
                        ),
                        capability_profile=(
                            untap_closure.profile if untap_closure is not None else None
                        ),
                        capability_fingerprint=(
                            untap_closure.fingerprint if untap_closure is not None else None
                        ),
                    )
                )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


def _compile_scotty_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (BEAM_ME_UP_CAPABILITY_ID,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != SCOTTY_NAME:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        lowered_texts: set[str] = set()
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            mat = material_line_for(node.text).casefold()
            if "each card in your graveyard has beam me up" not in mat:
                new_nodes.append(node)
                continue
            changed = True
            lowered_texts.add(node.text)
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason=(
                            "Scotty's Beam me up grant requires trusted capability "
                            f"{BEAM_ME_UP_CAPABILITY_ID!r} for profile {capability_profile!r}."
                        ),
                        blockers=gate.blockers,
                    ),
                )
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="static_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="battlefield",
                    event="continuous",
                    lowerable=True,
                    exact=not residual_ids,
                    template_id=SCOTTY_GRANT_TEMPLATE_ID,
                    mechanics=("beam-me-up", "cant-be-beamed-up"),
                    handlers=(
                        {
                            "handler_id": SCOTTY_GRANT_TEMPLATE_ID,
                            "schema_version": 1,
                            "event": "continuous",
                            "grant": {
                                "timing": "controller_main_phase",
                                "zone": "graveyard",
                                "cost_source": "printed_mana_cost",
                                "self_cant_be_beamed_up_for_grant": True,
                            },
                        },
                    ),
                    residual_ids=residual_ids,
                    runtime_coverage=("beam_me_up_fixed_mana", "cant_be_beamed_up_continuous"),
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


def _compile_rose_noble_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (DOCTORS_COMPANION_CAP,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    ref_spec = PartnerReferenceSpec(kind=CommanderPairingKind.DOCTORS_COMPANION)
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != ROSE_NOBLE_NAME:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        lowered_texts: set[str] = set()
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            mat = material_line_for(node.text).casefold()
            if "doctor spell or creature spell with doctor's companion" not in mat:
                new_nodes.append(node)
                continue
            changed = True
            lowered_texts.add(node.text)
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason="Rose Noble requires trusted doctor's companion capability.",
                        blockers=gate.blockers,
                    ),
                )
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="triggered_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="battlefield",
                    event="spell.cast",
                    lowerable=True,
                    exact=not residual_ids,
                    template_id=PARTNER_REFERENCE_TEMPLATE_ID,
                    mechanics=("cr-603-handling-triggered-abilities", "partner-reference"),
                    effects=({"op": "draw", "player": "$controller", "count": 1, "private": True},),
                    event_condition={
                        "op": "doctor_or_creature_with_partner_reference",
                        "caster": "controller",
                        "subtype": "Doctor",
                        "creature_only_for_partner": True,
                        "partner_reference": ref_spec.to_dict(),
                    },
                    residual_ids=residual_ids,
                    runtime_coverage=("partner_ability_reference",),
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


def _compile_unearthly_child_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (DOCTORS_COMPANION_CAP,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    ref_spec = PartnerReferenceSpec(kind=CommanderPairingKind.DOCTORS_COMPANION)
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != AN_UNEARTHLY_CHILD_NAME:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        lowered_texts: set[str] = set()
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            mat = material_line_for(node.text).casefold()
            if "a card with doctor's companion, or a vehicle card" not in mat:
                new_nodes.append(node)
                continue
            changed = True
            lowered_texts.add(node.text)
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason="An Unearthly Child requires trusted doctor's companion capability.",
                        blockers=gate.blockers,
                    ),
                )
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="triggered_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="battlefield",
                    event="saga.chapter",
                    lowerable=True,
                    exact=not residual_ids,
                    template_id=PARTNER_REFERENCE_TEMPLATE_ID,
                    mechanics=("cr-714-saga-cards", "partner-reference"),
                    effects=(
                        {
                            "op": "reveal_until_match_to_hand_rest_bottom_random",
                            "chapters": [1, 2, 3],
                            "match_any": [
                                {"subtype": "Doctor"},
                                {"partner_reference": ref_spec.to_dict()},
                                {"subtype": "Vehicle"},
                            ],
                        },
                    ),
                    residual_ids=residual_ids,
                    runtime_coverage=("partner_ability_reference",),
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


def _compile_akroma_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (PARTNER_CAP, AKROMA_COMBAT_PUMP_CAPABILITY_ID),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    ref_spec = PartnerReferenceSpec(kind=None)
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != AKROMA_IXIDOR_NAME:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        lowered_texts: set[str] = set()
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            mat = material_line_for(node.text).casefold()
            if (
                "vigilance, and partner" not in mat
                or AKROMA_COMBAT_PUMP_TRIGGER_TEXT_FRAGMENT not in mat
            ):
                new_nodes.append(node)
                continue
            changed = True
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason=(
                            "Akroma combat trigger requires trusted "
                            f"{PARTNER_CAP!r} and {AKROMA_COMBAT_PUMP_CAPABILITY_ID!r}."
                        ),
                        blockers=gate.blockers,
                    ),
                )
            else:
                lowered_texts.add(node.text)
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="triggered_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="battlefield",
                    event="step.beginning_of_combat",
                    lowerable=True,
                    exact=not residual_ids,
                    template_id=AKROMA_COMBAT_PUMP_TEMPLATE_ID,
                    mechanics=("cr-603-handling-triggered-abilities", "partner-reference"),
                    handlers=(
                        akroma_pump_descriptor(),
                        {
                            "handler_id": PARTNER_REFERENCE_TEMPLATE_ID,
                            "schema_version": 1,
                            "event": "step.beginning_of_combat",
                            "partner_reference": ref_spec.to_dict(),
                            "fingerprint": ref_spec.fingerprint,
                        },
                    ),
                    residual_ids=residual_ids,
                    runtime_coverage=("partner_ability_reference", "akroma_multi_keyword_combat_pump"),
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset(BEAM_ME_UP_CARDS),
        compile_fn=_compile_beam_me_up_keyword_faces,
        required_capabilities=(BEAM_ME_UP_CAPABILITY_ID,),
    ),
    P2FaceHandler(
        face_names=frozenset({MAROONED_NAME}),
        compile_fn=_compile_marooned_faces,
        required_capabilities=(BEAM_ME_UP_CAPABILITY_ID,),
    ),
    P2FaceHandler(
        face_names=frozenset({SCOTTY_NAME}),
        compile_fn=_compile_scotty_faces,
        required_capabilities=(BEAM_ME_UP_CAPABILITY_ID,),
    ),
    P2FaceHandler(
        face_names=frozenset({ROSE_NOBLE_NAME}),
        compile_fn=_compile_rose_noble_faces,
        required_capabilities=(DOCTORS_COMPANION_CAP,),
    ),
    P2FaceHandler(
        face_names=frozenset({AN_UNEARTHLY_CHILD_NAME}),
        compile_fn=_compile_unearthly_child_faces,
        required_capabilities=(DOCTORS_COMPANION_CAP,),
    ),
    P2FaceHandler(
        face_names=frozenset({AKROMA_IXIDOR_NAME}),
        compile_fn=_compile_akroma_faces,
        required_capabilities=(PARTNER_CAP, AKROMA_COMBAT_PUMP_CAPABILITY_ID),
    ),
)

__all__ = ["BEAM_ME_UP_CARDS", "P2_FACE_HANDLERS"]
