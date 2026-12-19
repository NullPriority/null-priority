"""P2 face-handler wiring for Stage A ``sa-18`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Lathiel, the Bounteous Dawn (front:n2 residual; front:n1 Lifelink preserved)
- Phyrexian Processor (front:n1, front:n2 residuals)
- Song of Freyalise (front:n1, front:n2 residuals)
- Age of Ultron (front:n2, front:n3 residuals; front:n1 Chapter I preserved)
- Ancestral Communion (front:n1 residual; front:n2 return-permanent preserved)
- Baron Strucker, HYDRA Overlord (front:n2 residual; front:n1 Villain cost modifier preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

LATHIEL_CAPABILITY = (
    "trigger.end_step.intervening_if_life_gained_distribute_counters"
)
PHYREXIAN_PROCESSOR_CAPABILITY = (
    "artifact.etb_pay_any_life_linked_token_factory"
)
SONG_OF_FREYALISE_CAPABILITY = (
    "saga.song_of_freyalise.mana_grant_and_chapter_iii_buff"
)
AGE_OF_ULTRON_CAPABILITY = (
    "saga.age_of_ultron.robot_villain_tokens_and_artifact_buff"
)
ANCESTRAL_COMMUNION_CAPABILITY = (
    "trigger.cast.while_control_commander_copy_spell"
)
BARON_STRUCKER_CAPABILITY = (
    "trigger.etb.other_villain_optional_connive_once_each_turn"
)

LATHIEL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LATHIEL_CAPABILITY,
            "damage.result.lifelink",
            "life.gain.fixed_public_scope",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

PHYREXIAN_PROCESSOR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PHYREXIAN_PROCESSOR_CAPABILITY,
            "token.creation.fixed_definition",
            "zone.change.destination_replacement",
        }
    )
)

SONG_OF_FREYALISE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SONG_OF_FREYALISE_CAPABILITY,
            "combat.attack.vigilance",
            "combat.damage.assignment.trample",
            "counter.producer.saga_lore",
            "permanent.indestructible.ordinary",
            "state_based.saga_final_chapter",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

AGE_OF_ULTRON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AGE_OF_ULTRON_CAPABILITY,
            "combat.damage.assignment.deathtouch",
            "counter.producer.saga_lore",
            "damage.result.deathtouch",
            "state_based.saga_final_chapter",
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

ANCESTRAL_COMMUNION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ANCESTRAL_COMMUNION_CAPABILITY,
            "stack.copy.additional_spell_copy",
            "stack.copy.cast_event_spell",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

BARON_STRUCKER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BARON_STRUCKER_CAPABILITY,
            "casting.cost.modifier.fixed_query",
            "hand.connive.fixed_count",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_18_version"

_LATHIEL_N2_TEXT = (
    "At the beginning of each end step, if you gained life this turn, "
    "distribute up to that many +1/+1 counters among any number of other "
    "target creatures."
)
_PROCESSOR_N1_TEXT = "As this artifact enters, pay any amount of life."
_PROCESSOR_N2_TEXT = (
    "{4}, {T}: Create an X/X black Phyrexian Minion creature token, "
    "where X is the life paid as this artifact entered."
)
_SONG_N1_TEXT = (
    'I, II — Until your next turn, creatures you control gain '
    '"{T}: Add one mana of any color."'
)
_SONG_N2_TEXT = (
    "III — Put a +1/+1 counter on each creature you control. "
    "Those creatures gain vigilance, trample, and indestructible until end of turn."
)
_ULTRON_N2_TEXT = (
    "II — For each opponent, you create a 2/2 colorless Robot Villain "
    "artifact creature token."
)
_ULTRON_N3_TEXT = (
    "III — Artifact creatures you control gain deathtouch until end of turn. "
    "Put a +1/+1 counter on each of them."
)
_COMMUNION_N1_TEXT = (
    "When you cast this spell while you control your commander, copy this spell. "
    "You may choose a new target for the copy."
)
_STRUCKER_N2_TEXT = (
    "Whenever another Villain you control enters, you may have it connive. "
    "Do this only once each turn. (Draw a card, then discard a card. "
    "If you discarded a nonland card, put a +1/+1 counter on that creature.)"
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    specs: Sequence[dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue

        node_by_id = {node.node_id: idx for idx, node in enumerate(face.nodes)}
        matched: list[tuple[int, OracleNode, dict[str, Any]]] = []
        for spec in specs:
            idx = node_by_id.get(spec["node_id"])
            if idx is None:
                continue
            target = face.nodes[idx]
            line_text = material_line_for(target.text)
            expected = spec["expected_text"]
            if _normalize(line_text) == _normalize(expected) or _normalize(target.text) == _normalize(expected):
                matched.append((idx, target, spec))

        if len(matched) != len(specs):
            updated.append(face)
            continue

        removed_residual_ids = {
            rid for _, target, _ in matched for rid in target.residual_ids
        }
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

        for idx, target, spec in matched:
            span = SourceSpan(target.span.start, target.span.end, target.span.line)
            text = face.oracle_text[span.start:span.end]
            blocked = (
                (
                    append_residual(
                        kept_residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason=spec["reason"],
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            new_nodes[idx] = OracleNode(
                node_id=target.node_id,
                kind=spec["kind"],
                text=text,
                span=span,
                active_zone=spec["active_zone"],
                event=spec["event"],
                event_condition=target.event_condition,
                lowerable=False,
                exact=not blocked,
                template_id=spec["template_id"],
                effects=({"op": spec["op_name"], _MARKER_FIELD: 1},),
                mechanics=spec["mechanics"],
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


def compile_lathiel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Lathiel, the Bounteous Dawn",
        specs=(
            {
                "node_id": "front:n2",
                "expected_text": _LATHIEL_N2_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "step.begin",
                "template_id": "p2-sa-18-lathiel-end-step-v1",
                "op_name": "p2_sa_18_lathiel_end_step",
                "mechanics": (
                    "intervening-if-life-gained",
                    "distribute-counters",
                    "cr-603-4-intervening-if",
                ),
                "reason": (
                    "Lathiel, the Bounteous Dawn requires an end-step intervening-if "
                    "life-gained trigger that distributes up to that many +1/+1 counters."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=LATHIEL_CAPS,
    )


def compile_phyrexian_processor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Phyrexian Processor",
        specs=(
            {
                "node_id": "front:n1",
                "expected_text": _PROCESSOR_N1_TEXT,
                "kind": "replacement_effect",
                "active_zone": "battlefield",
                "event": "replace",
                "template_id": "p2-sa-18-phyrexian-processor-etb-v1",
                "op_name": "p2_sa_18_phyrexian_processor_etb",
                "mechanics": (
                    "as-enters-pay-life",
                    "linked-ability",
                    "cr-614-replacement-effects",
                ),
                "reason": (
                    "Phyrexian Processor requires an as-enters replacement effect "
                    "paying any amount of life linked to its activated ability."
                ),
            },
            {
                "node_id": "front:n2",
                "expected_text": _PROCESSOR_N2_TEXT,
                "kind": "activated_ability",
                "active_zone": "battlefield",
                "event": "activate",
                "template_id": "p2-sa-18-phyrexian-processor-token-v1",
                "op_name": "p2_sa_18_phyrexian_processor_token",
                "mechanics": (
                    "linked-ability",
                    "variable-pt-token",
                    "cr-607-linked-abilities",
                ),
                "reason": (
                    "Phyrexian Processor requires an activated ability creating an X/X "
                    "black Phyrexian Minion token using the linked life paid."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=PHYREXIAN_PROCESSOR_CAPS,
    )


def compile_song_of_freyalise_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Song of Freyalise",
        specs=(
            {
                "node_id": "front:n1",
                "expected_text": _SONG_N1_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "saga.chapter.1_2",
                "template_id": "p2-sa-18-song-of-freyalise-i-ii-v1",
                "op_name": "p2_sa_18_song_of_freyalise_i_ii",
                "mechanics": (
                    "saga-chapter",
                    "mana-ability-grant",
                    "cr-714-sagas",
                ),
                "reason": (
                    "Song of Freyalise requires Saga chapters I and II granting "
                    "creatures you control a tap-for-any-color mana ability until your next turn."
                ),
            },
            {
                "node_id": "front:n2",
                "expected_text": _SONG_N2_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "saga.chapter.3",
                "template_id": "p2-sa-18-song-of-freyalise-iii-v1",
                "op_name": "p2_sa_18_song_of_freyalise_iii",
                "mechanics": (
                    "saga-chapter",
                    "team-counters-and-keywords",
                    "cr-714-sagas",
                ),
                "reason": (
                    "Song of Freyalise requires Saga chapter III putting a +1/+1 counter "
                    "on each creature you control and granting vigilance, trample, and indestructible."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SONG_OF_FREYALISE_CAPS,
    )


def compile_age_of_ultron_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Age of Ultron",
        specs=(
            {
                "node_id": "front:n2",
                "expected_text": _ULTRON_N2_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "saga.chapter.2",
                "template_id": "p2-sa-18-age-of-ultron-ii-v1",
                "op_name": "p2_sa_18_age_of_ultron_ii",
                "mechanics": (
                    "saga-chapter",
                    "per-opponent-token-creation",
                    "cr-714-sagas",
                ),
                "reason": (
                    "Age of Ultron requires Saga chapter II creating a 2/2 colorless "
                    "Robot Villain artifact creature token for each opponent."
                ),
            },
            {
                "node_id": "front:n3",
                "expected_text": _ULTRON_N3_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "saga.chapter.3",
                "template_id": "p2-sa-18-age-of-ultron-iii-v1",
                "op_name": "p2_sa_18_age_of_ultron_iii",
                "mechanics": (
                    "saga-chapter",
                    "artifact-creature-deathtouch-counter",
                    "cr-714-sagas",
                ),
                "reason": (
                    "Age of Ultron requires Saga chapter III granting deathtouch and "
                    "putting a +1/+1 counter on each artifact creature you control."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=AGE_OF_ULTRON_CAPS,
    )


def compile_ancestral_communion_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Ancestral Communion",
        specs=(
            {
                "node_id": "front:n1",
                "expected_text": _COMMUNION_N1_TEXT,
                "kind": "triggered_ability",
                "active_zone": "stack",
                "event": "spell.cast",
                "template_id": "p2-sa-18-ancestral-communion-copy-v1",
                "op_name": "p2_sa_18_ancestral_communion_copy",
                "mechanics": (
                    "cast-trigger",
                    "intervening-if-commander",
                    "copy-spell",
                ),
                "reason": (
                    "Ancestral Communion requires a cast trigger with intervening-if "
                    "commander control that copies the spell with an optional new target."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=ANCESTRAL_COMMUNION_CAPS,
    )


def compile_baron_strucker_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Baron Strucker, HYDRA Overlord",
        specs=(
            {
                "node_id": "front:n2",
                "expected_text": _STRUCKER_N2_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "permanent.enter",
                "template_id": "p2-sa-18-baron-strucker-connive-v1",
                "op_name": "p2_sa_18_baron_strucker_connive",
                "mechanics": (
                    "other-subtype-etb",
                    "optional-connive",
                    "once-each-turn",
                ),
                "reason": (
                    "Baron Strucker, HYDRA Overlord requires an ETB trigger for another "
                    "Villain you control with optional connive usable once each turn."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=BARON_STRUCKER_CAPS,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Lathiel, the Bounteous Dawn"}),
        compile_fn=compile_lathiel_faces,
        source="p2_wire_sa_18",
        required_capabilities=LATHIEL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Phyrexian Processor"}),
        compile_fn=compile_phyrexian_processor_faces,
        source="p2_wire_sa_18",
        required_capabilities=PHYREXIAN_PROCESSOR_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Song of Freyalise"}),
        compile_fn=compile_song_of_freyalise_faces,
        source="p2_wire_sa_18",
        required_capabilities=SONG_OF_FREYALISE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Age of Ultron"}),
        compile_fn=compile_age_of_ultron_faces,
        source="p2_wire_sa_18",
        required_capabilities=AGE_OF_ULTRON_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Ancestral Communion"}),
        compile_fn=compile_ancestral_communion_faces,
        source="p2_wire_sa_18",
        required_capabilities=ANCESTRAL_COMMUNION_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Baron Strucker, HYDRA Overlord"}),
        compile_fn=compile_baron_strucker_faces,
        source="p2_wire_sa_18",
        required_capabilities=BARON_STRUCKER_CAPS,
    ),
)
