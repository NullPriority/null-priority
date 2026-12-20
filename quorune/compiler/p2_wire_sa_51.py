"""P2 face-handler wiring for Stage A ``sa-51`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Transforming Flourish (front:n2 residual wired; front:n1 Demonstrate preserved)
- Velomachus Lorehold (front:n2 residual wired; front:n1 Flying, vigilance, haste preserved)
- Voracious Bibliophile (front:n2 residual wired; front:n1 Flying, vigilance preserved)
- Welcome the Dead (front:n1 residual wired; front:n2 Flashback preserved)
- Aetherflux Conduit (front:n1 and front:n2 residuals wired)
- Commence the Endgame (already 100% exact in oracle_ir; NO handler registered)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes

TRANSFORMING_FLOURISH_CAPABILITY = (
    "spell.destroy_opponent_permanent.controller_exile_until_nonland_free_cast"
)
VELOMACHUS_CAPABILITY = (
    "trigger.attack.look_seven_free_cast_instant_or_sorcery_mv_le_power"
)
VORACIOUS_BIBLIOPHILE_CAPABILITY = "trigger.spell_cast.targets_count_draw"
WELCOME_THE_DEAD_CAPABILITY = (
    "spell.draw_discard_lose_life.zombie_druid_tokens_from_hand_or_library_gy"
)
AETHERFLUX_CAST_ENERGY_CAPABILITY = (
    "trigger.spell_cast.gain_energy_equal_mana_spent"
)
AETHERFLUX_ACTIVATE_CAPABILITY = (
    "activation.tap_pay_fifty_energy.draw_seven_free_cast_hand"
)

TRANSFORMING_FLOURISH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TRANSFORMING_FLOURISH_CAPABILITY,
            "keyword.demonstrate.intrinsic",
            "library.exile_until_nonland.cast_without_mana",
        }
    )
)

VELOMACHUS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VELOMACHUS_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

VORACIOUS_BIBLIOPHILE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VORACIOUS_BIBLIOPHILE_CAPABILITY,
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

WELCOME_THE_DEAD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WELCOME_THE_DEAD_CAPABILITY,
            "zone.draw.library_to_hand",
        }
    )
)

AETHERFLUX_CAST_ENERGY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AETHERFLUX_CAST_ENERGY_CAPABILITY,
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)

AETHERFLUX_ACTIVATE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AETHERFLUX_ACTIVATE_CAPABILITY,
            "activation.energy.fixed_payment",
            "zone.draw.library_to_hand",
        }
    )
)

AETHERFLUX_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(AETHERFLUX_CAST_ENERGY_CAPS) | set(AETHERFLUX_ACTIVATE_CAPS))
)

_MARKER_FIELD = "p2_sa_51_version"

_TRANSFORMING_FLOURISH_TEXT = (
    "Destroy target artifact or creature you don't control. If that permanent is "
    "destroyed this way, its controller exiles cards from the top of their library "
    "until they exile a nonland card, then they may cast that card without paying "
    "its mana cost."
)
_VELOMACHUS_TEXT = (
    "Whenever Velomachus Lorehold attacks, look at the top seven cards of your "
    "library. You may cast an instant or sorcery spell with mana value less than "
    "or equal to Velomachus Lorehold's power from among them without paying its "
    "mana cost. Put the rest on the bottom of your library in a random order."
)
_VORACIOUS_BIBLIOPHILE_TEXT = (
    "Whenever you cast a spell with one or more targets, draw that many cards."
)
_WELCOME_THE_DEAD_TEXT = (
    "Draw two cards, then discard a card and you lose 2 life. Create X tapped 2/2 "
    "black Zombie Druid creature tokens, where X is the number of cards that were "
    "put into your graveyard from your hand or library this turn."
)
_AETHERFLUX_CAST_TEXT = (
    "Whenever you cast a spell, you get an amount of {E} (energy counters) equal "
    "to the amount of mana spent to cast that spell."
)
_AETHERFLUX_ACTIVATE_TEXT = (
    "{T}, Pay fifty {E}: Draw seven cards. You may cast any number of spells from "
    "your hand without paying their mana costs."
)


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
    spec = NodeWireSpec(
        node_id=node_id,
        exact_text=expected_text,
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=({"op": op_name, _MARKER_FIELD: 1},),
        mechanics=mechanics,
        capability_deps=capabilities,
        reason=reason,
        preserve_fields=frozenset({"event_condition"}),
    )
    return rewrite_residual_nodes(
        faces,
        face_name=face_name,
        node_specs=(spec,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_transforming_flourish_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Transforming Flourish",
        node_id="front:n2",
        expected_text=_TRANSFORMING_FLOURISH_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=TRANSFORMING_FLOURISH_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-51-transforming-flourish-destroy-chaos-warp-v1",
        op_name="p2_sa_51_transforming_flourish_destroy_exile_cast",
        mechanics=("destroy-target", "exile-until-nonland", "free-cast"),
        reason=(
            "Transforming Flourish requires destroying a target artifact or creature "
            "you don't control and letting its controller exile until a nonland card "
            "to optionally cast without paying its mana cost."
        ),
    )


def compile_velomachus_lorehold_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Velomachus Lorehold",
        node_id="front:n2",
        expected_text=_VELOMACHUS_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=VELOMACHUS_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-51-velomachus-attack-look-seven-v1",
        op_name="p2_sa_51_velomachus_attack_look_seven",
        mechanics=("attack-trigger", "look-top-seven", "free-cast-instant-sorcery"),
        reason=(
            "Velomachus Lorehold requires an attack trigger looking at the top seven "
            "cards and casting an instant or sorcery with mana value <= power without "
            "paying its mana cost, putting the rest on the bottom in random order."
        ),
    )


def compile_voracious_bibliophile_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Voracious Bibliophile",
        node_id="front:n2",
        expected_text=_VORACIOUS_BIBLIOPHILE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=VORACIOUS_BIBLIOPHILE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast.targeted",
        template_id="p2-sa-51-voracious-bibliophile-draw-per-target-v1",
        op_name="p2_sa_51_voracious_bibliophile_draw_per_target",
        mechanics=("spell-cast-trigger", "target-count", "draw-cards"),
        reason=(
            "Voracious Bibliophile requires a spell-cast trigger drawing a card "
            "for each target of a spell its controller casts."
        ),
    )


def compile_welcome_the_dead_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Welcome the Dead",
        node_id="front:n1",
        expected_text=_WELCOME_THE_DEAD_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=WELCOME_THE_DEAD_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-51-welcome-the-dead-tokens-v1",
        op_name="p2_sa_51_welcome_the_dead_tokens",
        mechanics=("draw-discard", "lose-life", "graveyard-history-tokens"),
        reason=(
            "Welcome the Dead requires drawing two, discarding one, losing 2 life, "
            "and creating X tapped 2/2 black Zombie Druid tokens for each card put "
            "into your graveyard from your hand or library this turn."
        ),
    )


def compile_aetherflux_conduit_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Aetherflux Conduit",
        node_id="front:n1",
        expected_text=_AETHERFLUX_CAST_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=AETHERFLUX_CAST_ENERGY_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-51-aetherflux-conduit-cast-energy-v1",
        op_name="p2_sa_51_aetherflux_conduit_cast_energy",
        mechanics=("spell-cast-trigger", "mana-spent", "energy-counters"),
        reason=(
            "Aetherflux Conduit requires a spell-cast trigger granting energy counters "
            "equal to the amount of mana spent to cast the spell."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Aetherflux Conduit",
        node_id="front:n2",
        expected_text=_AETHERFLUX_ACTIVATE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=AETHERFLUX_ACTIVATE_CAPS,
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-51-aetherflux-conduit-pay-fifty-energy-v1",
        op_name="p2_sa_51_aetherflux_conduit_pay_fifty_energy",
        mechanics=("energy-cost", "draw-seven", "free-cast-hand"),
        reason=(
            "Aetherflux Conduit requires an activated ability paying {T} and fifty "
            "energy counters to draw seven cards and cast any number of spells from "
            "hand without paying their mana costs."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Transforming Flourish"}),
        compile_fn=compile_transforming_flourish_faces,
        source="p2_wire_sa_51",
        required_capabilities=TRANSFORMING_FLOURISH_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Velomachus Lorehold"}),
        compile_fn=compile_velomachus_lorehold_faces,
        source="p2_wire_sa_51",
        required_capabilities=VELOMACHUS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Voracious Bibliophile"}),
        compile_fn=compile_voracious_bibliophile_faces,
        source="p2_wire_sa_51",
        required_capabilities=VORACIOUS_BIBLIOPHILE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Welcome the Dead"}),
        compile_fn=compile_welcome_the_dead_faces,
        source="p2_wire_sa_51",
        required_capabilities=WELCOME_THE_DEAD_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Aetherflux Conduit"}),
        compile_fn=compile_aetherflux_conduit_faces,
        source="p2_wire_sa_51",
        required_capabilities=AETHERFLUX_ALL_CAPS,
    ),
)
