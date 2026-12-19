"""P2 face-handler wiring for Stage A ``sa-68`` (6 Commander precon cards).

Leaves ``Trenchpost`` completely untouched (already ``exact=True`` in baseline)
and preserves every already-exact baseline node:
- ``Sphinx of the Revelation`` ``front:n1`` (Flying, lifelink)
- ``Sunken Palace`` ``front:n1`` (enters tapped) and ``front:n2`` (``{T}: Add {U}.``)
- ``Tarmogoyf Nest`` ``front:n1`` (Enchant land)
- ``Titans' Vanguard`` ``front:n1:devoid`` (Devoid) and ``front:n3`` (Trample)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_68 import (
    CAPABILITY_SPHINX_ACTIVATE,
    CAPABILITY_SPHINX_TRIGGER,
    CAPABILITY_SUNKEN_PALACE,
    CAPABILITY_TARMOGOYF_NEST,
    CAPABILITY_TEMPT_WITH_MAYHEM,
    CAPABILITY_TITANS_VANGUARD,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_68_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
SPHINX_TRIGGER_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "life.gain.fixed_public_scope",
    "trigger.placement.apnap",
)
SPHINX_ACTIVATE_DEPS: tuple[str, ...] = (
    "activation.energy.fixed_payment",
    "cost.energy.fixed_resolution_payment",
    "zone.draw.library_to_hand",
)
SUNKEN_PALACE_DEPS: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "activation.selected_zone_change.fixed",
    "mana.activated.fixed_output",
    "stack.copy.additional_spell_copy",
    "stack.copy.paid_nonmana_activation",
)
TARMOGOYF_NEST_DEPS: tuple[str, ...] = (
    "attachment.aura.simple_object",
    "condition.history.graveyard_card_types",
    "continuous.power_toughness.live_quantity",
    "token.creation.fixed_definition",
)
TEMPT_WITH_MAYHEM_DEPS: tuple[str, ...] = (
    "stack.copy.additional_spell_copy",
    "stack.copy.fixed_instant_or_sorcery",
    "target.revalidate_resolution",
)
TITANS_VANGUARD_DEPS: tuple[str, ...] = (
    "continuous.characteristics.devoid",
    "counter.placement.mixed_controlled_recipients_plus_one",
    "trigger.event.normalized_self_attack",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

SPHINX_TRIGGER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SPHINX_TRIGGER, *SPHINX_TRIGGER_DEPS})
)
SPHINX_ACTIVATE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SPHINX_ACTIVATE, *SPHINX_ACTIVATE_DEPS})
)
SPHINX_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*SPHINX_TRIGGER_CAPS, *SPHINX_ACTIVATE_CAPS})
)
SUNKEN_PALACE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SUNKEN_PALACE, *SUNKEN_PALACE_DEPS})
)
TARMOGOYF_NEST_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TARMOGOYF_NEST, *TARMOGOYF_NEST_DEPS})
)
TEMPT_WITH_MAYHEM_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TEMPT_WITH_MAYHEM, *TEMPT_WITH_MAYHEM_DEPS})
)
TITANS_VANGUARD_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TITANS_VANGUARD, *TITANS_VANGUARD_DEPS})
)

_SPHINX_TRIGGER_TEXT = (
    "Whenever you gain life, you get that many {E} (energy counters)."
)
_SPHINX_ACTIVATE_TEXT = "{W}{U}{U}, {T}, Pay X {E}: Draw X cards."
_SUNKEN_PALACE_TEXT = (
    "{1}{U}, {T}, Exile seven cards from your graveyard: Add {U}. When you spend "
    "this mana to cast a spell or activate an ability, copy that spell or ability. "
    "You may choose new targets for the copy. (Mana abilities can't be copied.)"
)
_TARMOGOYF_NEST_TEXT = (
    'Enchanted land has "{1}{G}, {T}: Create a Tarmogoyf token." '
    "(It's a {1}{G} Lhurgoyf creature with \"Tarmogoyf's power is equal to the "
    "number of card types among cards in all graveyards and its toughness is equal "
    'to that number plus 1.")'
)
_TEMPT_WITH_MAYHEM_TEXT = (
    "Tempting offer — Choose target instant or sorcery spell. Each opponent may copy "
    "that spell and may choose new targets for the copy they control. You copy that "
    "spell once plus an additional time for each opponent who copied the spell this "
    "way. You may choose new targets for the copies you control."
)
_TITANS_VANGUARD_TEXT = (
    "When you cast this spell and whenever this creature attacks, put a +1/+1 "
    "counter on each colorless creature you control."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start:span.end]
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=None,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_sphinx_of_the_revelation_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Sphinx of the Revelation":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _SPHINX_TRIGGER_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="life.gained",
                        template_id="p2-sa-68-sphinx-trigger-v1",
                        operation="p2_sa_68_sphinx_trigger",
                        mechanics=("p2-sa-68-life-gain-energy", "cr-122-1d", "cr-119-9"),
                        required_capabilities=SPHINX_TRIGGER_CAPS,
                        reason=(
                            "Sphinx of the Revelation requires gaining energy counters "
                            "equal to life gained per discrete life-gaining event."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            elif not node.exact and _node_matches(
                node, _SPHINX_ACTIVATE_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="activated_ability",
                        active_zone="battlefield",
                        event="activate",
                        template_id="p2-sa-68-sphinx-activate-v1",
                        operation="p2_sa_68_sphinx_activate",
                        mechanics=("p2-sa-68-pay-x-energy-draw-x", "cr-122-1d", "cr-107-3a"),
                        required_capabilities=SPHINX_ACTIVATE_CAPS,
                        reason=(
                            "Sphinx of the Revelation requires paying announced X energy "
                            "counters as an activation cost to draw X cards."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
        if not replaced:
            updated.append(face)
            continue
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_sunken_palace_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Sunken Palace":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _SUNKEN_PALACE_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="activated_ability",
                        active_zone="battlefield",
                        event="activate",
                        template_id="p2-sa-68-sunken-palace-v1",
                        operation="p2_sa_68_sunken_palace",
                        mechanics=("p2-sa-68-mana-spend-copy", "cr-603-7", "cr-707-10"),
                        required_capabilities=SUNKEN_PALACE_CAPS,
                        reason=(
                            "Sunken Palace requires a delayed trigger on spending mana "
                            "to copy a nonmana spell or ability with optional new targets."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
        if not replaced:
            updated.append(face)
            continue
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tarmogoyf_nest_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Tarmogoyf Nest":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _TARMOGOYF_NEST_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="static_ability",
                        active_zone="battlefield",
                        event="continuous",
                        template_id="p2-sa-68-tarmogoyf-nest-v1",
                        operation="p2_sa_68_tarmogoyf_nest",
                        mechanics=("p2-sa-68-grant-tarmogoyf-token", "cr-613-1f", "cr-111-3"),
                        required_capabilities=TARMOGOYF_NEST_CAPS,
                        reason=(
                            "Tarmogoyf Nest grants enchanted land an activated ability "
                            "creating a Tarmogoyf token with CDA P/T from all graveyards."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
        if not replaced:
            updated.append(face)
            continue
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tempt_with_mayhem_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Tempt with Mayhem":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _TEMPT_WITH_MAYHEM_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="spell_ability",
                        active_zone="stack",
                        event="resolve",
                        template_id="p2-sa-68-tempt-with-mayhem-v1",
                        operation="p2_sa_68_tempt_with_mayhem",
                        mechanics=("p2-sa-68-tempting-offer-copy", "cr-707-10", "cr-115-5"),
                        required_capabilities=TEMPT_WITH_MAYHEM_CAPS,
                        reason=(
                            "Tempt with Mayhem requires a tempting-offer stack copy "
                            "sequence for target instant or sorcery spell."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
        if not replaced:
            updated.append(face)
            continue
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_titans_vanguard_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Titans' Vanguard":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _TITANS_VANGUARD_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="spell.cast_or_self_attack",
                        template_id="p2-sa-68-titans-vanguard-v1",
                        operation="p2_sa_68_titans_vanguard",
                        mechanics=("p2-sa-68-cast-attack-colorless-pump", "cr-603-2", "cr-702-114a"),
                        required_capabilities=TITANS_VANGUARD_CAPS,
                        reason=(
                            "Titans' Vanguard requires a dual cast/attack trigger placing "
                            "a +1/+1 counter on each colorless creature you control."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
        if not replaced:
            updated.append(face)
            continue
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Sphinx of the Revelation"}),
        compile_fn=compile_sphinx_of_the_revelation_faces,
        source="p2_wire_sa_68",
        required_capabilities=SPHINX_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Sunken Palace"}),
        compile_fn=compile_sunken_palace_faces,
        source="p2_wire_sa_68",
        required_capabilities=SUNKEN_PALACE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tarmogoyf Nest"}),
        compile_fn=compile_tarmogoyf_nest_faces,
        source="p2_wire_sa_68",
        required_capabilities=TARMOGOYF_NEST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tempt with Mayhem"}),
        compile_fn=compile_tempt_with_mayhem_faces,
        source="p2_wire_sa_68",
        required_capabilities=TEMPT_WITH_MAYHEM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Titans' Vanguard"}),
        compile_fn=compile_titans_vanguard_faces,
        source="p2_wire_sa_68",
        required_capabilities=TITANS_VANGUARD_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "SPHINX_ACTIVATE_CAPS",
    "SPHINX_ACTIVATE_DEPS",
    "SPHINX_ALL_CAPS",
    "SPHINX_TRIGGER_CAPS",
    "SPHINX_TRIGGER_DEPS",
    "SUNKEN_PALACE_CAPS",
    "SUNKEN_PALACE_DEPS",
    "TARMOGOYF_NEST_CAPS",
    "TARMOGOYF_NEST_DEPS",
    "TEMPT_WITH_MAYHEM_CAPS",
    "TEMPT_WITH_MAYHEM_DEPS",
    "TITANS_VANGUARD_CAPS",
    "TITANS_VANGUARD_DEPS",
    "compile_sphinx_of_the_revelation_faces",
    "compile_sunken_palace_faces",
    "compile_tarmogoyf_nest_faces",
    "compile_tempt_with_mayhem_faces",
    "compile_titans_vanguard_faces",
]
