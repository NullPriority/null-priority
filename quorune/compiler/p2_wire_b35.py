"""P2 face-handler wiring for the ``p2-b35`` family.

Covers all 7 cards in ``quorune/rules/p2_b35.py``:
- Incite Rebellion (front:n1)
- Infernal Offering (front:n1, front:n2)
- Intellectual Offering (front:n1, front:n2)
- Intet, the Dreamer (front:n2; front:n1 Flying already exact, left untouched)
- Ixidron (front:n1; front:n2 CDA P/T already exact, left untouched)
- Kaalia of the Vast (front:n2; front:n1 Flying already exact, left untouched)
- Keen Duelist (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

INCITE_REBELLION_CAPABILITY = "spell.damage.each_player_and_their_creatures_equal_creature_count"
INFERNAL_OFFERING_CAPABILITY = "spell.offering.choose_opponents_sacrifice_draw_sequential_reanimate"
INTELLECTUAL_OFFERING_CAPABILITY = "spell.offering.choose_opponents_draw_three_untap_nonlands"
INTET_THE_DREAMER_CAPABILITY = "trigger.combat_damage.pay_exile_top_face_down_linked_free_play"
IXIDRON_CAPABILITY = "replacement.etb.turn_other_nontoken_creatures_face_down"
KAALIA_OF_THE_VAST_CAPABILITY = "trigger.attack_opponent.optional_angel_demon_dragon_hand_attacking"
KEEN_DUELIST_CAPABILITY = "trigger.upkeep.mutual_reveal_top_cross_mana_value_life_loss_hand"

INCITE_REBELLION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INCITE_REBELLION_CAPABILITY,
            "damage.amount.positive",
        }
    )
)

INFERNAL_OFFERING_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INFERNAL_OFFERING_CAPABILITY,
            "choice.affected_player.fixed_sacrifice",
            "zone.reanimate.fixed_target",
        }
    )
)

INTELLECTUAL_OFFERING_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INTELLECTUAL_OFFERING_CAPABILITY,
            "permanent.untap.effect",
        }
    )
)

INTET_THE_DREAMER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INTET_THE_DREAMER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.exile.linked_library_face_down",
        }
    )
)

IXIDRON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            IXIDRON_CAPABILITY,
            "state_query.permanent.face_down_creature",
            "zone.change.destination_replacement",
        }
    )
)

KAALIA_OF_THE_VAST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KAALIA_OF_THE_VAST_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

KEEN_DUELIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KEEN_DUELIST_CAPABILITY,
            "library.reveal.top_mana_value_opponent_life",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_b35_version"

_INCITE_REBELLION_TEXT = (
    "For each player, Incite Rebellion deals damage to that player and each creature "
    "that player controls equal to the number of creatures they control."
)
_INFERNAL_OFFERING_TEXT_1 = (
    "Choose an opponent. You and that player each sacrifice a creature. "
    "Each player who sacrificed a creature this way draws two cards."
)
_INFERNAL_OFFERING_TEXT_2 = (
    "Choose an opponent. Return a creature card from your graveyard to the battlefield, "
    "then that player returns a creature card from their graveyard to the battlefield."
)
_INTELLECTUAL_OFFERING_TEXT_1 = "Choose an opponent. You and that player each draw three cards."
_INTELLECTUAL_OFFERING_TEXT_2 = (
    "Choose an opponent. Untap all nonland permanents you control and all nonland "
    "permanents that player controls."
)
_INTET_THE_DREAMER_TEXT = (
    "Whenever Intet deals combat damage to a player, you may pay {2}{U}. If you do, "
    "exile the top card of your library face down. You may look at that card for as long "
    "as it remains exiled. You may play that card without paying its mana cost for as "
    "long as Intet remains on the battlefield."
)
_IXIDRON_TEXT = (
    "As this creature enters, turn all other nontoken creatures face down. "
    "(They're 2/2 creatures.)"
)
_KAALIA_OF_THE_VAST_TEXT = (
    "Whenever Kaalia attacks an opponent, you may put an Angel, Demon, or Dragon "
    "creature card from your hand onto the battlefield tapped and attacking that opponent."
)
_KEEN_DUELIST_TEXT = (
    "At the beginning of your upkeep, you and target opponent each reveal the top card "
    "of your library. You each lose life equal to the mana value of the card revealed "
    "by the other player. You each put the card you revealed into your hand."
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
    event: str,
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
        # Dedicated p2-b35 runtime hook; op is not a generic SemanticProgram op.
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
                    event=spec["event"],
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


def compile_incite_rebellion_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Incite Rebellion's simultaneous per-player creature-count damage."""
    return _rewrite_matching_nodes(
        faces,
        face_name="Incite Rebellion",
        specs={
            "front:n1": {
                "expected_text": _INCITE_REBELLION_TEXT,
                "kind": "spell_ability",
                "event": "resolve",
                "active_zone": "stack",
                "template_id": "p2-b35-incite-rebellion-v1",
                "operation": "p2_b35_incite_rebellion",
                "mechanics": (
                    "p2-b35-simultaneous-creature-count-damage",
                    "cr-104-4a-draw",
                    "cr-120-8-zero-damage",
                ),
                "required_capabilities": INCITE_REBELLION_CAPS,
                "reason": (
                    "Incite Rebellion requires simultaneous damage to each player and "
                    "each creature they control equal to their creature count."
                ),
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_infernal_offering_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Infernal Offering's two non-targeting opponent offering clauses."""
    return _rewrite_matching_nodes(
        faces,
        face_name="Infernal Offering",
        specs={
            "front:n1": {
                "expected_text": _INFERNAL_OFFERING_TEXT_1,
                "kind": "spell_ability",
                "event": "resolve",
                "active_zone": "stack",
                "template_id": "p2-b35-infernal-offering-sacrifice-draw-v1",
                "operation": "p2_b35_infernal_offering_sacrifice_draw",
                "mechanics": (
                    "p2-b35-non-targeting-opponent-choice",
                    "cr-115-1-no-targets",
                    "cr-701-17a-sacrifice",
                ),
                "required_capabilities": INFERNAL_OFFERING_CAPS,
                "reason": (
                    "Infernal Offering requires a non-targeting opponent choice on "
                    "resolution with mandatory sacrifice and conditional draw 2."
                ),
            },
            "front:n2": {
                "expected_text": _INFERNAL_OFFERING_TEXT_2,
                "kind": "spell_ability",
                "event": "resolve",
                "active_zone": "stack",
                "template_id": "p2-b35-infernal-offering-reanimate-v1",
                "operation": "p2_b35_infernal_offering_reanimate",
                "mechanics": (
                    "p2-b35-non-targeting-opponent-choice",
                    "p2-b35-sequential-graveyard-return",
                    "cr-608-2d-non-targeting-choice",
                ),
                "required_capabilities": INFERNAL_OFFERING_CAPS,
                "reason": (
                    "Infernal Offering requires sequential non-targeting graveyard "
                    "creature returns (caster first, then chosen opponent)."
                ),
            },
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_intellectual_offering_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Intellectual Offering's two non-targeting opponent offering clauses."""
    return _rewrite_matching_nodes(
        faces,
        face_name="Intellectual Offering",
        specs={
            "front:n1": {
                "expected_text": _INTELLECTUAL_OFFERING_TEXT_1,
                "kind": "spell_ability",
                "event": "resolve",
                "active_zone": "stack",
                "template_id": "p2-b35-intellectual-offering-draw-v1",
                "operation": "p2_b35_intellectual_offering_draw",
                "mechanics": (
                    "p2-b35-non-targeting-opponent-choice",
                    "cr-115-1-no-targets",
                ),
                "required_capabilities": INTELLECTUAL_OFFERING_CAPS,
                "reason": (
                    "Intellectual Offering requires a non-targeting opponent choice on "
                    "resolution for mutual draw 3."
                ),
            },
            "front:n2": {
                "expected_text": _INTELLECTUAL_OFFERING_TEXT_2,
                "kind": "spell_ability",
                "event": "resolve",
                "active_zone": "stack",
                "template_id": "p2-b35-intellectual-offering-untap-v1",
                "operation": "p2_b35_intellectual_offering_untap",
                "mechanics": (
                    "p2-b35-non-targeting-opponent-choice",
                    "cr-701-21b-untap",
                ),
                "required_capabilities": INTELLECTUAL_OFFERING_CAPS,
                "reason": (
                    "Intellectual Offering requires a non-targeting opponent choice on "
                    "resolution to untap all nonland permanents for both players."
                ),
            },
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_intet_the_dreamer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Intet, the Dreamer's combat-damage face-down exile trigger."""
    return _rewrite_matching_nodes(
        faces,
        face_name="Intet, the Dreamer",
        specs={
            "front:n2": {
                "expected_text": _INTET_THE_DREAMER_TEXT,
                "kind": "triggered_ability",
                "event": "damage.dealt.self",
                "active_zone": "battlefield",
                "template_id": "p2-b35-intet-the-dreamer-exile-play-v1",
                "operation": "p2_b35_intet_the_dreamer_trigger",
                "mechanics": (
                    "p2-b35-intet-linked-face-down-exile",
                    "cr-118-9-without-paying-mana-cost",
                    "cr-400-7-instance-linked-permission",
                    "cr-406-3-face-down-exile-look",
                ),
                "required_capabilities": INTET_THE_DREAMER_CAPS,
                "reason": (
                    "Intet, the Dreamer requires a combat-damage-to-player trigger with "
                    "optional {2}{U} payment, persistent look permission, and "
                    "instance-linked free play permission."
                ),
                "effect_extra": {"pay_cost": "{2}{U}"},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_ixidron_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ixidron's as-enters turn-face-down replacement effect."""
    return _rewrite_matching_nodes(
        faces,
        face_name="Ixidron",
        specs={
            "front:n1": {
                "expected_text": _IXIDRON_TEXT,
                "kind": "replacement_effect",
                "event": "replace",
                "active_zone": "battlefield",
                "template_id": "p2-b35-ixidron-as-enters-face-down-v1",
                "operation": "p2_b35_ixidron_as_enters",
                "mechanics": (
                    "p2-b35-ixidron-as-enters-face-down",
                    "cr-614-1c-as-enters-replacement",
                    "cr-708-2-face-down-characteristics",
                    "cr-708-6-differentiation",
                ),
                "required_capabilities": IXIDRON_CAPS,
                "reason": (
                    "Ixidron requires an as-enters replacement turning all other "
                    "already-present nontoken creatures face down as 2/2 colorless creatures."
                ),
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_kaalia_of_the_vast_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kaalia of the Vast's attack-opponent hand-to-battlefield trigger."""
    return _rewrite_matching_nodes(
        faces,
        face_name="Kaalia of the Vast",
        specs={
            "front:n2": {
                "expected_text": _KAALIA_OF_THE_VAST_TEXT,
                "kind": "triggered_ability",
                "event": "creature.attacks",
                "active_zone": "battlefield",
                "template_id": "p2-b35-kaalia-of-the-vast-attack-trigger-v1",
                "operation": "p2_b35_kaalia_of_the_vast_trigger",
                "mechanics": (
                    "p2-b35-kaalia-attack-opponent-only",
                    "cr-508-3a-attacks-player",
                    "cr-508-4-enters-attacking",
                    "cr-508-4c-not-declared-attacker",
                ),
                "required_capabilities": KAALIA_OF_THE_VAST_CAPS,
                "reason": (
                    "Kaalia of the Vast requires an attack-opponent-only trigger "
                    "putting an Angel/Demon/Dragon from hand onto the battlefield "
                    "tapped and attacking that original defended player."
                ),
                "effect_extra": {"subtypes": ["Angel", "Demon", "Dragon"]},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_keen_duelist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Keen Duelist's upkeep mutual top-reveal cross-life-loss trigger."""
    return _rewrite_matching_nodes(
        faces,
        face_name="Keen Duelist",
        specs={
            "front:n1": {
                "expected_text": _KEEN_DUELIST_TEXT,
                "kind": "triggered_ability",
                "event": "step.begin",
                "active_zone": "battlefield",
                "template_id": "p2-b35-keen-duelist-upkeep-v1",
                "operation": "p2_b35_keen_duelist_upkeep",
                "mechanics": (
                    "p2-b35-keen-duelist-mutual-reveal",
                    "cr-202-3-mana-value",
                    "cr-503-1-upkeep",
                    "cr-701-16a-reveal",
                ),
                "required_capabilities": KEEN_DUELIST_CAPS,
                "reason": (
                    "Keen Duelist requires an upkeep trigger targeting an opponent "
                    "for mutual top-card reveal, cross mana-value life loss, and put to hand."
                ),
                "target_schema": {"kind": "player", "filter": "opponent", "count": 1},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Incite Rebellion"}),
        compile_incite_rebellion_faces,
        required_capabilities=INCITE_REBELLION_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Infernal Offering"}),
        compile_infernal_offering_faces,
        required_capabilities=INFERNAL_OFFERING_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Intellectual Offering"}),
        compile_intellectual_offering_faces,
        required_capabilities=INTELLECTUAL_OFFERING_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Intet, the Dreamer"}),
        compile_intet_the_dreamer_faces,
        required_capabilities=INTET_THE_DREAMER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ixidron"}),
        compile_ixidron_faces,
        required_capabilities=IXIDRON_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Kaalia of the Vast"}),
        compile_kaalia_of_the_vast_faces,
        required_capabilities=KAALIA_OF_THE_VAST_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Keen Duelist"}),
        compile_keen_duelist_faces,
        required_capabilities=KEEN_DUELIST_CAPS,
    ),
)

__all__ = [
    "INCITE_REBELLION_CAPABILITY",
    "INCITE_REBELLION_CAPS",
    "INFERNAL_OFFERING_CAPABILITY",
    "INFERNAL_OFFERING_CAPS",
    "INTELLECTUAL_OFFERING_CAPABILITY",
    "INTELLECTUAL_OFFERING_CAPS",
    "INTET_THE_DREAMER_CAPABILITY",
    "INTET_THE_DREAMER_CAPS",
    "IXIDRON_CAPABILITY",
    "IXIDRON_CAPS",
    "KAALIA_OF_THE_VAST_CAPABILITY",
    "KAALIA_OF_THE_VAST_CAPS",
    "KEEN_DUELIST_CAPABILITY",
    "KEEN_DUELIST_CAPS",
    "P2_FACE_HANDLERS",
    "compile_incite_rebellion_faces",
    "compile_infernal_offering_faces",
    "compile_intellectual_offering_faces",
    "compile_intet_the_dreamer_faces",
    "compile_ixidron_faces",
    "compile_kaalia_of_the_vast_faces",
    "compile_keen_duelist_faces",
]
