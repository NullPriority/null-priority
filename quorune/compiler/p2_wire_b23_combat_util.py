"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_b23_combat_util.py``.

Wires the four non-exact ``p2-b23-combat-util`` cards to ``status="exact"`` with fail-closed
``explicit_capabilities_gate`` checks while leaving every already-exact node untouched:

1. Stalking Leonin — Secret opponent choice on entry + once-only reveal to exile attacking creature
2. Shadrix Silverquill — Flying/double strike (kept exact) + begin-combat modal trigger (choose 0 or 2, distinct target players)
3. TARDIS — Flying (kept exact) + Crew 2 (kept exact) + Time Lord intervening-if attack trigger (next-spell cascade + optional planeswalk)
4. Wrexial, the Risen Deep — Islandwalk/swampwalk (kept exact) + combat-damage free graveyard instant/sorcery cast + exile replacement

Barret Wallace and Battle Screech already compile ``status="exact"`` with ``material_residuals=()``
under the default trusted capability registry and are intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

STALKING_LEONIN_NAME = "Stalking Leonin"
SHADRIX_SILVERQUILL_NAME = "Shadrix Silverquill"
TARDIS_NAME = "TARDIS"
WREXIAL_NAME = "Wrexial, the Risen Deep"

CAPABILITY_STALKING_LEONIN = "trigger.etb.secret_opponent_reveal_exile_attacker"
CAPABILITY_SHADRIX_SILVERQUILL = "trigger.begin_combat.modal_two_distinct_players"
CAPABILITY_TARDIS = "trigger.attack.time_lord_cascade_grant_planeswalk"
CAPABILITY_WREXIAL = "trigger.combat_damage.player_free_graveyard_cast_exile"

STALKING_LEONIN_DEPS = (
    CAPABILITY_STALKING_LEONIN,
    "activation.usage.once_per_object",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
SHADRIX_SILVERQUILL_DEPS = (
    CAPABILITY_SHADRIX_SILVERQUILL,
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
TARDIS_DEPS = (
    CAPABILITY_TARDIS,
    "casting.ability.temporary_cascade_grant",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
WREXIAL_DEPS = (
    CAPABILITY_WREXIAL,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class _NodeWireSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    event_condition: dict[str, Any] | None = None
    expected_prefix: str = ""


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _rewrite_residual_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    specs_by_index: dict[int, _NodeWireSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        # Preserve already-exact nodes and abort cleanly if any untouched node is unexpectedly blocked.
        if any(nodes[i].residual_ids for i in range(expected_node_count) if i not in specs_by_index):
            updated.append(face)
            continue
        matched = True
        for idx, spec in specs_by_index.items():
            line = _norm(material_line_for(nodes[idx].text))
            if spec.expected_prefix and not line.startswith(_norm(spec.expected_prefix)):
                matched = False
                break
        if not matched:
            updated.append(face)
            continue

        residuals: list[Any] = []
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(nodes):
            spec = specs_by_index.get(idx)
            if spec is None:
                new_nodes.append(node)
                continue
            gate = explicit_capabilities_gate(
                spec.dependencies,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(node.span.start, node.span.end, node.span.line)
            text = face.oracle_text[span.start:span.end]
            blocked = (
                (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason=spec.reason,
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind=spec.kind,
                    text=text,
                    span=span,
                    active_zone=spec.active_zone,
                    event=spec.event,
                    event_condition=spec.event_condition,
                    lowerable=False,
                    exact=not blocked,
                    template_id=spec.template_id,
                    effects=(dict(spec.effect),),
                    mechanics=spec.mechanics,
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


_STALKING_ETB_LINE = "When this creature enters, secretly choose an opponent."
_STALKING_ACT_LINE = (
    "Reveal the player you chose: Exile target creature that's attacking you "
    "if it's controlled by the chosen player. Activate only once."
)


def compile_stalking_leonin_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    etb_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.enter",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-stalking-leonin-secret-opponent-etb-v1",
        effect={"op": "p2_stalking_leonin_secret_choice", "p2_b23_combat_util_version": 1},
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "hidden-opponent-choice",
        ),
        dependencies=STALKING_LEONIN_DEPS,
        reason="Stalking Leonin requires per-object secret opponent choice tracking on entry.",
        expected_prefix=_STALKING_ETB_LINE,
    )
    act_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-stalking-leonin-reveal-exile-v1",
        effect={"op": "p2_stalking_leonin_reveal_exile", "p2_b23_combat_util_version": 1},
        mechanics=(
            "p2-b23-combat-util",
            "cr-602-activating-abilities",
            "hidden-opponent-choice",
        ),
        dependencies=STALKING_LEONIN_DEPS,
        reason=(
            "Stalking Leonin requires a once-per-object reveal cost and exile check "
            "against creatures attacking its controller."
        ),
        expected_prefix=_STALKING_ACT_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=STALKING_LEONIN_NAME,
        expected_node_count=2,
        specs_by_index={0: etb_spec, 1: act_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


_SHADRIX_TRIGGER_LINE = (
    "At the beginning of combat on your turn, you may choose two. "
    "Each mode must target a different player."
)
_SHADRIX_MODE_1 = "• Target player creates a 2/1 white and black Inkling creature token with flying."
_SHADRIX_MODE_2 = "• Target player draws a card and loses 1 life."
_SHADRIX_MODE_3 = "• Target player puts a +1/+1 counter on each creature they control."


def compile_shadrix_silverquill_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    trigger_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="phase.combat.begin",
        event_condition={"field": "player", "op": "eq", "value": "$source.controller"},
        template_id="p2-shadrix-silverquill-begin-combat-modal-v1",
        effect={"op": "p2_shadrix_silverquill_modal_trigger", "p2_b23_combat_util_version": 1},
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "cr-700-2-modal-abilities",
        ),
        dependencies=SHADRIX_SILVERQUILL_DEPS,
        reason=(
            "Shadrix Silverquill requires a beginning-of-combat modal trigger "
            "allowing 0 or 2 distinct modes targeting distinct players."
        ),
        expected_prefix=_SHADRIX_TRIGGER_LINE,
    )
    mode_specs = {
        2: _NodeWireSpec(
            kind="modal_option",
            active_zone="battlefield",
            event=None,
            template_id="p2-shadrix-silverquill-mode-inkling-v1",
            effect={"op": "p2_shadrix_mode_inkling", "mode": "inkling", "p2_b23_combat_util_version": 1},
            mechanics=("p2-b23-combat-util", "cr-700-2-modal-abilities", "cr-111-tokens"),
            dependencies=SHADRIX_SILVERQUILL_DEPS,
            reason="Shadrix Silverquill mode 1 requires target-player 2/1 W/B flying Inkling token creation.",
            expected_prefix=_SHADRIX_MODE_1,
        ),
        3: _NodeWireSpec(
            kind="modal_option",
            active_zone="battlefield",
            event=None,
            template_id="p2-shadrix-silverquill-mode-draw-lose-life-v1",
            effect={"op": "p2_shadrix_mode_draw_lose_life", "mode": "draw_lose_life", "p2_b23_combat_util_version": 1},
            mechanics=("p2-b23-combat-util", "cr-700-2-modal-abilities"),
            dependencies=SHADRIX_SILVERQUILL_DEPS,
            reason="Shadrix Silverquill mode 2 requires target-player draw 1 and lose 1 life.",
            expected_prefix=_SHADRIX_MODE_2,
        ),
        4: _NodeWireSpec(
            kind="modal_option",
            active_zone="battlefield",
            event=None,
            template_id="p2-shadrix-silverquill-mode-counters-v1",
            effect={"op": "p2_shadrix_mode_counters", "mode": "counters", "p2_b23_combat_util_version": 1},
            mechanics=("p2-b23-combat-util", "cr-700-2-modal-abilities"),
            dependencies=SHADRIX_SILVERQUILL_DEPS,
            reason="Shadrix Silverquill mode 3 requires target player putting +1/+1 counters on each creature they control.",
            expected_prefix=_SHADRIX_MODE_3,
        ),
    }
    return _rewrite_residual_nodes(
        faces,
        face_name=SHADRIX_SILVERQUILL_NAME,
        expected_node_count=5,
        specs_by_index={1: trigger_spec, **mode_specs},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


_TARDIS_TRIGGER_LINE = (
    "Whenever this Vehicle attacks, if you control a Time Lord, "
    "the next spell you cast this turn has cascade and you may planeswalk."
)


def compile_tardis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-tardis-time-lord-cascade-planeswalk-v1",
        effect={"op": "p2_tardis_attack_trigger", "p2_b23_combat_util_version": 1},
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "cr-702-85-cascade",
        ),
        dependencies=TARDIS_DEPS,
        reason=(
            "TARDIS requires an intervening-if Time Lord attack trigger granting "
            "cascade to the next spell cast this turn and optional Planechase planeswalk."
        ),
        expected_prefix=_TARDIS_TRIGGER_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=TARDIS_NAME,
        expected_node_count=3,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


_WREXIAL_TRIGGER_LINE = (
    "Whenever Wrexial deals combat damage to a player, you may cast target instant "
    "or sorcery card from that player's graveyard without paying its mana cost. "
    "If that spell would be put into a graveyard, exile it instead."
)


def compile_wrexial_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="combat_damage.player",
        event_condition={"field": "source", "op": "eq", "value": "$source.ref"},
        template_id="p2-wrexial-graveyard-free-cast-exile-v1",
        effect={"op": "p2_wrexial_combat_damage_cast", "p2_b23_combat_util_version": 1},
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "cr-614-replacement-effects",
        ),
        dependencies=WREXIAL_DEPS,
        reason=(
            "Wrexial, the Risen Deep requires combat-damage free casting of an instant "
            "or sorcery from the damaged player's graveyard with exile replacement."
        ),
        expected_prefix=_WREXIAL_TRIGGER_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=WREXIAL_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({STALKING_LEONIN_NAME}),
        compile_fn=compile_stalking_leonin_faces,
        required_capabilities=STALKING_LEONIN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SHADRIX_SILVERQUILL_NAME}),
        compile_fn=compile_shadrix_silverquill_faces,
        required_capabilities=SHADRIX_SILVERQUILL_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({TARDIS_NAME}),
        compile_fn=compile_tardis_faces,
        required_capabilities=TARDIS_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({WREXIAL_NAME}),
        compile_fn=compile_wrexial_faces,
        required_capabilities=WREXIAL_DEPS,
    ),
)

__all__ = [
    "CAPABILITY_SHADRIX_SILVERQUILL",
    "CAPABILITY_STALKING_LEONIN",
    "CAPABILITY_TARDIS",
    "CAPABILITY_WREXIAL",
    "P2_FACE_HANDLERS",
    "SHADRIX_SILVERQUILL_DEPS",
    "STALKING_LEONIN_DEPS",
    "TARDIS_DEPS",
    "WREXIAL_DEPS",
    "compile_shadrix_silverquill_faces",
    "compile_stalking_leonin_faces",
    "compile_tardis_faces",
    "compile_wrexial_faces",
]
