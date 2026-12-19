"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b47.py`` cards.

Covers all 7 cards in family ``p2-b47``:
- Veteran Explorer
- Villainous Wealth
- Volcanic Offering
- Volcanic Vision
- Wave of Vitriol
- Weathered Sentinels
- Wolfcaller's Howl

Each handler preserves already-exact nodes (such as ``Defender, reach, vigilance,
trample`` and the attack trigger on ``Weathered Sentinels``) and replaces only the
card's residual nodes with typed, capability-gated ``OracleNode`` entries
(``lowerable=False`` because the helpers execute outside generic
``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_b47 import (
    VETERAN_EXPLORER_CAPABILITY,
    VILLAINOUS_WEALTH_CAPABILITY,
    VOLCANIC_OFFERING_CAPABILITY,
    VOLCANIC_VISION_CAPABILITY,
    WAVE_OF_VITRIOL_CAPABILITY,
    WEATHERED_SENTINELS_CAPABILITY,
    WOLFCALLERS_HOWL_CAPABILITY,
)
from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# Card / face names
VETERAN_EXPLORER_NAME = "Veteran Explorer"
VILLAINOUS_WEALTH_NAME = "Villainous Wealth"
VOLCANIC_OFFERING_NAME = "Volcanic Offering"
VOLCANIC_VISION_NAME = "Volcanic Vision"
WAVE_OF_VITRIOL_NAME = "Wave of Vitriol"
WEATHERED_SENTINELS_NAME = "Weathered Sentinels"
WOLFCALLERS_HOWL_NAME = "Wolfcaller's Howl"

P2_B47_CAPABILITIES: dict[str, str] = {
    VETERAN_EXPLORER_NAME: VETERAN_EXPLORER_CAPABILITY,
    VILLAINOUS_WEALTH_NAME: VILLAINOUS_WEALTH_CAPABILITY,
    VOLCANIC_OFFERING_NAME: VOLCANIC_OFFERING_CAPABILITY,
    VOLCANIC_VISION_NAME: VOLCANIC_VISION_CAPABILITY,
    WAVE_OF_VITRIOL_NAME: WAVE_OF_VITRIOL_CAPABILITY,
    WEATHERED_SENTINELS_NAME: WEATHERED_SENTINELS_CAPABILITY,
    WOLFCALLERS_HOWL_NAME: WOLFCALLERS_HOWL_CAPABILITY,
}

P2_B47_ORACLE_IDS: dict[str, str] = {
    VETERAN_EXPLORER_NAME: "fa9677d2-1535-4c57-baa8-c0408e15da47",
    VILLAINOUS_WEALTH_NAME: "f2fae95d-074b-4c0c-99cd-f9385a424c05",
    VOLCANIC_OFFERING_NAME: "05e0a10d-532a-451c-a54e-27e64969fe0e",
    VOLCANIC_VISION_NAME: "fe3b4c74-2bf8-464a-8f55-9de401a8c4b9",
    WAVE_OF_VITRIOL_NAME: "5b8b1f03-9e2e-40f2-97e0-c9fb8d780d56",
    WEATHERED_SENTINELS_NAME: "0903b941-82f1-4d3e-9717-29ab7d0c8cef",
    WOLFCALLERS_HOWL_NAME: "e4383685-04e2-4516-b089-863c8d309250",
}

# Dependency tuples
VETERAN_EXPLORER_DEPENDENCIES: tuple[str, ...] = (VETERAN_EXPLORER_CAPABILITY,)
VILLAINOUS_WEALTH_DEPENDENCIES: tuple[str, ...] = (VILLAINOUS_WEALTH_CAPABILITY,)
VOLCANIC_OFFERING_DEPENDENCIES: tuple[str, ...] = (VOLCANIC_OFFERING_CAPABILITY,)
VOLCANIC_VISION_DEPENDENCIES: tuple[str, ...] = (VOLCANIC_VISION_CAPABILITY,)
WAVE_OF_VITRIOL_DEPENDENCIES: tuple[str, ...] = (WAVE_OF_VITRIOL_CAPABILITY,)
WEATHERED_SENTINELS_DEPENDENCIES: tuple[str, ...] = (WEATHERED_SENTINELS_CAPABILITY,)
WOLFCALLERS_HOWL_DEPENDENCIES: tuple[str, ...] = (WOLFCALLERS_HOWL_CAPABILITY,)

# Template IDs
VETERAN_EXPLORER_TEMPLATE_ID = "veteran-explorer-dies-apnap-basic-search-v1"
VILLAINOUS_WEALTH_TEMPLATE_ID = "villainous-wealth-exile-cast-x-v1"
VOLCANIC_OFFERING_LANDS_TEMPLATE_ID = "volcanic-offering-destroy-lands-v1"
VOLCANIC_OFFERING_CREATURES_TEMPLATE_ID = "volcanic-offering-damage-creatures-v1"
VOLCANIC_VISION_TEMPLATE_ID = "volcanic-vision-return-sweep-exile-v1"
WAVE_OF_VITRIOL_TEMPLATE_ID = "wave-of-vitriol-mass-sac-basic-search-v1"
WEATHERED_SENTINELS_DEFENDER_TEMPLATE_ID = "weathered-sentinels-defender-override-v1"
WOLFCALLERS_HOWL_TEMPLATE_ID = "wolfcallers-howl-upkeep-wolves-v1"

# Canonical oracle clause texts (normalized whitespace)
_VETERAN_EXPLORER_TEXT = (
    "When this creature dies, each player may search their library for up to two "
    "basic land cards, put them onto the battlefield, then shuffle."
)
_VILLAINOUS_WEALTH_TEXT = (
    "Target opponent exiles the top X cards of their library. You may cast any "
    "number of spells with mana value X or less from among them without paying "
    "their mana costs."
)
_VOLCANIC_OFFERING_LINES = (
    "Destroy target nonbasic land you don't control and target nonbasic land of an "
    "opponent's choice you don't control.",
    "Volcanic Offering deals 7 damage to target creature you don't control and 7 "
    "damage to target creature of an opponent's choice you don't control.",
)
_VOLCANIC_VISION_TEXT = (
    "Return target instant or sorcery card from your graveyard to your hand. "
    "Volcanic Vision deals damage equal to that card's mana value to each creature "
    "your opponents control. Exile Volcanic Vision."
)
_WAVE_OF_VITRIOL_TEXT = (
    "Each player sacrifices all artifacts, enchantments, and nonbasic lands they "
    "control. For each land sacrificed this way, its controller may search their "
    "library for a basic land card and put it onto the battlefield tapped. Then "
    "each player who searched their library this way shuffles."
)
_WEATHERED_SENTINELS_DEFENDER_TEXT = (
    "This creature can attack players who attacked you during their last turn as "
    "though it didn't have defender."
)
_WOLFCALLERS_HOWL_TEXT = (
    "At the beginning of your upkeep, create X 2/2 green Wolf creature tokens, "
    "where X is the number of your opponents with four or more cards in hand."
)


def _norm(text: str, material_line_for: Any) -> str:
    return normalize_line(material_line_for(text))


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    kind: str,
    template_id: str,
    effect_op: str,
    mechanics: tuple[str, ...],
    reason: str,
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
    active_zone: str | None = None,
    event: str | None = None,
    event_condition: dict[str, Any] | None = None,
) -> OracleNode:
    preserve = {
        name
        for name, val in (("active_zone", active_zone), ("event", event))
        if val is None
    }
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone or node.active_zone,
        event=event,
        event_condition=event_condition,
        template_id=template_id,
        effects=({"op": effect_op, "template_id": template_id},),
        capability_deps=dependencies,
        reason=reason,
        mechanics=mechanics,
        node_id=node.node_id,
        preserve_fields=frozenset(preserve),
        matcher=lambda _n, _mlf: True,
    )
    existing_ids = {r.residual_id for r in residuals}
    sentinel = OracleNode(
        node_id="__preserve__",
        kind="keyword",
        text="",
        span=node.span,
        active_zone=node.active_zone,
        event=None,
        lowerable=False,
        exact=True,
        residual_ids=tuple(sorted(existing_ids)),
    )
    target = node if not (node.exact and not node.residual_ids) else OracleNode(
        node_id=node.node_id,
        kind=node.kind,
        text=node.text,
        span=node.span,
        active_zone=node.active_zone,
        event=node.event,
        lowerable=node.lowerable,
        exact=False,
        cost=node.cost,
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        residual_ids=node.residual_ids,
    )
    temp_face = OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=(target, sentinel),
        residuals=tuple(residuals),
    )
    rewritten = rewrite_residual_nodes(
        (temp_face,),
        face_name=face.face_name,
        node_specs=(spec,),
        material_line_for=lambda t: t,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )[0]
    for res in rewritten.residuals:
        if res.residual_id not in existing_ids:
            residuals.append(res)
    return rewritten.nodes[0]


def compile_veteran_explorer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != VETERAN_EXPLORER_NAME
            or len(face.nodes) != 1
            or _norm(face.nodes[0].text, material_line_for) != _VETERAN_EXPLORER_TEXT.casefold()
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node0 = _wire_node(
            face,
            face.nodes[0],
            kind="triggered_ability",
            template_id=VETERAN_EXPLORER_TEMPLATE_ID,
            effect_op="veteran_explorer_apnap_basic_search",
            mechanics=(
                "veteran-explorer-dies-apnap-basic-search",
                "cr-603-handling-triggered-abilities",
                "cr-701-19-search",
            ),
            reason=(
                "Veteran Explorer requires APNAP optional basic land search onto the "
                "battlefield untapped followed by APNAP shuffle for players who searched."
            ),
            dependencies=VETERAN_EXPLORER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
            event="creature.dies",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_villainous_wealth_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != VILLAINOUS_WEALTH_NAME
            or len(face.nodes) != 1
            or _norm(face.nodes[0].text, material_line_for) != _VILLAINOUS_WEALTH_TEXT.casefold()
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node0 = _wire_node(
            face,
            face.nodes[0],
            kind="spell_ability",
            template_id=VILLAINOUS_WEALTH_TEMPLATE_ID,
            effect_op="villainous_wealth_exile_and_cast",
            mechanics=(
                "villainous-wealth-exile-cast",
                "cr-107-3-x-costs",
                "cr-118-9-without-paying-mana-cost",
            ),
            reason=(
                "Villainous Wealth requires announced-X exile and casting nonland spells "
                "with MV <= X without paying their mana costs during resolution (LIFO, X=0)."
            ),
            dependencies=VILLAINOUS_WEALTH_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_volcanic_offering_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != VOLCANIC_OFFERING_NAME
            or len(face.nodes) != 2
            or tuple(_norm(n.text, material_line_for) for n in face.nodes)
            != tuple(line.casefold() for line in _VOLCANIC_OFFERING_LINES)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node0 = _wire_node(
            face,
            face.nodes[0],
            kind="spell_ability",
            template_id=VOLCANIC_OFFERING_LANDS_TEMPLATE_ID,
            effect_op="volcanic_offering_destroy_nonbasic_lands",
            mechanics=(
                "volcanic-offering-opponent-chosen-targets",
                "cr-115-targets",
                "cr-601-2c-choosing-targets",
            ),
            reason=(
                "Volcanic Offering requires cast-time opponent selection (non-targeting) "
                "and dual nonbasic land targets with partial fizzle revalidation."
            ),
            dependencies=VOLCANIC_OFFERING_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
        node1 = _wire_node(
            face,
            face.nodes[1],
            kind="spell_ability",
            template_id=VOLCANIC_OFFERING_CREATURES_TEMPLATE_ID,
            effect_op="volcanic_offering_damage_creatures",
            mechanics=(
                "volcanic-offering-opponent-chosen-targets",
                "cr-115-targets",
                "cr-120-damage",
            ),
            reason=(
                "Volcanic Offering requires cast-time opponent selection (non-targeting) "
                "and dual creature 7-damage targets with partial fizzle revalidation."
            ),
            dependencies=VOLCANIC_OFFERING_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0, node1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_volcanic_vision_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != VOLCANIC_VISION_NAME
            or len(face.nodes) != 1
            or _norm(face.nodes[0].text, material_line_for) != _VOLCANIC_VISION_TEXT.casefold()
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node0 = _wire_node(
            face,
            face.nodes[0],
            kind="spell_ability",
            template_id=VOLCANIC_VISION_TEMPLATE_ID,
            effect_op="volcanic_vision_return_sweep_exile",
            mechanics=(
                "volcanic-vision-return-sweep-exile",
                "cr-120-damage",
                "cr-608-2b-illegal-targets",
            ),
            reason=(
                "Volcanic Vision requires returning a target instant/sorcery (X=0 MV), "
                "sweeping opponents' creatures for MV damage, and self-exile on resolution."
            ),
            dependencies=VOLCANIC_VISION_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_wave_of_vitriol_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != WAVE_OF_VITRIOL_NAME
            or len(face.nodes) != 1
            or _norm(face.nodes[0].text, material_line_for) != _WAVE_OF_VITRIOL_TEXT.casefold()
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node0 = _wire_node(
            face,
            face.nodes[0],
            kind="spell_ability",
            template_id=WAVE_OF_VITRIOL_TEMPLATE_ID,
            effect_op="wave_of_vitriol_mass_sac_basic_search",
            mechanics=(
                "wave-of-vitriol-mass-sac-basic-search",
                "cr-701-17-sacrifice",
                "cr-701-19-search",
            ),
            reason=(
                "Wave of Vitriol requires mass sacrifice of artifacts, enchantments, and "
                "nonbasic lands followed by APNAP tapped basic land search and shuffle."
            ),
            dependencies=WAVE_OF_VITRIOL_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_weathered_sentinels_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != WEATHERED_SENTINELS_NAME
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not face.nodes[2].exact
            or _norm(face.nodes[1].text, material_line_for)
            != _WEATHERED_SENTINELS_DEFENDER_TEXT.casefold()
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node1 = _wire_node(
            face,
            face.nodes[1],
            kind="static_ability",
            template_id=WEATHERED_SENTINELS_DEFENDER_TEMPLATE_ID,
            effect_op="weathered_sentinels_defender_override",
            mechanics=(
                "weathered-sentinels-defender-override",
                "cr-508-1-declare-attackers",
                "cr-702-3-defender",
            ),
            reason=(
                "Weathered Sentinels requires a static defender override allowing attacks "
                "against players who attacked its controller during their last turn."
            ),
            dependencies=WEATHERED_SENTINELS_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], node1, face.nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_wolfcallers_howl_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != WOLFCALLERS_HOWL_NAME
            or len(face.nodes) != 1
            or _norm(face.nodes[0].text, material_line_for) != _WOLFCALLERS_HOWL_TEXT.casefold()
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node0 = _wire_node(
            face,
            face.nodes[0],
            kind="triggered_ability",
            template_id=WOLFCALLERS_HOWL_TEMPLATE_ID,
            effect_op="wolfcallers_howl_upkeep_wolves",
            mechanics=(
                "wolfcallers-howl-upkeep-wolves",
                "cr-603-handling-triggered-abilities",
                "cr-111-tokens",
            ),
            reason=(
                "Wolfcaller's Howl requires an upkeep trigger that counts opponents with "
                "four or more cards in hand at resolution and creates that many 2/2 green Wolves."
            ),
            dependencies=WOLFCALLERS_HOWL_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
            event="step.upkeep.begins",
            event_condition={"field": "active_player", "op": "eq", "value": "$source.controller"},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({VETERAN_EXPLORER_NAME}),
        compile_fn=compile_veteran_explorer_faces,
        required_capabilities=VETERAN_EXPLORER_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({VILLAINOUS_WEALTH_NAME}),
        compile_fn=compile_villainous_wealth_faces,
        required_capabilities=VILLAINOUS_WEALTH_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({VOLCANIC_OFFERING_NAME}),
        compile_fn=compile_volcanic_offering_faces,
        required_capabilities=VOLCANIC_OFFERING_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({VOLCANIC_VISION_NAME}),
        compile_fn=compile_volcanic_vision_faces,
        required_capabilities=VOLCANIC_VISION_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({WAVE_OF_VITRIOL_NAME}),
        compile_fn=compile_wave_of_vitriol_faces,
        required_capabilities=WAVE_OF_VITRIOL_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({WEATHERED_SENTINELS_NAME}),
        compile_fn=compile_weathered_sentinels_faces,
        required_capabilities=WEATHERED_SENTINELS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({WOLFCALLERS_HOWL_NAME}),
        compile_fn=compile_wolfcallers_howl_faces,
        required_capabilities=WOLFCALLERS_HOWL_DEPENDENCIES,
    ),
)

__all__ = [
    "P2_B47_CAPABILITIES",
    "P2_B47_ORACLE_IDS",
    "P2_FACE_HANDLERS",
    "VETERAN_EXPLORER_CAPABILITY",
    "VETERAN_EXPLORER_DEPENDENCIES",
    "VETERAN_EXPLORER_NAME",
    "VETERAN_EXPLORER_TEMPLATE_ID",
    "VILLAINOUS_WEALTH_CAPABILITY",
    "VILLAINOUS_WEALTH_DEPENDENCIES",
    "VILLAINOUS_WEALTH_NAME",
    "VILLAINOUS_WEALTH_TEMPLATE_ID",
    "VOLCANIC_OFFERING_CAPABILITY",
    "VOLCANIC_OFFERING_CREATURES_TEMPLATE_ID",
    "VOLCANIC_OFFERING_DEPENDENCIES",
    "VOLCANIC_OFFERING_LANDS_TEMPLATE_ID",
    "VOLCANIC_OFFERING_NAME",
    "VOLCANIC_VISION_CAPABILITY",
    "VOLCANIC_VISION_DEPENDENCIES",
    "VOLCANIC_VISION_NAME",
    "VOLCANIC_VISION_TEMPLATE_ID",
    "WAVE_OF_VITRIOL_CAPABILITY",
    "WAVE_OF_VITRIOL_DEPENDENCIES",
    "WAVE_OF_VITRIOL_NAME",
    "WAVE_OF_VITRIOL_TEMPLATE_ID",
    "WEATHERED_SENTINELS_CAPABILITY",
    "WEATHERED_SENTINELS_DEFENDER_TEMPLATE_ID",
    "WEATHERED_SENTINELS_DEPENDENCIES",
    "WEATHERED_SENTINELS_NAME",
    "WOLFCALLERS_HOWL_CAPABILITY",
    "WOLFCALLERS_HOWL_DEPENDENCIES",
    "WOLFCALLERS_HOWL_NAME",
    "WOLFCALLERS_HOWL_TEMPLATE_ID",
    "compile_veteran_explorer_faces",
    "compile_villainous_wealth_faces",
    "compile_volcanic_offering_faces",
    "compile_volcanic_vision_faces",
    "compile_wave_of_vitriol_faces",
    "compile_weathered_sentinels_faces",
    "compile_wolfcallers_howl_faces",
]
