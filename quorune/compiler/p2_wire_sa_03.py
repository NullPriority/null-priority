"""P2 face-handler wiring for Stage A ``sa-03`` cards.

Covers all 5 cards with baseline compiler residuals in ``quorune/rules/p2_sa_03.py``:
- Command Chair (front:n3; front:n1/n2 already exact and preserved)
- Commander Spock (front:n1)
- Concerted Effort (front:n1)
- Conquest Mission (front:n1)
- Ensign Harry Kim, Operations (front:n1; front:n2 already exact and preserved)

``Curzon Dax, Bound by Blood`` is already ``exact`` in the baseline compiler and is
intentionally left unregistered / untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

COMMAND_CHAIR_CAPABILITY = "mana.activated.any_color_greatest_commander_mv"
COMMANDER_SPOCK_CAPABILITY = "trigger.enter_or_attack.reveal_top_free_cast_by_unique_lands"
CONCERTED_EFFORT_CAPABILITY = "trigger.upkeep.share_keywords_until_eot"
CONQUEST_MISSION_CAPABILITY = "trigger.nontoken_artifact_etb.quest_counter_borg_tokens"
ENSIGN_HARRY_KIM_CAPABILITY = "trigger.other_creature_etb.intervening_if_greater_power_counter"

COMMAND_CHAIR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            COMMAND_CHAIR_CAPABILITY,
            "mana.activated.fixed_output",
        }
    )
)

COMMANDER_SPOCK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            COMMANDER_SPOCK_CAPABILITY,
            "casting.permission.one_shot_exile_without_mana",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

CONCERTED_EFFORT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONCERTED_EFFORT_CAPABILITY,
            "combat.block.landwalk.basic_type",
            "continuous.ability.fixed_query_keyword_grant",
            "trigger.placement.apnap",
        }
    )
)

CONQUEST_MISSION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONQUEST_MISSION_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

ENSIGN_HARRY_KIM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ENSIGN_HARRY_KIM_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_03_version"

_COMMAND_CHAIR_N3_TEXT = (
    "{T}: Add X mana of any one color, where X is the greatest mana value "
    "among commanders you control."
)
_COMMANDER_SPOCK_TEXT = (
    "Strange new worlds — Whenever Commander Spock enters or attacks, reveal the top card "
    "of your library. You may cast that card without paying its mana cost if that spell's "
    "mana value is equal to or less than the number of differently named lands you control. "
    "If it's a land card, you may put it onto the battlefield tapped. If that card is still "
    "on top of your library, draw a card."
)
_CONCERTED_EFFORT_TEXT = (
    "At the beginning of each upkeep, creatures you control gain flying until end of turn "
    "if a creature you control has flying. The same is true for fear, first strike, double "
    "strike, landwalk, protection, trample, and vigilance."
)
_CONQUEST_MISSION_TEXT = (
    "Whenever a nontoken artifact you control enters, put a quest counter on this "
    "enchantment. Create a 1/1 colorless Borg artifact creature token. If this enchantment "
    "has six or more quest counters on it, create two of those tokens instead."
)
_ENSIGN_KIM_N1_TEXT = (
    "Whenever another creature you control enters, if it has greater power than Ensign Kim, "
    "put a +1/+1 counter on Ensign Kim."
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
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated p2-sa-03 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_command_chair_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Command Chair's front:n3 while preserving exact nodes front:n1 and front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Command Chair"
            or len(face.nodes) != 3
            or not (face.nodes[0].exact and face.nodes[1].exact)
            or not _node_matches(face.nodes[2], _COMMAND_CHAIR_N3_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="mana_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-sa-03-command-chair-commander-mana-v1",
            operation="p2_sa_03_command_chair_mana",
            mechanics=(
                "p2-sa-03-command-chair-dynamic-mana",
                "cr-605-1a-mana-abilities",
                "cr-903-3-commanders",
            ),
            required_capabilities=COMMAND_CHAIR_CAPS,
            reason=(
                "Command Chair requires a mana ability that adds X mana of any one color, "
                "where X is the greatest mana value among any commanders you control."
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


def compile_commander_spock_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Commander Spock's Strange new worlds enters-or-attacks trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Commander Spock"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _COMMANDER_SPOCK_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter",
            active_zone="battlefield",
            template_id="p2-sa-03-commander-spock-strange-new-worlds-v1",
            operation="p2_sa_03_commander_spock_trigger",
            mechanics=(
                "p2-sa-03-commander-spock-reveal-cast-land-draw",
                "cr-107-3b-x-with-free-cast",
                "cr-118-9-without-paying-mana-cost",
                "cr-202-3e-x-mana-value",
            ),
            required_capabilities=COMMANDER_SPOCK_CAPS,
            reason=(
                "Commander Spock requires revealing the top card of your library on enter or "
                "attack, optionally free-casting it if mana value <= differently named lands "
                "you control, putting a land onto the battlefield tapped, or drawing it."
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


def compile_concerted_effort_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Concerted Effort's upkeep keyword-sharing trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Concerted Effort"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _CONCERTED_EFFORT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.begin",
            active_zone="battlefield",
            template_id="p2-sa-03-concerted-effort-upkeep-v1",
            operation="p2_sa_03_concerted_effort_upkeep",
            mechanics=(
                "p2-sa-03-concerted-effort-keyword-share",
                "cr-503-1-upkeep",
                "cr-611-2c-continuous-effect-lock",
                "cr-613-1f-layer-6-abilities",
            ),
            required_capabilities=CONCERTED_EFFORT_CAPS,
            reason=(
                "Concerted Effort requires sharing flying, fear, first strike, double strike, "
                "all landwalk variants, all protection variants, trample, and vigilance across "
                "creatures you control until end of turn at each upkeep."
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


def compile_conquest_mission_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Conquest Mission's nontoken artifact ETB quest counter + Borg token trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Conquest Mission"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _CONQUEST_MISSION_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter",
            active_zone="battlefield",
            template_id="p2-sa-03-conquest-mission-borg-tokens-v1",
            operation="p2_sa_03_conquest_mission_trigger",
            mechanics=(
                "p2-sa-03-conquest-mission-quest-borg",
                "cr-111-1-tokens",
                "cr-122-1a-counters",
                "cr-608-2h-last-known-information",
            ),
            required_capabilities=CONQUEST_MISSION_CAPS,
            reason=(
                "Conquest Mission requires putting a quest counter on itself and creating "
                "one or two 1/1 colorless Borg artifact creature tokens using LKI if it left "
                "the battlefield before resolution."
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


def compile_ensign_harry_kim_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ensign Harry Kim, Operations's front:n1 while preserving exact front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Ensign Harry Kim, Operations"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _ENSIGN_KIM_N1_TEXT, material_line_for)
            or not face.nodes[1].exact
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter",
            active_zone="battlefield",
            template_id="p2-sa-03-ensign-harry-kim-intervening-if-v1",
            operation="p2_sa_03_ensign_harry_kim_trigger",
            mechanics=(
                "p2-sa-03-ensign-kim-intervening-if-power",
                "cr-603-4-intervening-if-clauses",
                "cr-608-2h-last-known-information",
            ),
            required_capabilities=ENSIGN_HARRY_KIM_CAPS,
            reason=(
                "Ensign Harry Kim, Operations requires an intervening-if ETB trigger comparing "
                "the entering creature's power (or LKI power if it left) to Ensign Kim's power."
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
        frozenset({"Command Chair"}),
        compile_command_chair_faces,
        required_capabilities=COMMAND_CHAIR_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Commander Spock"}),
        compile_commander_spock_faces,
        required_capabilities=COMMANDER_SPOCK_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Concerted Effort"}),
        compile_concerted_effort_faces,
        required_capabilities=CONCERTED_EFFORT_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Conquest Mission"}),
        compile_conquest_mission_faces,
        required_capabilities=CONQUEST_MISSION_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ensign Harry Kim, Operations"}),
        compile_ensign_harry_kim_faces,
        required_capabilities=ENSIGN_HARRY_KIM_CAPS,
    ),
)

__all__ = [
    "COMMANDER_SPOCK_CAPABILITY",
    "COMMANDER_SPOCK_CAPS",
    "COMMAND_CHAIR_CAPABILITY",
    "COMMAND_CHAIR_CAPS",
    "CONCERTED_EFFORT_CAPABILITY",
    "CONCERTED_EFFORT_CAPS",
    "CONQUEST_MISSION_CAPABILITY",
    "CONQUEST_MISSION_CAPS",
    "ENSIGN_HARRY_KIM_CAPABILITY",
    "ENSIGN_HARRY_KIM_CAPS",
    "P2_FACE_HANDLERS",
    "compile_command_chair_faces",
    "compile_commander_spock_faces",
    "compile_concerted_effort_faces",
    "compile_conquest_mission_faces",
    "compile_ensign_harry_kim_faces",
]
