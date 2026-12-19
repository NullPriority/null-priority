"""P2 face-handler wiring for Stage A ``sa-30`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- ``W'Kabi, Shield of the Nation`` (``front:n2`` wired; ``front:n1`` Vigilance preserved)
- ``War Machine, Avenging Arsenal`` (``front:n2`` wired; ``front:n1`` Flying preserved)
- ``West Coast Expansion`` (``front:n1`` wired)
- ``Willie Lumpkin, Postman`` (``front:n2`` wired; ``front:n1`` unblockable preserved)
- ``Conspicuous Snoop`` (``front:n3`` wired; ``front:n1`` reveal top and ``front:n2`` cast Goblin preserved)
- ``Den of the Bugbear`` (``front:n3`` wired; ``front:n1`` enters-tapped and ``front:n2`` ``{T}: Add {R}`` preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

WKABI_CAPABILITY = "trigger.attack_with_commander.artifact_mv4_rhino_token"
WAR_MACHINE_CAPABILITY = "trigger.attack.modified_creatures_gain_double_strike"
WEST_COAST_EXPANSION_CAPABILITY = "spell.draw_x.if_x_ge_5_free_cast_hero_from_hand"
WILLIE_LUMPKIN_CAPABILITY = (
    "trigger.combat_damage_opponent.draw_and_may_draw_for_attack_lock"
)
CONSPICUOUS_SNOOP_CAPABILITY = (
    "static.library_top_goblin_grants_activated_abilities"
)
DEN_OF_THE_BUGBEAR_CAPABILITY = (
    "activated.animate_land_goblin_attack_token_tapped_attacking"
)

WKABI_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WKABI_CAPABILITY,
            "combat.damage.assignment.trample",
            "format.commander.designated_construction",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

WAR_MACHINE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WAR_MACHINE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

WEST_COAST_EXPANSION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WEST_COAST_EXPANSION_CAPABILITY,
            "casting.alternative_cost.conditional_zero_mana",
        }
    )
)

WILLIE_LUMPKIN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WILLIE_LUMPKIN_CAPABILITY,
            "actions.restriction.static_player",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

CONSPICUOUS_SNOOP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONSPICUOUS_SNOOP_CAPABILITY,
            "static.library_top.cast_power4_creature_haste_eot",
        }
    )
)

DEN_OF_THE_BUGBEAR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DEN_OF_THE_BUGBEAR_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_30_version"

_WKABI_TEXT = (
    "Whenever you attack with your commander, if you control an artifact with "
    "mana value 4 or greater, create a 4/4 green Rhino creature token with trample."
)
_WAR_MACHINE_TEXT = (
    "Whenever War Machine attacks, attacking modified creatures you control gain "
    "double strike until end of turn. (Equipment, Auras you control, and counters "
    "are modifications.)"
)
_WEST_COAST_EXPANSION_TEXT = (
    "Draw X cards. If X is 5 or more, you may cast a Hero spell from your hand "
    "without paying its mana cost."
)
_WILLIE_LUMPKIN_TEXT = (
    "Whenever Willie Lumpkin deals combat damage to an opponent, you draw a card "
    "and that player may draw a card. If they do, that player can't attack you or "
    "permanents you control during their next turn."
)
_CONSPICUOUS_SNOOP_TEXT = (
    "As long as the top card of your library is a Goblin card, this creature has "
    "all activated abilities of that card."
)
_DEN_OF_THE_BUGBEAR_TEXT = (
    '{3}{R}: Until end of turn, this land becomes a 3/2 red Goblin creature with '
    '"Whenever this creature attacks, create a 1/1 red Goblin creature token that\'s '
    'tapped and attacking." It\'s still a land.'
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    node_id: str,
    expected_text: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    op_name: str,
    mechanics: tuple[str, ...],
    reason: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        target_idx = next(
            (idx for idx, node in enumerate(face.nodes) if node.node_id == node_id),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        target = face.nodes[target_idx]
        line_text = material_line_for(target.text)
        if (
            _normalize(line_text) != _normalize(expected_text)
            and _normalize(target.text) != _normalize(expected_text)
        ):
            updated.append(face)
            continue

        target_residuals = set(target.residual_ids)
        kept_residuals = [
            res for res in face.residuals if res.residual_id not in target_residuals
        ]
        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target.span.start, target.span.end, target.span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    kept_residuals,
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
        new_node = OracleNode(
            node_id=target.node_id,
            kind=kind,
            text=text,
            span=span,
            active_zone=active_zone,
            event=event,
            event_condition=target.event_condition,
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=({"op": op_name, _MARKER_FIELD: 1},),
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        new_nodes = list(face.nodes)
        new_nodes[target_idx] = new_node
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_wkabi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="W'Kabi, Shield of the Nation",
        node_id="front:n2",
        expected_text=_WKABI_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=WKABI_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-30-wkabi-commander-rhino-v1",
        op_name="p2_sa_30_wkabi_commander_rhino",
        mechanics=("intervening-if", "commander-attack", "token-trample"),
        reason=(
            "W'Kabi, Shield of the Nation requires an intervening-if commander attack "
            "trigger checking for an artifact with mana value 4 or greater and creating "
            "a 4/4 green Rhino creature token with trample."
        ),
    )


def compile_war_machine_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="War Machine, Avenging Arsenal",
        node_id="front:n2",
        expected_text=_WAR_MACHINE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=WAR_MACHINE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-30-war-machine-modified-double-strike-v1",
        op_name="p2_sa_30_war_machine_modified_double_strike",
        mechanics=("attack-trigger", "modified-creatures", "grant-double-strike"),
        reason=(
            "War Machine, Avenging Arsenal requires an attack trigger granting double "
            "strike until end of turn to attacking modified creatures you control."
        ),
    )


def compile_west_coast_expansion_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="West Coast Expansion",
        node_id="front:n1",
        expected_text=_WEST_COAST_EXPANSION_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=WEST_COAST_EXPANSION_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-30-west-coast-expansion-v1",
        op_name="p2_sa_30_west_coast_expansion",
        mechanics=("draw-x", "conditional-free-cast", "hero-subtype"),
        reason=(
            "West Coast Expansion requires a spell drawing X cards and conditionally "
            "allowing a Hero spell to be cast from hand without paying its mana cost when X >= 5."
        ),
    )


def compile_willie_lumpkin_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Willie Lumpkin, Postman",
        node_id="front:n2",
        expected_text=_WILLIE_LUMPKIN_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=WILLIE_LUMPKIN_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        template_id="p2-sa-30-willie-lumpkin-draw-lock-v1",
        op_name="p2_sa_30_willie_lumpkin_draw_lock",
        mechanics=("combat-damage-trigger", "optional-opponent-draw", "attack-restriction"),
        reason=(
            "Willie Lumpkin, Postman requires a combat-damage-to-opponent trigger that "
            "draws a card, offers the damaged player a draw, and locks them from attacking "
            "you or your permanents during their next turn if they draw."
        ),
    )


def compile_conspicuous_snoop_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Conspicuous Snoop",
        node_id="front:n3",
        expected_text=_CONSPICUOUS_SNOOP_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CONSPICUOUS_SNOOP_CAPS,
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-30-conspicuous-snoop-grant-activated-v1",
        op_name="p2_sa_30_conspicuous_snoop_grant_activated",
        mechanics=("static-library-top", "grant-activated-abilities", "cr-613-1f"),
        reason=(
            "Conspicuous Snoop requires a continuous static ability granting all "
            "activated abilities of a Goblin card on top of its controller's library."
        ),
    )


def compile_den_of_the_bugbear_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Den of the Bugbear",
        node_id="front:n3",
        expected_text=_DEN_OF_THE_BUGBEAR_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=DEN_OF_THE_BUGBEAR_CAPS,
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-30-den-of-the-bugbear-animate-v1",
        op_name="p2_sa_30_den_of_the_bugbear_animate",
        mechanics=("animate-land", "grant-attack-trigger", "token-tapped-attacking"),
        reason=(
            "Den of the Bugbear requires an activated animation ability turning it into "
            "a 3/2 red Goblin creature (still a land) with a stacking attack trigger "
            "that creates a 1/1 red Goblin token tapped and attacking."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"W'Kabi, Shield of the Nation"}),
        compile_fn=compile_wkabi_faces,
        source="p2_wire_sa_30",
        required_capabilities=WKABI_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"War Machine, Avenging Arsenal"}),
        compile_fn=compile_war_machine_faces,
        source="p2_wire_sa_30",
        required_capabilities=WAR_MACHINE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"West Coast Expansion"}),
        compile_fn=compile_west_coast_expansion_faces,
        source="p2_wire_sa_30",
        required_capabilities=WEST_COAST_EXPANSION_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Willie Lumpkin, Postman"}),
        compile_fn=compile_willie_lumpkin_faces,
        source="p2_wire_sa_30",
        required_capabilities=WILLIE_LUMPKIN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Conspicuous Snoop"}),
        compile_fn=compile_conspicuous_snoop_faces,
        source="p2_wire_sa_30",
        required_capabilities=CONSPICUOUS_SNOOP_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Den of the Bugbear"}),
        compile_fn=compile_den_of_the_bugbear_faces,
        source="p2_wire_sa_30",
        required_capabilities=DEN_OF_THE_BUGBEAR_CAPS,
    ),
)
