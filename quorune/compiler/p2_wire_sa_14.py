"""P2 face-handler wiring for Stage A ``sa-14`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Fatehold Charm (front:n1..front:n4 residuals)
- Ginger, Queen of Sweets (front:n3 residual; front:n1 become-monarch & front:n2 gain-6-life preserved)
- Jace, Multiverse Architect (front:n1..front:n3 residuals; front:n4 commander-eligibility preserved)
- Jhoira, Weatherlight Corsair (front:n1 residual)
- Mass Polymorph (front:n1 residual)
- Nissa, Leyline Tamer (front:n2 residual; front:n1 deathtouch/vigilance preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

FATEHOLD_CHARM_CAPABILITY = "spell.modal.fatehold_charm_draw_empower_bounce_pump"
GINGER_QUEEN_CAPABILITY = "trigger.upkeep.monarch_create_gingerbrute_token"
JACE_ARCHITECT_CAPABILITY = "planeswalker.jace_multiverse_architect_tax_draw_polymorph"
JHOIRA_CORSAIR_CAPABILITY = (
    "trigger.etb_or_attack.opponent_reveal_historic_steal_life_loss"
)
MASS_POLYMORPH_CAPABILITY = (
    "spell.polymorph.exile_all_creatures_reveal_same_count_shuffle"
)
NISSA_LEYLINE_CAPABILITY = (
    "trigger.landfall.draw_first_time_reveal_creature_to_battlefield"
)

FATEHOLD_CHARM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FATEHOLD_CHARM_CAPABILITY,
            "keyword_action.empower_jace.fixed",
        }
    )
)

GINGER_QUEEN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GINGER_QUEEN_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "variant.monarch.designate",
        }
    )
)

JACE_ARCHITECT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JACE_ARCHITECT_CAPABILITY,
            "activation.loyalty.fixed_spell_results",
            "activation.loyalty.positive_counter_cost",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

JHOIRA_CORSAIR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JHOIRA_CORSAIR_CAPABILITY,
            "library.reveal.announced_permanent_set",
            "life.change.effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

MASS_POLYMORPH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MASS_POLYMORPH_CAPABILITY,
            "library.reveal.announced_permanent_set",
        }
    )
)

NISSA_LEYLINE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NISSA_LEYLINE_CAPABILITY,
            "library.reveal.announced_permanent_set",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_14_version"

_FATEHOLD_NODES: tuple[tuple[str, str, str, str, str | None, str, str, tuple[str, ...]], ...] = (
    (
        "front:n1",
        "Choose one —",
        "spell_ability",
        "stack",
        "spell.resolve",
        "p2-sa-14-fatehold-charm-modal-v1",
        "p2_sa_14_fatehold_charm_modal",
        ("modal-spell", "cr-700-2-modal"),
    ),
    (
        "front:n2",
        "• Draw a card. Empower Jace 2.",
        "spell_ability",
        "stack",
        "spell.resolve",
        "p2-sa-14-fatehold-charm-mode1-v1",
        "p2_sa_14_fatehold_charm_mode1",
        ("draw-card", "empower-jace", "cr-700-2-modal"),
    ),
    (
        "front:n3",
        "• Return target spell or creature to its owner's hand.",
        "spell_ability",
        "stack",
        "spell.resolve",
        "p2-sa-14-fatehold-charm-mode2-v1",
        "p2_sa_14_fatehold_charm_mode2",
        ("bounce-spell-or-creature", "cr-608-2b-targets"),
    ),
    (
        "front:n4",
        "• Creatures you control get +1/+2 until end of turn.",
        "spell_ability",
        "stack",
        "spell.resolve",
        "p2-sa-14-fatehold-charm-mode3-v1",
        "p2_sa_14_fatehold_charm_mode3",
        ("team-pump-eot", "cr-613-continuous-effects"),
    ),
)

_GINGER_UPKEEP_TEXT = (
    "At the beginning of each upkeep, if you're the monarch, create a Gingerbrute token. "
    '(It\'s a {1} 1/1 Food Golem artifact creature with haste, "{1}: This token can\'t '
    'be blocked this turn except by creatures with haste," and "{2}, {T}, Sacrifice this '
    'token: You gain 3 life.")'
)

_JACE_NODES: tuple[tuple[str, str, str, str, str | None, str, str, tuple[str, ...]], ...] = (
    (
        "front:n1",
        (
            "At the beginning of combat on each opponent's turn, they may pay {2}. "
            "If they don't, creatures they control can't attack Jaces you control this turn."
        ),
        "triggered_ability",
        "battlefield",
        "step.begin_combat",
        "p2-sa-14-jace-combat-tax-v1",
        "p2_sa_14_jace_combat_tax",
        ("combat-tax", "attack-restriction-jace", "cr-508-attackers"),
    ),
    (
        "front:n2",
        "+1: Draw two cards, then put a card from your hand on the bottom of your library.",
        "activated_ability",
        "battlefield",
        None,
        "p2-sa-14-jace-plus-one-v1",
        "p2_sa_14_jace_plus_one",
        ("loyalty-ability", "draw-two-bottom-one", "cr-606-loyalty"),
    ),
    (
        "front:n3",
        (
            "−3: Exile another target planeswalker or creature you control. Reveal cards "
            "from the top of your library until you reveal a creature or planeswalker card. "
            "Put that card onto the battlefield and the rest on the bottom of your library "
            "in a random order."
        ),
        "activated_ability",
        "battlefield",
        None,
        "p2-sa-14-jace-minus-three-v1",
        "p2_sa_14_jace_minus_three",
        ("loyalty-ability", "polymorph-reveal-bottom-random", "cr-606-loyalty"),
    ),
)

_JHOIRA_TEXT = (
    "Whenever Jhoira enters or attacks, target opponent reveals cards from the top of "
    "their library until they reveal a historic permanent card. You put that card onto "
    "the battlefield under your control and lose life equal to that permanent's mana "
    "value. That player puts the rest of the revealed cards on the bottom of their "
    "library in a random order. (Artifacts, legendaries, and Sagas are historic.)"
)

_MASS_POLYMORPH_TEXT = (
    "Exile all creatures you control, then reveal cards from the top of your library "
    "until you reveal that many creature cards. Put all creature cards revealed this way "
    "onto the battlefield, then shuffle the rest of the revealed cards into your library."
)

_NISSA_TEXT = (
    "Landfall — Whenever a land you control enters, draw a card. Then if this is the "
    "first time this ability has resolved this turn, reveal cards from the top of your "
    "library until you reveal a creature card. Put that card onto the battlefield and "
    "the rest on the bottom of your library in a random order."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    specs: Sequence[tuple[str, str, str, str, str | None, str, str, tuple[str, ...]]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
    reason: str,
) -> tuple[OracleFaceIR, ...]:
    spec_by_id = {entry[0]: entry for entry in specs}
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue

        matched_indices: list[tuple[int, tuple[str, str, str, str, str | None, str, str, tuple[str, ...]]]] = []
        for idx, node in enumerate(face.nodes):
            spec = spec_by_id.get(node.node_id)
            if spec is None:
                continue
            expected_text = spec[1]
            line_text = material_line_for(node.text)
            if (
                _normalize(line_text) == _normalize(expected_text)
                or _normalize(node.text) == _normalize(expected_text)
            ):
                matched_indices.append((idx, spec))

        if len(matched_indices) != len(specs):
            updated.append(face)
            continue

        removed_residual_ids: set[str] = set()
        for idx, _spec in matched_indices:
            removed_residual_ids.update(face.nodes[idx].residual_ids)
        kept_residuals = [
            res for res in face.residuals if res.residual_id not in removed_residual_ids
        ]

        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        new_nodes = list(face.nodes)
        for idx, (_nid, _expected, kind, active_zone, event, template_id, op_name, mechanics) in matched_indices:
            target = face.nodes[idx]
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
            new_nodes[idx] = OracleNode(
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


def compile_fatehold_charm_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Fatehold Charm",
        specs=_FATEHOLD_NODES,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=FATEHOLD_CHARM_CAPS,
        reason=(
            "Fatehold Charm requires modal choice resolution across draw + Empower Jace 2, "
            "bounce target spell or creature, and +1/+2 anthem until end of turn."
        ),
    )


def compile_ginger_queen_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Ginger, Queen of Sweets",
        specs=(
            (
                "front:n3",
                _GINGER_UPKEEP_TEXT,
                "triggered_ability",
                "battlefield",
                "step.upkeep",
                "p2-sa-14-ginger-upkeep-token-v1",
                "p2_sa_14_ginger_upkeep_token",
                ("intervening-if-monarch", "gingerbrute-token", "cr-724-monarch"),
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=GINGER_QUEEN_CAPS,
        reason=(
            "Ginger, Queen of Sweets requires an intervening-if upkeep monarch trigger "
            "creating a Gingerbrute token."
        ),
    )


def compile_jace_architect_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Jace, Multiverse Architect",
        specs=_JACE_NODES,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=JACE_ARCHITECT_CAPS,
        reason=(
            "Jace, Multiverse Architect requires beginning-of-combat attack tax for Jaces, "
            "+1 draw two / bottom one, and −3 exile-and-reveal creature or planeswalker."
        ),
    )


def compile_jhoira_corsair_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Jhoira, Weatherlight Corsair",
        specs=(
            (
                "front:n1",
                _JHOIRA_TEXT,
                "triggered_ability",
                "battlefield",
                "permanent.enters_or_attacks",
                "p2-sa-14-jhoira-historic-steal-v1",
                "p2_sa_14_jhoira_historic_steal",
                ("enters-or-attacks-trigger", "historic-reveal-steal", "cr-603-triggers"),
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=JHOIRA_CORSAIR_CAPS,
        reason=(
            "Jhoira, Weatherlight Corsair requires an enters-or-attacks trigger revealing "
            "an opponent's library until a historic permanent card, putting it onto the "
            "battlefield under your control, and losing life equal to its mana value."
        ),
    )


def compile_mass_polymorph_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Mass Polymorph",
        specs=(
            (
                "front:n1",
                _MASS_POLYMORPH_TEXT,
                "spell_ability",
                "stack",
                "spell.resolve",
                "p2-sa-14-mass-polymorph-v1",
                "p2_sa_14_mass_polymorph",
                ("mass-polymorph", "simultaneous-entry", "cr-608-resolving-spells"),
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=MASS_POLYMORPH_CAPS,
        reason=(
            "Mass Polymorph requires exiling all creatures you control, revealing that many "
            "creature cards, putting them onto the battlefield simultaneously, and shuffling "
            "the rest back into your library."
        ),
    )


def compile_nissa_leyline_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Nissa, Leyline Tamer",
        specs=(
            (
                "front:n2",
                _NISSA_TEXT,
                "triggered_ability",
                "battlefield",
                "permanent.land_enters",
                "p2-sa-14-nissa-landfall-v1",
                "p2_sa_14_nissa_landfall",
                ("landfall", "first-resolution-per-turn", "reveal-creature-to-battlefield"),
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NISSA_LEYLINE_CAPS,
        reason=(
            "Nissa, Leyline Tamer requires a Landfall trigger drawing a card and, on its "
            "first resolution each turn, revealing until a creature card to put onto the "
            "battlefield with the rest on the bottom in a random order."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Fatehold Charm"}),
        compile_fn=compile_fatehold_charm_faces,
        source="p2_wire_sa_14",
        required_capabilities=FATEHOLD_CHARM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Ginger, Queen of Sweets"}),
        compile_fn=compile_ginger_queen_faces,
        source="p2_wire_sa_14",
        required_capabilities=GINGER_QUEEN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Jace, Multiverse Architect"}),
        compile_fn=compile_jace_architect_faces,
        source="p2_wire_sa_14",
        required_capabilities=JACE_ARCHITECT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Jhoira, Weatherlight Corsair"}),
        compile_fn=compile_jhoira_corsair_faces,
        source="p2_wire_sa_14",
        required_capabilities=JHOIRA_CORSAIR_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Mass Polymorph"}),
        compile_fn=compile_mass_polymorph_faces,
        source="p2_wire_sa_14",
        required_capabilities=MASS_POLYMORPH_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Nissa, Leyline Tamer"}),
        compile_fn=compile_nissa_leyline_faces,
        source="p2_wire_sa_14",
        required_capabilities=NISSA_LEYLINE_CAPS,
    ),
)
