"""P2 face-handler wiring for the ``p2-b40`` card family.

Covers all 7 cards in ``quorune/rules/p2_b40.py``:
- Primordial Mist (front:n1, front:n2)
- Professor Hojo (front:n1, front:n2)
- Progenitor's Icon (front:n3 only; front:n1 and front:n2 already exact — preserved untouched)
- Reaper's Scythe (front:n2 only; front:n1, front:n3, front:n4 already exact — preserved untouched)
- Reef Worm (front:n1)
- Reign of the Pit (front:n1)
- Rejoin the Fight (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

PRIMORDIAL_MIST_CAPABILITY = "permanent.manifest.end_step_optional_and_exile_play"
PROFESSOR_HOJO_CAPABILITY = "creature.activated_target.first_discount_and_once_turn_draw"
PROGENITORS_ICON_CAPABILITY = "artifact.chosen_type.next_spell_flash_grant"
REAPERS_SCYTHE_CAPABILITY = "equipment.end_step.soul_counter_per_player_life_loss"
REEF_WORM_CAPABILITY = "trigger.death.token_chain_fish_whale_kraken"
REIGN_OF_THE_PIT_CAPABILITY = "spell.sacrifice.each_player_creature_demon_token_lki_power"
REJOIN_THE_FIGHT_CAPABILITY = "spell.mill.opponent_distinct_graveyard_creature_return"

PRIMORDIAL_MIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PRIMORDIAL_MIST_CAPABILITY,
            "keyword_action.manifest.card",
            "permanent.exile.effect",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

PROFESSOR_HOJO_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PROFESSOR_HOJO_CAPABILITY,
            "trigger.placement.apnap",
        }
    )
)

PROGENITORS_ICON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PROGENITORS_ICON_CAPABILITY,
            "casting.permission.classic_flash_cleanup",
        }
    )
)

REAPERS_SCYTHE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REAPERS_SCYTHE_CAPABILITY,
            "trigger.placement.apnap",
        }
    )
)

REEF_WORM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REEF_WORM_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.placement.apnap",
        }
    )
)

REIGN_OF_THE_PIT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REIGN_OF_THE_PIT_CAPABILITY,
            "token.creation.fixed_definition",
            "zone.change.destination_replacement",
        }
    )
)

REJOIN_THE_FIGHT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REJOIN_THE_FIGHT_CAPABILITY,
            "zone.change.destination_replacement",
        }
    )
)

_MARKER_FIELD = "p2_b40_version"

_PRIMORDIAL_MIST_N1_TEXT = (
    "At the beginning of your end step, you may manifest the top card of your library. "
    "(Put it onto the battlefield face down as a 2/2 creature. Turn it face up any time "
    "for its mana cost if it's a creature card.)"
)
_PRIMORDIAL_MIST_N2_TEXT = (
    "Exile a face-down permanent you control face up: You may play that card this turn. "
    "(You still pay its costs. Timing rules still apply.)"
)
_PROFESSOR_HOJO_N1_TEXT = (
    "The first activated ability you activate during your turn that targets a creature "
    "you control costs {2} less to activate."
)
_PROFESSOR_HOJO_N2_TEXT = (
    "Whenever one or more creatures you control become the target of an activated ability, "
    "draw a card. This ability triggers only once each turn."
)
_PROGENITORS_ICON_N3_TEXT = (
    "{T}: The next spell of the chosen type you cast this turn can be cast as though it had flash."
)
_REAPERS_SCYTHE_N2_TEXT = (
    "At the beginning of your end step, put a soul counter on this Equipment for each "
    "player who lost life this turn."
)
_REEF_WORM_TEXT = (
    'When this creature dies, create a 3/3 blue Fish creature token with '
    '"When this token dies, create a 6/6 blue Whale creature token with '
    "'When this token dies, create a 9/9 blue Kraken creature token.'\""
)
_REIGN_OF_THE_PIT_TEXT = (
    "Each player sacrifices a creature of their choice. Create an X/X black Demon "
    "creature token with flying, where X is the total power of the creatures sacrificed this way."
)
_REJOIN_THE_FIGHT_TEXT = (
    "Mill three cards. Then starting with the next opponent in turn order, each opponent "
    "chooses a creature card in your graveyard that hasn't been chosen. Return each card "
    "chosen this way to the battlefield under your control."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _matches_node_text(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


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
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    if effect_extra:
        effect_payload.update(effect_extra)
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=(effect_payload,),
        capability_deps=required_capabilities,
        reason=reason,
        mechanics=mechanics,
        node_id=node.node_id,
        cost=cost,
        target_schema=target_schema,
        event_condition=event_condition,
        preserve_fields=frozenset({"cost", "target_schema", "event_condition"}),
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


def _keep_residuals_for_untouched_nodes(
    face: OracleFaceIR,
    replaced_node_ids: set[str],
) -> list[Any]:
    kept_ids: set[str] = set()
    for node in face.nodes:
        if node.node_id not in replaced_node_ids:
            kept_ids.update(node.residual_ids)
    return [r for r in face.residuals if r.residual_id in kept_ids]


def compile_primordial_mist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Primordial Mist's end-step optional manifest trigger and exile-to-play ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Primordial Mist"
            or len(face.nodes) != 2
            or not _matches_node_text(face.nodes[0], _PRIMORDIAL_MIST_N1_TEXT, material_line_for)
            or not _matches_node_text(face.nodes[1], _PRIMORDIAL_MIST_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.end.begin",
            active_zone="battlefield",
            template_id="p2-b40-primordial-mist-end-step-manifest-v1",
            operation="p2_b40_primordial_mist_manifest",
            mechanics=(
                "p2-b40-primordial-mist",
                "cr-701-40-manifest",
                "cr-708-2-face-down-permanents",
            ),
            required_capabilities=PRIMORDIAL_MIST_CAPS,
            reason=(
                "Primordial Mist requires optional end-step manifest with privacy-safe "
                "face-down permanent tracking."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event="ability.activated",
            active_zone="battlefield",
            template_id="p2-b40-primordial-mist-exile-play-v1",
            operation="p2_b40_primordial_mist_exile_play",
            mechanics=(
                "p2-b40-primordial-mist",
                "cr-708-9-exile-face-up",
                "cr-601-2-play-permission-timing",
            ),
            required_capabilities=PRIMORDIAL_MIST_CAPS,
            reason=(
                "Primordial Mist requires exiling a face-down permanent face up as a cost "
                "and granting play permission for this turn under normal timing rules."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_professor_hojo_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Professor Hojo's first-activated-ability discount and once-per-turn draw trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Professor Hojo"
            or len(face.nodes) != 2
            or not _matches_node_text(face.nodes[0], _PROFESSOR_HOJO_N1_TEXT, material_line_for)
            or not _matches_node_text(face.nodes[1], _PROFESSOR_HOJO_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="static_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-b40-professor-hojo-ability-discount-v1",
            operation="p2_b40_professor_hojo_discount",
            mechanics=(
                "p2-b40-professor-hojo",
                "cr-601-2f-generic-cost-reduction",
                "once-per-turn-activated-ability-discount",
            ),
            required_capabilities=PROFESSOR_HOJO_CAPS,
            reason=(
                "Professor Hojo requires tracking the first activated ability activated "
                "during your turn targeting a creature you control for a {2} generic discount."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.targeted_by_activated_ability",
            active_zone="battlefield",
            template_id="p2-b40-professor-hojo-target-draw-v1",
            operation="p2_b40_professor_hojo_draw",
            mechanics=(
                "p2-b40-professor-hojo",
                "cr-603-2-triggered-abilities",
                "once-per-turn-trigger-limit",
            ),
            required_capabilities=PROFESSOR_HOJO_CAPS,
            reason=(
                "Professor Hojo requires a once-per-turn trigger when one or more creatures "
                "you control become the target of an activated ability."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_progenitors_icon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Progenitor's Icon front:n3 only; preserve exact front:n1 and front:n2 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Progenitor's Icon"
            or len(face.nodes) != 3
            or not _matches_node_text(face.nodes[2], _PROGENITORS_ICON_N3_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _keep_residuals_for_untouched_nodes(face, {face.nodes[2].node_id})
        n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="activated_ability",
            event="ability.activated",
            active_zone="battlefield",
            template_id="p2-b40-progenitors-icon-flash-grant-v1",
            operation="p2_b40_progenitors_icon_flash",
            mechanics=(
                "p2-b40-progenitors-icon",
                "cr-702-8-flash-grant",
                "cr-601-3-next-spell-permission",
            ),
            required_capabilities=PROGENITORS_ICON_CAPS,
            reason=(
                "Progenitor's Icon requires granting flash to the next spell of the chosen "
                "creature type cast this turn (no-op if no type was chosen)."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_reapers_scythe_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Reaper's Scythe front:n2 only; preserve exact front:n1, front:n3, front:n4 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Reaper's Scythe"
            or len(face.nodes) != 4
            or not _matches_node_text(face.nodes[1], _REAPERS_SCYTHE_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _keep_residuals_for_untouched_nodes(face, {face.nodes[1].node_id})
        n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="step.end.begin",
            active_zone="battlefield",
            template_id="p2-b40-reapers-scythe-soul-counters-v1",
            operation="p2_b40_reapers_scythe_end_step",
            mechanics=(
                "p2-b40-reapers-scythe",
                "cr-603-2-triggered-abilities",
                "cr-122-1-counters-per-player-life-loss",
            ),
            required_capabilities=REAPERS_SCYTHE_CAPS,
            reason=(
                "Reaper's Scythe requires an end-step trigger counting distinct players "
                "who lost life this turn and adding that many soul counters."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], n2, face.nodes[2], face.nodes[3]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_reef_worm_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Reef Worm's nested death-trigger token chain (Worm -> Fish -> Whale -> Kraken)."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Reef Worm"
            or len(face.nodes) != 1
            or not _matches_node_text(face.nodes[0], _REEF_WORM_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.dies",
            active_zone="battlefield",
            template_id="p2-b40-reef-worm-death-chain-v1",
            operation="p2_b40_reef_worm_death_chain",
            mechanics=(
                "p2-b40-reef-worm",
                "cr-700-4-dies",
                "cr-111-1-token-creation-nested-death-trigger",
            ),
            required_capabilities=REEF_WORM_CAPS,
            reason=(
                "Reef Worm requires a chained dies trigger creating Fish, Whale, and Kraken "
                "tokens with nested dies triggers."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_reign_of_the_pit_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Reign of the Pit's simultaneous sacrifice and LKI-power X/X Demon token."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Reign of the Pit"
            or len(face.nodes) != 1
            or not _matches_node_text(face.nodes[0], _REIGN_OF_THE_PIT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="spell.resolved",
            active_zone="stack",
            template_id="p2-b40-reign-of-the-pit-v1",
            operation="p2_b40_reign_of_the_pit",
            mechanics=(
                "p2-b40-reign-of-the-pit",
                "cr-101-4-apnap-simultaneous-sacrifice",
                "cr-608-2h-last-known-information-power",
            ),
            required_capabilities=REIGN_OF_THE_PIT_CAPS,
            reason=(
                "Reign of the Pit requires turn-order sacrifice choices executed simultaneously "
                "and creating an X/X Demon token using the sum of last-known powers (including negatives)."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_rejoin_the_fight_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Rejoin the Fight's mill 3 and opponent distinct graveyard creature return."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Rejoin the Fight"
            or len(face.nodes) != 1
            or not _matches_node_text(face.nodes[0], _REJOIN_THE_FIGHT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="spell.resolved",
            active_zone="stack",
            template_id="p2-b40-rejoin-the-fight-v1",
            operation="p2_b40_rejoin_the_fight",
            mechanics=(
                "p2-b40-rejoin-the-fight",
                "cr-701-13-mill",
                "cr-608-2d-opponent-distinct-graveyard-choice",
            ),
            required_capabilities=REJOIN_THE_FIGHT_CAPS,
            reason=(
                "Rejoin the Fight requires milling three cards, then each opponent in turn "
                "order choosing a distinct creature card in caster's graveyard to return."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Primordial Mist"}),
        compile_fn=compile_primordial_mist_faces,
        source="p2_wire_b40",
        required_capabilities=PRIMORDIAL_MIST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Professor Hojo"}),
        compile_fn=compile_professor_hojo_faces,
        source="p2_wire_b40",
        required_capabilities=PROFESSOR_HOJO_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Progenitor's Icon"}),
        compile_fn=compile_progenitors_icon_faces,
        source="p2_wire_b40",
        required_capabilities=PROGENITORS_ICON_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Reaper's Scythe"}),
        compile_fn=compile_reapers_scythe_faces,
        source="p2_wire_b40",
        required_capabilities=REAPERS_SCYTHE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Reef Worm"}),
        compile_fn=compile_reef_worm_faces,
        source="p2_wire_b40",
        required_capabilities=REEF_WORM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Reign of the Pit"}),
        compile_fn=compile_reign_of_the_pit_faces,
        source="p2_wire_b40",
        required_capabilities=REIGN_OF_THE_PIT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Rejoin the Fight"}),
        compile_fn=compile_rejoin_the_fight_faces,
        source="p2_wire_b40",
        required_capabilities=REJOIN_THE_FIGHT_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "PRIMORDIAL_MIST_CAPABILITY",
    "PRIMORDIAL_MIST_CAPS",
    "PROFESSOR_HOJO_CAPABILITY",
    "PROFESSOR_HOJO_CAPS",
    "PROGENITORS_ICON_CAPABILITY",
    "PROGENITORS_ICON_CAPS",
    "REAPERS_SCYTHE_CAPABILITY",
    "REAPERS_SCYTHE_CAPS",
    "REEF_WORM_CAPABILITY",
    "REEF_WORM_CAPS",
    "REIGN_OF_THE_PIT_CAPABILITY",
    "REIGN_OF_THE_PIT_CAPS",
    "REJOIN_THE_FIGHT_CAPABILITY",
    "REJOIN_THE_FIGHT_CAPS",
    "compile_primordial_mist_faces",
    "compile_professor_hojo_faces",
    "compile_progenitors_icon_faces",
    "compile_reapers_scythe_faces",
    "compile_reef_worm_faces",
    "compile_reign_of_the_pit_faces",
    "compile_rejoin_the_fight_faces",
]
