"""P2 face-handler wiring for the ``sa-43`` Commander precon card family.

Covers the 6 cards with baseline compiler residuals in ``quorune/rules/p2_sa_43.py``:
- Vraska, Betrayal's Sting (wires front:n1, front:n3, front:n4; preserves exact front:n2)
- Depthshaker Titan (wires front:n1, front:n2)
- Eumidian Hatchery (wires front:n1, front:n2)
- Eumidian Wastewaker (wires front:n1; preserves exact front:n2 Encore)
- Evendo Brushrazer (wires front:n1, front:n2; preserves exact front:n3 mana ability)
- Exploration Broodship (wires front:n4; preserves exact front:n1, front:n2,
  front:station-symbol-scope, front:n3)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from ..rules.p2_sa_43 import (
    DEPTHSHAKER_CAPABILITY,
    EUMIDIAN_HATCHERY_CAPABILITY,
    EUMIDIAN_WASTEWAKER_CAPABILITY,
    EVENDO_BRUSHRAZER_CAPABILITY,
    EXPLORATION_BROODSHIP_CAPABILITY,
    VRASKA_CAPABILITY,
)

VRASKA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VRASKA_CAPABILITY,
            "activation.loyalty.committed_usage",
            "counter.producer.proliferate",
            "library.draw.current_turn_settlement",
            "life.change.effect",
            "mana.activated.color_set",
            "mana.payment.black_to_phyrexian_life",
        }
    )
)

DEPTHSHAKER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DEPTHSHAKER_CAPABILITY,
            "combat.attack.haste",
            "combat.damage.assignment.trample",
            "combat.trigger.melee",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

EUMIDIAN_HATCHERY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EUMIDIAN_HATCHERY_CAPABILITY,
            "mana.activated.fixed_output",
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

EUMIDIAN_WASTEWAKER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EUMIDIAN_WASTEWAKER_CAPABILITY,
            "library.draw.current_turn_settlement",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "zone.discard.typed_cause",
        }
    )
)

EVENDO_BRUSHRAZER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EVENDO_BRUSHRAZER_CAPABILITY,
            "mana.activated.fixed_output",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.impulse_access.fixed",
        }
    )
)

EXPLORATION_BROODSHIP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXPLORATION_BROODSHIP_CAPABILITY,
            "continuous.characteristics.station_symbols",
            "counter.producer.station",
            "mana.production.current_turn_land_play",
        }
    )
)

_MARKER_FIELD = "p2_sa_43_version"

_VRASKA_COMPLEATED = (
    "Compleated ({B/P} can be paid with {B} or 2 life. If life was paid, "
    "this planeswalker enters with two fewer loyalty counters.)"
)
_VRASKA_MINUS_TWO = (
    '−2: Target creature becomes a Treasure artifact with '
    '"{T}, Sacrifice this artifact: Add one mana of any color" '
    'and loses all other card types and abilities.'
)
_VRASKA_MINUS_NINE = (
    "−9: If target player has fewer than nine poison counters, "
    "they get a number of poison counters equal to the difference."
)
_DEPTHSHAKER_ETB = (
    "When this creature enters, any number of target noncreature artifacts you control "
    "become 3/3 artifact creatures. Sacrifice them at the beginning of the next end step."
)
_DEPTHSHAKER_STATIC = (
    "Each artifact creature you control has melee, trample, and haste. "
    "(Whenever a creature with melee attacks, it gets +1/+1 until end of turn "
    "for each opponent you attacked this combat.)"
)
_HATCHERY_MANA = "{T}, Pay 1 life: Add {B}. Put a hatchling counter on this land."
_HATCHERY_DIES = (
    "When this land is put into a graveyard from the battlefield, for each hatchling "
    "counter on it, create a 1/1 black Insect creature token with flying."
)
_WASTEWAKER_ATTACK = (
    "Whenever this creature attacks, you and defending player each discard a card or "
    "sacrifice a permanent. You draw a card for each land card put into a graveyard this way."
)
_BRUSHRAZER_TRIGGER = (
    "Whenever you sacrifice a nontoken permanent, exile the top card of your library."
)
_BRUSHRAZER_STATIC = (
    "During your turn, as long as you've sacrificed a nontoken permanent this turn, "
    "you may play cards exiled with this creature."
)
_BROODSHIP_STATIC = (
    "Once during each of your turns, you may cast a permanent spell from your graveyard "
    "by sacrificing a land in addition to paying its other costs."
)


def _wire_residual_nodes(
    face: OracleFaceIR,
    *,
    target_texts: dict[str, tuple[str, str]],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
) -> OracleFaceIR:
    """Replace only the specified residual nodes on ``face``, leaving exact nodes intact."""
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    preserved_ids = {
        node.node_id
        for node in face.nodes
        if node.exact or node.text not in target_texts
    }
    final_residuals = [
        res
        for res in face.residuals
        if any(
            res.residual_id in node.residual_ids
            for node in face.nodes
            if node.node_id in preserved_ids
        )
    ]
    blocked_ids: tuple[str, ...] = ()
    if gate.blockers:
        end = len(face.oracle_text)
        rid = append_residual(
            final_residuals,
            kind="dependency_contract",
            text=face.oracle_text,
            span=SourceSpan(0, end, 1),
            reason=reason,
            blockers=gate.blockers,
        )
        blocked_ids = (rid,)

    closure = gate.closure
    matched_texts: set[str] = set()
    new_nodes: list[OracleNode] = []
    for node in face.nodes:
        spec = target_texts.get(node.text)
        if node.exact or spec is None:
            new_nodes.append(node)
            continue
        template_id, op_name = spec
        matched_texts.add(node.text)
        new_nodes.append(
            OracleNode(
                node_id=node.node_id,
                kind=node.kind,
                text=node.text,
                span=node.span,
                active_zone=node.active_zone,
                event=node.event,
                lowerable=False,
                exact=not blocked_ids,
                template_id=template_id,
                cost=node.cost,
                effects=({"op": op_name, _MARKER_FIELD: 1},),
                target_schema=node.target_schema,
                event_condition=node.event_condition,
                trigger_limit=node.trigger_limit,
                runtime_coverage=node.runtime_coverage,
                mechanics=node.mechanics,
                residual_ids=blocked_ids,
                capability_dependencies=gate.capabilities,
                capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
                linked_static_paragraph=node.linked_static_paragraph,
            )
        )
    if not matched_texts:
        return face
    return OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=tuple(new_nodes),
        residuals=tuple(final_residuals),
    )


def _make_single_face_compiler(
    face_name: str,
    target_texts: dict[str, tuple[str, str]],
    required_capabilities: tuple[str, ...],
    reason: str,
):
    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        del material_line_for
        updated: list[OracleFaceIR] = []
        for face in faces:
            if face.face_name != face_name:
                updated.append(face)
                continue
            updated.append(
                _wire_residual_nodes(
                    face,
                    target_texts=target_texts,
                    required_capabilities=required_capabilities,
                    reason=reason,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
            )
        return tuple(updated)

    return _compile


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Vraska, Betrayal's Sting"}),
        compile_fn=_make_single_face_compiler(
            "Vraska, Betrayal's Sting",
            {
                _VRASKA_COMPLEATED: ("vraska-compleated-entry-v1", "vraska_compleated_entry"),
                _VRASKA_MINUS_TWO: ("vraska-treasure-overwrite-v1", "vraska_treasure_overwrite"),
                _VRASKA_MINUS_NINE: ("vraska-poison-difference-v1", "vraska_poison_difference"),
            },
            VRASKA_CAPS,
            "Vraska, Betrayal's Sting requires trusted compleated/treasure/poison capability closure.",
        ),
        source="p2_wire_sa_43",
        required_capabilities=VRASKA_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Depthshaker Titan"}),
        compile_fn=_make_single_face_compiler(
            "Depthshaker Titan",
            {
                _DEPTHSHAKER_ETB: ("depthshaker-etb-animate-v1", "depthshaker_etb_animate"),
                _DEPTHSHAKER_STATIC: ("depthshaker-artifact-keywords-v1", "depthshaker_artifact_keywords"),
            },
            DEPTHSHAKER_CAPS,
            "Depthshaker Titan requires trusted animate/melee/trample/haste capability closure.",
        ),
        source="p2_wire_sa_43",
        required_capabilities=DEPTHSHAKER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Eumidian Hatchery"}),
        compile_fn=_make_single_face_compiler(
            "Eumidian Hatchery",
            {
                _HATCHERY_MANA: ("eumidian-hatchery-mana-v1", "eumidian_hatchery_mana"),
                _HATCHERY_DIES: ("eumidian-hatchery-dies-tokens-v1", "eumidian_hatchery_dies_tokens"),
            },
            EUMIDIAN_HATCHERY_CAPS,
            "Eumidian Hatchery requires trusted hatchling mana and death-token capability closure.",
        ),
        source="p2_wire_sa_43",
        required_capabilities=EUMIDIAN_HATCHERY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Eumidian Wastewaker"}),
        compile_fn=_make_single_face_compiler(
            "Eumidian Wastewaker",
            {
                _WASTEWAKER_ATTACK: ("eumidian-wastewaker-attack-v1", "eumidian_wastewaker_attack"),
            },
            EUMIDIAN_WASTEWAKER_CAPS,
            "Eumidian Wastewaker requires trusted discard/sacrifice/land-draw capability closure.",
        ),
        source="p2_wire_sa_43",
        required_capabilities=EUMIDIAN_WASTEWAKER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Evendo Brushrazer"}),
        compile_fn=_make_single_face_compiler(
            "Evendo Brushrazer",
            {
                _BRUSHRAZER_TRIGGER: ("evendo-brushrazer-exile-trigger-v1", "evendo_brushrazer_exile_trigger"),
                _BRUSHRAZER_STATIC: ("evendo-brushrazer-play-permission-v1", "evendo_brushrazer_play_permission"),
            },
            EVENDO_BRUSHRAZER_CAPS,
            "Evendo Brushrazer requires trusted linked-exile impulse-play capability closure.",
        ),
        source="p2_wire_sa_43",
        required_capabilities=EVENDO_BRUSHRAZER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Exploration Broodship"}),
        compile_fn=_make_single_face_compiler(
            "Exploration Broodship",
            {
                _BROODSHIP_STATIC: ("exploration-broodship-gy-cast-v1", "exploration_broodship_gy_cast"),
            },
            EXPLORATION_BROODSHIP_CAPS,
            "Exploration Broodship requires trusted graveyard-cast-sac-land capability closure.",
        ),
        source="p2_wire_sa_43",
        required_capabilities=EXPLORATION_BROODSHIP_CAPS,
    ),
)

__all__ = [
    "DEPTHSHAKER_CAPABILITY",
    "DEPTHSHAKER_CAPS",
    "EUMIDIAN_HATCHERY_CAPABILITY",
    "EUMIDIAN_HATCHERY_CAPS",
    "EUMIDIAN_WASTEWAKER_CAPABILITY",
    "EUMIDIAN_WASTEWAKER_CAPS",
    "EVENDO_BRUSHRAZER_CAPABILITY",
    "EVENDO_BRUSHRAZER_CAPS",
    "EXPLORATION_BROODSHIP_CAPABILITY",
    "EXPLORATION_BROODSHIP_CAPS",
    "P2_FACE_HANDLERS",
    "VRASKA_CAPABILITY",
    "VRASKA_CAPS",
]
