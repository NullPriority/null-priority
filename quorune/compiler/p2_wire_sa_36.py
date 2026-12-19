"""P2 face-handler wiring for Stage A ``sa-36`` (6 newest Commander precon cards).

Preserves every already-exact face and node untouched:
- Renegade Bull: ``front:n3`` wired; ``front:n1`` Trample and ``front:n2`` spell-cast pump preserved.
- Rootha, Mastering the Moment: ``front:n1`` wired.
- Spirit of Resilience: ``front:n1`` wired.
- Stensian Sanguinist // Exsanguinate: ``Stensian Sanguinist:n1`` and ``Exsanguinate:n1`` wired.
- Striding Shotcaller // Run the Play: ``Run the Play:n1`` wired; ``Striding Shotcaller`` face already exact (NO handler registered).
- Tanazir Quandrix: ``front:n3`` wired; ``front:n1`` Flying/trample and ``front:n2`` ETB counter doubling preserved.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

RENEGADE_BULL_ATTACK_CAPABILITY = (
    "trigger.attack.exile_graveyard_instant_sorcery_copy_free_cast"
)
ROOTHA_COMBAT_TOKEN_CAPABILITY = (
    "trigger.begin_combat.if_cast_instant_sorcery_create_x_elemental"
)
SPIRIT_OF_RESILIENCE_CAPABILITY = (
    "trigger.leave_graveyard.counter_optional_copy_artifact_or_creature"
)
STENSIAN_SANGUINIST_CAPABILITY = (
    "trigger.attack.target_deathtouch_delayed_combat_damage_prepare"
)
EXSANGUINATE_CAPABILITY = (
    "spell.each_opponent_loses_x_life_gain_life_lost"
)
RUN_THE_PLAY_CAPABILITY = (
    "spell.up_to_x_targets_counter_flying_draw"
)
TANAZIR_QUANDRIX_ATTACK_CAPABILITY = (
    "trigger.attack.may_set_other_creatures_base_pt_to_source"
)

RENEGADE_BULL_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RENEGADE_BULL_ATTACK_CAPABILITY,
            "copy.card.retained_snapshot",
            "target.revalidate_resolution",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

ROOTHA_COMBAT_TOKEN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ROOTHA_COMBAT_TOKEN_CAPABILITY,
            "combat.attack.haste",
            "combat.block.flying",
            "quantity_expression.cast_spell_mana_value",
            "trigger.placement.apnap",
        }
    )
)

SPIRIT_OF_RESILIENCE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SPIRIT_OF_RESILIENCE_CAPABILITY,
            "copy.card.retained_snapshot",
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

STENSIAN_SANGUINIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STENSIAN_SANGUINIST_CAPABILITY,
            "card.preparation.source_result",
            "combat.damage.assignment.deathtouch",
            "target.revalidate_resolution",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)

EXSANGUINATE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXSANGUINATE_CAPABILITY,
            "life.change.effect",
            "quantity_expression.scalar_effect_amount",
        }
    )
)

RUN_THE_PLAY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RUN_THE_PLAY_CAPABILITY,
            "combat.block.flying",
            "counter.producer.fixed_effect",
            "target.revalidate_resolution",
            "zone.draw.library_to_hand",
        }
    )
)

TANAZIR_QUANDRIX_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TANAZIR_QUANDRIX_ATTACK_CAPABILITY,
            "continuous.resolution.derived_base_power_toughness",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_36_version"

_RENEGADE_BULL_ATTACK_TEXT = (
    "Whenever this creature attacks, exile up to one target instant or sorcery "
    "card from your graveyard and copy it. You may cast the copy without paying its mana cost."
)
_ROOTHA_COMBAT_TEXT = (
    "At the beginning of combat on your turn, if you've cast an instant or sorcery spell "
    "this turn, create an X/X blue and red Elemental creature token with flying and haste, "
    "where X is the greatest mana value among instant and sorcery spells you've cast this turn."
)
_SPIRIT_OF_RESILIENCE_TEXT = (
    "Whenever one or more cards leave your graveyard, put a +1/+1 counter on this creature, "
    "then you may have this creature become a copy of an artifact or creature card from among "
    "those cards until end of turn."
)
_STENSIAN_SANGUINIST_TEXT = (
    "Whenever you attack, target creature gains deathtouch until end of turn. Whenever that "
    "creature deals combat damage to a player this combat, this creature becomes prepared. "
    "(While it's prepared, you may cast a copy of its spell. Doing so unprepares it.)"
)
_EXSANGUINATE_TEXT = (
    "Each opponent loses X life. You gain life equal to the life lost this way."
)
_RUN_THE_PLAY_TEXT = (
    "Put a +1/+1 counter on each of up to X target creatures. Those creatures gain flying "
    "until end of turn. Draw a card."
)
_TANAZIR_QUANDRIX_ATTACK_TEXT = (
    "Whenever Tanazir Quandrix attacks, you may have the base power and toughness of other "
    "creatures you control become equal to Tanazir Quandrix's power and toughness until end of turn."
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


def compile_renegade_bull_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Renegade Bull",
        node_id="front:n3",
        expected_text=_RENEGADE_BULL_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=RENEGADE_BULL_ATTACK_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-36-renegade-bull-attack-copy-free-cast-v1",
        op_name="p2_sa_36_renegade_bull_attack_copy_free_cast",
        mechanics=("exile-graveyard-copy", "free-cast", "cr-707-12-copy-card"),
        reason=(
            "Renegade Bull requires an attack trigger that exiles up to one target "
            "instant or sorcery card from your graveyard, copies it, and optionally "
            "casts the copy without paying its mana cost."
        ),
    )


def compile_rootha_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Rootha, Mastering the Moment",
        node_id="front:n1",
        expected_text=_ROOTHA_COMBAT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=ROOTHA_COMBAT_TOKEN_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        template_id="p2-sa-36-rootha-combat-elemental-token-v1",
        op_name="p2_sa_36_rootha_combat_elemental_token",
        mechanics=("intervening-if", "greatest-mana-value", "create-x-elemental-token"),
        reason=(
            "Rootha, Mastering the Moment requires a beginning-of-combat intervening-if "
            "trigger creating an X/X blue and red Elemental token with flying and haste."
        ),
    )


def compile_spirit_of_resilience_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Spirit of Resilience",
        node_id="front:n1",
        expected_text=_SPIRIT_OF_RESILIENCE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SPIRIT_OF_RESILIENCE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="card.leave_graveyard",
        template_id="p2-sa-36-spirit-of-resilience-leave-gy-copy-v1",
        op_name="p2_sa_36_spirit_of_resilience_leave_gy_copy",
        mechanics=("leave-graveyard-batch", "plus1-counter", "optional-copy-until-eot"),
        reason=(
            "Spirit of Resilience requires a batched leave-graveyard trigger that adds "
            "a +1/+1 counter and optionally copies an artifact or creature card from among "
            "those cards until end of turn."
        ),
    )


def compile_stensian_sanguinist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Stensian Sanguinist",
        node_id="Stensian Sanguinist:n1",
        expected_text=_STENSIAN_SANGUINIST_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=STENSIAN_SANGUINIST_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-36-stensian-sanguinist-attack-prepare-v1",
        op_name="p2_sa_36_stensian_sanguinist_attack_prepare",
        mechanics=("attack-deathtouch", "delayed-combat-damage-trigger", "prepare"),
        reason=(
            "Stensian Sanguinist requires an attack trigger granting deathtouch until "
            "end of turn and creating a delayed combat-damage trigger that prepares it."
        ),
    )


def compile_exsanguinate_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Exsanguinate",
        node_id="Exsanguinate:n1",
        expected_text=_EXSANGUINATE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=EXSANGUINATE_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-36-exsanguinate-x-drain-v1",
        op_name="p2_sa_36_exsanguinate_x_drain",
        mechanics=("x-spell", "each-opponent-lose-life", "gain-life-lost"),
        reason=(
            "Exsanguinate requires a spell effect causing each opponent to lose X life "
            "and its controller to gain life equal to the total life lost this way."
        ),
    )


def compile_run_the_play_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Run the Play",
        node_id="Run the Play:n1",
        expected_text=_RUN_THE_PLAY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=RUN_THE_PLAY_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-36-run-the-play-up-to-x-v1",
        op_name="p2_sa_36_run_the_play_up_to_x",
        mechanics=("up-to-x-targets", "plus1-counter", "grant-flying-eot", "draw-one"),
        reason=(
            "Run the Play requires a spell effect putting a +1/+1 counter on each of up "
            "to X target creatures, granting them flying until end of turn, and drawing a card."
        ),
    )


def compile_tanazir_quandrix_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Tanazir Quandrix",
        node_id="front:n3",
        expected_text=_TANAZIR_QUANDRIX_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=TANAZIR_QUANDRIX_ATTACK_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-36-tanazir-attack-base-pt-v1",
        op_name="p2_sa_36_tanazir_attack_base_pt",
        mechanics=("attack-trigger", "layer-7b-base-pt", "snapshot-actual-pt"),
        reason=(
            "Tanazir Quandrix requires an attack trigger that optionally sets the base "
            "power and toughness of other controlled creatures to its current power and "
            "toughness until end of turn."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Renegade Bull"}),
        compile_fn=compile_renegade_bull_faces,
        source="p2_wire_sa_36",
        required_capabilities=RENEGADE_BULL_ATTACK_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Rootha, Mastering the Moment"}),
        compile_fn=compile_rootha_faces,
        source="p2_wire_sa_36",
        required_capabilities=ROOTHA_COMBAT_TOKEN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Spirit of Resilience"}),
        compile_fn=compile_spirit_of_resilience_faces,
        source="p2_wire_sa_36",
        required_capabilities=SPIRIT_OF_RESILIENCE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Stensian Sanguinist"}),
        compile_fn=compile_stensian_sanguinist_faces,
        source="p2_wire_sa_36",
        required_capabilities=STENSIAN_SANGUINIST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Exsanguinate"}),
        compile_fn=compile_exsanguinate_faces,
        source="p2_wire_sa_36",
        required_capabilities=EXSANGUINATE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Run the Play"}),
        compile_fn=compile_run_the_play_faces,
        source="p2_wire_sa_36",
        required_capabilities=RUN_THE_PLAY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tanazir Quandrix"}),
        compile_fn=compile_tanazir_quandrix_faces,
        source="p2_wire_sa_36",
        required_capabilities=TANAZIR_QUANDRIX_ATTACK_CAPS,
    ),
)
