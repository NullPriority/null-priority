"""P2 face-handler wiring for the ``p2-b45`` family.

Covers all 7 cards in ``quorune/rules/p2_b45.py`` while preserving every
already-exact node untouched:
- Surge to Victory (front:n1)
- Sword of Hours (front:n2; preserves front:n1 and front:n3)
- Tempt with Glory (front:n1)
- Temur War Shaman (front:n2; preserves front:n1)
- Thancred Waters (front:n2; preserves front:n1:flash and front:n3)
- The Warring Triad (front:n2, front:n3; preserves front:n1)
- Theoretical Duplication (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

SURGE_TO_VICTORY_CAPABILITY = "spell.exile_gy.pump_mv_delayed_combat_copy_free_cast"
SWORD_OF_HOURS_CAPABILITY = "trigger.combat_damage.d12_double_plus_one_counters"
TEMPT_WITH_GLORY_CAPABILITY = "spell.tempting_offer.plus_one_counters_per_creature"
TEMUR_WAR_SHAMAN_CAPABILITY = "trigger.turned_face_up.optional_creature_fight"
THANCRED_WATERS_CAPABILITY = "trigger.etb.royal_guard_legendary_indestructible_while_controlled"
THE_WARRING_TRIAD_CAPABILITY = "static_activated.graveyard_threshold_not_creature_and_mill_mana_stack"
THEORETICAL_DUPLICATION_CAPABILITY = "spell.turn_watcher.opponent_nontoken_creature_etb_token_copy"

SURGE_TO_VICTORY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SURGE_TO_VICTORY_CAPABILITY,
            "card.exile.public_graveyard",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SWORD_OF_HOURS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SWORD_OF_HOURS_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

TEMPT_WITH_GLORY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TEMPT_WITH_GLORY_CAPABILITY,
            "trigger.placement.apnap",
        }
    )
)

TEMUR_WAR_SHAMAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TEMUR_WAR_SHAMAN_CAPABILITY,
            "keyword_action.manifest.card",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

THANCRED_WATERS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            THANCRED_WATERS_CAPABILITY,
            "permanent.indestructible.ordinary",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

THE_WARRING_TRIAD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            THE_WARRING_TRIAD_CAPABILITY,
            "mana.activated.fixed_output",
            "zone.mill.fixed",
        }
    )
)

THEORETICAL_DUPLICATION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            THEORETICAL_DUPLICATION_CAPABILITY,
            "token.creation.fixed_copy",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

_MARKER_FIELD = "p2_b45_version"

_SURGE_TO_VICTORY_TEXT = (
    "Exile target instant or sorcery card from your graveyard. Creatures you control get "
    "+X/+0 until end of turn, where X is that card's mana value. Whenever a creature you "
    "control deals combat damage to a player this turn, copy the exiled card. You may cast "
    "the copy without paying its mana cost."
)
_SWORD_OF_HOURS_TEXT = (
    "Whenever equipped creature deals combat damage, roll a d12. If the result is greater "
    "than the damage dealt or the result is 12, double the number of +1/+1 counters on that "
    "creature."
)
_TEMPT_WITH_GLORY_TEXT = (
    "Tempting offer — Put a +1/+1 counter on each creature you control. Each opponent may "
    "put a +1/+1 counter on each creature they control. For each opponent who does, put a "
    "+1/+1 counter on each creature you control."
)
_TEMUR_WAR_SHAMAN_TEXT = (
    "Whenever a permanent you control is turned face up, if it's a creature, you may have "
    "it fight target creature you don't control."
)
_THANCRED_WATERS_TEXT = (
    "Royal Guard — When Thancred Waters enters, another target legendary permanent you "
    "control gains indestructible for as long as you control Thancred Waters."
)
_THE_WARRING_TRIAD_STATIC_TEXT = (
    "As long as there are fewer than eight cards in your graveyard, The Warring Triad isn't "
    "a creature."
)
_THE_WARRING_TRIAD_ACTIVATED_TEXT = (
    "{T}, Mill a card: Target player adds one mana of any color. (Activate only as an instant.)"
)
_THEORETICAL_DUPLICATION_TEXT = (
    "Whenever a nontoken creature an opponent controls enters this turn, create a token "
    "that's a copy of that creature."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _matches_node_text(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    expected = _norm_text(expected_text)
    return (
        _norm_text(material_line_for(node.text)) == expected
        or _norm_text(node.text) == expected
    )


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
        # Dedicated p2-b45 runtime hook; op is not a generic SemanticProgram op.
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


def _wire_single_node_face(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    kind: str,
    event: str,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != face_name
            or len(face.nodes) != 1
            or face.nodes[0].exact
            or not _matches_node_text(face.nodes[0], expected_text, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        node = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind=kind,
            event=event,
            active_zone=active_zone,
            template_id=template_id,
            operation=operation,
            mechanics=mechanics,
            required_capabilities=required_capabilities,
            reason=reason,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            target_schema=target_schema,
            event_condition=event_condition,
            effect_extra=effect_extra,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _wire_matching_nodes_preserve_exact(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_specs: dict[str, dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        residuals: list[Any] = [
            r for r in face.residuals if r.residual_id not in {rid for n in face.nodes if not n.exact for rid in n.residual_ids}
        ]
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            if node.exact:
                new_nodes.append(node)
                continue
            spec = expected_node_specs.get(node.node_id)
            if spec is None or not _matches_node_text(node, spec["expected_text"], material_line_for):
                updated.append(face)
                break
            changed = True
            new_nodes.append(
                _wired_node(
                    face=face,
                    node=node,
                    residuals=residuals,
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
        else:
            if not changed:
                updated.append(face)
                continue
            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=tuple(new_nodes),
                    residuals=tuple(residuals),
                )
            )
    return tuple(updated)


def compile_surge_to_victory_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="Surge to Victory",
        expected_text=_SURGE_TO_VICTORY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="spell_ability",
        event="spell.resolve",
        active_zone="stack",
        template_id="p2-b45-surge-to-victory-v1",
        operation="p2_b45_surge_to_victory",
        mechanics=(
            "p2-b45-surge-to-victory",
            "cr-603-delayed-triggers",
            "cr-707-copying-spells",
        ),
        required_capabilities=SURGE_TO_VICTORY_CAPS,
        reason=(
            "Surge to Victory requires graveyard exile, +X/+0 pump by mana value, and a "
            "turn-scoped delayed combat-damage trigger copying and casting the exiled card free."
        ),
        target_schema={
            "count": 1,
            "zone": "graveyard",
            "owner": "controller",
            "card_types": ["instant", "sorcery"],
        },
        effect_extra={"forced_x": 0, "allow_alternative_costs": False},
    )


def compile_sword_of_hours_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_nodes_preserve_exact(
        faces,
        face_name="Sword of Hours",
        expected_node_specs={
            "front:n2": {
                "expected_text": _SWORD_OF_HOURS_TEXT,
                "kind": "triggered_ability",
                "event": "combat_damage.dealt",
                "active_zone": "battlefield",
                "template_id": "p2-b45-sword-of-hours-d12-v1",
                "operation": "p2_b45_sword_of_hours_d12",
                "mechanics": (
                    "p2-b45-sword-of-hours",
                    "cr-706-rolling-a-die",
                    "cr-122-counters",
                ),
                "required_capabilities": SWORD_OF_HOURS_CAPS,
                "reason": (
                    "Sword of Hours requires rolling a d12 on equipped creature combat damage "
                    "and doubling its +1/+1 counters if result > damage or result == 12."
                ),
                "effect_extra": {"die_sides": 12, "rolls_even_if_dead": True},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_tempt_with_glory_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="Tempt with Glory",
        expected_text=_TEMPT_WITH_GLORY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="spell_ability",
        event="spell.resolve",
        active_zone="stack",
        template_id="p2-b45-tempt-with-glory-v1",
        operation="p2_b45_tempt_with_glory",
        mechanics=(
            "p2-b45-tempt-with-glory",
            "cr-101-4-apnap-decisions",
            "cr-122-counters",
        ),
        required_capabilities=TEMPT_WITH_GLORY_CAPS,
        reason=(
            "Tempt with Glory requires sequential turn-order tempting-offer decisions with "
            "simultaneous opponent counter placement followed by repeated caster bonuses."
        ),
        effect_extra={"counter_type": "+1/+1", "opponent_resolution_simultaneous": True},
    )


def compile_temur_war_shaman_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_nodes_preserve_exact(
        faces,
        face_name="Temur War Shaman",
        expected_node_specs={
            "front:n2": {
                "expected_text": _TEMUR_WAR_SHAMAN_TEXT,
                "kind": "triggered_ability",
                "event": "permanent.turned_face_up",
                "active_zone": "battlefield",
                "template_id": "p2-b45-temur-war-shaman-fight-v1",
                "operation": "p2_b45_temur_war_shaman_fight",
                "mechanics": (
                    "p2-b45-temur-war-shaman",
                    "cr-701-34-manifest",
                    "cr-701-12-fight",
                ),
                "required_capabilities": TEMUR_WAR_SHAMAN_CAPS,
                "reason": (
                    "Temur War Shaman requires a turned-face-up creature trigger with an "
                    "optional fight against target creature you don't control."
                ),
                "target_schema": {
                    "count": 1,
                    "zone": "battlefield",
                    "controller": "not_controller",
                    "card_types": ["creature"],
                },
                "effect_extra": {"optional": True},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_thancred_waters_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_nodes_preserve_exact(
        faces,
        face_name="Thancred Waters",
        expected_node_specs={
            "front:n2": {
                "expected_text": _THANCRED_WATERS_TEXT,
                "kind": "triggered_ability",
                "event": "permanent.enters_battlefield",
                "active_zone": "battlefield",
                "template_id": "p2-b45-thancred-royal-guard-v1",
                "operation": "p2_b45_thancred_royal_guard",
                "mechanics": (
                    "p2-b45-thancred-waters",
                    "cr-611-2b-duration-while-controlled",
                    "cr-702-12-indestructible",
                ),
                "required_capabilities": THANCRED_WATERS_CAPS,
                "reason": (
                    "Thancred Waters requires Royal Guard ETB indestructible grant bounded by "
                    "continuous control of Thancred Waters."
                ),
                "target_schema": {
                    "count": 1,
                    "zone": "battlefield",
                    "controller": "controller",
                    "supertypes": ["legendary"],
                    "exclude_self": True,
                },
                "effect_extra": {"keyword": "indestructible", "duration": "while_you_control_source"},
            }
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_the_warring_triad_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_nodes_preserve_exact(
        faces,
        face_name="The Warring Triad",
        expected_node_specs={
            "front:n2": {
                "expected_text": _THE_WARRING_TRIAD_STATIC_TEXT,
                "kind": "static_ability",
                "event": "continuous.layer4",
                "active_zone": "battlefield",
                "template_id": "p2-b45-warring-triad-static-v1",
                "operation": "p2_b45_warring_triad_not_creature",
                "mechanics": (
                    "p2-b45-the-warring-triad",
                    "cr-613-1d-type-changing",
                    "cr-506-4-removed-from-combat",
                ),
                "required_capabilities": THE_WARRING_TRIAD_CAPS,
                "reason": (
                    "The Warring Triad requires a battlefield-only layer-4 type removal while "
                    "fewer than eight cards are in your graveyard."
                ),
                "effect_extra": {"graveyard_threshold": 8, "removes_types": ["Creature", "God"]},
            },
            "front:n3": {
                "expected_text": _THE_WARRING_TRIAD_ACTIVATED_TEXT,
                "kind": "activated_ability",
                "event": "ability.activate",
                "active_zone": "battlefield",
                "template_id": "p2-b45-warring-triad-mill-mana-v1",
                "operation": "p2_b45_warring_triad_mill_mana",
                "mechanics": (
                    "p2-b45-the-warring-triad",
                    "cr-605-1a-not-mana-ability",
                    "cr-701-13-mill",
                ),
                "required_capabilities": THE_WARRING_TRIAD_CAPS,
                "reason": (
                    "The Warring Triad requires a non-mana stack-using activated ability with "
                    "tap and mill cost granting target player one mana of any color."
                ),
                "cost": {"tap": True, "mill": 1},
                "target_schema": {"count": 1, "kind": "player"},
                "effect_extra": {"is_mana_ability": False, "uses_stack": True},
            },
        },
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_theoretical_duplication_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="Theoretical Duplication",
        expected_text=_THEORETICAL_DUPLICATION_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="spell.resolve",
        active_zone="stack",
        template_id="p2-b45-theoretical-duplication-v1",
        operation="p2_b45_theoretical_duplication",
        mechanics=(
            "p2-b45-theoretical-duplication",
            "cr-603-delayed-triggers",
            "cr-707-token-copies",
        ),
        required_capabilities=THEORETICAL_DUPLICATION_CAPS,
        reason=(
            "Theoretical Duplication requires a turn-scoped watcher creating a token copy "
            "whenever a nontoken creature an opponent controls enters."
        ),
        effect_extra={"nontoken_only": True, "opponent_controlled": True},
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Surge to Victory"}),
        compile_fn=compile_surge_to_victory_faces,
        source="p2_wire_b45",
        required_capabilities=SURGE_TO_VICTORY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Sword of Hours"}),
        compile_fn=compile_sword_of_hours_faces,
        source="p2_wire_b45",
        required_capabilities=SWORD_OF_HOURS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tempt with Glory"}),
        compile_fn=compile_tempt_with_glory_faces,
        source="p2_wire_b45",
        required_capabilities=TEMPT_WITH_GLORY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Temur War Shaman"}),
        compile_fn=compile_temur_war_shaman_faces,
        source="p2_wire_b45",
        required_capabilities=TEMUR_WAR_SHAMAN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Thancred Waters"}),
        compile_fn=compile_thancred_waters_faces,
        source="p2_wire_b45",
        required_capabilities=THANCRED_WATERS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"The Warring Triad"}),
        compile_fn=compile_the_warring_triad_faces,
        source="p2_wire_b45",
        required_capabilities=THE_WARRING_TRIAD_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Theoretical Duplication"}),
        compile_fn=compile_theoretical_duplication_faces,
        source="p2_wire_b45",
        required_capabilities=THEORETICAL_DUPLICATION_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "SURGE_TO_VICTORY_CAPABILITY",
    "SURGE_TO_VICTORY_CAPS",
    "SWORD_OF_HOURS_CAPABILITY",
    "SWORD_OF_HOURS_CAPS",
    "TEMPT_WITH_GLORY_CAPABILITY",
    "TEMPT_WITH_GLORY_CAPS",
    "TEMUR_WAR_SHAMAN_CAPABILITY",
    "TEMUR_WAR_SHAMAN_CAPS",
    "THANCRED_WATERS_CAPABILITY",
    "THANCRED_WATERS_CAPS",
    "THEORETICAL_DUPLICATION_CAPABILITY",
    "THEORETICAL_DUPLICATION_CAPS",
    "THE_WARRING_TRIAD_CAPABILITY",
    "THE_WARRING_TRIAD_CAPS",
    "compile_surge_to_victory_faces",
    "compile_sword_of_hours_faces",
    "compile_tempt_with_glory_faces",
    "compile_temur_war_shaman_faces",
    "compile_thancred_waters_faces",
    "compile_the_warring_triad_faces",
    "compile_theoretical_duplication_faces",
]
