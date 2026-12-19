"""P2 face-handler wiring for Stage A ``sa-35`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Lorehold Archivist (front:n2 residual wired; Lorehold Archivist:n1 First strike preserved)
- Restore Relic (Restore Relic:n1 residual wired)
- Muddle, the Ever-Changing (front:n1 residual wired)
- Nev, the Practical Dean (front:n2 residual wired; front:n1 trample static preserved)
- Prismari Pianist (front:n1 residual wired)
- Quintorius, Loremaster (front:n2 and front:n3 residuals wired; front:n1 Vigilance preserved)
- Mana Bloom (already 100% exact in oracle_ir; NO handler registered)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

LOREHOLD_ARCHIVIST_CAPABILITY = "trigger.upkeep.if_gy_artifact_or_creature_3_become_prepared"
RESTORE_RELIC_CAPABILITY = "spell.graveyard.exile_artifact_or_creature_token_copy"
MUDDLE_CAPABILITY = "trigger.spell_cast.become_copy_nonlegendary_with_myriad"
NEV_CAPABILITY = "trigger.first_x_spell_cast.put_x_plus1_counters"
PRISMARI_PIANIST_CAPABILITY = "trigger.spell_cast.elemental_token_scaled_mv5"
QUINTORIUS_END_STEP_CAPABILITY = "trigger.end_step.exile_gy_noncreature_nonland_create_spirit"
QUINTORIUS_ACTIVATED_CAPABILITY = "activated.linked_exile_free_cast_library_bottom"

LOREHOLD_ARCHIVIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LOREHOLD_ARCHIVIST_CAPABILITY,
            "trigger.condition.fixed_public_state",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

RESTORE_RELIC_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RESTORE_RELIC_CAPABILITY,
            "card.exile.public_graveyard_token_copy",
        }
    )
)

MUDDLE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MUDDLE_CAPABILITY,
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "token.copy.optional_controlled_set",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

NEV_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NEV_CAPABILITY,
            "counter.producer.dynamic_self_entry",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

PRISMARI_PIANIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PRISMARI_PIANIST_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

QUINTORIUS_END_STEP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            QUINTORIUS_END_STEP_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

QUINTORIUS_ACTIVATED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            QUINTORIUS_ACTIVATED_CAPABILITY,
            "activation.selected_zone_change.fixed",
            "zone.library_bottom.resolving_spell",
        }
    )
)

QUINTORIUS_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(QUINTORIUS_END_STEP_CAPS) | set(QUINTORIUS_ACTIVATED_CAPS))
)

_MARKER_FIELD = "p2_sa_35_version"

_LOREHOLD_ARCHIVIST_TEXT = (
    "At the beginning of your upkeep, if there are three or more artifact and/or "
    "creature cards in your graveyard, this creature becomes prepared. "
    "(While it's prepared, you may cast a copy of its spell. Doing so unprepares it.)"
)
_RESTORE_RELIC_TEXT = (
    "Exile target artifact or creature card from your graveyard. "
    "Create a token that's a copy of it."
)
_MUDDLE_TEXT = (
    "Whenever you cast an instant or sorcery spell, Muddle becomes a copy of up to "
    "one target nonlegendary creature you control until end of turn, except it has myriad. "
    "(Whenever it attacks, for each opponent other than defending player, you may create "
    "a token copy that's tapped and attacking that player or a planeswalker they control. "
    "Exile the tokens at end of combat.)"
)
_NEV_TEXT = (
    "Whenever you cast your first spell with {X} in its mana cost each turn, "
    "put X +1/+1 counters on Nev."
)
_PRISMARI_PIANIST_TEXT = (
    "Whenever you cast an instant or sorcery spell, create a 1/1 blue and red "
    "Elemental creature token. If that spell's mana value is 5 or greater, "
    "create three of those tokens instead."
)
_QUINTORIUS_END_STEP_TEXT = (
    "At the beginning of your end step, exile target noncreature, nonland card "
    "from your graveyard. Create a 3/2 red and white Spirit creature token."
)
_QUINTORIUS_ACTIVATED_TEXT = (
    "{1}{R}{W}, {T}, Sacrifice a Spirit: Choose target card exiled with Quintorius. "
    "You may cast that card this turn without paying its mana cost. If that spell "
    "would be put into a graveyard, put it on the bottom of its owner's library instead."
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
        old_node = face.nodes[target_idx]
        if _normalize(material_line_for(old_node.text)) != _normalize(material_line_for(expected_text)):
            updated.append(face)
            continue

        old_res_ids = set(old_node.residual_ids)
        residuals = [res for res in face.residuals if res.residual_id not in old_res_ids]
        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(old_node.span.start, old_node.span.end, old_node.span.line)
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
        new_node = OracleNode(
            node_id=old_node.node_id,
            kind=kind,
            text=text,
            span=span,
            active_zone=active_zone,
            event=event,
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
        nodes = list(face.nodes)
        nodes[target_idx] = new_node
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_lorehold_archivist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Lorehold Archivist",
        node_id="Lorehold Archivist:n2",
        expected_text=_LOREHOLD_ARCHIVIST_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=LOREHOLD_ARCHIVIST_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        template_id="p2-sa-35-lorehold-archivist-upkeep-prepare-v1",
        op_name="p2_sa_35_lorehold_archivist_upkeep_prepare",
        mechanics=("prepared", "intervening-if", "cr-603-handling-triggered-abilities"),
        reason="Lorehold Archivist requires intervening-if upkeep trigger to become prepared.",
    )


def compile_restore_relic_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Restore Relic",
        node_id="Restore Relic:n1",
        expected_text=_RESTORE_RELIC_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=RESTORE_RELIC_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-35-restore-relic-token-copy-v1",
        op_name="p2_sa_35_restore_relic_token_copy",
        mechanics=("graveyard-exile", "token-copy", "cr-707-copying-objects"),
        reason="Restore Relic requires exiling target artifact/creature card from graveyard and creating a token copy.",
    )


def compile_muddle_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Muddle, the Ever-Changing",
        node_id="front:n1",
        expected_text=_MUDDLE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=MUDDLE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-35-muddle-copy-myriad-v1",
        op_name="p2_sa_35_muddle_copy_myriad",
        mechanics=("copy-effect", "myriad", "cr-707-copying-objects", "cr-702-116-myriad"),
        reason="Muddle, the Ever-Changing requires spell-cast trigger to become a copy with myriad until end of turn.",
    )


def compile_nev_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Nev, the Practical Dean",
        node_id="front:n2",
        expected_text=_NEV_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NEV_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-35-nev-first-x-spell-counters-v1",
        op_name="p2_sa_35_nev_first_x_spell_counters",
        mechanics=("x-spell-watcher", "plus-one-counters", "cr-107-3-x-costs"),
        reason="Nev, the Practical Dean requires first-X-spell-each-turn trigger placing X +1/+1 counters.",
    )


def compile_prismari_pianist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Prismari Pianist",
        node_id="front:n1",
        expected_text=_PRISMARI_PIANIST_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=PRISMARI_PIANIST_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-35-prismari-pianist-elementals-v1",
        op_name="p2_sa_35_prismari_pianist_elementals",
        mechanics=("spell-cast-token", "mana-value-scaling", "cr-202-3-mana-value"),
        reason="Prismari Pianist requires spell-cast trigger creating 1 or 3 Elemental tokens scaled on mana value >= 5.",
    )


def compile_quintorius_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    step1 = _replace_single_node(
        faces,
        face_name="Quintorius, Loremaster",
        node_id="front:n2",
        expected_text=_QUINTORIUS_END_STEP_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=QUINTORIUS_END_STEP_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        template_id="p2-sa-35-quintorius-end-step-exile-spirit-v1",
        op_name="p2_sa_35_quintorius_end_step_exile_spirit",
        mechanics=("linked-exile", "token-creation", "cr-607-linked-abilities"),
        reason="Quintorius, Loremaster requires end-step linked exile trigger creating a 3/2 Spirit token.",
    )
    return _replace_single_node(
        step1,
        face_name="Quintorius, Loremaster",
        node_id="front:n3",
        expected_text=_QUINTORIUS_ACTIVATED_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=QUINTORIUS_ACTIVATED_CAPS,
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-35-quintorius-linked-free-cast-bottom-v1",
        op_name="p2_sa_35_quintorius_linked_free_cast_bottom",
        mechanics=("linked-exile", "free-cast", "replacement-effect", "cr-607-linked-abilities", "cr-614-replacement-effects"),
        reason="Quintorius, Loremaster requires linked exile free-cast activation with bottom-of-library replacement.",
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Lorehold Archivist"}),
        compile_fn=compile_lorehold_archivist_faces,
        source="p2_wire_sa_35",
        required_capabilities=LOREHOLD_ARCHIVIST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Restore Relic"}),
        compile_fn=compile_restore_relic_faces,
        source="p2_wire_sa_35",
        required_capabilities=RESTORE_RELIC_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Muddle, the Ever-Changing"}),
        compile_fn=compile_muddle_faces,
        source="p2_wire_sa_35",
        required_capabilities=MUDDLE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Nev, the Practical Dean"}),
        compile_fn=compile_nev_faces,
        source="p2_wire_sa_35",
        required_capabilities=NEV_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Prismari Pianist"}),
        compile_fn=compile_prismari_pianist_faces,
        source="p2_wire_sa_35",
        required_capabilities=PRISMARI_PIANIST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Quintorius, Loremaster"}),
        compile_fn=compile_quintorius_faces,
        source="p2_wire_sa_35",
        required_capabilities=QUINTORIUS_ALL_CAPS,
    ),
)

__all__ = [
    "LOREHOLD_ARCHIVIST_CAPABILITY",
    "LOREHOLD_ARCHIVIST_CAPS",
    "MUDDLE_CAPABILITY",
    "MUDDLE_CAPS",
    "NEV_CAPABILITY",
    "NEV_CAPS",
    "P2_FACE_HANDLERS",
    "PRISMARI_PIANIST_CAPABILITY",
    "PRISMARI_PIANIST_CAPS",
    "QUINTORIUS_ACTIVATED_CAPABILITY",
    "QUINTORIUS_ACTIVATED_CAPS",
    "QUINTORIUS_ALL_CAPS",
    "QUINTORIUS_END_STEP_CAPABILITY",
    "QUINTORIUS_END_STEP_CAPS",
    "RESTORE_RELIC_CAPABILITY",
    "RESTORE_RELIC_CAPS",
    "compile_lorehold_archivist_faces",
    "compile_muddle_faces",
    "compile_nev_faces",
    "compile_prismari_pianist_faces",
    "compile_quintorius_faces",
    "compile_restore_relic_faces",
]
