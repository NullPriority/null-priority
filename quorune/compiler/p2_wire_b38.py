"""P2 face-handler wiring for the ``p2-b38`` commander/utility card family.

Covers all 7 cards in ``quorune/rules/p2_b38.py``:
- Merciful Mandate (front:n1)
- Mirror Match (front:n2; preserves exact front:n1 cast restriction)
- New Blood (front:n1; replaces both additional-cost and spell-effect residuals)
- Nils, Discipline Enforcer (front:n1 end-step trigger, front:n2 static attack tax)
- O-Kagachi, Vengeful Kami (front:n2; preserves exact front:n1 Flying, trample)
- Observed Stasis (front:n3; preserves exact front:n1:flash, front:n2, front:n4)
- Occult Epiphany (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

MERCIFUL_MANDATE_CAPABILITY = "spell.untap.all_creatures_optional_end_combat"
MIRROR_MATCH_CAPABILITY = "spell.token.copy_attackers_blocking_exile_eoc"
NEW_BLOOD_CAPABILITY = "spell.control.tap_vampire_cost_text_replace_creature_type"
NILS_END_STEP_CAPABILITY = "trigger.end_step.per_player_optional_plus_one_counter"
NILS_ATTACK_TAX_CAPABILITY = "combat.declaration.counter_scaled_attack_tax"
O_KAGACHI_CAPABILITY = "trigger.combat_damage.attacked_last_turn_exile_nonland"
OBSERVED_STASIS_CAPABILITY = "trigger.etb.aura_remove_from_combat_draw_tapped"
OCCULT_EPIPHANY_CAPABILITY = "spell.draw_discard_x.spirit_flyers_per_card_type"

MERCIFUL_MANDATE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MERCIFUL_MANDATE_CAPABILITY,
            "permanent.untap.all_creatures",
            "turn.end_combat",
        }
    )
)

MIRROR_MATCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MIRROR_MATCH_CAPABILITY,
            "token.creation.fixed_copy",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

NEW_BLOOD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NEW_BLOOD_CAPABILITY,
            "continuous.control.fixed_resolution",
            "cost.tap.controlled_untapped_resolution",
        }
    )
)

NILS_END_STEP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NILS_END_STEP_CAPABILITY,
            "trigger.placement.apnap",
        }
    )
)

NILS_ATTACK_TAX_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NILS_ATTACK_TAX_CAPABILITY,
            "combat.declaration.bound_static_rules",
        }
    )
)

NILS_ALL_CAPS: tuple[str, ...] = tuple(sorted(set(NILS_END_STEP_CAPS) | set(NILS_ATTACK_TAX_CAPS)))

O_KAGACHI_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            O_KAGACHI_CAPABILITY,
            "permanent.exile.effect",
            "trigger.placement.apnap",
        }
    )
)

OBSERVED_STASIS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            OBSERVED_STASIS_CAPABILITY,
            "trigger.placement.apnap",
        }
    )
)

OCCULT_EPIPHANY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            OCCULT_EPIPHANY_CAPABILITY,
            "token.creation.fixed_definition",
        }
    )
)

_MARKER_FIELD = "p2_b38_version"

_MERCIFUL_MANDATE_TEXT = (
    "Untap all creatures you control. If it's a combat phase, you may end the combat phase. "
    "(Remove all attackers and blockers from combat. Exile all spells and abilities from the "
    "stack, including this spell.)"
)
_MIRROR_MATCH_TEXT = (
    "For each creature attacking you or a planeswalker you control, create a token that's a "
    "copy of that creature and that's blocking that creature. Exile those tokens at end of combat."
)
_NEW_BLOOD_TEXT = (
    "As an additional cost to cast this spell, tap an untapped Vampire you control.\n"
    "Gain control of target creature. Change the text of that creature by replacing all "
    "instances of one creature type with Vampire."
)
_NILS_END_STEP_TEXT = (
    "At the beginning of your end step, for each player, put a +1/+1 counter on up to one "
    "target creature that player controls."
)
_NILS_ATTACK_TAX_TEXT = (
    "Each creature with one or more counters on it can't attack you or planeswalkers you "
    "control unless its controller pays {X}, where X is the number of counters on that creature."
)
_O_KAGACHI_TEXT = (
    "Whenever O-Kagachi deals combat damage to a player, if that player attacked you during "
    "their last turn, exile target nonland permanent that player controls."
)
_OBSERVED_STASIS_TEXT = (
    "When this Aura enters, remove enchanted creature from combat. Then draw a card for each "
    "tapped creature its controller controls."
)
_OCCULT_EPIPHANY_TEXT = (
    "Draw X cards, then discard X cards. Create a 1/1 white Spirit creature token with flying "
    "for each card type among cards discarded this way."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _matches_node_text(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    return _norm_text(line) == _norm_text(expected_text) or _norm_text(node.text) == _norm_text(expected_text)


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


def _keep_residuals_for_untouched(face: OracleFaceIR, touched_residual_ids: set[str]) -> list[Any]:
    return [r for r in face.residuals if r.residual_id not in touched_residual_ids]


def compile_merciful_mandate_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Merciful Mandate's untap-all and optional end-combat-phase spell effect."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Merciful Mandate"
            or len(face.nodes) != 1
            or not _matches_node_text(face.nodes[0], _MERCIFUL_MANDATE_TEXT, material_line_for)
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
            template_id="p2-b38-merciful-mandate-v1",
            operation="p2_b38_merciful_mandate_resolve",
            mechanics=(
                "p2-b38-merciful-mandate",
                "cr-701-21b-untap",
                "cr-725-2-end-combat-phase",
            ),
            required_capabilities=MERCIFUL_MANDATE_CAPS,
            reason=(
                "Merciful Mandate requires untapping all controlled creatures and optionally "
                "ending the combat phase (exiling the stack, running SBAs, skipping EOC)."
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


def compile_mirror_match_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Mirror Match's blocking copy-token spell effect, preserving front:n1 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Mirror Match"
            or len(face.nodes) != 2
            or not _matches_node_text(face.nodes[1], _MIRROR_MATCH_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _keep_residuals_for_untouched(face, set(face.nodes[1].residual_ids))
        wired = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b38-mirror-match-v1",
            operation="p2_b38_mirror_match_resolve",
            mechanics=(
                "p2-b38-mirror-match",
                "cr-509-blocking-tokens",
                "cr-603-7-delayed-triggered-abilities",
                "cr-707-2-copiable-values",
            ),
            required_capabilities=MIRROR_MATCH_CAPS,
            reason=(
                "Mirror Match requires creating blocking copy tokens for each creature attacking "
                "you or a planeswalker you control and exiling those tokens at end of combat."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_new_blood_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire New Blood's tap-Vampire additional cost, control gain, and CR 612 text replacement."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "New Blood"
            or len(face.nodes) != 1
            or not _matches_node_text(face.nodes[0], _NEW_BLOOD_TEXT, material_line_for)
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
            template_id="p2-b38-new-blood-v1",
            operation="p2_b38_new_blood_resolve",
            mechanics=(
                "p2-b38-new-blood",
                "cr-118-8-additional-cost",
                "cr-612-text-changing-effects",
                "cr-613-1b-layer-2-control",
            ),
            required_capabilities=NEW_BLOOD_CAPS,
            reason=(
                "New Blood requires tapping an untapped Vampire as an additional cost, gaining "
                "control of target creature, and replacing one creature type with Vampire in printed text."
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


def compile_nils_discipline_enforcer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Nils, Discipline Enforcer's end-step counter trigger and counter-scaled attack tax."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Nils, Discipline Enforcer"
            or len(face.nodes) != 2
            or not _matches_node_text(face.nodes[0], _NILS_END_STEP_TEXT, material_line_for)
            or not _matches_node_text(face.nodes[1], _NILS_ATTACK_TAX_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        end_step_node = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.begin",
            active_zone="battlefield",
            template_id="p2-b38-nils-end-step-counters-v1",
            operation="p2_b38_nils_end_step_trigger",
            mechanics=(
                "p2-b38-nils-end-step",
                "cr-122-1-counters",
                "cr-603-2-triggered-abilities",
            ),
            required_capabilities=NILS_END_STEP_CAPS,
            reason=(
                "Nils, Discipline Enforcer requires an end-step trigger putting a +1/+1 counter "
                "on up to one target creature each player controls."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        attack_tax_node = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="static_ability",
            event="combat.declare_attackers.cost",
            active_zone="battlefield",
            template_id="p2-b38-nils-attack-tax-v1",
            operation="p2_b38_nils_attack_tax",
            mechanics=(
                "p2-b38-nils-attack-tax",
                "cr-508-1d-attack-costs",
                "cr-122-1-counters",
            ),
            required_capabilities=NILS_ATTACK_TAX_CAPS,
            reason=(
                "Nils, Discipline Enforcer requires a variable attack tax equal to the total "
                "number of counters on each attacking creature targeting you or your planeswalkers."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(end_step_node, attack_tax_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_o_kagachi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire O-Kagachi, Vengeful Kami's combat-damage exile trigger, preserving Flying, trample."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "O-Kagachi, Vengeful Kami"
            or len(face.nodes) != 2
            or not _matches_node_text(face.nodes[1], _O_KAGACHI_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _keep_residuals_for_untouched(face, set(face.nodes[1].residual_ids))
        wired = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.combat_damage.player",
            active_zone="battlefield",
            template_id="p2-b38-o-kagachi-exile-trigger-v1",
            operation="p2_b38_o_kagachi_trigger",
            mechanics=(
                "p2-b38-o-kagachi",
                "cr-508-3a-declared-attacker-history",
                "cr-603-4-intervening-if",
            ),
            required_capabilities=O_KAGACHI_CAPS,
            reason=(
                "O-Kagachi, Vengeful Kami requires an intervening-if combat damage trigger "
                "checking declared-player-attack history from the damaged player's last turn."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_observed_stasis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Observed Stasis's ETB trigger, preserving Flash, Enchant, and static blank/pacify."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Observed Stasis"
            or len(face.nodes) != 4
            or not _matches_node_text(face.nodes[2], _OBSERVED_STASIS_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _keep_residuals_for_untouched(face, set(face.nodes[2].residual_ids))
        wired = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter.self",
            active_zone="battlefield",
            template_id="p2-b38-observed-stasis-etb-v1",
            operation="p2_b38_observed_stasis_etb",
            mechanics=(
                "p2-b38-observed-stasis",
                "cr-506-4-remove-from-combat",
                "cr-121-1-draw",
            ),
            required_capabilities=OBSERVED_STASIS_CAPS,
            reason=(
                "Observed Stasis requires an ETB trigger removing the enchanted creature from "
                "combat (without untapping) and drawing a card per tapped creature its controller controls."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], wired, face.nodes[3]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_occult_epiphany_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Occult Epiphany's draw X, discard X, Spirit flyers per discarded card type."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Occult Epiphany"
            or len(face.nodes) != 1
            or not _matches_node_text(face.nodes[0], _OCCULT_EPIPHANY_TEXT, material_line_for)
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
            template_id="p2-b38-occult-epiphany-v1",
            operation="p2_b38_occult_epiphany_resolve",
            mechanics=(
                "p2-b38-occult-epiphany",
                "cr-205-2a-card-types",
                "cr-111-tokens",
            ),
            required_capabilities=OCCULT_EPIPHANY_CAPS,
            reason=(
                "Occult Epiphany requires drawing X cards, discarding X cards, and creating a "
                "1/1 white Spirit token with flying for each distinct CR 205.2a card type discarded."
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
        frozenset({"Merciful Mandate"}),
        compile_merciful_mandate_faces,
        required_capabilities=MERCIFUL_MANDATE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Mirror Match"}),
        compile_mirror_match_faces,
        required_capabilities=MIRROR_MATCH_CAPS,
    ),
    P2FaceHandler(
        frozenset({"New Blood"}),
        compile_new_blood_faces,
        required_capabilities=NEW_BLOOD_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Nils, Discipline Enforcer"}),
        compile_nils_discipline_enforcer_faces,
        required_capabilities=NILS_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"O-Kagachi, Vengeful Kami"}),
        compile_o_kagachi_faces,
        required_capabilities=O_KAGACHI_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Observed Stasis"}),
        compile_observed_stasis_faces,
        required_capabilities=OBSERVED_STASIS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Occult Epiphany"}),
        compile_occult_epiphany_faces,
        required_capabilities=OCCULT_EPIPHANY_CAPS,
    ),
)

__all__ = [
    "MERCIFUL_MANDATE_CAPABILITY",
    "MERCIFUL_MANDATE_CAPS",
    "MIRROR_MATCH_CAPABILITY",
    "MIRROR_MATCH_CAPS",
    "NEW_BLOOD_CAPABILITY",
    "NEW_BLOOD_CAPS",
    "NILS_ALL_CAPS",
    "NILS_ATTACK_TAX_CAPABILITY",
    "NILS_ATTACK_TAX_CAPS",
    "NILS_END_STEP_CAPABILITY",
    "NILS_END_STEP_CAPS",
    "OBSERVED_STASIS_CAPABILITY",
    "OBSERVED_STASIS_CAPS",
    "OCCULT_EPIPHANY_CAPABILITY",
    "OCCULT_EPIPHANY_CAPS",
    "O_KAGACHI_CAPABILITY",
    "O_KAGACHI_CAPS",
    "P2_FACE_HANDLERS",
    "compile_merciful_mandate_faces",
    "compile_mirror_match_faces",
    "compile_new_blood_faces",
    "compile_nils_discipline_enforcer_faces",
    "compile_o_kagachi_faces",
    "compile_observed_stasis_faces",
    "compile_occult_epiphany_faces",
]
