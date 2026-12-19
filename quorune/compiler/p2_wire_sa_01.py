"""P2 face-handler wiring for Stage A ``sa-01`` (2026-11-13 TRC Commander cards).

Covers the 5 residual cards in ``quorune/rules/p2_sa_01.py``:
- Alexander, Ship's Fool (front:n2; front:n1 Vigilance, haste already exact and preserved)
- Assimilate the Wounded (front:n1)
- Assimilation Assessor (front:n2; front:n1 ETB exile graveyard already exact and preserved)
- B'Elanna Torres, Scrapper (front:n2; front:n1 Vigilance, trample already exact and preserved)
- Battle of Wolf 359 (front:n1)

``Amanda Grayson, Logic's Link`` is already ``exact`` in the baseline compiler and is NOT
registered here so it remains completely untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

ALEXANDER_CAPABILITY = "activation.reveal_top_each_player_draw_random_opponent_max_mv_damage"
ASSIMILATE_THE_WOUNDED_CAPABILITY = "spell.assimilate.each_opponent_graveyard_died_this_turn"
ASSIMILATION_ASSESSOR_CAPABILITY = "trigger.attack.assimilate_linked_exiled_creature"
BELANNA_TORRES_CAPABILITY = "activation.surveil_two_optional_reveal_artifact_draw_or_counters"
BATTLE_OF_WOLF_359_CAPABILITY = "spell.pump.nonartifact_creatures_minus_controlled_artifact_creatures"

ALEXANDER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ALEXANDER_CAPABILITY,
            "damage.result.random_opponent_creature",
            "zone.draw.library_to_hand",
        }
    )
)

ASSIMILATE_THE_WOUNDED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ASSIMILATE_THE_WOUNDED_CAPABILITY,
            "zone.reanimate.entry_counters",
            "zone.reanimate.fixed_target_set",
        }
    )
)

ASSIMILATION_ASSESSOR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ASSIMILATION_ASSESSOR_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.reanimate.entry_counters",
        }
    )
)

BELANNA_TORRES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BELANNA_TORRES_CAPABILITY,
            "counter.producer.fixed_effect",
            "library.surveil.fixed_controller",
            "zone.draw.library_to_hand",
        }
    )
)

BATTLE_OF_WOLF_359_CAPS: tuple[str, ...] = (BATTLE_OF_WOLF_359_CAPABILITY,)

_MARKER_FIELD = "p2_sa_01_version"

_ALEXANDER_TEXT = (
    "{T}: Each player reveals the top card of their library, then draws a card. "
    "Alexander deals X damage to a random opponent, where X is the greatest mana "
    "value among cards revealed this way."
)
_ASSIMILATE_THE_WOUNDED_TEXT = (
    "For each opponent, assimilate up to one target creature card from that player's "
    "graveyard that was put there from the battlefield this turn. (Put it onto the "
    "battlefield under your control with a +1/+1 counter. It's a Borg artifact "
    "creature and loses all other creature types.)"
)
_ASSIMILATION_ASSESSOR_TEXT = (
    "Whenever this creature attacks, assimilate a creature card exiled with it. "
    "(Put it onto the battlefield under your control with a +1/+1 counter. It's a "
    "Borg artifact creature and loses all other creature types.)"
)
_BELANNA_TORRES_TEXT = (
    "{2}, {T}: Surveil 2, then you may reveal the top card of your library. If an "
    "artifact card is revealed this way, draw a card. If you don't draw a card this "
    "way, put two +1/+1 counters on B'Elanna Torres."
)
_BATTLE_OF_WOLF_359_TEXT = (
    "All nonartifact creatures get -X/-X until end of turn, where X is the number "
    "of artifact creatures you control."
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
        # Dedicated sa-01 runtime hook; op is not a generic SemanticProgram op.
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


def compile_alexander_ships_fool_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Alexander, Ship's Fool's front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Alexander, Ship's Fool"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _ALEXANDER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-01-alexander-ships-fool-v1",
            operation="p2_sa_01_alexander_ships_fool_activate",
            mechanics=(
                "p2-sa-01-alexander-reveal-draw-random-damage",
                "cr-202-3e-x-mana-value-zero",
                "cr-701-20-reveal",
            ),
            required_capabilities=ALEXANDER_CAPS,
            reason=(
                "Alexander, Ship's Fool requires each player to reveal the top card of their "
                "library, draw a card, and deal damage equal to the greatest revealed mana value "
                "to a random opponent."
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


def compile_assimilate_the_wounded_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Assimilate the Wounded's spell effect."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Assimilate the Wounded"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _ASSIMILATE_THE_WOUNDED_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-sa-01-assimilate-the-wounded-v1",
            operation="p2_sa_01_assimilate_the_wounded_resolve",
            mechanics=(
                "p2-sa-01-assimilate-keyword-action",
                "cr-608-2b-partial-resolution",
                "cr-701-72-assimilate",
            ),
            required_capabilities=ASSIMILATE_THE_WOUNDED_CAPS,
            reason=(
                "Assimilate the Wounded requires assimilating up to one target creature card "
                "from each opponent's graveyard that was put there from the battlefield this turn."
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


def compile_assimilation_assessor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Assimilation Assessor's front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Assimilation Assessor"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _ASSIMILATION_ASSESSOR_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-01-assimilation-assessor-attack-v1",
            operation="p2_sa_01_assimilation_assessor_trigger",
            mechanics=(
                "p2-sa-01-assimilate-keyword-action",
                "cr-607-2a-linked-exile",
                "cr-701-72-assimilate",
            ),
            required_capabilities=ASSIMILATION_ASSESSOR_CAPS,
            reason=(
                "Assimilation Assessor requires assimilating a creature card exiled with it "
                "whenever it attacks."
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


def compile_belanna_torres_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire B'Elanna Torres, Scrapper's front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "B'Elanna Torres, Scrapper"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _BELANNA_TORRES_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-01-belanna-torres-scrapper-v1",
            operation="p2_sa_01_belanna_torres_activate",
            mechanics=(
                "p2-sa-01-belanna-surveil-reveal-artifact-draw",
                "cr-701-20-reveal",
                "cr-701-25-surveil",
            ),
            required_capabilities=BELANNA_TORRES_CAPS,
            reason=(
                "B'Elanna Torres, Scrapper requires surveil 2, optional top-card reveal, "
                "draw if an artifact is revealed this way, or two +1/+1 counters if no card "
                "was drawn this way."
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


def compile_battle_of_wolf_359_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Battle of Wolf 359's spell effect."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Battle of Wolf 359"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _BATTLE_OF_WOLF_359_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-sa-01-battle-of-wolf-359-v1",
            operation="p2_sa_01_battle_of_wolf_359_resolve",
            mechanics=(
                "p2-sa-01-battle-of-wolf-359-minus-x",
                "cr-611-2c-locked-affected-set",
                "cr-613-4c-pt-modifying-effects",
            ),
            required_capabilities=BATTLE_OF_WOLF_359_CAPS,
            reason=(
                "Battle of Wolf 359 requires locking X to the number of artifact creatures "
                "you control on resolution and giving all nonartifact creatures -X/-X until end of turn."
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Alexander, Ship's Fool"}),
        compile_alexander_ships_fool_faces,
        required_capabilities=ALEXANDER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Assimilate the Wounded"}),
        compile_assimilate_the_wounded_faces,
        required_capabilities=ASSIMILATE_THE_WOUNDED_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Assimilation Assessor"}),
        compile_assimilation_assessor_faces,
        required_capabilities=ASSIMILATION_ASSESSOR_CAPS,
    ),
    P2FaceHandler(
        frozenset({"B'Elanna Torres, Scrapper"}),
        compile_belanna_torres_faces,
        required_capabilities=BELANNA_TORRES_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Battle of Wolf 359"}),
        compile_battle_of_wolf_359_faces,
        required_capabilities=BATTLE_OF_WOLF_359_CAPS,
    ),
)

__all__ = [
    "ALEXANDER_CAPABILITY",
    "ALEXANDER_CAPS",
    "ASSIMILATE_THE_WOUNDED_CAPABILITY",
    "ASSIMILATE_THE_WOUNDED_CAPS",
    "ASSIMILATION_ASSESSOR_CAPABILITY",
    "ASSIMILATION_ASSESSOR_CAPS",
    "BATTLE_OF_WOLF_359_CAPABILITY",
    "BATTLE_OF_WOLF_359_CAPS",
    "BELANNA_TORRES_CAPABILITY",
    "BELANNA_TORRES_CAPS",
    "P2_FACE_HANDLERS",
    "compile_alexander_ships_fool_faces",
    "compile_assimilate_the_wounded_faces",
    "compile_assimilation_assessor_faces",
    "compile_battle_of_wolf_359_faces",
    "compile_belanna_torres_faces",
]
