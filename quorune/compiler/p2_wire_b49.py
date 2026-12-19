"""P2 face-handler wiring for the ``p2-b49`` family.

Covers all 7 cards with baseline compiler residuals in
``quorune/rules/p2_b49.py``:
- Abandoned Sarcophagus (front:n1, front:n2)
- Aberrant Return (front:n1)
- Abstract Performance (front:n1)
- Ace's Baseball Bat (front:n2; front:n1/n3/n4 already exact and preserved)
- Ace, Fearless Rebel (front:n1; front:n2 Doctor's companion already exact and preserved)
- Acolyte Hybrid (front:n1)
- Acorn Catapult (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

ABANDONED_SARCOPHAGUS_CAST_CAPABILITY = "static.graveyard.cast_cycling_spells"
ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPABILITY = "replacement.graveyard.exile_noncycled_cycling_cards"
ABERRANT_RETURN_CAPABILITY = "spell.reanimate.one_to_three_creatures_minus_one_counter"
ABSTRACT_PERFORMANCE_CAPABILITY = "spell.library.face_down_face_up_piles_opponent_choice_free_cast"
ACES_BASEBALL_BAT_CAPABILITY = "static.equipped.attacking_first_strike_dalek_lure"
ACE_FEARLESS_REBEL_CAPABILITY = "trigger.attack.nitro9_artifact_sac_counter_fight"
ACOLYTE_HYBRID_CAPABILITY = "trigger.attack.destroy_artifact_controller_draw"
ACORN_CATAPULT_CAPABILITY = "activation.damage.any_target_squirrel_token"

ABANDONED_SARCOPHAGUS_CAST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ABANDONED_SARCOPHAGUS_CAST_CAPABILITY,
            "activation.cycling.hand",
            "activation.typecycling.hand",
            "casting.permission.command_owned_graveyard",
        }
    )
)

ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPABILITY,
            "activation.cycling.hand",
            "activation.typecycling.hand",
            "zone.change.destination_replacement",
        }
    )
)

ABANDONED_SARCOPHAGUS_CAPS: tuple[str, ...] = tuple(
    sorted(set(ABANDONED_SARCOPHAGUS_CAST_CAPS) | set(ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPS))
)

ABERRANT_RETURN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ABERRANT_RETURN_CAPABILITY,
            "zone.reanimate.entry_counters",
            "zone.reanimate.fixed_target_set",
        }
    )
)

ABSTRACT_PERFORMANCE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ABSTRACT_PERFORMANCE_CAPABILITY,
            "casting.permission.one_shot_exile_without_mana",
            "library.exile_two_face_down_piles_opponent_choice",
        }
    )
)

ACES_BASEBALL_BAT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ACES_BASEBALL_BAT_CAPABILITY,
            "combat.block.requirement_this_combat",
            "continuous.attached.fixed_characteristics",
        }
    )
)

ACE_FEARLESS_REBEL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ACE_FEARLESS_REBEL_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

ACOLYTE_HYBRID_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ACOLYTE_HYBRID_CAPABILITY,
            "permanent.destroy.effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

ACORN_CATAPULT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ACORN_CATAPULT_CAPABILITY,
            "token.creation.fixed_definition",
        }
    )
)

_MARKER_FIELD = "p2_b49_version"

_SARCOPHAGUS_CAST_TEXT = (
    "You may cast spells that have a cycling ability from your graveyard."
)
_SARCOPHAGUS_REPLACEMENT_TEXT = (
    "If a card that has a cycling ability would be put into your graveyard "
    "from anywhere and it wasn't cycled, exile it instead."
)
_ABERRANT_RETURN_TEXT = (
    "Put one, two, or three target creature cards from graveyards onto the "
    "battlefield under your control. Each of them enters with an additional "
    "-1/-1 counter on it."
)
_ABSTRACT_PERFORMANCE_TEXT = (
    "Exile the top four cards of your library in a face-down pile, then exile "
    "the top four cards of your library in a face-up pile. An opponent chooses "
    "one of those piles. Put that pile into your graveyard. Look at the cards "
    "in the other pile. You may cast a spell from among them without paying "
    "its mana cost. Put the rest into your hand."
)
_ACES_BAT_TEXT = (
    "As long as equipped creature is attacking, it has first strike and must "
    "be blocked by a Dalek if able."
)
_ACE_NITRO9_TEXT = (
    "Nitro-9 — Whenever Ace attacks, you may sacrifice an artifact. When you "
    "do, put a +1/+1 counter on Ace, then it fights up to one target creature "
    "defending player controls."
)
_ACOLYTE_HYBRID_TEXT = (
    "Heavy Rock Cutter — Whenever this creature attacks, destroy up to one "
    "target artifact. If an artifact is destroyed this way, its controller "
    "draws a card."
)
_ACORN_CATAPULT_TEXT = (
    "{1}, {T}: This artifact deals 1 damage to any target. That permanent's "
    "controller or that player creates a 1/1 green Squirrel creature token."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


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


def _matches_single_node(
    face: OracleFaceIR,
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
) -> bool:
    return (
        face.face_name == face_name
        and len(face.nodes) == 1
        and _node_matches(face.nodes[0], expected_text, material_line_for)
    )


def compile_abandoned_sarcophagus_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Abandoned Sarcophagus's graveyard cycling-cast permission and exile replacement."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Abandoned Sarcophagus"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _SARCOPHAGUS_CAST_TEXT, material_line_for)
            or not _node_matches(face.nodes[1], _SARCOPHAGUS_REPLACEMENT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        cast_node = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="static_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-b49-abandoned-sarcophagus-cast-v1",
            operation="p2_b49_abandoned_sarcophagus_cast",
            mechanics=(
                "p2-b49-sarcophagus-graveyard-cycling-cast",
                "cr-601-2-casting-spells",
                "cr-702-29-cycling",
            ),
            required_capabilities=ABANDONED_SARCOPHAGUS_CAST_CAPS,
            reason=(
                "Abandoned Sarcophagus requires granting permission to cast spells with "
                "cycling (or cycling variants) from the controller's graveyard without "
                "allowing cycling activations or land plays from the graveyard."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        repl_node = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="replacement_effect",
            event="zone.move.graveyard",
            active_zone="battlefield",
            template_id="p2-b49-abandoned-sarcophagus-exile-v1",
            operation="p2_b49_abandoned_sarcophagus_replacement",
            mechanics=(
                "p2-b49-sarcophagus-graveyard-exile-replacement",
                "cr-614-1a-replacement-effects",
                "cr-702-29-cycling",
            ),
            required_capabilities=ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPS,
            reason=(
                "Abandoned Sarcophagus requires replacing graveyard entry of non-cycled "
                "cards with cycling (excluding tokens and permanents that lost cycling)."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(cast_node, repl_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_aberrant_return_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Aberrant Return's 1-3 creature reanimation with an additional -1/-1 counter."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Aberrant Return",
            expected_text=_ABERRANT_RETURN_TEXT,
            material_line_for=material_line_for,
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
            template_id="p2-b49-aberrant-return-reanimate-v1",
            operation="p2_b49_aberrant_return_resolve",
            mechanics=(
                "p2-b49-reanimate-one-to-three-minus-one",
                "cr-608-2b-partial-resolution",
                "cr-614-1c-enters-with-counters",
            ),
            required_capabilities=ABERRANT_RETURN_CAPS,
            reason=(
                "Aberrant Return requires reanimating 1, 2, or 3 target creature cards "
                "from graveyards under the controller's control with an additional -1/-1 counter."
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


def compile_abstract_performance_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Abstract Performance's face-down/face-up exile piles and free spell cast."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Abstract Performance",
            expected_text=_ABSTRACT_PERFORMANCE_TEXT,
            material_line_for=material_line_for,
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
            template_id="p2-b49-abstract-performance-piles-v1",
            operation="p2_b49_abstract_performance_resolve",
            mechanics=(
                "p2-b49-abstract-performance-piles",
                "cr-107-3b-x-with-free-cast",
                "cr-118-9-without-paying-mana-cost",
                "cr-406-3-exiled-face-down",
            ),
            required_capabilities=ABSTRACT_PERFORMANCE_CAPS,
            reason=(
                "Abstract Performance requires face-down and face-up 4-card exile piles, "
                "chosen-opponent pile selection, privacy gating, optional free cast while "
                "resolving, and putting the rest into hand."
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


def compile_aces_baseball_bat_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ace's Baseball Bat's front:n2 while preserving exact nodes n1, n3, and n4."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Ace's Baseball Bat"
            or len(face.nodes) != 4
            or not _node_matches(face.nodes[1], _ACES_BAT_TEXT, material_line_for)
            or not (face.nodes[0].exact and face.nodes[2].exact and face.nodes[3].exact)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="static_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-b49-aces-baseball-bat-attacking-v1",
            operation="p2_b49_aces_baseball_bat_attacking",
            mechanics=(
                "p2-b49-aces-bat-first-strike-dalek-lure",
                "cr-509-1c-blocking-requirements",
                "cr-613-1f-layer-6-abilities",
            ),
            required_capabilities=ACES_BASEBALL_BAT_CAPS,
            reason=(
                "Ace's Baseball Bat requires granting first strike and a single-Dalek "
                "blocking requirement while the equipped creature is attacking."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2, face.nodes[2], face.nodes[3]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ace_fearless_rebel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ace, Fearless Rebel's Nitro-9 trigger while preserving exact Doctor's companion."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Ace, Fearless Rebel"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _ACE_NITRO9_TEXT, material_line_for)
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
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-b49-ace-fearless-rebel-nitro9-v1",
            operation="p2_b49_ace_nitro9_trigger",
            mechanics=(
                "p2-b49-ace-nitro9-reflexive-fight",
                "cr-603-12-reflexive-triggered-abilities",
                "cr-608-2b-illegal-target-fizzle",
                "cr-701-12-fight",
            ),
            required_capabilities=ACE_FEARLESS_REBEL_CAPS,
            reason=(
                "Ace, Fearless Rebel requires an attack-triggered optional artifact "
                "sacrifice with a reflexive +1/+1 counter and optional fight trigger."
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


def compile_acolyte_hybrid_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Acolyte Hybrid's Heavy Rock Cutter attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Acolyte Hybrid",
            expected_text=_ACOLYTE_HYBRID_TEXT,
            material_line_for=material_line_for,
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
            template_id="p2-b49-acolyte-hybrid-heavy-rock-cutter-v1",
            operation="p2_b49_acolyte_hybrid_trigger",
            mechanics=(
                "p2-b49-heavy-rock-cutter-destroy-draw",
                "cr-701-7-destroy",
                "cr-702-12-indestructible",
            ),
            required_capabilities=ACOLYTE_HYBRID_CAPS,
            reason=(
                "Acolyte Hybrid requires destroying up to one target artifact on attack "
                "and having its controller draw a card if the destruction occurred."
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


def compile_acorn_catapult_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Acorn Catapult's activated ping + Squirrel token creation."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Acorn Catapult",
            expected_text=_ACORN_CATAPULT_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="activated_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-b49-acorn-catapult-squirrel-ping-v1",
            operation="p2_b49_acorn_catapult_activate",
            mechanics=(
                "p2-b49-acorn-catapult-damage-squirrel",
                "cr-608-2b-illegal-target-fizzle",
                "cr-120-3-damage-prevention-redirection",
            ),
            required_capabilities=ACORN_CATAPULT_CAPS,
            reason=(
                "Acorn Catapult requires dealing 1 damage to any target and creating a "
                "1/1 green Squirrel token for the original target or its controller."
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
        frozenset({"Abandoned Sarcophagus"}),
        compile_abandoned_sarcophagus_faces,
        required_capabilities=ABANDONED_SARCOPHAGUS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Aberrant Return"}),
        compile_aberrant_return_faces,
        required_capabilities=ABERRANT_RETURN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Abstract Performance"}),
        compile_abstract_performance_faces,
        required_capabilities=ABSTRACT_PERFORMANCE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ace's Baseball Bat"}),
        compile_aces_baseball_bat_faces,
        required_capabilities=ACES_BASEBALL_BAT_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ace, Fearless Rebel"}),
        compile_ace_fearless_rebel_faces,
        required_capabilities=ACE_FEARLESS_REBEL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Acolyte Hybrid"}),
        compile_acolyte_hybrid_faces,
        required_capabilities=ACOLYTE_HYBRID_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Acorn Catapult"}),
        compile_acorn_catapult_faces,
        required_capabilities=ACORN_CATAPULT_CAPS,
    ),
)

__all__ = [
    "ABANDONED_SARCOPHAGUS_CAPS",
    "ABANDONED_SARCOPHAGUS_CAST_CAPABILITY",
    "ABANDONED_SARCOPHAGUS_CAST_CAPS",
    "ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPABILITY",
    "ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPS",
    "ABERRANT_RETURN_CAPABILITY",
    "ABERRANT_RETURN_CAPS",
    "ABSTRACT_PERFORMANCE_CAPABILITY",
    "ABSTRACT_PERFORMANCE_CAPS",
    "ACES_BASEBALL_BAT_CAPABILITY",
    "ACES_BASEBALL_BAT_CAPS",
    "ACE_FEARLESS_REBEL_CAPABILITY",
    "ACE_FEARLESS_REBEL_CAPS",
    "ACOLYTE_HYBRID_CAPABILITY",
    "ACOLYTE_HYBRID_CAPS",
    "ACORN_CATAPULT_CAPABILITY",
    "ACORN_CATAPULT_CAPS",
    "P2_FACE_HANDLERS",
    "compile_abandoned_sarcophagus_faces",
    "compile_aberrant_return_faces",
    "compile_abstract_performance_faces",
    "compile_ace_fearless_rebel_faces",
    "compile_aces_baseball_bat_faces",
    "compile_acolyte_hybrid_faces",
    "compile_acorn_catapult_faces",
]
