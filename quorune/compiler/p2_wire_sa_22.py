"""P2 face-handler wiring for Stage A ``sa-22`` (6 newest Commander precon cards).

Covers the 6 residual cards backed by ``quorune/rules/p2_sa_22.py``:
- Glorious Purpose (front:n1, front:n2)
- Hawkeye, Avenging Archer (front:n2; front:n1 Reach & front:n3 ping already exact and preserved)
- Heart-Shaped Herb (front:n2; front:n1 damage prevention already exact and preserved)
- Helmut Zemo, Mastermind (front:n1)
- Hercules, Olympian Hero (front:n1, front:n2)
- Human Torch (front:n1, front:n2)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

GLORIOUS_PURPOSE_CAPABILITY = (
    "trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast"
)
HAWKEYE_CAPABILITY = (
    "trigger.dies.opponent_creature_damaged_by_source_this_turn_draw"
)
HEART_SHAPED_HERB_CAPABILITY = (
    "activation.sacrifice_self_optional_sac_creature_return_three_counters_monarch"
)
HELMUT_ZEMO_CAPABILITY = (
    "trigger.attack.graveyard_cast_mv_le_power_exile_rider_counter"
)
HERCULES_CAPABILITY = (
    "trigger.attack_counter_indestructible_and_first_damage_counters"
)
HUMAN_TORCH_CAPABILITY = (
    "trigger.combat_noncreature_keywords_and_attack_pay_rgwu_splash_combat_damage"
)

GLORIOUS_PURPOSE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GLORIOUS_PURPOSE_CAPABILITY,
            "counter.producer.fixed_effect",
            "hand.connive.fixed_count",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

HAWKEYE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HAWKEYE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

HEART_SHAPED_HERB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HEART_SHAPED_HERB_CAPABILITY,
            "counter.producer.fixed_effect",
            "monarch.become_controller",
            "zone.reanimate.entry_counters",
        }
    )
)

HELMUT_ZEMO_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HELMUT_ZEMO_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

HERCULES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HERCULES_CAPABILITY,
            "counter.producer.fixed_effect",
            "permanent.indestructible.ordinary",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

HUMAN_TORCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HUMAN_TORCH_CAPABILITY,
            "combat.attack.haste",
            "combat.block.flying",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_22_version"

_GLORIOUS_PURPOSE_N1_TEXT = (
    "Whenever a creature you control connives, put a +1/+1 counter on that creature "
    "and a plan counter on this enchantment."
)
_GLORIOUS_PURPOSE_N2_TEXT = (
    "When the sixth plan counter is put on this enchantment, sacrifice it. If you do, "
    "exile the top four cards of your library. You may cast any number of spells from "
    "among them without paying their mana costs. Put the rest into your hand."
)
_HAWKEYE_N2_TEXT = (
    "Whenever a creature an opponent controls dies, if Hawkeye dealt damage to it "
    "this turn, draw a card."
)
_HEART_SHAPED_HERB_N2_TEXT = (
    "{2}, {T}, Sacrifice this artifact: You may sacrifice a creature. If you do, "
    "return that card to the battlefield under its owner's control with three +1/+1 "
    "counters on it and you become the monarch."
)
_HELMUT_ZEMO_N1_TEXT = (
    "Whenever Helmut Zemo attacks, you may cast target instant or sorcery card with "
    "mana value less than or equal to his power from your graveyard. If that spell "
    "would be put into your graveyard, exile it instead. If you cast a spell this way, "
    "put a +1/+1 counter on Helmut Zemo."
)
_HERCULES_N1_TEXT = (
    "Whenever Hercules attacks, put a +1/+1 counter on him. He gains indestructible "
    "until end of turn."
)
_HERCULES_N2_TEXT = (
    "Whenever Hercules is dealt damage for the first time each turn, put that many "
    "+1/+1 counters on him. (He must survive the damage to get the counters.)"
)
_HUMAN_TORCH_N1_TEXT = (
    "At the beginning of combat on your turn, if you've cast a noncreature spell this "
    "turn, Human Torch gains flying, double strike, and haste until end of turn."
)
_HUMAN_TORCH_N2_TEXT = (
    "Whenever Human Torch attacks, you may pay {R}{G}{W}{U}. If you do, until end of "
    "turn, whenever he deals combat damage to an opponent, he deals that much damage "
    "to each other opponent."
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
        # Dedicated sa-22 runtime hook; op is not a generic SemanticProgram op.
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


def compile_glorious_purpose_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Glorious Purpose's connive and sixth-plan-counter triggered abilities."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Glorious Purpose"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _GLORIOUS_PURPOSE_N1_TEXT, material_line_for)
            or not _node_matches(face.nodes[1], _GLORIOUS_PURPOSE_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.connives",
            active_zone="battlefield",
            template_id="p2-sa-22-glorious-purpose-connive-v1",
            operation="p2_sa_22_glorious_purpose_connive_trigger",
            mechanics=(
                "p2-sa-22-glorious-purpose-connive-plan-counter",
                "cr-122-1a-counters",
                "cr-701-50-connive",
            ),
            required_capabilities=GLORIOUS_PURPOSE_CAPS,
            reason=(
                "Glorious Purpose requires putting a +1/+1 counter on a conniving creature "
                "you control and a plan counter on itself."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="counter.added",
            active_zone="battlefield",
            template_id="p2-sa-22-glorious-purpose-sixth-plan-v1",
            operation="p2_sa_22_glorious_purpose_sixth_plan_trigger",
            mechanics=(
                "p2-sa-22-glorious-purpose-sixth-plan-sacrifice",
                "cr-118-9-without-paying-mana-cost",
                "cr-603-12-reflexive-style-if-you-do",
            ),
            required_capabilities=GLORIOUS_PURPOSE_CAPS,
            reason=(
                "Glorious Purpose requires sacrificing itself on its sixth plan counter, "
                "exiling four cards, casting any number without paying mana costs, and "
                "putting the rest into hand."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_hawkeye_avenging_archer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Hawkeye, Avenging Archer's front:n2 while preserving exact front:n1 and front:n3."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Hawkeye, Avenging Archer"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not face.nodes[2].exact
            or not _node_matches(face.nodes[1], _HAWKEYE_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.dies",
            active_zone="battlefield",
            template_id="p2-sa-22-hawkeye-dies-draw-v1",
            operation="p2_sa_22_hawkeye_dies_draw_trigger",
            mechanics=(
                "p2-sa-22-hawkeye-damaged-this-turn-dies",
                "cr-603-4-intervening-if",
                "cr-700-4-dies",
            ),
            required_capabilities=HAWKEYE_CAPS,
            reason=(
                "Hawkeye, Avenging Archer requires drawing a card when a creature an "
                "opponent controls dies after Hawkeye dealt damage to it this turn."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2, face.nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_heart_shaped_herb_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Heart-Shaped Herb's front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Heart-Shaped Herb"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _HEART_SHAPED_HERB_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-sa-22-heart-shaped-herb-activate-v1",
            operation="p2_sa_22_heart_shaped_herb_activate",
            mechanics=(
                "p2-sa-22-heart-shaped-herb-sac-return-monarch",
                "cr-614-1c-enters-with-counters",
                "cr-726-1-the-monarch",
            ),
            required_capabilities=HEART_SHAPED_HERB_CAPS,
            reason=(
                "Heart-Shaped Herb requires optionally sacrificing a creature, returning "
                "it under its owner's control with three +1/+1 counters, and becoming the monarch."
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


def compile_helmut_zemo_mastermind_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Helmut Zemo, Mastermind's attack-triggered graveyard cast ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Helmut Zemo, Mastermind"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _HELMUT_ZEMO_N1_TEXT, material_line_for)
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
            template_id="p2-sa-22-helmut-zemo-attack-v1",
            operation="p2_sa_22_helmut_zemo_attack_trigger",
            mechanics=(
                "p2-sa-22-helmut-zemo-graveyard-cast-exile-rider",
                "cr-601-3-permission-to-cast",
                "cr-614-1a-exile-instead",
            ),
            required_capabilities=HELMUT_ZEMO_CAPS,
            reason=(
                "Helmut Zemo, Mastermind requires attack-triggered permission to cast a "
                "targeted instant or sorcery with MV <= power from graveyard, exile rider, "
                "and a +1/+1 counter if cast."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_hercules_olympian_hero_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Hercules, Olympian Hero's attack and first-damage-each-turn triggers."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Hercules, Olympian Hero"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _HERCULES_N1_TEXT, material_line_for)
            or not _node_matches(face.nodes[1], _HERCULES_N2_TEXT, material_line_for)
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
            template_id="p2-sa-22-hercules-attack-v1",
            operation="p2_sa_22_hercules_attack_trigger",
            mechanics=(
                "p2-sa-22-hercules-attack-counter-indestructible",
                "cr-122-1a-counters",
                "cr-702-12-indestructible",
            ),
            required_capabilities=HERCULES_CAPS,
            reason=(
                "Hercules, Olympian Hero requires putting a +1/+1 counter on himself and "
                "gaining indestructible until end of turn whenever he attacks."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt",
            active_zone="battlefield",
            template_id="p2-sa-22-hercules-first-damage-v1",
            operation="p2_sa_22_hercules_first_damage_trigger",
            mechanics=(
                "p2-sa-22-hercules-first-damage-counters",
                "cr-120-3e-damage-to-creature",
                "cr-704-5g-lethal-damage-sba",
            ),
            required_capabilities=HERCULES_CAPS,
            reason=(
                "Hercules, Olympian Hero requires putting +1/+1 counters equal to the "
                "first damage dealt to him each turn if he survives."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_human_torch_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Human Torch's beginning-of-combat and attack-pay-splash triggers."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Human Torch"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _HUMAN_TORCH_N1_TEXT, material_line_for)
            or not _node_matches(face.nodes[1], _HUMAN_TORCH_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.begin",
            active_zone="battlefield",
            template_id="p2-sa-22-human-torch-boc-keywords-v1",
            operation="p2_sa_22_human_torch_boc_trigger",
            mechanics=(
                "p2-sa-22-human-torch-noncreature-keywords",
                "cr-507-1-beginning-of-combat",
                "cr-603-4-intervening-if",
            ),
            required_capabilities=HUMAN_TORCH_CAPS,
            reason=(
                "Human Torch requires granting flying, double strike, and haste until end "
                "of turn at beginning of combat if a noncreature spell was cast this turn."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-22-human-torch-attack-splash-v1",
            operation="p2_sa_22_human_torch_attack_trigger",
            mechanics=(
                "p2-sa-22-human-torch-rgwu-splash-damage",
                "cr-510-2-combat-damage",
                "cr-603-7-delayed-triggered-ability",
            ),
            required_capabilities=HUMAN_TORCH_CAPS,
            reason=(
                "Human Torch requires paying {R}{G}{W}{U} on attack to create a delayed "
                "trigger splashing combat damage dealt to an opponent to each other opponent."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Glorious Purpose"}),
        compile_glorious_purpose_faces,
        required_capabilities=GLORIOUS_PURPOSE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Hawkeye, Avenging Archer"}),
        compile_hawkeye_avenging_archer_faces,
        required_capabilities=HAWKEYE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Heart-Shaped Herb"}),
        compile_heart_shaped_herb_faces,
        required_capabilities=HEART_SHAPED_HERB_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Helmut Zemo, Mastermind"}),
        compile_helmut_zemo_mastermind_faces,
        required_capabilities=HELMUT_ZEMO_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Hercules, Olympian Hero"}),
        compile_hercules_olympian_hero_faces,
        required_capabilities=HERCULES_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Human Torch"}),
        compile_human_torch_faces,
        required_capabilities=HUMAN_TORCH_CAPS,
    ),
)

__all__ = [
    "GLORIOUS_PURPOSE_CAPABILITY",
    "GLORIOUS_PURPOSE_CAPS",
    "HAWKEYE_CAPABILITY",
    "HAWKEYE_CAPS",
    "HEART_SHAPED_HERB_CAPABILITY",
    "HEART_SHAPED_HERB_CAPS",
    "HELMUT_ZEMO_CAPABILITY",
    "HELMUT_ZEMO_CAPS",
    "HERCULES_CAPABILITY",
    "HERCULES_CAPS",
    "HUMAN_TORCH_CAPABILITY",
    "HUMAN_TORCH_CAPS",
    "P2_FACE_HANDLERS",
    "compile_glorious_purpose_faces",
    "compile_hawkeye_avenging_archer_faces",
    "compile_heart_shaped_herb_faces",
    "compile_helmut_zemo_mastermind_faces",
    "compile_hercules_olympian_hero_faces",
    "compile_human_torch_faces",
]
