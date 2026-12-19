"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_13.py``.

Wires the five residual ``sa-13`` cards to ``status="exact"`` with fail-closed
``explicit_capabilities_gate`` checks while leaving every already-exact node untouched:

1. Scrapshooter — Gift a card (kept exact) + Reach (kept exact) + gift-promised ETB destroy trigger
2. Serra Avenger — Flying, vigilance (kept exact) + cast prohibition on your 1st/2nd/3rd turns
3. Tangleweave Armor — Living weapon (kept exact) + Equip {4} (kept exact) + greatest commander MV +X/+X
4. Undead Butler — ETB mill 3 (kept exact) + dies optional self-exile reflexive GY-to-hand trigger
5. Wojek Investigator — Flying, vigilance (kept exact) + upkeep investigate per opponent with larger hand

The Elder Dragon War already compiles ``status="exact"`` under the default trusted capability
registry and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

SCRAPSHOOTER_NAME = "Scrapshooter"
SERRA_AVENGER_NAME = "Serra Avenger"
TANGLEWEAVE_ARMOR_NAME = "Tangleweave Armor"
UNDEAD_BUTLER_NAME = "Undead Butler"
WOJEK_INVESTIGATOR_NAME = "Wojek Investigator"

CAPABILITY_SCRAPSHOOTER = "trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment"
CAPABILITY_SERRA_AVENGER = "casting.prohibition.own_first_three_turns"
CAPABILITY_TANGLEWEAVE_ARMOR = "continuous.equipment.pump_greatest_commander_mana_value"
CAPABILITY_UNDEAD_BUTLER = "trigger.dies.optional_exile_self_reflexive_return_creature"
CAPABILITY_WOJEK_INVESTIGATOR = "trigger.upkeep.investigate_per_opponent_larger_hand"

SCRAPSHOOTER_DEPS = (
    CAPABILITY_SCRAPSHOOTER,
    "casting.additional_cost.gift_card_spell",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
SERRA_AVENGER_DEPS = (
    CAPABILITY_SERRA_AVENGER,
    "casting.prohibition.fixed_public",
)
TANGLEWEAVE_ARMOR_DEPS = (
    CAPABILITY_TANGLEWEAVE_ARMOR,
    "attachment.equip.fixed_mana",
    "format.commander.designated_construction",
)
UNDEAD_BUTLER_DEPS = (
    CAPABILITY_UNDEAD_BUTLER,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
WOJEK_INVESTIGATOR_DEPS = (
    CAPABILITY_WOJEK_INVESTIGATOR,
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class _NodeWireSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    event_condition: dict[str, Any] | None = None
    expected_prefix: str = ""


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _rewrite_residual_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    specs_by_index: dict[int, _NodeWireSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        # Preserve already-exact nodes and bail out if an untouched node unexpectedly has residuals.
        if any(nodes[i].residual_ids for i in range(expected_node_count) if i not in specs_by_index):
            updated.append(face)
            continue
        matched = True
        for idx, spec in specs_by_index.items():
            line = _norm(material_line_for(nodes[idx].text))
            if spec.expected_prefix and not line.startswith(_norm(spec.expected_prefix)):
                matched = False
                break
        if not matched:
            updated.append(face)
            continue

        residuals: list[Any] = []
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(nodes):
            spec = specs_by_index.get(idx)
            if spec is None:
                new_nodes.append(node)
                continue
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
                    event_condition=spec.event_condition,
                    lowerable=False,
                    exact=not blocked,
                    template_id=spec.template_id,
                    effects=(dict(spec.effect),),
                    mechanics=spec.mechanics,
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
                )
            )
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


def compile_scrapshooter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.enter",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-scrapshooter-gift-etb-destroy-v1",
        effect={"op": "p2_scrapshooter_gift_etb_destroy", "p2_sa_13_version": 1},
        mechanics=(
            "p2-sa-13",
            "cr-702-174-gift",
            "cr-603-handling-triggered-abilities",
        ),
        dependencies=SCRAPSHOOTER_DEPS,
        reason="Scrapshooter requires gift-promised ETB conditional destruction of opponent artifact or enchantment.",
        expected_prefix="When this creature enters, if the gift was promised, destroy target artifact or enchantment an opponent controls.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=SCRAPSHOOTER_NAME,
        expected_node_count=3,
        specs_by_index={2: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_serra_avenger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="all",
        event=None,
        template_id="p2-serra-avenger-own-first-three-turns-v1",
        effect={"op": "p2_serra_avenger_cast_prohibition", "p2_sa_13_version": 1},
        mechanics=(
            "p2-sa-13",
            "cr-101-2-cant-beats-can",
            "cr-601-2-casting-spells",
        ),
        dependencies=SERRA_AVENGER_DEPS,
        reason="Serra Avenger requires a cast prohibition during the caster's first, second, or third turns.",
        expected_prefix="You can't cast Serra Avenger during your first, second, or third turns of the game.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=SERRA_AVENGER_NAME,
        expected_node_count=2,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_tangleweave_armor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-tangleweave-armor-commander-mv-pump-v1",
        effect={"op": "p2_tangleweave_armor_pump", "p2_sa_13_version": 1},
        mechanics=(
            "p2-sa-13",
            "cr-613-4c-pt-modifying-effects",
            "cr-903-3-commander",
        ),
        dependencies=TANGLEWEAVE_ARMOR_DEPS,
        reason="Tangleweave Armor requires dynamic +X/+X based on the greatest mana value among your commanders.",
        expected_prefix="Equipped creature gets +X/+X, where X is the greatest mana value among your commanders.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=TANGLEWEAVE_ARMOR_NAME,
        expected_node_count=3,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_undead_butler_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.dies",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-undead-butler-dies-reflexive-return-v1",
        effect={"op": "p2_undead_butler_dies_reflexive", "p2_sa_13_version": 1},
        mechanics=(
            "p2-sa-13",
            "cr-603-12-reflexive-triggered-abilities",
            "cr-700-4-dies",
        ),
        dependencies=UNDEAD_BUTLER_DEPS,
        reason="Undead Butler requires optional self-exile on death with a reflexive graveyard creature return trigger.",
        expected_prefix="When this creature dies, you may exile it. When you do, return target creature card from your graveyard to your hand.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=UNDEAD_BUTLER_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_wojek_investigator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "upkeep"},
        template_id="p2-wojek-investigator-upkeep-clues-v1",
        effect={"op": "p2_wojek_investigator_upkeep", "p2_sa_13_version": 1},
        mechanics=(
            "p2-sa-13",
            "cr-701-16-investigate",
            "cr-503-1-upkeep-step",
        ),
        dependencies=WOJEK_INVESTIGATOR_DEPS,
        reason="Wojek Investigator requires upkeep investigating once for each opponent with more cards in hand.",
        expected_prefix="At the beginning of your upkeep, investigate once for each opponent who has more cards in hand than you.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=WOJEK_INVESTIGATOR_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({SCRAPSHOOTER_NAME}),
        compile_fn=compile_scrapshooter_faces,
        source="p2_wire_sa_13",
        required_capabilities=SCRAPSHOOTER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SERRA_AVENGER_NAME}),
        compile_fn=compile_serra_avenger_faces,
        source="p2_wire_sa_13",
        required_capabilities=SERRA_AVENGER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({TANGLEWEAVE_ARMOR_NAME}),
        compile_fn=compile_tangleweave_armor_faces,
        source="p2_wire_sa_13",
        required_capabilities=TANGLEWEAVE_ARMOR_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({UNDEAD_BUTLER_NAME}),
        compile_fn=compile_undead_butler_faces,
        source="p2_wire_sa_13",
        required_capabilities=UNDEAD_BUTLER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({WOJEK_INVESTIGATOR_NAME}),
        compile_fn=compile_wojek_investigator_faces,
        source="p2_wire_sa_13",
        required_capabilities=WOJEK_INVESTIGATOR_DEPS,
    ),
)

__all__ = [
    "CAPABILITY_SCRAPSHOOTER",
    "CAPABILITY_SERRA_AVENGER",
    "CAPABILITY_TANGLEWEAVE_ARMOR",
    "CAPABILITY_UNDEAD_BUTLER",
    "CAPABILITY_WOJEK_INVESTIGATOR",
    "P2_FACE_HANDLERS",
    "SCRAPSHOOTER_DEPS",
    "SCRAPSHOOTER_NAME",
    "SERRA_AVENGER_DEPS",
    "SERRA_AVENGER_NAME",
    "TANGLEWEAVE_ARMOR_DEPS",
    "TANGLEWEAVE_ARMOR_NAME",
    "UNDEAD_BUTLER_DEPS",
    "UNDEAD_BUTLER_NAME",
    "WOJEK_INVESTIGATOR_DEPS",
    "WOJEK_INVESTIGATOR_NAME",
    "compile_scrapshooter_faces",
    "compile_serra_avenger_faces",
    "compile_tangleweave_armor_faces",
    "compile_undead_butler_faces",
    "compile_wojek_investigator_faces",
]
