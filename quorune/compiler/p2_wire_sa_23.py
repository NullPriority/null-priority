"""P2 face-handler wiring for Stage A ``sa-23`` (newest Commander precon cards).

Covers all 6 residual cards in ``quorune/rules/p2_sa_23.py``:
- Invisible Woman (front:n2; front:n1 beginning-of-combat token already exact and preserved)
- Iron Man, Armored Avenger (front:n3; front:n1 Flying and front:n2 draw counter already exact and preserved)
- Iron Monger, Sadistic Tycoon (front:n2; front:n1 Flying already exact and preserved)
- Jocasta, Automaton Avenger (front:n2, front:n3; front:n1 Flying already exact and preserved)
- Kang Prime (front:n2; front:n1 Flying already exact and preserved)
- Killmonger, Ruthless Usurper (front:n2, front:n3; front:n1 Trample already exact and preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

INVISIBLE_WOMAN_CAPABILITY = "trigger.attack.optional_pay_rgwu_reflexive_pump_unblockable"
IRON_MAN_CAPABILITY = "trigger.attack.other_attacking_modified_creatures_gain_flying"
IRON_MONGER_CAPABILITY = "trigger.connive.controlled_creature_counters_each_villain"
JOCASTA_DAMAGE_CAPABILITY = "trigger.combat_damage.commander_self_counter"
JOCASTA_ATTACK_CAPABILITY = "trigger.attack.commander_graveyard_return_tapped_attacking"
KANG_PRIME_CAPABILITY = "trigger.enter_or_attack.exile_until_nonland_suspend_two"
KILLMONGER_ATTACK_CAPABILITY = "trigger.attack.self_power_per_defending_artifact"
KILLMONGER_DAMAGE_CAPABILITY = "trigger.combat_damage.player_sacrifice_artifact_treasure"

INVISIBLE_WOMAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INVISIBLE_WOMAN_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

IRON_MAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            IRON_MAN_CAPABILITY,
            "combat.block.flying",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        }
    )
)

IRON_MONGER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            IRON_MONGER_CAPABILITY,
            "counter.producer.fixed_effect",
            "hand.connive.fixed_count",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

JOCASTA_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JOCASTA_DAMAGE_CAPABILITY,
            "counter.producer.fixed_effect",
            "state_query.commander.permanent_designation",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)

JOCASTA_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JOCASTA_ATTACK_CAPABILITY,
            "state_query.commander.permanent_designation",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.reanimate.fixed_target",
        }
    )
)

JOCASTA_ALL_CAPS: tuple[str, ...] = tuple(sorted({*JOCASTA_DAMAGE_CAPS, *JOCASTA_ATTACK_CAPS}))

KANG_PRIME_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KANG_PRIME_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

KILLMONGER_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLMONGER_ATTACK_CAPABILITY,
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        }
    )
)

KILLMONGER_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLMONGER_DAMAGE_CAPABILITY,
            "choice.affected_player.fixed_sacrifice",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)

KILLMONGER_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*KILLMONGER_ATTACK_CAPS, *KILLMONGER_DAMAGE_CAPS})
)

_MARKER_FIELD = "p2_sa_23_version"

_INVISIBLE_WOMAN_TEXT = (
    "Whenever you attack, you may pay {R}{G}{W}{U}. When you do, target creature gets "
    "+1/+0 until end of turn for each creature you control and can't be blocked this turn."
)
_IRON_MAN_TEXT = (
    "Whenever Iron Man attacks, other attacking modified creatures gain flying until "
    "end of turn. (Equipment, Auras you control, and counters are modifications.)"
)
_IRON_MONGER_TEXT = (
    "Whenever a creature you control connives, put a +1/+1 counter on each Villain you control."
)
_JOCASTA_DAMAGE_TEXT = (
    "Whenever your commander deals combat damage to a player, put a +1/+1 counter on Jocasta."
)
_JOCASTA_ATTACK_TEXT = (
    "Whenever you attack with your commander, if this card is in your graveyard, "
    "you may return it to the battlefield tapped and attacking."
)
_KANG_PRIME_TEXT = (
    "Whenever Kang Prime enters or attacks, exile cards from the top of your library "
    "until you exile a nonland card. Put two time counters on that card. If it doesn't "
    "have suspend, it gains suspend. (At the beginning of your upkeep, remove a time "
    "counter. When the last is removed, you may cast it without paying its mana cost. "
    "If it's a creature, it has haste.)"
)
_KILLMONGER_ATTACK_TEXT = (
    "Whenever Killmonger attacks, he gets +1/+0 until end of turn for each artifact "
    "defending player controls."
)
_KILLMONGER_DAMAGE_TEXT = (
    "Whenever Killmonger deals combat damage to a player, that player sacrifices an "
    "artifact of their choice and you create a Treasure token."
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
        # Dedicated sa-23 runtime hook; op is not a generic SemanticProgram op.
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


def compile_invisible_woman_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Invisible Woman's front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Invisible Woman"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _INVISIBLE_WOMAN_TEXT, material_line_for)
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
            template_id="p2-sa-23-invisible-woman-attack-v1",
            operation="p2_sa_23_invisible_woman_attack",
            mechanics=(
                "p2-sa-23-invisible-woman-reflexive-pump-unblockable",
                "cr-509-1b-cant-be-blocked",
                "cr-603-12-reflexive-triggered-ability",
                "cr-611-2c-locked-value",
            ),
            required_capabilities=INVISIBLE_WOMAN_CAPS,
            reason=(
                "Invisible Woman requires an optional {R}{G}{W}{U} attack payment with a "
                "reflexive trigger granting +X/+0 and unblockable until end of turn."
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


def compile_iron_man_armored_avenger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Iron Man, Armored Avenger's front:n3 while preserving exact front:n1 and front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Iron Man, Armored Avenger"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[2], _IRON_MAN_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-23-iron-man-attack-v1",
            operation="p2_sa_23_iron_man_attack",
            mechanics=(
                "p2-sa-23-iron-man-modified-flying",
                "cr-700-9-modified",
                "cr-702-9-flying",
            ),
            required_capabilities=IRON_MAN_CAPS,
            reason=(
                "Iron Man, Armored Avenger requires granting flying until end of turn to "
                "other attacking modified creatures whenever he attacks."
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


def compile_iron_monger_sadistic_tycoon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Iron Monger, Sadistic Tycoon's front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Iron Monger, Sadistic Tycoon"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _IRON_MONGER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.connives",
            active_zone="battlefield",
            template_id="p2-sa-23-iron-monger-connive-v1",
            operation="p2_sa_23_iron_monger_connive",
            mechanics=(
                "p2-sa-23-iron-monger-connive-villain-counters",
                "cr-122-1a-plus-one-counter",
                "cr-701-50-connive",
            ),
            required_capabilities=IRON_MONGER_CAPS,
            reason=(
                "Iron Monger, Sadistic Tycoon requires putting a +1/+1 counter on each "
                "Villain you control whenever a creature you control connives."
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


def compile_jocasta_automaton_avenger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Jocasta, Automaton Avenger's front:n2 and front:n3 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Jocasta, Automaton Avenger"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _JOCASTA_DAMAGE_TEXT, material_line_for)
            or not _node_matches(face.nodes[2], _JOCASTA_ATTACK_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt.commander",
            active_zone="battlefield",
            template_id="p2-sa-23-jocasta-commander-damage-v1",
            operation="p2_sa_23_jocasta_commander_damage",
            mechanics=(
                "p2-sa-23-jocasta-commander-combat-damage-counter",
                "cr-120-2-damage",
                "cr-903-3-commander",
            ),
            required_capabilities=JOCASTA_DAMAGE_CAPS,
            reason=(
                "Jocasta, Automaton Avenger requires putting a +1/+1 counter on Jocasta "
                "whenever your commander deals combat damage to a player."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="commander.attacks",
            active_zone="graveyard",
            template_id="p2-sa-23-jocasta-commander-attack-v1",
            operation="p2_sa_23_jocasta_commander_attack",
            mechanics=(
                "p2-sa-23-jocasta-graveyard-return-tapped-attacking",
                "cr-508-4-put-onto-battlefield-attacking",
                "cr-603-4-intervening-if",
                "cr-903-3-commander",
            ),
            required_capabilities=JOCASTA_ATTACK_CAPS,
            reason=(
                "Jocasta, Automaton Avenger requires an intervening-if graveyard trigger "
                "to optionally return tapped and attacking when you attack with your commander."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2, wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_kang_prime_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kang Prime's front:n2 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Kang Prime"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _KANG_PRIME_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter_or_attack",
            active_zone="battlefield",
            template_id="p2-sa-23-kang-prime-suspend-v1",
            operation="p2_sa_23_kang_prime_trigger",
            mechanics=(
                "p2-sa-23-kang-prime-exile-nonland-suspend",
                "cr-406-2-exile",
                "cr-702-62a-suspend",
            ),
            required_capabilities=KANG_PRIME_CAPS,
            reason=(
                "Kang Prime requires exiling cards from the top of your library until a "
                "nonland card is exiled, placing two time counters on it, and granting suspend "
                "if it doesn't already have suspend."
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


def compile_killmonger_ruthless_usurper_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Killmonger, Ruthless Usurper's front:n2 and front:n3 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Killmonger, Ruthless Usurper"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _KILLMONGER_ATTACK_TEXT, material_line_for)
            or not _node_matches(face.nodes[2], _KILLMONGER_DAMAGE_TEXT, material_line_for)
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
            template_id="p2-sa-23-killmonger-attack-v1",
            operation="p2_sa_23_killmonger_attack",
            mechanics=(
                "p2-sa-23-killmonger-attack-pump-defending-artifacts",
                "cr-508-5-defending-player",
                "cr-611-2c-locked-value",
            ),
            required_capabilities=KILLMONGER_ATTACK_CAPS,
            reason=(
                "Killmonger, Ruthless Usurper requires granting +1/+0 until end of turn "
                "for each artifact defending player controls when he attacks."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt.self",
            active_zone="battlefield",
            template_id="p2-sa-23-killmonger-combat-damage-v1",
            operation="p2_sa_23_killmonger_combat_damage",
            mechanics=(
                "p2-sa-23-killmonger-sac-artifact-treasure",
                "cr-111-10a-treasure-token",
                "cr-701-21a-sacrifice",
            ),
            required_capabilities=KILLMONGER_DAMAGE_CAPS,
            reason=(
                "Killmonger, Ruthless Usurper requires forcing the damaged player to "
                "sacrifice an artifact of their choice and creating a Treasure token."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2, wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Invisible Woman"}),
        compile_invisible_woman_faces,
        required_capabilities=INVISIBLE_WOMAN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Iron Man, Armored Avenger"}),
        compile_iron_man_armored_avenger_faces,
        required_capabilities=IRON_MAN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Iron Monger, Sadistic Tycoon"}),
        compile_iron_monger_sadistic_tycoon_faces,
        required_capabilities=IRON_MONGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Jocasta, Automaton Avenger"}),
        compile_jocasta_automaton_avenger_faces,
        required_capabilities=JOCASTA_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Kang Prime"}),
        compile_kang_prime_faces,
        required_capabilities=KANG_PRIME_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Killmonger, Ruthless Usurper"}),
        compile_killmonger_ruthless_usurper_faces,
        required_capabilities=KILLMONGER_ALL_CAPS,
    ),
)

__all__ = [
    "INVISIBLE_WOMAN_CAPABILITY",
    "INVISIBLE_WOMAN_CAPS",
    "IRON_MAN_CAPABILITY",
    "IRON_MAN_CAPS",
    "IRON_MONGER_CAPABILITY",
    "IRON_MONGER_CAPS",
    "JOCASTA_ALL_CAPS",
    "JOCASTA_ATTACK_CAPABILITY",
    "JOCASTA_ATTACK_CAPS",
    "JOCASTA_DAMAGE_CAPABILITY",
    "JOCASTA_DAMAGE_CAPS",
    "KANG_PRIME_CAPABILITY",
    "KANG_PRIME_CAPS",
    "KILLMONGER_ALL_CAPS",
    "KILLMONGER_ATTACK_CAPABILITY",
    "KILLMONGER_ATTACK_CAPS",
    "KILLMONGER_DAMAGE_CAPABILITY",
    "KILLMONGER_DAMAGE_CAPS",
    "P2_FACE_HANDLERS",
    "compile_invisible_woman_faces",
    "compile_iron_man_armored_avenger_faces",
    "compile_iron_monger_sadistic_tycoon_faces",
    "compile_jocasta_automaton_avenger_faces",
    "compile_kang_prime_faces",
    "compile_killmonger_ruthless_usurper_faces",
]
