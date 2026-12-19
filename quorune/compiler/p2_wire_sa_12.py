"""P2 face-handler wiring for Stage A ``sa-12`` (6 newest Commander precon cards).

Preserves every already-exact card and node untouched:
- Cemetery Recruitment (already exact: ``fixed-graveyard-return-subtype-draw-v1``)
- Defy Death (already exact: ``fixed-reanimation-subtype-counters-v1``)
- Goddric, Cloaked Reveler (``front:n2`` residual; ``front:n1`` Haste preserved)
- Kalitas, Traitor of Ghet (``front:n2`` residual; ``front:n1`` Lifelink & ``front:n3`` activated ability preserved)
- Pugnacious Hammerskull (``front:n1`` residual)
- Sarkhan, Dragon Ascendant (``front:n1`` & ``front:n2`` residuals)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

GODDRIC_CAPABILITY = "static.celebration.become_dragon_4_4_flying_firebreathing"
KALITAS_CAPABILITY = "replacement.dies.opponent_nontoken_exile_create_zombie"
PUGNACIOUS_HAMMERSKULL_CAPABILITY = (
    "trigger.attack.intervening_if_no_other_dinosaur_stun_counter"
)
SARKHAN_BEHOLD_CAPABILITY = "trigger.etb.optional_behold_dragon_create_treasure"
SARKHAN_DRAGON_ETB_CAPABILITY = (
    "trigger.etb.controlled_dragon_counter_become_dragon_flying"
)

GODDRIC_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GODDRIC_CAPABILITY,
            "continuous.characteristics.fixed_type_replacement",
            "trigger.event.normalized_public_action",
        }
    )
)

KALITAS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KALITAS_CAPABILITY,
            "token.creation.fixed_definition",
            "zone.change.destination_replacement",
        }
    )
)

PUGNACIOUS_HAMMERSKULL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PUGNACIOUS_HAMMERSKULL_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SARKHAN_BEHOLD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SARKHAN_BEHOLD_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

SARKHAN_DRAGON_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SARKHAN_DRAGON_ETB_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

SARKHAN_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(SARKHAN_BEHOLD_CAPS) | set(SARKHAN_DRAGON_ETB_CAPS))
)

_MARKER_FIELD = "p2_sa_12_version"

_GODDRIC_TEXT = (
    "Celebration — As long as two or more nonland permanents entered the "
    "battlefield under your control this turn, Goddric is a Dragon with base "
    'power and toughness 4/4, flying, and "{R}: Dragons you control get +1/+0 '
    'until end of turn." (He loses all other creature types.)'
)
_KALITAS_TEXT = (
    "If a nontoken creature an opponent controls would die, instead exile "
    "that card and create a 2/2 black Zombie creature token."
)
_PUGNACIOUS_TEXT = (
    "Whenever this creature attacks while you don't control another Dinosaur, "
    "put a stun counter on it. (If a permanent with a stun counter would "
    "become untapped, remove one from it instead.)"
)
_SARKHAN_N1_TEXT = (
    "When Sarkhan enters, you may behold a Dragon. If you do, create a "
    "Treasure token. (To behold a Dragon, choose a Dragon you control or "
    "reveal a Dragon card from your hand.)"
)
_SARKHAN_N2_TEXT = (
    "Whenever a Dragon you control enters, put a +1/+1 counter on Sarkhan. "
    "Until end of turn, Sarkhan becomes a Dragon in addition to his other "
    "types and gains flying."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    specs: Sequence[dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue

        new_nodes = list(face.nodes)
        removed_residual_ids: set[str] = set()
        pending_residuals: list[dict[str, Any]] = []
        changed = False

        for spec in specs:
            node_id = spec["node_id"]
            expected_text = spec["expected_text"]
            target_idx = next(
                (idx for idx, node in enumerate(new_nodes) if node.node_id == node_id),
                None,
            )
            if target_idx is None:
                continue
            target = new_nodes[target_idx]
            line_text = material_line_for(target.text)
            if (
                _normalize(line_text) != _normalize(expected_text)
                and _normalize(target.text) != _normalize(expected_text)
            ):
                continue

            removed_residual_ids.update(target.residual_ids)
            gate = explicit_capabilities_gate(
                spec["capabilities"],
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(target.span.start, target.span.end, target.span.line)
            text = face.oracle_text[span.start:span.end]
            pending_residuals_for_node: list[str] = []
            if gate.blockers:
                pending_residuals.append(
                    {
                        "node_idx": target_idx,
                        "kind": "dependency_contract",
                        "text": text,
                        "span": span,
                        "reason": spec["reason"],
                        "blockers": gate.blockers,
                    }
                )
            new_nodes[target_idx] = OracleNode(
                node_id=target.node_id,
                kind=spec["kind"],
                text=text,
                span=span,
                active_zone=spec["active_zone"],
                event=spec["event"],
                event_condition=target.event_condition,
                lowerable=False,
                exact=not gate.blockers,
                template_id=spec["template_id"],
                effects=({"op": spec["op_name"], _MARKER_FIELD: 1},),
                mechanics=spec["mechanics"],
                residual_ids=tuple(pending_residuals_for_node),
                capability_dependencies=gate.capabilities,
                capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
            )
            changed = True

        if not changed:
            updated.append(face)
            continue

        kept_residuals = [
            res for res in face.residuals if res.residual_id not in removed_residual_ids
        ]
        for pending in pending_residuals:
            res_id = append_residual(
                kept_residuals,
                kind=pending["kind"],
                text=pending["text"],
                span=pending["span"],
                reason=pending["reason"],
                blockers=pending["blockers"],
            )
            idx = pending["node_idx"]
            node = new_nodes[idx]
            new_nodes[idx] = OracleNode(
                node_id=node.node_id,
                kind=node.kind,
                text=node.text,
                span=node.span,
                active_zone=node.active_zone,
                event=node.event,
                event_condition=node.event_condition,
                lowerable=node.lowerable,
                exact=False,
                template_id=node.template_id,
                effects=node.effects,
                mechanics=node.mechanics,
                residual_ids=(res_id,),
                capability_dependencies=node.capability_dependencies,
                capability_closure=node.capability_closure,
                capability_profile=node.capability_profile,
                capability_fingerprint=node.capability_fingerprint,
            )

        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_goddric_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Goddric, Cloaked Reveler",
        specs=(
            {
                "node_id": "front:n2",
                "expected_text": _GODDRIC_TEXT,
                "capabilities": GODDRIC_CAPS,
                "kind": "static_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-12-goddric-celebration-v1",
                "op_name": "p2_sa_12_goddric_celebration",
                "mechanics": (
                    "celebration",
                    "type-replacement-dragon",
                    "base-pt-4-4",
                    "cr-613-continuous-effects",
                ),
                "reason": (
                    "Goddric, Cloaked Reveler requires Celebration static "
                    "Dragon 4/4 flying and firebreathing characteristic modification."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_kalitas_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Kalitas, Traitor of Ghet",
        specs=(
            {
                "node_id": "front:n2",
                "expected_text": _KALITAS_TEXT,
                "capabilities": KALITAS_CAPS,
                "kind": "replacement_effect",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-12-kalitas-death-replacement-v1",
                "op_name": "p2_sa_12_kalitas_death_replacement",
                "mechanics": (
                    "dies-replacement-exile",
                    "token-creation-zombie",
                    "cr-614-replacement-effects",
                ),
                "reason": (
                    "Kalitas, Traitor of Ghet requires a replacement effect "
                    "exiling dying nontoken opponent creatures and creating a "
                    "2/2 black Zombie creature token."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_pugnacious_hammerskull_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Pugnacious Hammerskull",
        specs=(
            {
                "node_id": "front:n1",
                "expected_text": _PUGNACIOUS_TEXT,
                "capabilities": PUGNACIOUS_HAMMERSKULL_CAPS,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "creature.attacks",
                "template_id": "p2-sa-12-pugnacious-hammerskull-v1",
                "op_name": "p2_sa_12_pugnacious_hammerskull",
                "mechanics": (
                    "attack-trigger-condition",
                    "stun-counter",
                    "cr-603-triggers",
                ),
                "reason": (
                    "Pugnacious Hammerskull requires an attack trigger checking "
                    "whether you control another Dinosaur on declaration and "
                    "placing a stun counter."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_sarkhan_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Sarkhan, Dragon Ascendant",
        specs=(
            {
                "node_id": "front:n1",
                "expected_text": _SARKHAN_N1_TEXT,
                "capabilities": SARKHAN_BEHOLD_CAPS,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "permanent.enters",
                "template_id": "p2-sa-12-sarkhan-behold-v1",
                "op_name": "p2_sa_12_sarkhan_behold",
                "mechanics": (
                    "behold-dragon",
                    "treasure-token",
                    "cr-603-triggers",
                ),
                "reason": (
                    "Sarkhan, Dragon Ascendant requires an ETB trigger to "
                    "optionally behold a Dragon and create a Treasure token."
                ),
            },
            {
                "node_id": "front:n2",
                "expected_text": _SARKHAN_N2_TEXT,
                "capabilities": SARKHAN_DRAGON_ETB_CAPS,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "permanent.enters",
                "template_id": "p2-sa-12-sarkhan-dragon-etb-v1",
                "op_name": "p2_sa_12_sarkhan_dragon_etb",
                "mechanics": (
                    "dragon-etb-trigger",
                    "plus-one-counter",
                    "temporary-dragon-flying",
                    "cr-613-continuous-effects",
                ),
                "reason": (
                    "Sarkhan, Dragon Ascendant requires a Dragon-ETB trigger "
                    "adding a +1/+1 counter and granting Dragon and flying "
                    "until end of turn."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Goddric, Cloaked Reveler"}),
        compile_fn=compile_goddric_faces,
        source="p2_wire_sa_12",
        required_capabilities=GODDRIC_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Kalitas, Traitor of Ghet"}),
        compile_fn=compile_kalitas_faces,
        source="p2_wire_sa_12",
        required_capabilities=KALITAS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Pugnacious Hammerskull"}),
        compile_fn=compile_pugnacious_hammerskull_faces,
        source="p2_wire_sa_12",
        required_capabilities=PUGNACIOUS_HAMMERSKULL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Sarkhan, Dragon Ascendant"}),
        compile_fn=compile_sarkhan_faces,
        source="p2_wire_sa_12",
        required_capabilities=SARKHAN_ALL_CAPS,
    ),
)
