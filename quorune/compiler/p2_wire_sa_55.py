"""P2 face-handler wiring for the ``sa-55`` Commander precon batch.

Covers the 5 residual cards in ``quorune/rules/p2_sa_55.py``:
- Plaza of Harmony (``front:n3``; ``front:n1`` and ``front:n2`` already exact, left untouched)
- Barbflare Gremlin (``front:n2``; ``front:n1`` already exact, left untouched)
- Carrion Grub (``front:n1``; ``front:n2`` already exact, left untouched)
- Convert to Slime (``front:n1``, ``front:n2``)
- Demonic Covenant (``front:n2``; ``front:n1`` already exact, left untouched)

Curator Beastie is already ``status == "exact"`` and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_55 import (
    BARBFLARE_GREMLIN_CAPABILITY,
    CARRION_GRUB_CAPABILITY,
    CONVERT_TO_SLIME_CAPABILITY,
    DEMONIC_COVENANT_CAPABILITY,
    PLAZA_OF_HARMONY_CAPABILITY,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

PLAZA_OF_HARMONY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PLAZA_OF_HARMONY_CAPABILITY,
            "mana.activated.color_set",
            "mana.activated.fixed_output",
        }
    )
)

BARBFLARE_GREMLIN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BARBFLARE_GREMLIN_CAPABILITY,
            "damage.amount.positive",
            "mana.activated.fixed_output",
            "trigger.event.normalized_public_action",
        }
    )
)

CARRION_GRUB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CARRION_GRUB_CAPABILITY,
        }
    )
)

CONVERT_TO_SLIME_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONVERT_TO_SLIME_CAPABILITY,
            "condition.history.graveyard_card_types",
        }
    )
)

DEMONIC_COVENANT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DEMONIC_COVENANT_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_55_version"

_PLAZA_TEXT = "{T}: Add one mana of any type that a Gate you control could produce."
_BARBFLARE_TEXT = (
    "Whenever a player taps a land for mana, if this creature is tapped, that player "
    "adds one mana of any type that land produced. Then that land deals 1 damage to that player."
)
_CARRION_GRUB_TEXT = (
    "This creature gets +X/+0, where X is the greatest power among creature cards in your graveyard."
)
_CONVERT_TO_SLIME_TEXT_1 = (
    "Destroy up to one target artifact, up to one target creature, and up to one target enchantment."
)
_CONVERT_TO_SLIME_TEXT_2 = (
    "Delirium — Then if there are four or more card types among cards in your graveyard, "
    "create an X/X green Ooze creature token, where X is the total mana value of permanents destroyed this way."
)
_DEMONIC_COVENANT_TEXT = (
    "At the beginning of your end step, create a 5/5 black Demon creature token with flying, "
    "then mill two cards. If two cards that share all their card types were milled this way, "
    "sacrifice this enchantment."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    expected = _norm_text(expected_text)
    line = material_line_for(node.text)
    return _norm_text(line) == expected or _norm_text(node.text) == expected


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str | None,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    cost: dict[str, Any] | None = None,
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start : span.end]
    blocked = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    if effect_extra:
        effect_payload.update(effect_extra)
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-55 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=cost if cost is not None else node.cost,
        effects=(effect_payload,),
        target_schema=target_schema if target_schema is not None else node.target_schema,
        event_condition=event_condition if event_condition is not None else node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _rewrite_matching_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    specs: dict[str, dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        matched_any = False
        new_nodes: list[OracleNode] = []
        new_residuals: list[Any] = []
        existing_residuals = {r.residual_id: r for r in face.residuals}
        for node in face.nodes:
            spec = specs.get(node.node_id)
            if (
                spec is None
                or node.exact
                or not _node_matches(node, spec["expected_text"], material_line_for)
            ):
                new_nodes.append(node)
                for rid in node.residual_ids:
                    if rid in existing_residuals:
                        new_residuals.append(existing_residuals[rid])
                continue
            matched_any = True
            new_nodes.append(
                _wired_node(
                    face=face,
                    node=node,
                    residuals=new_residuals,
                    kind=spec["kind"],
                    event=spec.get("event"),
                    active_zone=spec["active_zone"],
                    template_id=spec["template_id"],
                    operation=spec["operation"],
                    mechanics=spec["mechanics"],
                    required_capabilities=spec["required_capabilities"],
                    reason=spec["reason"],
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                    cost=spec.get("cost"),
                    target_schema=spec.get("target_schema"),
                    event_condition=spec.get("event_condition"),
                    effect_extra=spec.get("effect_extra"),
                )
            )
        if not matched_any:
            updated.append(face)
            continue
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(new_residuals),
            )
        )
    return tuple(updated)


def _compile_plaza_of_harmony(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _rewrite_matching_nodes(
        faces,
        face_name="Plaza of Harmony",
        specs={
            "front:n3": {
                "expected_text": _PLAZA_TEXT,
                "kind": "mana_ability",
                "event": None,
                "active_zone": "battlefield",
                "template_id": "plaza-of-harmony-gate-mana-v1",
                "operation": "add_mana_type_controlled_gate_could_produce",
                "mechanics": ("mana_ability", "gate"),
                "required_capabilities": PLAZA_OF_HARMONY_CAPS,
                "reason": "Plaza of Harmony Gate mana ability requires trusted sa-55 capability closure.",
                "cost": {"tap": True},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_barbflare_gremlin(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _rewrite_matching_nodes(
        faces,
        face_name="Barbflare Gremlin",
        specs={
            "front:n2": {
                "expected_text": _BARBFLARE_TEXT,
                "kind": "triggered_ability",
                "event": "land.tapped_for_mana",
                "active_zone": "battlefield",
                "template_id": "barbflare-gremlin-mana-trigger-v1",
                "operation": "barbflare_tapped_land_mana_and_damage",
                "mechanics": ("mana_ability", "triggered_ability", "damage"),
                "required_capabilities": BARBFLARE_GREMLIN_CAPS,
                "reason": "Barbflare Gremlin triggered mana ability requires trusted sa-55 capability closure.",
                "event_condition": {"field": "source.tapped", "op": "eq", "value": True},
                "effect_extra": {"is_mana_ability": True, "damage_amount": 1},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_carrion_grub(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _rewrite_matching_nodes(
        faces,
        face_name="Carrion Grub",
        specs={
            "front:n1": {
                "expected_text": _CARRION_GRUB_TEXT,
                "kind": "static_ability",
                "event": None,
                "active_zone": "battlefield",
                "template_id": "carrion-grub-graveyard-power-pump-v1",
                "operation": "self_pump_greatest_graveyard_creature_power",
                "mechanics": ("static_ability", "power_pump", "graveyard"),
                "required_capabilities": CARRION_GRUB_CAPS,
                "reason": "Carrion Grub static pump requires trusted sa-55 capability closure.",
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_convert_to_slime(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _rewrite_matching_nodes(
        faces,
        face_name="Convert to Slime",
        specs={
            "front:n1": {
                "expected_text": _CONVERT_TO_SLIME_TEXT_1,
                "kind": "spell_ability",
                "event": None,
                "active_zone": "stack",
                "template_id": "convert-to-slime-destroy-v1",
                "operation": "destroy_up_to_one_artifact_creature_enchantment",
                "mechanics": ("destroy", "targeting"),
                "required_capabilities": CONVERT_TO_SLIME_CAPS,
                "reason": "Convert to Slime destroy clause requires trusted sa-55 capability closure.",
                "target_schema": {
                    "slots": [
                        {"name": "artifact", "types": ["artifact"], "min": 0, "max": 1},
                        {"name": "creature", "types": ["creature"], "min": 0, "max": 1},
                        {"name": "enchantment", "types": ["enchantment"], "min": 0, "max": 1},
                    ]
                },
            },
            "front:n2": {
                "expected_text": _CONVERT_TO_SLIME_TEXT_2,
                "kind": "spell_ability",
                "event": None,
                "active_zone": "stack",
                "template_id": "convert-to-slime-delirium-ooze-v1",
                "operation": "delirium_create_ooze_token_total_destroyed_mv",
                "mechanics": ("delirium", "token"),
                "required_capabilities": CONVERT_TO_SLIME_CAPS,
                "reason": "Convert to Slime delirium token clause requires trusted sa-55 capability closure.",
            },
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_demonic_covenant(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _rewrite_matching_nodes(
        faces,
        face_name="Demonic Covenant",
        specs={
            "front:n2": {
                "expected_text": _DEMONIC_COVENANT_TEXT,
                "kind": "triggered_ability",
                "event": "step.end_step.begin",
                "active_zone": "battlefield",
                "template_id": "demonic-covenant-end-step-v1",
                "operation": "end_step_demon_token_mill_two_shared_types_sacrifice",
                "mechanics": ("triggered_ability", "token", "mill", "sacrifice"),
                "required_capabilities": DEMONIC_COVENANT_CAPS,
                "reason": "Demonic Covenant end-step trigger requires trusted sa-55 capability closure.",
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Plaza of Harmony"}),
        compile_fn=_compile_plaza_of_harmony,
        source="p2_wire_sa_55",
        required_capabilities=PLAZA_OF_HARMONY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Barbflare Gremlin"}),
        compile_fn=_compile_barbflare_gremlin,
        source="p2_wire_sa_55",
        required_capabilities=BARBFLARE_GREMLIN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Carrion Grub"}),
        compile_fn=_compile_carrion_grub,
        source="p2_wire_sa_55",
        required_capabilities=CARRION_GRUB_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Convert to Slime"}),
        compile_fn=_compile_convert_to_slime,
        source="p2_wire_sa_55",
        required_capabilities=CONVERT_TO_SLIME_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Demonic Covenant"}),
        compile_fn=_compile_demonic_covenant,
        source="p2_wire_sa_55",
        required_capabilities=DEMONIC_COVENANT_CAPS,
    ),
)

__all__ = [
    "BARBFLARE_GREMLIN_CAPABILITY",
    "BARBFLARE_GREMLIN_CAPS",
    "CARRION_GRUB_CAPABILITY",
    "CARRION_GRUB_CAPS",
    "CONVERT_TO_SLIME_CAPABILITY",
    "CONVERT_TO_SLIME_CAPS",
    "DEMONIC_COVENANT_CAPABILITY",
    "DEMONIC_COVENANT_CAPS",
    "P2_FACE_HANDLERS",
    "PLAZA_OF_HARMONY_CAPABILITY",
    "PLAZA_OF_HARMONY_CAPS",
]
