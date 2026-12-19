"""P2 face-registry wiring for Deathtouch saboteurs & copy engines.

Converts the four residual cards backed by ``quorune.rules.p2_deathtouch_saboteur``
into capability-gated, exact ``OracleFaceIR`` contracts while leaving the two
already-exact family members (Damia, Sage of Stone and Liliana's Reaver) untouched:

- Shadow, Mysterious Assassin (Throw combat-damage trigger)
- Silas Renn, Seeker Adept (graveyard artifact cast-this-turn combat-damage trigger)
- Anhelo, the Painter (first instant/sorcery casualty 2 static grant)
- Ashnod the Uncaring (activated artifact/creature ability copy on direct sacrifice)

All already-exact sibling nodes (Deathtouch on all four cards, Partner on Silas Renn)
are preserved verbatim. Residual nodes are lowered with ``lowerable=False``, sorted
``capability_dependencies``, and strict fail-closed ``explicit_capabilities_gate`` checks.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_deathtouch_saboteur import (
    ANHELO_CASUALTY_POWER_MIN,
    CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY,
    CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY,
    CAPABILITY_SHADOW_THROW,
    CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST,
    SHADOW_DRAW_COUNT,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

SOURCE = "p2_wire_deathtouch_saboteur"

SHADOW_NAME = "Shadow, Mysterious Assassin"
SHADOW_TRIGGER_TEXT = (
    "Throw — Whenever Shadow deals combat damage to a player, you may sacrifice another "
    "nonland permanent. If you do, draw two cards and each opponent loses life equal to "
    "the mana value of the sacrificed permanent."
)
SHADOW_TEMPLATE_ID = "p2-deathtouch-shadow-throw-v1"
SHADOW_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_SHADOW_THROW,
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

SILAS_NAME = "Silas Renn, Seeker Adept"
SILAS_TRIGGER_TEXT = (
    "Whenever Silas Renn deals combat damage to a player, choose target artifact card "
    "in your graveyard. You may cast that card this turn."
)
SILAS_TEMPLATE_ID = "p2-deathtouch-silas-graveyard-artifact-cast-v1"
SILAS_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST,
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)

ANHELO_NAME = "Anhelo, the Painter"
ANHELO_STATIC_TEXT = (
    "The first instant or sorcery spell you cast each turn has casualty 2. "
    "(As you cast that spell, you may sacrifice a creature with power 2 or greater. "
    "When you do, copy the spell and you may choose new targets for the copy.)"
)
ANHELO_TEMPLATE_ID = "p2-deathtouch-anhelo-first-spell-casualty-v1"
ANHELO_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY,
            "casting.additional_cost.casualty_fixed",
        }
    )
)

ASHNOD_NAME = "Ashnod the Uncaring"
ASHNOD_TRIGGER_TEXT = (
    "Whenever you activate an ability of an artifact or creature that isn't a mana "
    "ability, if one or more permanents were sacrificed to activate it, you may copy "
    "that ability. You may choose new targets for the copy. (Sacrificing an artifact "
    "for mana to activate an ability doesn't count.)"
)
ASHNOD_TEMPLATE_ID = "p2-deathtouch-ashnod-sacrifice-ability-copy-v1"
ASHNOD_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY,
            "trigger.placement.apnap",
        }
    )
)


def _normalize_line(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    target_index: int,
    expected_line: str,
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    reason: str,
    node_kind: str,
    event: str,
    event_condition: dict[str, Any] | None,
    template_id: str,
    effects: tuple[dict[str, Any], ...],
    mechanics: tuple[str, ...],
    target_schema: dict[str, Any] | None = None,
) -> tuple[OracleFaceIR, ...]:
    normalized_expected = _normalize_line(expected_line)
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        if any(i != target_index and node.residual_ids for i, node in enumerate(nodes)):
            updated.append(face)
            continue
        target_node = nodes[target_index]
        actual_line = _normalize_line(target_node.text)
        if actual_line != normalized_expected:
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target_node.span.start, target_node.span.end, target_node.span.line)
        text = face.oracle_text[span.start:span.end]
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
            node_id=target_node.node_id,
            kind=node_kind,
            text=text,
            span=span,
            active_zone="battlefield",
            event=event,
            event_condition=event_condition,
            target_schema=target_schema,
            # Dedicated p2_deathtouch_saboteur contract; op is not a generic SemanticProgram op.
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=effects,
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        nodes[target_index] = new_node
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


def compile_shadow_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_single_node(
        faces,
        face_name=SHADOW_NAME,
        expected_node_count=2,
        target_index=1,
        expected_line=SHADOW_TRIGGER_TEXT,
        dependencies=SHADOW_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Shadow, Mysterious Assassin requires combat-damage optional sacrifice of "
            "another nonland permanent, drawing two cards and causing each opponent to "
            "lose life equal to its last-known mana value ({X} = 0)."
        ),
        node_kind="triggered_ability",
        event="damage.dealt.self",
        event_condition={"combat_only": True, "recipient": "player"},
        template_id=SHADOW_TEMPLATE_ID,
        effects=(
            {
                "op": "p2_shadow_throw_trigger",
                "optional_sacrifice_filter": "other_nonland_permanent_you_control",
                "draw_count": SHADOW_DRAW_COUNT,
                "opponent_life_loss_metric": "sacrificed_lki_mana_value",
                "x_is_zero": True,
            },
        ),
        mechanics=(
            "p2-deathtouch-shadow-throw",
            "cr-510-combat-damage-step",
            "cr-603-handling-triggered-abilities",
            "cr-701-17-sacrifice",
        ),
    )


def compile_silas_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_single_node(
        faces,
        face_name=SILAS_NAME,
        expected_node_count=3,
        target_index=1,
        expected_line=SILAS_TRIGGER_TEXT,
        dependencies=SILAS_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Silas Renn, Seeker Adept requires combat-damage-to-player targeting of an "
            "artifact card in your graveyard with single-use normal-timing cast permission "
            "this turn that persists if Silas Renn leaves the battlefield."
        ),
        node_kind="triggered_ability",
        event="damage.dealt.self",
        event_condition={"combat_only": True, "recipient": "player"},
        target_schema={
            "zone": "graveyard",
            "owner": "controller",
            "card_type": "artifact",
            "count": 1,
        },
        template_id=SILAS_TEMPLATE_ID,
        effects=(
            {
                "op": "p2_silas_graveyard_artifact_cast_permission",
                "duration": "this_turn",
                "changes_timing": False,
                "persists_after_source_leaves": True,
                "single_use_per_incarnation": True,
                "allows_playing_lands": False,
            },
        ),
        mechanics=(
            "p2-deathtouch-silas-graveyard-artifact-cast",
            "cr-510-combat-damage-step",
            "cr-603-handling-triggered-abilities",
            "cr-601-2-casting-spells",
        ),
    )


def compile_anhelo_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_single_node(
        faces,
        face_name=ANHELO_NAME,
        expected_node_count=2,
        target_index=1,
        expected_line=ANHELO_STATIC_TEXT,
        dependencies=ANHELO_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Anhelo, the Painter requires granting Casualty 2 to the first instant or "
            "sorcery spell you cast each turn (single creature sacrifice with power >= 2, "
            "single spell copy resolving before the original, copy is not cast)."
        ),
        node_kind="static_ability",
        event="continuous",
        event_condition={"spell_scope": "first_instant_or_sorcery_each_turn"},
        template_id=ANHELO_TEMPLATE_ID,
        effects=(
            {
                "op": "p2_anhelo_grant_first_instant_sorcery_casualty",
                "casualty_power_min": ANHELO_CASUALTY_POWER_MIN,
                "max_sacrifices": 1,
                "max_copies": 1,
                "copy_resolves_before_original": True,
                "copy_is_cast": False,
            },
        ),
        mechanics=(
            "p2-deathtouch-anhelo-first-spell-casualty",
            "cr-702-153-casualty",
            "cr-601-2-casting-spells",
            "cr-707-10-copying-spells-and-abilities",
        ),
    )


def compile_ashnod_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_single_node(
        faces,
        face_name=ASHNOD_NAME,
        expected_node_count=2,
        target_index=1,
        expected_line=ASHNOD_TRIGGER_TEXT,
        dependencies=ASHNOD_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Ashnod the Uncaring requires an activated-ability trigger for non-mana "
            "abilities of artifacts or creatures when one or more permanents were "
            "sacrificed directly to pay activation costs, optionally copying once."
        ),
        node_kind="triggered_ability",
        event="ability.activated",
        event_condition={
            "activator": "controller",
            "source_types_any": ("artifact", "creature"),
            "is_mana_ability": False,
            "direct_permanent_sacrifice_min": 1,
        },
        template_id=ASHNOD_TEMPLATE_ID,
        effects=(
            {
                "op": "p2_ashnod_copy_activated_ability",
                "optional": True,
                "copy_count": 1,
                "may_choose_new_targets": True,
                "excludes_mana_ability_sacrifices": True,
            },
        ),
        mechanics=(
            "p2-deathtouch-ashnod-sacrifice-ability-copy",
            "cr-602-activating-activated-abilities",
            "cr-603-handling-triggered-abilities",
            "cr-707-10-copying-spells-and-abilities",
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({SHADOW_NAME}),
        compile_fn=compile_shadow_faces,
        source=SOURCE,
        required_capabilities=SHADOW_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SILAS_NAME}),
        compile_fn=compile_silas_faces,
        source=SOURCE,
        required_capabilities=SILAS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ANHELO_NAME}),
        compile_fn=compile_anhelo_faces,
        source=SOURCE,
        required_capabilities=ANHELO_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ASHNOD_NAME}),
        compile_fn=compile_ashnod_faces,
        source=SOURCE,
        required_capabilities=ASHNOD_DEPENDENCIES,
    ),
)

__all__ = [
    "ANHELO_DEPENDENCIES",
    "ANHELO_NAME",
    "ASHNOD_DEPENDENCIES",
    "ASHNOD_NAME",
    "P2_FACE_HANDLERS",
    "SHADOW_DEPENDENCIES",
    "SHADOW_NAME",
    "SILAS_DEPENDENCIES",
    "SILAS_NAME",
    "compile_anhelo_faces",
    "compile_ashnod_faces",
    "compile_shadow_faces",
    "compile_silas_faces",
]
