"""P2 face-handler wiring for the ``p2-b36`` card family.

Covers all 7 cards in ``quorune/rules/p2_b36.py``:
- Kefka, Dancing Mad (preserves ``front:n1`` exact; wires ``front:n2``)
- Kirri, Talented Sprout (preserves ``front:n1`` exact; wires ``front:n2``)
- Kynaios and Tiro of Meletis (wires ``front:n1``)
- Lazotep Quarry (preserves ``front:n1`` and ``front:n2`` exact; wires ``front:n3``)
- Legions to Ashes (wires ``front:n1``)
- Loamcrafter Faun (wires ``front:n1``)
- Loaming Shaman (wires ``front:n1``)

Each handler replaces only the card's residual node(s) with typed,
capability-gated ``OracleNode`` entries (``lowerable=False`` because the
dedicated ``p2_b36`` helpers execute outside generic ``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_b36 import (
    CAPABILITY_KEFKA_END_STEP_GRAVEYARD_CAST,
    CAPABILITY_KIRRI_PLANT_TREEFOLK_LORD_AND_REGROW,
    CAPABILITY_KYNAIOS_GROUP_LAND_DROP_DRAW,
    CAPABILITY_LAZOTEP_QUARRY_ETERNALIZE,
    CAPABILITY_LEGIONS_TO_ASHES_EXILE,
    CAPABILITY_LOAMCRAFTER_REFLEXIVE_REGROW,
    CAPABILITY_LOAMING_SHAMAN_SHUFFLE,
)
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

_MARKER_FIELD = "p2_b36_version"

KEFKA_DEPS: tuple[str, ...] = (
    "card.exile.public_graveyard",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
KIRRI_DEPS: tuple[str, ...] = (
    "card.return.own_graveyard_to_owner_hand",
    "trigger.placement.apnap",
)
KYNAIOS_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
LAZOTEP_QUARRY_DEPS: tuple[str, ...] = (
    "card.exile.public_graveyard",
    "token.creation.fixed_copy",
    "zone.change.destination_replacement",
)
LEGIONS_TO_ASHES_DEPS: tuple[str, ...] = (
    "permanent.exile.effect",
    "zone.change.destination_replacement",
)
LOAMCRAFTER_FAUN_DEPS: tuple[str, ...] = (
    "card.return.own_graveyard_to_owner_hand",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
LOAMING_SHAMAN_DEPS: tuple[str, ...] = (
    "library.shuffle.target_player_selected_graveyard_cards",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

KEFKA_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_KEFKA_END_STEP_GRAVEYARD_CAST, *KEFKA_DEPS}))
KIRRI_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_KIRRI_PLANT_TREEFOLK_LORD_AND_REGROW, *KIRRI_DEPS}))
KYNAIOS_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_KYNAIOS_GROUP_LAND_DROP_DRAW, *KYNAIOS_DEPS}))
LAZOTEP_QUARRY_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_LAZOTEP_QUARRY_ETERNALIZE, *LAZOTEP_QUARRY_DEPS}))
LEGIONS_TO_ASHES_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_LEGIONS_TO_ASHES_EXILE, *LEGIONS_TO_ASHES_DEPS}))
LOAMCRAFTER_FAUN_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_LOAMCRAFTER_REFLEXIVE_REGROW, *LOAMCRAFTER_FAUN_DEPS}))
LOAMING_SHAMAN_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_LOAMING_SHAMAN_SHUFFLE, *LOAMING_SHAMAN_DEPS}))

_KEFKA_TEXT = (
    "At the beginning of your end step, exile a card at random from each opponent's graveyard. "
    "You may cast any number of spells from among cards exiled this way without paying their mana costs. "
    "Then each player who owns a spell you cast this way loses life equal to its mana value."
)
_KIRRI_TEXT = (
    "At the beginning of each of your postcombat main phases, return target Plant, Treefolk, "
    "or land card from your graveyard to your hand."
)
_KYNAIOS_TEXT = (
    "At the beginning of your end step, draw a card. Each player may put a land card from their "
    "hand onto the battlefield, then each opponent who didn't draws a card."
)
_LAZOTEP_QUARRY_TEXT = (
    "{X}{2}, {T}, Sacrifice a Desert: Exile target creature card with mana value X from your graveyard. "
    "Create a token that's a copy of it, except it's a 4/4 black Zombie. Activate only as a sorcery."
)
_LEGIONS_TO_ASHES_TEXT = (
    "Exile target nonland permanent an opponent controls and all tokens that player controls "
    "with the same name as that permanent."
)
_LOAMCRAFTER_FAUN_TEXT = (
    "When this creature enters, you may discard one or more land cards. When you do, return "
    "up to that many target nonland permanent cards from your graveyard to your hand."
)
_LOAMING_SHAMAN_TEXT = (
    "When this creature enters, target player shuffles any number of target cards from their "
    "graveyard into their library."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _wire_matching_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
    kind: str,
    event: str,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    cost: dict[str, Any] | None = None,
) -> tuple[OracleFaceIR, ...]:
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        capability_deps=required_capabilities,
        reason=reason,
        mechanics=mechanics,
        exact_text=expected_text,
        cost=cost,
        preserve_fields=frozenset({"cost", "target_schema", "event_condition"}),
    )
    return rewrite_residual_nodes(
        faces,
        face_name=face_name,
        node_specs=(spec,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_kefka_dancing_mad_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kefka, Dancing Mad's end-step graveyard free-cast trigger, preserving front:n1."""
    return _wire_matching_node(
        faces,
        face_name="Kefka, Dancing Mad",
        expected_text=_KEFKA_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="phase.end_step.begin",
        active_zone="battlefield",
        template_id="p2-b36-kefka-end-step-graveyard-cast-v1",
        operation="p2_b36_kefka_end_step_cast",
        mechanics=(
            "p2-b36-random-opponent-gy-free-cast",
            "cr-107-3b-x-equals-zero",
            "cr-118-9-without-paying-mana-cost",
            "cr-608-2g-lifo-cast-order",
        ),
        required_capabilities=KEFKA_CAPS,
        reason=(
            "Kefka, Dancing Mad requires random opponent graveyard exile, optional free-cast "
            "with X=0 and no alternative costs, and owner life loss equal to mana value."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_kirri_talented_sprout_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kirri, Talented Sprout's postcombat main phase regrow trigger, preserving front:n1."""
    return _wire_matching_node(
        faces,
        face_name="Kirri, Talented Sprout",
        expected_text=_KIRRI_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="phase.postcombat_main.begin",
        active_zone="battlefield",
        template_id="p2-b36-kirri-postcombat-regrow-v1",
        operation="p2_b36_kirri_postcombat_regrow",
        mechanics=(
            "p2-b36-postcombat-main-tribal-land-regrow",
            "cr-505-1-postcombat-main-phase",
            "cr-603-2-triggered-ability",
        ),
        required_capabilities=KIRRI_CAPS,
        reason=(
            "Kirri, Talented Sprout requires a postcombat main phase trigger returning "
            "target Plant, Treefolk, or land card from graveyard to hand."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_kynaios_and_tiro_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kynaios and Tiro of Meletis's end-step secret land drop / draw trigger."""
    return _wire_matching_node(
        faces,
        face_name="Kynaios and Tiro of Meletis",
        expected_text=_KYNAIOS_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="phase.end_step.begin",
        active_zone="battlefield",
        template_id="p2-b36-kynaios-group-land-drop-draw-v1",
        operation="p2_b36_kynaios_end_step",
        mechanics=(
            "p2-b36-simultaneous-secret-land-drop",
            "cr-101-4-apnap-choices",
            "cr-121-1-draw",
            "cr-608-2f-simultaneous-entry",
        ),
        required_capabilities=KYNAIOS_CAPS,
        reason=(
            "Kynaios and Tiro of Meletis requires controller draw, secret APNAP land selection "
            "with simultaneous entry, and draw for each opponent who did not put a land."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_lazotep_quarry_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Lazotep Quarry's sorcery-speed eternalize ability, preserving front:n1 and front:n2."""
    return _wire_matching_node(
        faces,
        face_name="Lazotep Quarry",
        expected_text=_LAZOTEP_QUARRY_TEXT,
        material_line_for=material_line_for,
        kind="activated_ability",
        event="activate",
        active_zone="battlefield",
        template_id="p2-b36-lazotep-quarry-eternalize-v1",
        operation="p2_b36_lazotep_quarry_eternalize",
        mechanics=(
            "p2-b36-sorcery-eternalize-mv-x",
            "cr-107-3b-copied-x-zero",
            "cr-307-5-sorcery-speed",
            "cr-707-9b-707-9d-copiable-overrides",
        ),
        required_capabilities=LAZOTEP_QUARRY_CAPS,
        reason=(
            "Lazotep Quarry requires sorcery-speed activation sacrificing a Desert to exile "
            "a creature card of mana value X and create a 4/4 black Zombie token copy."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        cost={"mana": "{X}{2}", "tap": True, "sacrifice_subtype": "Desert"},
    )


def compile_legions_to_ashes_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Legions to Ashes's target nonland permanent and same-name token exile."""
    return _wire_matching_node(
        faces,
        face_name="Legions to Ashes",
        expected_text=_LEGIONS_TO_ASHES_TEXT,
        material_line_for=material_line_for,
        kind="spell_ability",
        event="resolve",
        active_zone="stack",
        template_id="p2-b36-legions-to-ashes-exile-v1",
        operation="p2_b36_legions_to_ashes_resolve",
        mechanics=(
            "p2-b36-exile-target-and-same-name-tokens",
            "cr-111-1-tokens",
            "cr-201-2-card-name",
            "cr-608-2b-fizzle-illegal-target",
        ),
        required_capabilities=LEGIONS_TO_ASHES_CAPS,
        reason=(
            "Legions to Ashes requires exiling target opponent-controlled nonland permanent "
            "and all same-name tokens controlled by that player, fizzling if target is illegal."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_loamcrafter_faun_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Loamcrafter Faun's optional land discard and reflexive graveyard regrow trigger."""
    return _wire_matching_node(
        faces,
        face_name="Loamcrafter Faun",
        expected_text=_LOAMCRAFTER_FAUN_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="permanent.enters_battlefield",
        active_zone="battlefield",
        template_id="p2-b36-loamcrafter-faun-reflexive-regrow-v1",
        operation="p2_b36_loamcrafter_faun_etb",
        mechanics=(
            "p2-b36-optional-land-discard-reflexive-regrow",
            "cr-603-12-reflexive-triggered-abilities",
            "cr-608-2b-partial-resolution",
            "cr-701-8-discard",
        ),
        required_capabilities=LOAMCRAFTER_FAUN_CAPS,
        reason=(
            "Loamcrafter Faun requires an ETB optional land discard emitting a CR 603.12 "
            "reflexive trigger whose targets are chosen when stacked."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_loaming_shaman_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Loaming Shaman's ETB target-player graveyard shuffle trigger."""
    return _wire_matching_node(
        faces,
        face_name="Loaming Shaman",
        expected_text=_LOAMING_SHAMAN_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="permanent.enters_battlefield",
        active_zone="battlefield",
        template_id="p2-b36-loaming-shaman-shuffle-v1",
        operation="p2_b36_loaming_shaman_etb",
        mechanics=(
            "p2-b36-target-player-graveyard-shuffle",
            "cr-608-2b-partial-resolution",
            "cr-701-20-shuffle",
        ),
        required_capabilities=LOAMING_SHAMAN_CAPS,
        reason=(
            "Loaming Shaman requires targeting a player and any number of cards in their graveyard, "
            "still shuffling on 0 or all-illegal card targets but fizzling if target player is illegal."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Kefka, Dancing Mad"}),
        compile_kefka_dancing_mad_faces,
        required_capabilities=KEFKA_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Kirri, Talented Sprout"}),
        compile_kirri_talented_sprout_faces,
        required_capabilities=KIRRI_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Kynaios and Tiro of Meletis"}),
        compile_kynaios_and_tiro_faces,
        required_capabilities=KYNAIOS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Lazotep Quarry"}),
        compile_lazotep_quarry_faces,
        required_capabilities=LAZOTEP_QUARRY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Legions to Ashes"}),
        compile_legions_to_ashes_faces,
        required_capabilities=LEGIONS_TO_ASHES_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Loamcrafter Faun"}),
        compile_loamcrafter_faun_faces,
        required_capabilities=LOAMCRAFTER_FAUN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Loaming Shaman"}),
        compile_loaming_shaman_faces,
        required_capabilities=LOAMING_SHAMAN_CAPS,
    ),
)

__all__ = [
    "KEFKA_CAPS",
    "KEFKA_DEPS",
    "KIRRI_CAPS",
    "KIRRI_DEPS",
    "KYNAIOS_CAPS",
    "KYNAIOS_DEPS",
    "LAZOTEP_QUARRY_CAPS",
    "LAZOTEP_QUARRY_DEPS",
    "LEGIONS_TO_ASHES_CAPS",
    "LEGIONS_TO_ASHES_DEPS",
    "LOAMCRAFTER_FAUN_CAPS",
    "LOAMCRAFTER_FAUN_DEPS",
    "LOAMING_SHAMAN_CAPS",
    "LOAMING_SHAMAN_DEPS",
    "P2_FACE_HANDLERS",
    "compile_kefka_dancing_mad_faces",
    "compile_kirri_talented_sprout_faces",
    "compile_kynaios_and_tiro_faces",
    "compile_lazotep_quarry_faces",
    "compile_legions_to_ashes_faces",
    "compile_loamcrafter_faun_faces",
    "compile_loaming_shaman_faces",
]
