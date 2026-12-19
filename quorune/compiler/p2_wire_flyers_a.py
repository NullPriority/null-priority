"""Auto-discovered P2 face handlers for the ``p2-flyers-a`` flying precon family.

Wires the five residual cards from ``quorune/rules/p2_flyers_a.py`` into exact,
capability-gated ``OracleFaceIR`` lowering without modifying ``oracle_ir.py`` or
engine runtime modules.

Cards handled:
- Archangel of Strife (linked APNAP war/peace enters choice + static P/T grants)
- Combat Calligrapher (reuses ``attacker_declared_defender_token`` + Inkling restriction)
- Conundrum Sphinx (APNAP card-name choice + simultaneous top-card reveal, privacy-safe)
- Djinn of Infinite Deceits (non-combat ``{T}`` exchange of two nonlegendary creatures)
- Dragon Whelp (``{R}`` +1/+0 until EOT; 4th+ activation schedules delayed end-step sacrifice)

Baseline already-exact card (left untouched, not registered here):
- Angelic Sleuth
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules import attacker_declared_defender_token as _addt
from ..rules import p2_flyers_a as _rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

ARCHANGEL_OF_STRIFE_NAME = "Archangel of Strife"
COMBAT_CALLIGRAPHER_NAME = "Combat Calligrapher"
CONUNDRUM_SPHINX_NAME = "Conundrum Sphinx"
DJINN_OF_INFINITE_DECEITS_NAME = "Djinn of Infinite Deceits"
DRAGON_WHELP_NAME = "Dragon Whelp"

ARCHANGEL_CAPABILITY = "choice.enters.apnap_war_or_peace_linked_pt"
COMBAT_CALLIGRAPHER_CAPABILITY = "token.creation.combat_calligrapher_inkling_attack"
CONUNDRUM_SPHINX_CAPABILITY = "trigger.attack.apnap_card_name_simultaneous_top_reveal"
DJINN_CAPABILITY = "activated.control.noncombat_exchange_two_nonlegendary_creatures"
DRAGON_WHELP_CAPABILITY = "activated.pump.fourth_activation_delayed_end_step_sacrifice"

ARCHANGEL_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            ARCHANGEL_CAPABILITY,
            "continuous.ability.static_characteristic_grant",
            "trigger.placement.apnap",
        }
    )
)
COMBAT_CALLIGRAPHER_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            COMBAT_CALLIGRAPHER_CAPABILITY,
            "token.creation.attacker_declared_defender",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
CONUNDRUM_SPHINX_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            CONUNDRUM_SPHINX_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
DJINN_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            DJINN_CAPABILITY,
            "activation.mana_cost.static_generic",
            "continuous.control.permanent_exchange",
        }
    )
)
DRAGON_WHELP_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            DRAGON_WHELP_CAPABILITY,
            "activation.mana_cost.static_generic",
            "trigger.delayed.fixed_object_action",
        }
    )
)

ARCHANGEL_ENTERS_TEXT = "As this creature enters, each player chooses war or peace."
ARCHANGEL_WAR_TEXT = "Creatures controlled by players who chose war get +3/+0."
ARCHANGEL_PEACE_TEXT = "Creatures controlled by players who chose peace get +0/+3."

COMBAT_CALLIGRAPHER_TRIGGER_TEXT = (
    "Whenever a player attacks one of your opponents, that attacking player creates a "
    "tapped 2/1 white and black Inkling creature token with flying that's attacking that opponent."
)

CONUNDRUM_SPHINX_TRIGGER_TEXT = (
    "Whenever this creature attacks, each player chooses a card name. Then each player "
    "reveals the top card of their library. If the card a player revealed has the name "
    "they chose, that player puts it into their hand. If it doesn't, that player puts it "
    "on the bottom of their library."
)

DJINN_ACTIVATED_TEXT = (
    "{T}: Exchange control of two target nonlegendary creatures. "
    "You can't activate this ability during combat."
)

DRAGON_WHELP_ACTIVATED_TEXT = (
    "{R}: This creature gets +1/+0 until end of turn. If this ability has been activated "
    "four or more times this turn, sacrifice this creature at the beginning of the next end step."
)


def _norm_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _node_span_and_text(face: OracleFaceIR, node: OracleNode) -> tuple[SourceSpan, str]:
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    return span, face.oracle_text[span.start : span.end]


def _blocked_residual(
    residuals: list[Any],
    *,
    text: str,
    span: SourceSpan,
    reason: str,
    blockers: tuple[str, ...],
) -> tuple[str, ...]:
    if not blockers:
        return ()
    return (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=blockers,
        ),
    )


def compile_archangel_of_strife_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Archangel of Strife's linked APNAP war/peace choice and static P/T grants."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ARCHANGEL_OF_STRIFE_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != ARCHANGEL_ENTERS_TEXT.casefold()
            or _norm_line(material_line_for, nodes[2].text) != ARCHANGEL_WAR_TEXT.casefold()
            or _norm_line(material_line_for, nodes[3].text) != ARCHANGEL_PEACE_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            ARCHANGEL_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []

        span1, text1 = _node_span_and_text(face, nodes[1])
        blocked1 = _blocked_residual(
            residuals,
            text=text1,
            span=span1,
            reason=(
                "Archangel of Strife requires linked APNAP enters-the-battlefield "
                "war/peace player choices."
            ),
            blockers=gate.blockers,
        )
        node1 = OracleNode(
            node_id=nodes[1].node_id,
            kind="replacement_effect",
            text=text1,
            span=span1,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked1,
            template_id="archangel-of-strife-enters-choice-v1",
            effects=(
                {
                    "op": "p2_flyers_a_archangel_enters_choice",
                    "choices": list(_rules.ARCHANGEL_OF_STRIFE_CHOICES),
                    "order": "apnap",
                    "public_progressive": True,
                },
            ),
            mechanics=(
                "p2-flyers-a-archangel-of-strife",
                "cr-607-linked-abilities",
                "cr-614-12-enters-choice",
            ),
            residual_ids=blocked1,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span2, text2 = _node_span_and_text(face, nodes[2])
        blocked2 = _blocked_residual(
            residuals,
            text=text2,
            span=span2,
            reason="Archangel of Strife war static P/T grant requires its linked choice contract.",
            blockers=gate.blockers,
        )
        node2 = OracleNode(
            node_id=nodes[2].node_id,
            kind="static_ability",
            text=text2,
            span=span2,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked2,
            template_id="archangel-of-strife-war-static-v1",
            effects=(
                {
                    "op": "p2_flyers_a_archangel_static_pt",
                    "choice": "war",
                    "power_bonus": _rules.WAR_BONUS[0],
                    "toughness_bonus": _rules.WAR_BONUS[1],
                    "layer": "7c",
                },
            ),
            mechanics=(
                "p2-flyers-a-archangel-of-strife",
                "cr-607-linked-abilities",
                "cr-613-7c-pt-modify",
            ),
            residual_ids=blocked2,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span3, text3 = _node_span_and_text(face, nodes[3])
        blocked3 = _blocked_residual(
            residuals,
            text=text3,
            span=span3,
            reason="Archangel of Strife peace static P/T grant requires its linked choice contract.",
            blockers=gate.blockers,
        )
        node3 = OracleNode(
            node_id=nodes[3].node_id,
            kind="static_ability",
            text=text3,
            span=span3,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked3,
            template_id="archangel-of-strife-peace-static-v1",
            effects=(
                {
                    "op": "p2_flyers_a_archangel_static_pt",
                    "choice": "peace",
                    "power_bonus": _rules.PEACE_BONUS[0],
                    "toughness_bonus": _rules.PEACE_BONUS[1],
                    "layer": "7c",
                },
            ),
            mechanics=(
                "p2-flyers-a-archangel-of-strife",
                "cr-607-linked-abilities",
                "cr-613-7c-pt-modify",
            ),
            residual_ids=blocked3,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], node1, node2, node3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_combat_calligrapher_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Combat Calligrapher's Inkling attack-token trigger under strict gating."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != COMBAT_CALLIGRAPHER_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or nodes[1].residual_ids
            or _norm_line(material_line_for, nodes[2].text) != COMBAT_CALLIGRAPHER_TRIGGER_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            COMBAT_CALLIGRAPHER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[2])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Combat Calligrapher requires the attacker-declared-defender Inkling token "
                "creation trigger capability."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event=_addt.DIRECT_PLAYER_ATTACK_EVENT,
            event_condition={"field": "defending_player", "op": "opponent_of", "value": "$source.controller"},
            lowerable=False,
            exact=not blocked,
            template_id="combat-calligrapher-inkling-attack-trigger-v1",
            effects=(_rules.combat_calligrapher_token_effect(),),
            mechanics=(
                "p2-flyers-a-combat-calligrapher",
                "attacker-declared-defender-token",
                "cr-508-3a-player-attacks-trigger",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_conundrum_sphinx_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Conundrum Sphinx's APNAP card-name + simultaneous top-reveal attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != CONUNDRUM_SPHINX_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != CONUNDRUM_SPHINX_TRIGGER_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            CONUNDRUM_SPHINX_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[1])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Conundrum Sphinx requires APNAP card-name selection followed by simultaneous "
                "privacy-safe top-card reveal and hand/bottom placement."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="creature.attacks",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            lowerable=False,
            exact=not blocked,
            template_id="conundrum-sphinx-attack-trigger-v1",
            effects=(
                {
                    "op": "p2_flyers_a_conundrum_sphinx_reveal",
                    "order": "apnap",
                    "simultaneous_reveal": True,
                    "match_own_choice_only": True,
                    "match_destination": "hand",
                    "miss_destination": "bottom",
                },
            ),
            mechanics=(
                "p2-flyers-a-conundrum-sphinx",
                "cr-201-4-choose-a-card-name",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_djinn_of_infinite_deceits_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Djinn of Infinite Deceits' non-combat creature control-exchange ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != DJINN_OF_INFINITE_DECEITS_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != DJINN_ACTIVATED_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            DJINN_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[1])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Djinn of Infinite Deceits requires a non-combat tap activated ability "
                "exchanging control of two distinct target nonlegendary creatures."
            ),
            blockers=gate.blockers,
        )
        activated_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="activated_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event=None,
            target_schema={
                "count": 2,
                "distinct": True,
                "card_type": "creature",
                "supertype_excluded": "legendary",
                "controller_restriction": None,
            },
            lowerable=False,
            exact=not blocked,
            template_id="djinn-of-infinite-deceits-exchange-v1",
            effects=(
                {
                    "op": "p2_flyers_a_djinn_exchange_control",
                    "cost": {"tap": True},
                    "disallowed_phase": "combat",
                    "fizzle_if_either_illegal": True,
                    "noop_if_same_controller": True,
                },
            ),
            mechanics=(
                "p2-flyers-a-djinn-of-infinite-deceits",
                "cr-701-10-exchange",
                "cr-602-activated-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], activated_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_dragon_whelp_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Dragon Whelp's firebreathing + 4th-activation delayed end-step sacrifice."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != DRAGON_WHELP_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != DRAGON_WHELP_ACTIVATED_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            DRAGON_WHELP_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[1])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Dragon Whelp requires per-turn activation counting where the 4th and each "
                "subsequent activation schedules a delayed end-step sacrifice trigger."
            ),
            blockers=gate.blockers,
        )
        activated_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="activated_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked,
            template_id="dragon-whelp-firebreathing-delayed-sac-v1",
            effects=(
                {
                    "op": "p2_flyers_a_dragon_whelp_pump",
                    "cost": {"mana": "{R}"},
                    "power_bonus": 1,
                    "toughness_bonus": 0,
                    "duration": "end_of_turn",
                    "delayed_sacrifice_threshold": _rules.DRAGON_WHELP_THRESHOLD,
                    "trigger_step": "end_step",
                },
            ),
            mechanics=(
                "p2-flyers-a-dragon-whelp",
                "cr-603-7-delayed-triggered-abilities",
                "cr-602-activated-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], activated_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({ARCHANGEL_OF_STRIFE_NAME}),
        compile_fn=compile_archangel_of_strife_faces,
        required_capabilities=ARCHANGEL_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({COMBAT_CALLIGRAPHER_NAME}),
        compile_fn=compile_combat_calligrapher_faces,
        required_capabilities=COMBAT_CALLIGRAPHER_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({CONUNDRUM_SPHINX_NAME}),
        compile_fn=compile_conundrum_sphinx_faces,
        required_capabilities=CONUNDRUM_SPHINX_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({DJINN_OF_INFINITE_DECEITS_NAME}),
        compile_fn=compile_djinn_of_infinite_deceits_faces,
        required_capabilities=DJINN_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({DRAGON_WHELP_NAME}),
        compile_fn=compile_dragon_whelp_faces,
        required_capabilities=DRAGON_WHELP_DEPENDENCIES,
    ),
)

__all__ = [
    "ARCHANGEL_CAPABILITY",
    "ARCHANGEL_DEPENDENCIES",
    "COMBAT_CALLIGRAPHER_CAPABILITY",
    "COMBAT_CALLIGRAPHER_DEPENDENCIES",
    "CONUNDRUM_SPHINX_CAPABILITY",
    "CONUNDRUM_SPHINX_DEPENDENCIES",
    "DJINN_CAPABILITY",
    "DJINN_DEPENDENCIES",
    "DRAGON_WHELP_CAPABILITY",
    "DRAGON_WHELP_DEPENDENCIES",
    "P2_FACE_HANDLERS",
    "compile_archangel_of_strife_faces",
    "compile_combat_calligrapher_faces",
    "compile_conundrum_sphinx_faces",
    "compile_djinn_of_infinite_deceits_faces",
    "compile_dragon_whelp_faces",
]
