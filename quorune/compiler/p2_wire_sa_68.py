"""P2 face-handler wiring for Stage A ``sa-68`` (6 Commander precon cards).

Leaves ``Trenchpost`` completely untouched (already ``exact=True`` in baseline)
and preserves every already-exact baseline node:
- ``Sphinx of the Revelation`` ``front:n1`` (Flying, lifelink)
- ``Sunken Palace`` ``front:n1`` (enters tapped) and ``front:n2`` (``{T}: Add {U}.``)
- ``Tarmogoyf Nest`` ``front:n1`` (Enchant land)
- ``Titans' Vanguard`` ``front:n1:devoid`` (Devoid) and ``front:n3`` (Trample)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_68 import (
    CAPABILITY_SPHINX_ACTIVATE,
    CAPABILITY_SPHINX_TRIGGER,
    CAPABILITY_SUNKEN_PALACE,
    CAPABILITY_TARMOGOYF_NEST,
    CAPABILITY_TEMPT_WITH_MAYHEM,
    CAPABILITY_TITANS_VANGUARD,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_68_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
SPHINX_TRIGGER_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "life.gain.fixed_public_scope",
    "trigger.placement.apnap",
)
SPHINX_ACTIVATE_DEPS: tuple[str, ...] = (
    "activation.energy.fixed_payment",
    "cost.energy.fixed_resolution_payment",
    "zone.draw.library_to_hand",
)
SUNKEN_PALACE_DEPS: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "activation.selected_zone_change.fixed",
    "mana.activated.fixed_output",
    "stack.copy.additional_spell_copy",
    "stack.copy.paid_nonmana_activation",
)
TARMOGOYF_NEST_DEPS: tuple[str, ...] = (
    "attachment.aura.simple_object",
    "condition.history.graveyard_card_types",
    "continuous.power_toughness.live_quantity",
    "token.creation.fixed_definition",
)
TEMPT_WITH_MAYHEM_DEPS: tuple[str, ...] = (
    "stack.copy.additional_spell_copy",
    "stack.copy.fixed_instant_or_sorcery",
    "target.revalidate_resolution",
)
TITANS_VANGUARD_DEPS: tuple[str, ...] = (
    "continuous.characteristics.devoid",
    "counter.placement.mixed_controlled_recipients_plus_one",
    "trigger.event.normalized_self_attack",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

SPHINX_TRIGGER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SPHINX_TRIGGER, *SPHINX_TRIGGER_DEPS})
)
SPHINX_ACTIVATE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SPHINX_ACTIVATE, *SPHINX_ACTIVATE_DEPS})
)
SPHINX_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*SPHINX_TRIGGER_CAPS, *SPHINX_ACTIVATE_CAPS})
)
SUNKEN_PALACE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SUNKEN_PALACE, *SUNKEN_PALACE_DEPS})
)
TARMOGOYF_NEST_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TARMOGOYF_NEST, *TARMOGOYF_NEST_DEPS})
)
TEMPT_WITH_MAYHEM_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TEMPT_WITH_MAYHEM, *TEMPT_WITH_MAYHEM_DEPS})
)
TITANS_VANGUARD_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TITANS_VANGUARD, *TITANS_VANGUARD_DEPS})
)

_SPHINX_TRIGGER_TEXT = (
    "Whenever you gain life, you get that many {E} (energy counters)."
)
_SPHINX_ACTIVATE_TEXT = "{W}{U}{U}, {T}, Pay X {E}: Draw X cards."
_SUNKEN_PALACE_TEXT = (
    "{1}{U}, {T}, Exile seven cards from your graveyard: Add {U}. When you spend "
    "this mana to cast a spell or activate an ability, copy that spell or ability. "
    "You may choose new targets for the copy. (Mana abilities can't be copied.)"
)
_TARMOGOYF_NEST_TEXT = (
    'Enchanted land has "{1}{G}, {T}: Create a Tarmogoyf token." '
    "(It's a {1}{G} Lhurgoyf creature with \"Tarmogoyf's power is equal to the "
    "number of card types among cards in all graveyards and its toughness is equal "
    'to that number plus 1.")'
)
_TEMPT_WITH_MAYHEM_TEXT = (
    "Tempting offer — Choose target instant or sorcery spell. Each opponent may copy "
    "that spell and may choose new targets for the copy they control. You copy that "
    "spell once plus an additional time for each opponent who copied the spell this "
    "way. You may choose new targets for the copies you control."
)
_TITANS_VANGUARD_TEXT = (
    "When you cast this spell and whenever this creature attacks, put a +1/+1 "
    "counter on each colorless creature you control."
)


def compile_sphinx_of_the_revelation_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name="Sphinx of the Revelation",
        node_specs=(
            NodeWireSpec(
                exact_text=_SPHINX_TRIGGER_TEXT,
                kind="triggered_ability",
                active_zone="battlefield",
                event="life.gained",
                template_id="p2-sa-68-sphinx-trigger-v1",
                effects=({"op": "p2_sa_68_sphinx_trigger", _MARKER_FIELD: 1},),
                mechanics=("p2-sa-68-life-gain-energy", "cr-122-1d", "cr-119-9"),
                capability_deps=SPHINX_TRIGGER_CAPS,
                reason="Sphinx of the Revelation requires gaining energy counters "
                                        "equal to life gained per discrete life-gaining event.",
            ),
            NodeWireSpec(
                exact_text=_SPHINX_ACTIVATE_TEXT,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-68-sphinx-activate-v1",
                effects=({"op": "p2_sa_68_sphinx_activate", _MARKER_FIELD: 1},),
                mechanics=("p2-sa-68-pay-x-energy-draw-x", "cr-122-1d", "cr-107-3a"),
                capability_deps=SPHINX_ACTIVATE_CAPS,
                reason="Sphinx of the Revelation requires paying announced X energy "
                                        "counters as an activation cost to draw X cards.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        require_all_specs_matched=False,
    )


def compile_sunken_palace_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name="Sunken Palace",
        node_specs=(
            NodeWireSpec(
                exact_text=_SUNKEN_PALACE_TEXT,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-68-sunken-palace-v1",
                effects=({"op": "p2_sa_68_sunken_palace", _MARKER_FIELD: 1},),
                mechanics=("p2-sa-68-mana-spend-copy", "cr-603-7", "cr-707-10"),
                capability_deps=SUNKEN_PALACE_CAPS,
                reason="Sunken Palace requires a delayed trigger on spending mana "
                                        "to copy a nonmana spell or ability with optional new targets.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        require_all_specs_matched=False,
    )


def compile_tarmogoyf_nest_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name="Tarmogoyf Nest",
        node_specs=(
            NodeWireSpec(
                exact_text=_TARMOGOYF_NEST_TEXT,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-68-tarmogoyf-nest-v1",
                effects=({"op": "p2_sa_68_tarmogoyf_nest", _MARKER_FIELD: 1},),
                mechanics=("p2-sa-68-grant-tarmogoyf-token", "cr-613-1f", "cr-111-3"),
                capability_deps=TARMOGOYF_NEST_CAPS,
                reason="Tarmogoyf Nest grants enchanted land an activated ability "
                                        "creating a Tarmogoyf token with CDA P/T from all graveyards.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        require_all_specs_matched=False,
    )


def compile_tempt_with_mayhem_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name="Tempt with Mayhem",
        node_specs=(
            NodeWireSpec(
                exact_text=_TEMPT_WITH_MAYHEM_TEXT,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-68-tempt-with-mayhem-v1",
                effects=({"op": "p2_sa_68_tempt_with_mayhem", _MARKER_FIELD: 1},),
                mechanics=("p2-sa-68-tempting-offer-copy", "cr-707-10", "cr-115-5"),
                capability_deps=TEMPT_WITH_MAYHEM_CAPS,
                reason="Tempt with Mayhem requires a tempting-offer stack copy "
                                        "sequence for target instant or sorcery spell.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        require_all_specs_matched=False,
    )


def compile_titans_vanguard_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name="Titans' Vanguard",
        node_specs=(
            NodeWireSpec(
                exact_text=_TITANS_VANGUARD_TEXT,
                kind="triggered_ability",
                active_zone="battlefield",
                event="spell.cast_or_self_attack",
                template_id="p2-sa-68-titans-vanguard-v1",
                effects=({"op": "p2_sa_68_titans_vanguard", _MARKER_FIELD: 1},),
                mechanics=("p2-sa-68-cast-attack-colorless-pump", "cr-603-2", "cr-702-114a"),
                capability_deps=TITANS_VANGUARD_CAPS,
                reason="Titans' Vanguard requires a dual cast/attack trigger placing "
                                        "a +1/+1 counter on each colorless creature you control.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        require_all_specs_matched=False,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Sphinx of the Revelation"}),
        compile_fn=compile_sphinx_of_the_revelation_faces,
        source="p2_wire_sa_68",
        required_capabilities=SPHINX_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Sunken Palace"}),
        compile_fn=compile_sunken_palace_faces,
        source="p2_wire_sa_68",
        required_capabilities=SUNKEN_PALACE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tarmogoyf Nest"}),
        compile_fn=compile_tarmogoyf_nest_faces,
        source="p2_wire_sa_68",
        required_capabilities=TARMOGOYF_NEST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tempt with Mayhem"}),
        compile_fn=compile_tempt_with_mayhem_faces,
        source="p2_wire_sa_68",
        required_capabilities=TEMPT_WITH_MAYHEM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Titans' Vanguard"}),
        compile_fn=compile_titans_vanguard_faces,
        source="p2_wire_sa_68",
        required_capabilities=TITANS_VANGUARD_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "SPHINX_ACTIVATE_CAPS",
    "SPHINX_ACTIVATE_DEPS",
    "SPHINX_ALL_CAPS",
    "SPHINX_TRIGGER_CAPS",
    "SPHINX_TRIGGER_DEPS",
    "SUNKEN_PALACE_CAPS",
    "SUNKEN_PALACE_DEPS",
    "TARMOGOYF_NEST_CAPS",
    "TARMOGOYF_NEST_DEPS",
    "TEMPT_WITH_MAYHEM_CAPS",
    "TEMPT_WITH_MAYHEM_DEPS",
    "TITANS_VANGUARD_CAPS",
    "TITANS_VANGUARD_DEPS",
    "compile_sphinx_of_the_revelation_faces",
    "compile_sunken_palace_faces",
    "compile_tarmogoyf_nest_faces",
    "compile_tempt_with_mayhem_faces",
    "compile_titans_vanguard_faces",
]
