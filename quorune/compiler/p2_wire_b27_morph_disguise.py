"""Auto-discovered P2 face handlers for the ``p2-b27-morph-disguise`` morph/manifest/die-roll family.

Wires all five residual cards from ``quorune/rules/p2_b27_morph_disguise.py`` into exact,
capability-gated ``OracleFaceIR`` lowering without modifying ``oracle_ir.py`` or
engine runtime modules.

Cards handled (5 residual):
- Yedora, Grave Gardener (death trigger returns another nontoken creature face down as a Forest land)
- Hooded Hydra (``As this creature is turned face up, put five +1/+1 counters on it.`` replacement)
- Ghastly Conscription (exile all creature cards from target player's graveyard, shuffle, manifest)
- Component Pouch (``{T}, Remove a component counter: Add two mana of different colors.`` + d20 table)
- Clay Golem (``{6}, Roll a d8: Monstrosity X, where X is the result.``)

Already exact (not registered / preserved untouched):
- Trail of Mystery (both triggered abilities already compile exact)

Note: ``Kheru Spellsnatcher`` belongs to ``p2_morph_flip_triggers``, not this module.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules import p2_b27_morph_disguise as _rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

YEDORA_NAME = "Yedora, Grave Gardener"
HOODED_HYDRA_NAME = "Hooded Hydra"
GHASTLY_CONSCRIPTION_NAME = "Ghastly Conscription"
COMPONENT_POUCH_NAME = "Component Pouch"
CLAY_GOLEM_NAME = "Clay Golem"

YEDORA_CAPABILITY = "trigger.dies.return_face_down_as_forest_land"
HOODED_HYDRA_CAPABILITY = "replacement.turn_face_up.hooded_hydra_five_plus_one_counters"
GHASTLY_CONSCRIPTION_CAPABILITY = "spell.graveyard.exile_creatures_shuffle_manifest"
COMPONENT_POUCH_CAPABILITY = "activated.die_roll.component_pouch_d20_and_mana"
CLAY_GOLEM_CAPABILITY = "activated.die_roll.clay_golem_monstrosity_x"

YEDORA_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            YEDORA_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
HOODED_HYDRA_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            HOODED_HYDRA_CAPABILITY,
            "casting.morph.fixed_mana",
        }
    )
)
GHASTLY_CONSCRIPTION_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            GHASTLY_CONSCRIPTION_CAPABILITY,
            "keyword_action.manifest.card",
        }
    )
)
COMPONENT_POUCH_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            COMPONENT_POUCH_CAPABILITY,
            "random.die.controller_extra_ignore_lowest",
        }
    )
)
CLAY_GOLEM_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            CLAY_GOLEM_CAPABILITY,
            "activation.mana_cost.static_generic",
            "permanent.designation.monstrous",
            "random.die.controller_extra_ignore_lowest",
        }
    )
)

YEDORA_TRIGGER_TEXT = (
    "Whenever another nontoken creature you control dies, you may return it to the "
    "battlefield face down under its owner's control. It's a Forest land."
)
HOODED_HYDRA_TURN_UP_TEXT = (
    "As this creature is turned face up, put five +1/+1 counters on it."
)
GHASTLY_CONSCRIPTION_TEXT = (
    "Exile all creature cards from target player's graveyard in a face-down pile, "
    "shuffle that pile, then manifest those cards."
)
COMPONENT_POUCH_MANA_TEXT = (
    "{T}, Remove a component counter from this artifact: Add two mana of different colors."
)
COMPONENT_POUCH_ROLL_TEXT = "{T}: Roll a d20."
COMPONENT_POUCH_TABLE_LOW_TEXT = "1—9 | Put a component counter on this artifact."
COMPONENT_POUCH_TABLE_HIGH_TEXT = "10—20 | Put two component counters on this artifact."
CLAY_GOLEM_MONSTROSITY_TEXT = (
    "{6}, Roll a d8: Monstrosity X, where X is the result."
)


def _norm_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _node_span_and_text(face: OracleFaceIR, node: OracleNode) -> tuple[SourceSpan, str]:
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    return span, face.oracle_text[span.start : span.end]


def _blocked_residual(
    residuals: list[Any],
    *,
    text: str,
    span: SourceSpan,
    reason: str,
    blockers: tuple[str, ...],
) -> tuple[str, ...]:
    if not blockers:
        return ()
    return (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=blockers,
        ),
    )


def compile_yedora_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Yedora, Grave Gardener's death trigger returning creatures face down as Forests."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != YEDORA_NAME or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text) != YEDORA_TRIGGER_TEXT.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            YEDORA_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[0])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Yedora, Grave Gardener requires a death trigger returning another nontoken "
                "creature face down under its owner's control as a Forest land."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="zone.change",
            event_condition={
                "from_zone": "battlefield",
                "to_zone": "graveyard",
                "subject": "other_nontoken_creature_controlled_by_source_controller",
            },
            lowerable=False,
            exact=not blocked,
            template_id="yedora-grave-gardener-forest-return-v1",
            effects=(
                {
                    "op": "p2_b27_yedora_return_face_down_forest",
                    "optional": True,
                    "controller": "$dying.owner",
                    "characteristics": _rules.yedora_face_down_forest_characteristics(),
                    "expire_overlay_on_turn_up": True,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-yedora",
                "cr-708-face-down-spells-and-permanents",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(trigger_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_hooded_hydra_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Hooded Hydra's turn-face-up replacement while preserving its 3 exact nodes."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != HOODED_HYDRA_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or nodes[1].residual_ids
            or nodes[2].residual_ids
            or _norm_line(material_line_for, nodes[3].text) != HOODED_HYDRA_TURN_UP_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            HOODED_HYDRA_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[3])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Hooded Hydra requires a non-stack replacement effect adding five +1/+1 "
                "counters as it is turned face up."
            ),
            blockers=gate.blockers,
        )
        replacement_node = OracleNode(
            node_id=nodes[3].node_id,
            kind="replacement_effect",
            text=text,
            span=span,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked,
            template_id="hooded-hydra-turn-face-up-counters-v1",
            effects=(
                {
                    "op": "p2_b27_hooded_hydra_turn_up_counters",
                    "counters_added": _rules.HOODED_HYDRA_TURN_UP_COUNTERS,
                    "counter_kind": "+1/+1",
                    "uses_stack": False,
                    "applies_to_any_turn_up_method": True,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-hooded-hydra",
                "cr-702-37-morph",
                "cr-614-replacement-effects",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], nodes[2], replacement_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ghastly_conscription_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Ghastly Conscription's exile-pile shuffle and manifest spell effect."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != GHASTLY_CONSCRIPTION_NAME or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text) != GHASTLY_CONSCRIPTION_TEXT.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            GHASTLY_CONSCRIPTION_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[0])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Ghastly Conscription requires exiling all creature cards from target "
                "player's graveyard into a face-down pile, shuffling, and manifesting them."
            ),
            blockers=gate.blockers,
        )
        spell_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="spell_ability",
            text=text,
            span=span,
            active_zone="stack",
            event=None,
            lowerable=False,
            exact=not blocked,
            template_id="ghastly-conscription-exile-shuffle-manifest-v1",
            effects=(
                {
                    "op": "p2_b27_ghastly_conscription_manifest",
                    "target_player": "any",
                    "source_zone": "graveyard",
                    "card_filter": "creature",
                    "shuffle_face_down_pile": True,
                    "controller": "$caster",
                    "preserve_owner": True,
                    "hidden_from_opponents": True,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-ghastly-conscription",
                "cr-701-34-manifest",
                "cr-708-face-down-spells-and-permanents",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(spell_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_component_pouch_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Component Pouch's two-color mana ability and d20 results table."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != COMPONENT_POUCH_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if (
            _norm_line(material_line_for, nodes[0].text) != COMPONENT_POUCH_MANA_TEXT.casefold()
            or _norm_line(material_line_for, nodes[1].text) != COMPONENT_POUCH_ROLL_TEXT.casefold()
            or _norm_line(material_line_for, nodes[2].text) != COMPONENT_POUCH_TABLE_LOW_TEXT.casefold()
            or _norm_line(material_line_for, nodes[3].text) != COMPONENT_POUCH_TABLE_HIGH_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            COMPONENT_POUCH_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        reason = (
            "Component Pouch requires a two-different-colors mana ability costing a "
            "component counter and a d20 roll results table (1-9: +1, 10-20: +2)."
        )

        span0, text0 = _node_span_and_text(face, nodes[0])
        blocked0 = _blocked_residual(residuals, text=text0, span=span0, reason=reason, blockers=gate.blockers)
        mana_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="mana_ability",
            text=text0,
            span=span0,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked0,
            template_id="component-pouch-two-different-colors-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_mana",
                    "cost": {"tap": True, "remove_counters": {"component": 1}},
                    "mana_count": 2,
                    "distinct_colors": True,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-605-mana-abilities",
            ),
            residual_ids=blocked0,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span1, text1 = _node_span_and_text(face, nodes[1])
        blocked1 = _blocked_residual(residuals, text=text1, span=span1, reason=reason, blockers=gate.blockers)
        roll_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="activated_ability",
            text=text1,
            span=span1,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked1,
            template_id="component-pouch-roll-d20-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_roll",
                    "sides": 20,
                    "cost": {"tap": True},
                    "results_table": (
                        {"min": 1, "max": 9, "counters_added": 1},
                        {"min": 10, "max": 20, "counters_added": 2},
                    ),
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-706-rolling-a-die",
            ),
            residual_ids=blocked1,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span2, text2 = _node_span_and_text(face, nodes[2])
        blocked2 = _blocked_residual(residuals, text=text2, span=span2, reason=reason, blockers=gate.blockers)
        low_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="result_table_row",
            text=text2,
            span=span2,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked2,
            template_id="component-pouch-d20-row-1-9-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_table_row",
                    "min": 1,
                    "max": 9,
                    "counter_kind": "component",
                    "counters_added": 1,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-706-rolling-a-die",
            ),
            residual_ids=blocked2,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span3, text3 = _node_span_and_text(face, nodes[3])
        blocked3 = _blocked_residual(residuals, text=text3, span=span3, reason=reason, blockers=gate.blockers)
        high_node = OracleNode(
            node_id=nodes[3].node_id,
            kind="result_table_row",
            text=text3,
            span=span3,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked3,
            template_id="component-pouch-d20-row-10-20-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_table_row",
                    "min": 10,
                    "max": 20,
                    "counter_kind": "component",
                    "counters_added": 2,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-706-rolling-a-die",
            ),
            residual_ids=blocked3,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(mana_node, roll_node, low_node, high_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_clay_golem_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Clay Golem's d8-cost monstrosity ability while preserving its exact Berserk trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != CLAY_GOLEM_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[1].residual_ids
            or _norm_line(material_line_for, nodes[0].text) != CLAY_GOLEM_MONSTROSITY_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            CLAY_GOLEM_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[0])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Clay Golem requires an activated monstrosity X ability with {6} and "
                "rolling a d8 as part of the activation cost."
            ),
            blockers=gate.blockers,
        )
        activated_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="activated_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked,
            template_id="clay-golem-roll-d8-monstrosity-x-v1",
            effects=(
                {
                    "op": "p2_b27_clay_golem_monstrosity_x",
                    "mana_cost": "{6}",
                    "die_sides": 8,
                    "die_rolled_as_cost": True,
                    "activatable_while_monstrous": True,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-clay-golem",
                "cr-701-37-monstrosity",
                "cr-706-rolling-a-die",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(activated_node, nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({YEDORA_NAME}),
        compile_fn=compile_yedora_faces,
        required_capabilities=YEDORA_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({HOODED_HYDRA_NAME}),
        compile_fn=compile_hooded_hydra_faces,
        required_capabilities=HOODED_HYDRA_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({GHASTLY_CONSCRIPTION_NAME}),
        compile_fn=compile_ghastly_conscription_faces,
        required_capabilities=GHASTLY_CONSCRIPTION_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({COMPONENT_POUCH_NAME}),
        compile_fn=compile_component_pouch_faces,
        required_capabilities=COMPONENT_POUCH_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({CLAY_GOLEM_NAME}),
        compile_fn=compile_clay_golem_faces,
        required_capabilities=CLAY_GOLEM_DEPENDENCIES,
    ),
)

__all__ = [
    "CLAY_GOLEM_CAPABILITY",
    "CLAY_GOLEM_DEPENDENCIES",
    "CLAY_GOLEM_NAME",
    "COMPONENT_POUCH_CAPABILITY",
    "COMPONENT_POUCH_DEPENDENCIES",
    "COMPONENT_POUCH_NAME",
    "GHASTLY_CONSCRIPTION_CAPABILITY",
    "GHASTLY_CONSCRIPTION_DEPENDENCIES",
    "GHASTLY_CONSCRIPTION_NAME",
    "HOODED_HYDRA_CAPABILITY",
    "HOODED_HYDRA_DEPENDENCIES",
    "HOODED_HYDRA_NAME",
    "P2_FACE_HANDLERS",
    "YEDORA_CAPABILITY",
    "YEDORA_DEPENDENCIES",
    "YEDORA_NAME",
    "compile_clay_golem_faces",
    "compile_component_pouch_faces",
    "compile_ghastly_conscription_faces",
    "compile_hooded_hydra_faces",
    "compile_yedora_faces",
]
