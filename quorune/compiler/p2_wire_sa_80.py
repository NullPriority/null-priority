"""P2 face-handler wiring for Stage A ``sa-80`` (Fallout Commander precon cards).

Covers the 6 residual cards in ``quorune/rules/p2_sa_80.py``:
- Hancock, Ghoulish Mayor (front:n1; front:n2:undying preserved exact)
- Harold and Bob, First Numens (front:n2; front:n1 Reach, vigilance preserved exact)
- HELIOS One (front:n3; front:n1 and front:n2 preserved exact)
- Ian the Reckless (front:n1)
- Infesting Radroach (front:n3 and front:n4; front:n1 Flying and front:n2 can't block preserved exact)
- Jason Bright, Glowing Prophet (front:n1; front:n2 Come Fly With Me preserved exact)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

HANCOCK_CAPABILITY = "static.pump.zombie_or_mutant_by_source_counters"
HAROLD_AND_BOB_CAPABILITY = "trigger.dies.self_return_as_aura_enchant_forest_mana_rad"
HELIOS_ONE_CAPABILITY = "activation.energy.pay_x_sacrifice_destroy_nonland_mv_x"
IAN_THE_RECKLESS_CAPABILITY = "trigger.attack.modified_optional_damage_self_and_target"
INFESTING_RADROACH_COMBAT_CAPABILITY = "trigger.combat_damage.player_rad_counters"
INFESTING_RADROACH_MILL_CAPABILITY = "trigger.graveyard.opponent_mill_nonland_return_hand"
JASON_BRIGHT_CAPABILITY = "trigger.dies.zombie_or_mutant_power_differs_base_draw"

HANCOCK_CAPS: tuple[str, ...] = (HANCOCK_CAPABILITY,)

HAROLD_AND_BOB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HAROLD_AND_BOB_CAPABILITY,
            "attachment.aura.simple_object",
            "mana.activated.fixed_output",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "variant.rad.inherent_resolution",
            "zone.return.triggered_graveyard_aura_entry",
        }
    )
)

HELIOS_ONE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HELIOS_ONE_CAPABILITY,
            "activation.energy.fixed_payment",
            "activation.source_zone_change.fixed",
            "counter.producer.fixed_player_effect",
            "target.revalidate_resolution",
        }
    )
)

IAN_THE_RECKLESS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            IAN_THE_RECKLESS_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

INFESTING_RADROACH_COMBAT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INFESTING_RADROACH_COMBAT_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "variant.rad.inherent_resolution",
        }
    )
)

INFESTING_RADROACH_MILL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INFESTING_RADROACH_MILL_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.mill.event_recipient",
        }
    )
)

INFESTING_RADROACH_CAPS: tuple[str, ...] = tuple(
    sorted({*INFESTING_RADROACH_COMBAT_CAPS, *INFESTING_RADROACH_MILL_CAPS})
)

JASON_BRIGHT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JASON_BRIGHT_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

_MARKER_FIELD = "p2_sa_80_version"

_HANCOCK_TEXT = (
    "Each other creature you control that's a Zombie or Mutant gets +X/+X, "
    "where X is the number of counters on Hancock."
)
_HAROLD_AND_BOB_TEXT = (
    "When Harold and Bob dies, if it was a creature, return it to the battlefield. "
    "It's an Aura enchantment with enchant Forest you control and "
    "\"Enchanted Forest has '{T}: Add three mana of any one color. You get two rad counters.'\" "
    "Harold and Bob loses all other abilities."
)
_HELIOS_ONE_TEXT = (
    "{3}, {T}, Pay X {E}, Sacrifice this land: "
    "Destroy target nonland permanent with mana value X. Activate only as a sorcery."
)
_IAN_THE_RECKLESS_TEXT = (
    "Whenever Ian the Reckless attacks, if it's modified, you may have it deal damage "
    "equal to its power to you and any target. "
    "(Equipment, Auras you control, and counters are modifications.)"
)
_RADROACH_COMBAT_TEXT = (
    "Whenever this creature deals combat damage to a player, they get that many rad counters."
)
_RADROACH_MILL_TEXT = (
    "Whenever an opponent mills a nonland card, if this creature is in your graveyard, "
    "you may return it to your hand."
)
_JASON_BRIGHT_TEXT = (
    "Whenever a Zombie or Mutant you control dies, if its power was different from its base power, "
    "draw a card."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    expected = _norm_text(expected_text)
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
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-80 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=(effect_payload,),
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_hancock_ghoulish_mayor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Hancock, Ghoulish Mayor front:n1 while preserving exact front:n2:undying."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Hancock, Ghoulish Mayor"
            or len(face.nodes) != 2
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[0], _HANCOCK_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="static_ability",
            event="continuous",
            active_zone="battlefield",
            template_id="p2-sa-80-hancock-ghoulish-mayor-v1",
            operation="p2_sa_80_hancock_static_bonus",
            mechanics=(
                "p2-sa-80-hancock-static-counter-pump",
                "cr-613-4c-pt-modifying-effects",
            ),
            required_capabilities=HANCOCK_CAPS,
            reason=(
                "Hancock, Ghoulish Mayor requires a static +X/+X bonus to each other "
                "Zombie or Mutant you control, where X is the total number of counters on Hancock."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, face.nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_harold_and_bob_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Harold and Bob, First Numens front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Harold and Bob, First Numens"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _HAROLD_AND_BOB_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.dies.self",
            active_zone="battlefield",
            template_id="p2-sa-80-harold-and-bob-dies-aura-v1",
            operation="p2_sa_80_harold_and_bob_dies_return",
            mechanics=(
                "p2-sa-80-harold-and-bob-aura-return",
                "cr-303-4f-aura-enters-without-casting",
                "cr-725-1-rad-counters",
            ),
            required_capabilities=HAROLD_AND_BOB_CAPS,
            reason=(
                "Harold and Bob, First Numens requires returning as an Aura enchanting a Forest "
                "you control with a granted triple-mana plus two-rad-counter ability."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_helios_one_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire HELIOS One front:n3 while preserving exact front:n1 and front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "HELIOS One"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[2], _HELIOS_ONE_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-sa-80-helios-one-destroy-v1",
            operation="p2_sa_80_helios_one_destroy",
            mechanics=(
                "p2-sa-80-helios-one-energy-x-destroy",
                "cr-202-3e-x-mana-value-zero",
                "cr-602-5d-sorcery-timing",
            ),
            required_capabilities=HELIOS_ONE_CAPS,
            reason=(
                "HELIOS One requires paying X energy counters and sacrificing it at sorcery "
                "speed to destroy a target nonland permanent with mana value X."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ian_the_reckless_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ian the Reckless front:n1 attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Ian the Reckless"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _IAN_THE_RECKLESS_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-80-ian-the-reckless-attack-v1",
            operation="p2_sa_80_ian_the_reckless_attack",
            mechanics=(
                "p2-sa-80-ian-modified-intervening-if",
                "cr-603-4-intervening-if",
                "cr-700-9-modified",
            ),
            required_capabilities=IAN_THE_RECKLESS_CAPS,
            reason=(
                "Ian the Reckless requires an intervening-if modified check on attack and "
                "resolution (or LKI) with optional power damage to controller and any target."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_infesting_radroach_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Infesting Radroach front:n3 and front:n4 while preserving exact front:n1 and front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Infesting Radroach"
            or len(face.nodes) != 4
            or not face.nodes[0].exact
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[2], _RADROACH_COMBAT_TEXT, material_line_for)
            or not _node_matches(face.nodes[3], _RADROACH_MILL_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt.self",
            active_zone="battlefield",
            template_id="p2-sa-80-infesting-radroach-combat-v1",
            operation="p2_sa_80_radroach_combat_damage",
            mechanics=(
                "p2-sa-80-radroach-combat-rad-counters",
                "cr-725-1-rad-counters",
            ),
            required_capabilities=INFESTING_RADROACH_COMBAT_CAPS,
            reason=(
                "Infesting Radroach requires giving a damaged player rad counters equal to "
                "combat damage dealt."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n4 = _wired_node(
            face=face,
            node=face.nodes[3],
            residuals=residuals,
            kind="triggered_ability",
            event="card.milled",
            active_zone="graveyard",
            template_id="p2-sa-80-infesting-radroach-mill-v1",
            operation="p2_sa_80_radroach_mill_return",
            mechanics=(
                "p2-sa-80-radroach-graveyard-mill-return",
                "cr-701-13a-mill",
            ),
            required_capabilities=INFESTING_RADROACH_MILL_CAPS,
            reason=(
                "Infesting Radroach requires triggering from the graveyard when an opponent "
                "mills a nonland card (including same-batch self-mill)."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], wired_n3, wired_n4),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_jason_bright_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Jason Bright, Glowing Prophet front:n1 while preserving exact front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Jason Bright, Glowing Prophet"
            or len(face.nodes) != 2
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[0], _JASON_BRIGHT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.dies",
            active_zone="battlefield",
            template_id="p2-sa-80-jason-bright-dies-v1",
            operation="p2_sa_80_jason_bright_dies",
            mechanics=(
                "p2-sa-80-jason-bright-base-power-check",
                "cr-208-4-power-toughness",
                "cr-603-10a-leaves-the-battlefield-trigger",
            ),
            required_capabilities=JASON_BRIGHT_CAPS,
            reason=(
                "Jason Bright, Glowing Prophet requires drawing a card when a Zombie or Mutant "
                "you control dies with power different from its base power."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, face.nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Hancock, Ghoulish Mayor"}),
        compile_hancock_ghoulish_mayor_faces,
        required_capabilities=HANCOCK_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Harold and Bob, First Numens"}),
        compile_harold_and_bob_faces,
        required_capabilities=HAROLD_AND_BOB_CAPS,
    ),
    P2FaceHandler(
        frozenset({"HELIOS One"}),
        compile_helios_one_faces,
        required_capabilities=HELIOS_ONE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ian the Reckless"}),
        compile_ian_the_reckless_faces,
        required_capabilities=IAN_THE_RECKLESS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Infesting Radroach"}),
        compile_infesting_radroach_faces,
        required_capabilities=INFESTING_RADROACH_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Jason Bright, Glowing Prophet"}),
        compile_jason_bright_faces,
        required_capabilities=JASON_BRIGHT_CAPS,
    ),
)

__all__ = [
    "HANCOCK_CAPABILITY",
    "HANCOCK_CAPS",
    "HAROLD_AND_BOB_CAPABILITY",
    "HAROLD_AND_BOB_CAPS",
    "HELIOS_ONE_CAPABILITY",
    "HELIOS_ONE_CAPS",
    "IAN_THE_RECKLESS_CAPABILITY",
    "IAN_THE_RECKLESS_CAPS",
    "INFESTING_RADROACH_CAPS",
    "INFESTING_RADROACH_COMBAT_CAPABILITY",
    "INFESTING_RADROACH_COMBAT_CAPS",
    "INFESTING_RADROACH_MILL_CAPABILITY",
    "INFESTING_RADROACH_MILL_CAPS",
    "JASON_BRIGHT_CAPABILITY",
    "JASON_BRIGHT_CAPS",
    "P2_FACE_HANDLERS",
    "compile_hancock_ghoulish_mayor_faces",
    "compile_harold_and_bob_faces",
    "compile_helios_one_faces",
    "compile_ian_the_reckless_faces",
    "compile_infesting_radroach_faces",
    "compile_jason_bright_faces",
]
