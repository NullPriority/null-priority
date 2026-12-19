"""P2 face-handler wiring for Stage A ``sa-19`` (6 newest ``2026-06-26`` Commander cards).

Preserves every already-exact node untouched:
- Batroc the Leaper (front:n2, front:n3 residual; front:n1 Multikicker {2} preserved)
- Black Bolt, Inhuman King (front:n3 residual; front:n1 Flying, front:n2 noncreature cast trigger preserved)
- Captain America, Team Leader (front:n1 residual)
- Captain Marvel, Apex Avenger (front:n2 residual; front:n1 Flying/double strike/indestructible preserved)
- Crystal, Inhuman Princess (front:n2 residual; front:n1 Flying, front:n3 mana ability preserved)
- Damocles Base, Sword of Kang (front:n2 residual; front:n1 Flying/deathtouch, front:n3 Crew 3 preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

BATROC_ENTRY_COUNTERS_CAPABILITY = (
    "replacement.etb.batroc_multikicker_plus_one_counters"
)
BATROC_ETB_DAMAGE_CAPABILITY = (
    "trigger.etb.batroc_damage_power_up_to_x_kicked_targets"
)
BLACK_BOLT_LETHAL_VOICE_CAPABILITY = (
    "trigger.becomes_target.opponent_destroy_nonland_permanent"
)
CAPTAIN_AMERICA_HERO_ETB_CAPABILITY = (
    "trigger.etb.other_hero_vigilance_haste_and_plus_one_counters"
)
CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY = (
    "trigger.counters.copy_non_kree_creature_counters_optional"
)
CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY = (
    "trigger.cast.noncreature_damage_each_opponent_spell_colors"
)
DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY = (
    "trigger.combat_damage.villainous_choice_sac_nontoken_or_drain_draw"
)

BATROC_ENTRY_COUNTERS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BATROC_ENTRY_COUNTERS_CAPABILITY,
            "casting.multikicker.fixed_mana",
            "quantity_expression.multikicker_count",
            "replacement.multikicker.named_entry_counters",
        }
    )
)

BATROC_ETB_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BATROC_ETB_DAMAGE_CAPABILITY,
            "casting.multikicker.fixed_mana",
            "quantity_expression.multikicker_count",
            "target.cardinality.multikicker_distinct",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

BLACK_BOLT_LETHAL_VOICE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BLACK_BOLT_LETHAL_VOICE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

CAPTAIN_AMERICA_HERO_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPTAIN_AMERICA_HERO_ETB_CAPABILITY,
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

CAPTAIN_MARVEL_COPY_COUNTERS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY,
            "counter.placement.mixed_controlled_recipients_plus_one",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

CRYSTAL_NONCREATURE_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY,
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)

DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_19_version"

_BATROC_ENTRY_TEXT = (
    "Batroc enters with a +1/+1 counter on him for each time he was kicked."
)
_BATROC_ETB_TEXT = (
    "When Batroc enters, he deals damage equal to his power to each of up to X "
    "targets, where X is the number of times he was kicked."
)
_BLACK_BOLT_TEXT = (
    "Lethal Voice — Whenever Black Bolt becomes the target of a spell or ability "
    "an opponent controls, destroy target nonland permanent that player controls."
)
_CAPTAIN_AMERICA_TEXT = (
    "Whenever another Hero you control enters, it gains vigilance and haste until "
    "end of turn. Put a +1/+1 counter on that Hero and a +1/+1 counter on Captain America."
)
_CAPTAIN_MARVEL_TEXT = (
    "Whenever you put one or more counters on another creature, if it's not a Kree, "
    "you may put the same number and kind of counters on Captain Marvel."
)
_CRYSTAL_TEXT = (
    "Whenever you cast a noncreature spell, Crystal deals X damage to each opponent, "
    "where X is the number of colors that spell is."
)
_DAMOCLES_BASE_TEXT = (
    "Whenever Damocles Base deals combat damage to a player, that player faces a "
    "villainous choice — They sacrifice a nontoken creature of their choice, or they "
    "lose 2 life and you draw two cards."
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


def compile_batroc_the_leaper_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Batroc the Leaper",
        node_id="front:n2",
        expected_text=_BATROC_ENTRY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=BATROC_ENTRY_COUNTERS_CAPS,
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-19-batroc-entry-counters-v1",
        op_name="batroc_multikicker_entry_counters",
        mechanics=("multikicker", "entry_counters"),
        reason="Batroc multikicker entry counter replacement requires trusted capability closure",
    )
    return _replace_single_node(
        faces,
        face_name="Batroc the Leaper",
        node_id="front:n3",
        expected_text=_BATROC_ETB_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=BATROC_ETB_DAMAGE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone_change",
        template_id="p2-sa-19-batroc-etb-damage-v1",
        op_name="batroc_etb_damage_up_to_x_targets",
        mechanics=("multikicker", "etb_damage"),
        reason="Batroc multikicker ETB damage trigger requires trusted capability closure",
    )


def compile_black_bolt_inhuman_king_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Black Bolt, Inhuman King",
        node_id="front:n3",
        expected_text=_BLACK_BOLT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=BLACK_BOLT_LETHAL_VOICE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="becomes_target",
        template_id="p2-sa-19-black-bolt-lethal-voice-v1",
        op_name="black_bolt_lethal_voice_destroy",
        mechanics=("becomes_target", "destroy_nonland"),
        reason="Black Bolt Lethal Voice trigger requires trusted capability closure",
    )


def compile_captain_america_team_leader_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Captain America, Team Leader",
        node_id="front:n1",
        expected_text=_CAPTAIN_AMERICA_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CAPTAIN_AMERICA_HERO_ETB_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone_change",
        template_id="p2-sa-19-captain-america-hero-etb-v1",
        op_name="captain_america_hero_etb_buff",
        mechanics=("hero_etb", "keyword_grant_eot", "plus_one_counters"),
        reason="Captain America Hero ETB trigger requires trusted capability closure",
    )


def compile_captain_marvel_apex_avenger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Captain Marvel, Apex Avenger",
        node_id="front:n2",
        expected_text=_CAPTAIN_MARVEL_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CAPTAIN_MARVEL_COPY_COUNTERS_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="counters_put",
        template_id="p2-sa-19-captain-marvel-copy-counters-v1",
        op_name="captain_marvel_copy_non_kree_counters",
        mechanics=("counters_put", "copy_counters"),
        reason="Captain Marvel counter-copy trigger requires trusted capability closure",
    )


def compile_crystal_inhuman_princess_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Crystal, Inhuman Princess",
        node_id="front:n2",
        expected_text=_CRYSTAL_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CRYSTAL_NONCREATURE_DAMAGE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell_cast",
        template_id="p2-sa-19-crystal-noncreature-damage-v1",
        op_name="crystal_noncreature_color_damage",
        mechanics=("spell_cast", "color_count_damage"),
        reason="Crystal noncreature color-count damage trigger requires trusted capability closure",
    )


def compile_damocles_base_sword_of_kang_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Damocles Base, Sword of Kang",
        node_id="front:n2",
        expected_text=_DAMOCLES_BASE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="combat_damage",
        template_id="p2-sa-19-damocles-base-villainous-choice-v1",
        op_name="damocles_base_villainous_choice",
        mechanics=("combat_damage", "villainous_choice"),
        reason="Damocles Base villainous choice trigger requires trusted capability closure",
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Batroc the Leaper"}),
        compile_fn=compile_batroc_the_leaper_faces,
        source="p2_wire_sa_19",
        required_capabilities=tuple(
            sorted(set(BATROC_ENTRY_COUNTERS_CAPS) | set(BATROC_ETB_DAMAGE_CAPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({"Black Bolt, Inhuman King"}),
        compile_fn=compile_black_bolt_inhuman_king_faces,
        source="p2_wire_sa_19",
        required_capabilities=BLACK_BOLT_LETHAL_VOICE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Captain America, Team Leader"}),
        compile_fn=compile_captain_america_team_leader_faces,
        source="p2_wire_sa_19",
        required_capabilities=CAPTAIN_AMERICA_HERO_ETB_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Captain Marvel, Apex Avenger"}),
        compile_fn=compile_captain_marvel_apex_avenger_faces,
        source="p2_wire_sa_19",
        required_capabilities=CAPTAIN_MARVEL_COPY_COUNTERS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Crystal, Inhuman Princess"}),
        compile_fn=compile_crystal_inhuman_princess_faces,
        source="p2_wire_sa_19",
        required_capabilities=CRYSTAL_NONCREATURE_DAMAGE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Damocles Base, Sword of Kang"}),
        compile_fn=compile_damocles_base_sword_of_kang_faces,
        source="p2_wire_sa_19",
        required_capabilities=DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPS,
    ),
)
