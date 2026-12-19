"""P2 face-handler wiring for Stage A ``sa-37`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Tomik, Wielder of Law: preserves front:n1:affinity, front:n2; wires front:n3
- Venerable Warsinger: preserves front:n1; wires front:n2
- Witherbloom Command: wires front:n1..front:n5
- Yavimaya Bloomsage // Channel: wires Yavimaya Bloomsage:n1 and Channel:n1
- Zimone, All-Questioning: wires front:n1
- Bebop, Skull & Crossbones: preserves front:n1:pairing, front:n1:search, front:n2; wires front:n3
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

TOMIK_CAPABILITY = "trigger.attack.opponent_two_plus_at_you_or_planeswalker_drain_draw"
WARSINGER_CAPABILITY = "trigger.combat_damage.reanimate_creature_mv_le_damage"
WITHERBLOOM_COMMAND_CAPABILITY = "spell.modal.witherbloom_command_choose_two"
YAVIMAYA_BLOOMSAGE_CAPABILITY = "trigger.end_step.counter_power_seven_prepare"
CHANNEL_CAPABILITY = "spell.mana_ability_grant.pay_life_for_colorless"
ZIMONE_CAPABILITY = "trigger.end_step.landfall_prime_lands_primo_token"
BEBOP_CAPABILITY = "trigger.combat_damage.optional_draw_lose_life_per_counter"

TOMIK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TOMIK_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

WARSINGER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WARSINGER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.reanimate.fixed_target_set",
        }
    )
)

WITHERBLOOM_COMMAND_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WITHERBLOOM_COMMAND_CAPABILITY,
            "choice.modal.fixed_nonrepeating",
            "permanent.destroy.effect",
            "zone.mill.amount_replacement",
        }
    )
)

YAVIMAYA_BLOOMSAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            YAVIMAYA_BLOOMSAGE_CAPABILITY,
            "casting.permission.one_shot_exile_without_mana",
            "counter.producer.fixed_effect",
            "trigger.placement.apnap",
        }
    )
)

CHANNEL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CHANNEL_CAPABILITY,
        }
    )
)

ZIMONE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ZIMONE_CAPABILITY,
            "counter.producer.fixed_effect",
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

BEBOP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BEBOP_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

_MARKER_FIELD = "p2_sa_37_version"

_TOMIK_TEXT = (
    "Whenever an opponent attacks with creatures, if two or more of those creatures are "
    "attacking you and/or planeswalkers you control, that opponent loses 3 life and you "
    "draw a card."
)
_WARSINGER_TEXT = (
    "Whenever this creature deals combat damage to a player, you may return target creature "
    "card with mana value X or less from your graveyard to the battlefield, where X is the "
    "amount of damage this creature dealt to that player."
)
_WITHERBLOOM_HEADER = "Choose two —"
_WITHERBLOOM_MODE_1 = (
    "• Target player mills three cards, then you return a land card from your graveyard to "
    "your hand."
)
_WITHERBLOOM_MODE_2 = "• Destroy target noncreature, nonland permanent with mana value 2 or less."
_WITHERBLOOM_MODE_3 = "• Target creature gets -3/-1 until end of turn."
_WITHERBLOOM_MODE_4 = "• Target opponent loses 2 life and you gain 2 life."
_YAVIMAYA_TEXT = (
    "At the beginning of your end step, put a +1/+1 counter on target creature you control. "
    "Then if that creature has power 7 or greater, this creature becomes prepared. (While "
    "it's prepared, you may cast a copy of its spell. Doing so unprepares it.)"
)
_CHANNEL_TEXT = (
    "Until end of turn, any time you could activate a mana ability, you may pay 1 life. "
    "If you do, add {C}."
)
_ZIMONE_TEXT = (
    "At the beginning of your end step, if a land entered the battlefield under your control "
    "this turn and you control a prime number of lands, create Primo, the Indivisible, a "
    "legendary 0/0 green and blue Fractal creature token, then put that many +1/+1 counters "
    "on it. (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, and 31 are prime numbers.)"
)
_BEBOP_TEXT = (
    "Whenever Bebop deals combat damage to a player, you may draw X cards, where X is the "
    "number of counters on Bebop. If you do, you lose X life."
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
        # Dedicated sa-37 runtime hook; op is not a generic SemanticProgram op.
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


def compile_tomik_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Tomik, Wielder of Law's attack trigger while preserving affinity and keywords."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Tomik, Wielder of Law"
            or len(face.nodes) != 3
            or not (face.nodes[0].exact and face.nodes[1].exact)
            or not _node_matches(face.nodes[2], _TOMIK_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="opponent.attacks",
            active_zone="battlefield",
            template_id="p2-sa-37-tomik-attack-drain-draw-v1",
            operation="p2_sa_37_tomik_attack",
            mechanics=(
                "p2-sa-37-tomik-opponent-attack-trigger",
                "cr-508-1-declare-attackers",
                "cr-603-2-triggered-abilities",
            ),
            required_capabilities=TOMIK_CAPS,
            reason=(
                "Tomik, Wielder of Law requires an opponent attack trigger with intervening-if "
                "counting creatures attacking you and/or planeswalkers you control."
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


def compile_warsinger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Venerable Warsinger's combat-damage trigger while preserving keywords."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Venerable Warsinger"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _WARSINGER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt.self",
            active_zone="battlefield",
            template_id="p2-sa-37-warsinger-reanimate-v1",
            operation="p2_sa_37_warsinger_combat_damage",
            mechanics=(
                "p2-sa-37-warsinger-reanimate-mv-le-damage",
                "cr-510-2-combat-damage",
                "cr-603-2-triggered-abilities",
            ),
            required_capabilities=WARSINGER_CAPS,
            reason=(
                "Venerable Warsinger requires optional graveyard creature reanimation "
                "bounded by combat damage dealt to that player."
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


def compile_witherbloom_command_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Witherbloom Command's modal header and all four modes."""
    expected_lines = (
        _WITHERBLOOM_HEADER,
        _WITHERBLOOM_MODE_1,
        _WITHERBLOOM_MODE_2,
        _WITHERBLOOM_MODE_3,
        _WITHERBLOOM_MODE_4,
    )
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Witherbloom Command"
            or len(face.nodes) != 5
            or not all(
                _node_matches(node, expected, material_line_for)
                for node, expected in zip(face.nodes, expected_lines)
            )
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_nodes = tuple(
            _wired_node(
                face=face,
                node=node,
                residuals=residuals,
                kind="spell_ability",
                event="resolve",
                active_zone="stack",
                template_id=f"p2-sa-37-witherbloom-command-n{idx}-v1",
                operation=f"p2_sa_37_witherbloom_command_n{idx}",
                mechanics=(
                    "p2-sa-37-witherbloom-command-modal",
                    "cr-608-2b-partial-resolution",
                    "cr-700-2-modal-spells",
                ),
                required_capabilities=WITHERBLOOM_COMMAND_CAPS,
                reason=(
                    "Witherbloom Command requires choose-two nonrepeating modal resolution "
                    "with partial fizzle semantics and mill-then-return-land ordering."
                ),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            for idx, node in enumerate(face.nodes, start=1)
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=wired_nodes,
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_yavimaya_bloomsage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Yavimaya Bloomsage // Channel's prepare trigger and Channel mana-ability grant."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name == "Yavimaya Bloomsage"
            and len(face.nodes) == 1
            and _node_matches(face.nodes[0], _YAVIMAYA_TEXT, material_line_for)
        ):
            residuals: list[Any] = []
            wired = _wired_node(
                face=face,
                node=face.nodes[0],
                residuals=residuals,
                kind="triggered_ability",
                event="step.begin",
                active_zone="battlefield",
                template_id="p2-sa-37-yavimaya-bloomsage-prepare-v1",
                operation="p2_sa_37_yavimaya_bloomsage_end_step",
                mechanics=(
                    "p2-sa-37-prepare-exile-copy",
                    "cr-513-1-end-step",
                    "cr-707-10-copying-spells",
                ),
                required_capabilities=YAVIMAYA_BLOOMSAGE_CAPS,
                reason=(
                    "Yavimaya Bloomsage requires putting a +1/+1 counter on a target creature "
                    "you control and preparing the permanent if its resulting power is 7 or greater."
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
        elif (
            face.face_name == "Channel"
            and len(face.nodes) == 1
            and _node_matches(face.nodes[0], _CHANNEL_TEXT, material_line_for)
        ):
            residuals = []
            wired = _wired_node(
                face=face,
                node=face.nodes[0],
                residuals=residuals,
                kind="spell_ability",
                event="resolve",
                active_zone="stack",
                template_id="p2-sa-37-channel-mana-grant-v1",
                operation="p2_sa_37_channel_resolve",
                mechanics=(
                    "p2-sa-37-channel-pay-life-for-colorless",
                    "cr-119-4-paying-life",
                    "cr-605-3-activating-mana-abilities",
                ),
                required_capabilities=CHANNEL_CAPS,
                reason=(
                    "Channel requires granting controller permission until end of turn to pay "
                    "1 life to add {C} any time they could activate a mana ability."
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
        else:
            updated.append(face)
    return tuple(updated)


def compile_zimone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Zimone, All-Questioning's prime-landfall end-step trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Zimone, All-Questioning"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _ZIMONE_TEXT, material_line_for)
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
            template_id="p2-sa-37-zimone-prime-landfall-v1",
            operation="p2_sa_37_zimone_end_step",
            mechanics=(
                "p2-sa-37-zimone-prime-lands",
                "cr-513-1-end-step",
                "cr-603-4-intervening-if",
            ),
            required_capabilities=ZIMONE_CAPS,
            reason=(
                "Zimone, All-Questioning requires an end-step intervening-if trigger checking "
                "prior land entry this turn and general primality of controlled lands."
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


def compile_bebop_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Bebop, Skull & Crossbones's combat-damage trigger while preserving Partner and Deathtouch."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Bebop, Skull & Crossbones"
            or len(face.nodes) != 4
            or not (face.nodes[0].exact and face.nodes[1].exact and face.nodes[2].exact)
            or not _node_matches(face.nodes[3], _BEBOP_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[3],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt.self",
            active_zone="battlefield",
            template_id="p2-sa-37-bebop-combat-draw-life-loss-v1",
            operation="p2_sa_37_bebop_combat_damage",
            mechanics=(
                "p2-sa-37-bebop-counters-draw-loss",
                "cr-121-1-drawing-cards",
                "cr-510-2-combat-damage",
            ),
            required_capabilities=BEBOP_CAPS,
            reason=(
                "Bebop, Skull & Crossbones requires optional draw X and lose X life where X "
                "is the number of counters on Bebop calculated once on resolution."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], face.nodes[2], wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Tomik, Wielder of Law"}),
        compile_tomik_faces,
        required_capabilities=TOMIK_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Venerable Warsinger"}),
        compile_warsinger_faces,
        required_capabilities=WARSINGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Witherbloom Command"}),
        compile_witherbloom_command_faces,
        required_capabilities=WITHERBLOOM_COMMAND_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Yavimaya Bloomsage", "Channel"}),
        compile_yavimaya_bloomsage_faces,
        required_capabilities=tuple(sorted(set(YAVIMAYA_BLOOMSAGE_CAPS) | set(CHANNEL_CAPS))),
    ),
    P2FaceHandler(
        frozenset({"Zimone, All-Questioning"}),
        compile_zimone_faces,
        required_capabilities=ZIMONE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Bebop, Skull & Crossbones"}),
        compile_bebop_faces,
        required_capabilities=BEBOP_CAPS,
    ),
)

__all__ = [
    "BEBOP_CAPABILITY",
    "BEBOP_CAPS",
    "CHANNEL_CAPABILITY",
    "CHANNEL_CAPS",
    "P2_FACE_HANDLERS",
    "TOMIK_CAPABILITY",
    "TOMIK_CAPS",
    "WARSINGER_CAPABILITY",
    "WARSINGER_CAPS",
    "WITHERBLOOM_COMMAND_CAPABILITY",
    "WITHERBLOOM_COMMAND_CAPS",
    "YAVIMAYA_BLOOMSAGE_CAPABILITY",
    "YAVIMAYA_BLOOMSAGE_CAPS",
    "ZIMONE_CAPABILITY",
    "ZIMONE_CAPS",
    "compile_bebop_faces",
    "compile_tomik_faces",
    "compile_warsinger_faces",
    "compile_witherbloom_command_faces",
    "compile_yavimaya_bloomsage_faces",
    "compile_zimone_faces",
]
