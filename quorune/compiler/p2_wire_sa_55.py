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
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes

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


def _rewrite_matching_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    specs: dict[str, dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    node_specs: list[NodeWireSpec] = []
    for node_id, spec in specs.items():
        effect_payload: dict[str, Any] = {"op": spec["operation"], _MARKER_FIELD: 1}
        if spec.get("effect_extra"):
            effect_payload.update(spec["effect_extra"])
        node_specs.append(
            NodeWireSpec(
                node_id=node_id,
                exact_text=spec["expected_text"],
                kind=spec["kind"],
                event=spec.get("event"),
                active_zone=spec["active_zone"],
                template_id=spec["template_id"],
                effects=(effect_payload,),
                mechanics=spec["mechanics"],
                capability_deps=spec["required_capabilities"],
                reason=spec["reason"],
                cost=spec.get("cost"),
                target_schema=spec.get("target_schema"),
                event_condition=spec.get("event_condition"),
                preserve_fields=frozenset({"cost", "target_schema", "event_condition"}),
            )
        )
    return rewrite_residual_nodes(
        faces,
        face_name=face_name,
        node_specs=tuple(node_specs),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        require_all_specs_matched=False,
    )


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
