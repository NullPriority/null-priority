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
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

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

_STALKING_LEONIN_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.enter",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        node_index=0,
        template_id="p2-stalking-leonin-secret-opponent-etb-v1",
        effects=({"op": "p2_stalking_leonin_secret_choice", "p2_b23_combat_util_version": 1},),
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "hidden-opponent-choice",
        ),
        capability_deps=STALKING_LEONIN_DEPS,
        reason="Stalking Leonin requires per-object secret opponent choice tracking on entry.",
        startswith="When this creature enters, secretly choose an opponent.",
    ),
    NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        node_index=1,
        template_id="p2-stalking-leonin-reveal-exile-v1",
        effects=({"op": "p2_stalking_leonin_reveal_exile", "p2_b23_combat_util_version": 1},),
        mechanics=(
            "p2-b23-combat-util",
            "cr-602-activating-abilities",
            "hidden-opponent-choice",
        ),
        capability_deps=STALKING_LEONIN_DEPS,
        reason=(
            "Stalking Leonin requires a once-per-object reveal cost and exile check "
            "against creatures attacking its controller."
        ),
        startswith=(
            "Reveal the player you chose: Exile target creature that's attacking you "
            "if it's controlled by the chosen player. Activate only once."
        ),
    ),
)

_SHADRIX_SILVERQUILL_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="phase.combat.begin",
        event_condition={"field": "player", "op": "eq", "value": "$source.controller"},
        node_index=1,
        template_id="p2-shadrix-silverquill-begin-combat-modal-v1",
        effects=({"op": "p2_shadrix_silverquill_modal_trigger", "p2_b23_combat_util_version": 1},),
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "cr-700-2-modal-abilities",
        ),
        capability_deps=SHADRIX_SILVERQUILL_DEPS,
        reason=(
            "Shadrix Silverquill requires a beginning-of-combat modal trigger "
            "allowing 0 or 2 distinct modes targeting distinct players."
        ),
        startswith=(
            "At the beginning of combat on your turn, you may choose two. "
            "Each mode must target a different player."
        ),
    ),
    NodeWireSpec(
        kind="modal_option",
        active_zone="battlefield",
        event=None,
        node_index=2,
        template_id="p2-shadrix-silverquill-mode-inkling-v1",
        effects=({"op": "p2_shadrix_mode_inkling", "mode": "inkling", "p2_b23_combat_util_version": 1},),
        mechanics=("p2-b23-combat-util", "cr-700-2-modal-abilities", "cr-111-tokens"),
        capability_deps=SHADRIX_SILVERQUILL_DEPS,
        reason="Shadrix Silverquill mode 1 requires target-player 2/1 W/B flying Inkling token creation.",
        startswith="• Target player creates a 2/1 white and black Inkling creature token with flying.",
    ),
    NodeWireSpec(
        kind="modal_option",
        active_zone="battlefield",
        event=None,
        node_index=3,
        template_id="p2-shadrix-silverquill-mode-draw-lose-life-v1",
        effects=({"op": "p2_shadrix_mode_draw_lose_life", "mode": "draw_lose_life", "p2_b23_combat_util_version": 1},),
        mechanics=("p2-b23-combat-util", "cr-700-2-modal-abilities"),
        capability_deps=SHADRIX_SILVERQUILL_DEPS,
        reason="Shadrix Silverquill mode 2 requires target-player draw 1 and lose 1 life.",
        startswith="• Target player draws a card and loses 1 life.",
    ),
    NodeWireSpec(
        kind="modal_option",
        active_zone="battlefield",
        event=None,
        node_index=4,
        template_id="p2-shadrix-silverquill-mode-counters-v1",
        effects=({"op": "p2_shadrix_mode_counters", "mode": "counters", "p2_b23_combat_util_version": 1},),
        mechanics=("p2-b23-combat-util", "cr-700-2-modal-abilities"),
        capability_deps=SHADRIX_SILVERQUILL_DEPS,
        reason="Shadrix Silverquill mode 3 requires target player putting +1/+1 counters on each creature they control.",
        startswith="• Target player puts a +1/+1 counter on each creature they control.",
    ),
)

_TARDIS_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        node_index=1,
        template_id="p2-tardis-time-lord-cascade-planeswalk-v1",
        effects=({"op": "p2_tardis_attack_trigger", "p2_b23_combat_util_version": 1},),
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "cr-702-85-cascade",
        ),
        capability_deps=TARDIS_DEPS,
        reason=(
            "TARDIS requires an intervening-if Time Lord attack trigger granting "
            "cascade to the next spell cast this turn and optional Planechase planeswalk."
        ),
        startswith=(
            "Whenever this Vehicle attacks, if you control a Time Lord, "
            "the next spell you cast this turn has cascade and you may planeswalk."
        ),
    ),
)

_WREXIAL_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="combat_damage.player",
        event_condition={"field": "source", "op": "eq", "value": "$source.ref"},
        node_index=1,
        template_id="p2-wrexial-graveyard-free-cast-exile-v1",
        effects=({"op": "p2_wrexial_combat_damage_cast", "p2_b23_combat_util_version": 1},),
        mechanics=(
            "p2-b23-combat-util",
            "cr-603-handling-triggered-abilities",
            "cr-614-replacement-effects",
        ),
        capability_deps=WREXIAL_DEPS,
        reason=(
            "Wrexial, the Risen Deep requires combat-damage free casting of an instant "
            "or sorcery from the damaged player's graveyard with exile replacement."
        ),
        startswith=(
            "Whenever Wrexial deals combat damage to a player, you may cast target instant "
            "or sorcery card from that player's graveyard without paying its mana cost. "
            "If that spell would be put into a graveyard, exile it instead."
        ),
    ),
)


def compile_stalking_leonin_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=STALKING_LEONIN_NAME,
        node_specs=_STALKING_LEONIN_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_shadrix_silverquill_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=SHADRIX_SILVERQUILL_NAME,
        node_specs=_SHADRIX_SILVERQUILL_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=5,
        require_siblings_exact=True,
    )


def compile_tardis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=TARDIS_NAME,
        node_specs=_TARDIS_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_wrexial_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=WREXIAL_NAME,
        node_specs=_WREXIAL_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(
        STALKING_LEONIN_NAME,
        _STALKING_LEONIN_SPECS,
        expected_node_count=2,
        require_siblings_exact=True,
    ),
    build_face_handler(
        SHADRIX_SILVERQUILL_NAME,
        _SHADRIX_SILVERQUILL_SPECS,
        expected_node_count=5,
        require_siblings_exact=True,
    ),
    build_face_handler(
        TARDIS_NAME,
        _TARDIS_SPECS,
        expected_node_count=3,
        require_siblings_exact=True,
    ),
    build_face_handler(
        WREXIAL_NAME,
        _WREXIAL_SPECS,
        expected_node_count=2,
        require_siblings_exact=True,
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
