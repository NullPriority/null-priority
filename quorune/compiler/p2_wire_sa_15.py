"""P2 face-handler wiring for Stage A ``sa-15``.

Covers the 5 residual cards in ``quorune/rules/p2_sa_15.py`` (leaving already-exact
``Omnath, Locus of the Void`` and Venser's already-exact ``Flash`` node untouched):
- ``Plan for All Outcomes`` (``front:n1``, ``front:n2``)
- ``Proteus Staff`` (``front:n1``)
- ``Venser, Fervent Forger`` (``front:n2``, ``front:n3``, ``front:n4``; ``front:n1:flash`` preserved)
- ``Exchange of Words`` (``front:n1``)
- ``Extinction Event`` (``front:n1``)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

PLAN_FOR_ALL_OUTCOMES_CAPABILITY = "trigger.etb_and_first_noncreature_empower_jace"
PROTEUS_STAFF_CAPABILITY = "activated.sorcery.library_bottom_reveal_until_creature"
VENSER_FERVENT_FORGER_CAPABILITY = "trigger.modal.copy_opponent_spell_or_hasty_permanent_tokens"
EXCHANGE_OF_WORDS_CAPABILITY = "trigger.etb.exchange_text_boxes_duration"
EXTINCTION_EVENT_CAPABILITY = "spell.resolution.choose_parity_exile_creatures"

PLAN_FOR_ALL_OUTCOMES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PLAN_FOR_ALL_OUTCOMES_CAPABILITY,
            "keyword_action.empower_jace.fixed",
            "library.surveil.fixed_controller",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
PROTEUS_STAFF_CAPS: tuple[str, ...] = tuple(sorted({PROTEUS_STAFF_CAPABILITY, "zone.change.destination_replacement"}))
VENSER_FERVENT_FORGER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VENSER_FERVENT_FORGER_CAPABILITY,
            "casting.permission.classic_flash_cleanup",
            "combat.attack.haste",
            "token.creation.fixed_definition",
            "trigger.placement.apnap",
        }
    )
)
EXCHANGE_OF_WORDS_CAPS: tuple[str, ...] = tuple(sorted({EXCHANGE_OF_WORDS_CAPABILITY, "trigger.placement.apnap"}))
EXTINCTION_EVENT_CAPS: tuple[str, ...] = tuple(
    sorted({EXTINCTION_EVENT_CAPABILITY, "permanent.exile.effect", "zone.change.destination_replacement"})
)

_PRESERVE = frozenset({"cost", "target_schema", "event_condition"})

_PLAN_SPECS = (
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="permanent.enter.self",
        template_id="p2-sa-15-plan-etb-owner-library-v1",
        effects=({"op": "plan_etb_owner_library_choice", "p2_sa_15_version": 1},),
        mechanics=("triggered_ability", "library_top_or_bottom_owner_choice"),
        capability_deps=PLAN_FOR_ALL_OUTCOMES_CAPS,
        reason="Plan for All Outcomes ETB requires trusted sa-15 capability closure.",
        target_schema={"up_to": 1, "filter": "other_nonland_permanent"},
        node_index=0,
        exact_text=(
            "When this enchantment enters, the owner of up to one other target nonland permanent "
            "puts it on their choice of the top or bottom of their library."
        ),
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="spell.cast",
        template_id="p2-sa-15-plan-first-noncreature-empower-jace-v1",
        effects=({"op": "plan_first_noncreature_empower_jace", "p2_sa_15_version": 1, "empower_amount": 1},),
        mechanics=("triggered_ability", "empower_jace"),
        capability_deps=PLAN_FOR_ALL_OUTCOMES_CAPS,
        reason="Plan for All Outcomes empower Jace trigger requires trusted sa-15 capability closure.",
        event_condition={"spell_filter": "first_noncreature_each_turn", "controller_only": True},
        node_index=1,
        exact_text=(
            "Whenever you cast your first noncreature spell each turn, empower Jace 1. "
            '(Put a loyalty counter on a Jace token you control. If you don\'t control one, '
            'first create a blue Jace planeswalker token with "[−1]: Surveil 1" and "[−3]: Draw a card.")'
        ),
        preserve_fields=_PRESERVE,
    ),
)

_PROTEUS_STAFF_SPEC = NodeWireSpec(
    kind="activated_ability", active_zone="battlefield", event="activate",
    template_id="p2-sa-15-proteus-staff-v1",
    effects=({"op": "proteus_staff_polymorph", "p2_sa_15_version": 1},),
    mechanics=("activated_ability", "sorcery_timing", "library_reveal_until_creature"),
    capability_deps=PROTEUS_STAFF_CAPS,
    reason="Proteus Staff requires trusted sa-15 capability closure.",
    cost={"mana": "{2}{U}", "tap": True, "timing": "sorcery"},
    target_schema={"count": 1, "filter": "creature"},
    node_index=0,
    exact_text=(
        "{2}{U}, {T}: Put target creature on the bottom of its owner's library. "
        "That creature's controller reveals cards from the top of their library until they reveal "
        "a creature card. The player puts that card onto the battlefield and the rest on the bottom "
        "of their library in any order. Activate only as a sorcery."
    ),
    preserve_fields=_PRESERVE,
)

_VENSER_SPECS = (
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="permanent.enter.self",
        template_id="p2-sa-15-venser-modal-etb-v1",
        effects=({"op": "venser_modal_etb_header", "p2_sa_15_version": 1, "mode_count": 2, "choose_count": 1},),
        mechanics=("triggered_ability", "modal_choose_one"),
        capability_deps=VENSER_FERVENT_FORGER_CAPS,
        reason="Venser, Fervent Forger modal ETB requires trusted sa-15 capability closure.",
        node_index=1, exact_text="When Venser enters, choose one —", preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability_mode", active_zone="battlefield", event="permanent.enter.self",
        template_id="p2-sa-15-venser-mode-copy-spell-v1",
        effects=({"op": "venser_mode_copy_opponent_spell_twice", "p2_sa_15_version": 1, "copies": 2},),
        mechanics=("copy_spell", "retarget_optional"),
        capability_deps=VENSER_FERVENT_FORGER_CAPS,
        reason="Venser, Fervent Forger spell-copy mode requires trusted sa-15 capability closure.",
        target_schema={"count": 1, "filter": "opponent_instant_or_sorcery_spell"},
        node_index=2,
        exact_text=(
            "• Copy target instant or sorcery spell an opponent controls twice. "
            "You may choose new targets for the copies."
        ),
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability_mode", active_zone="battlefield", event="permanent.enter.self",
        template_id="p2-sa-15-venser-mode-copy-permanent-v1",
        effects=({"op": "venser_mode_two_hasty_permanent_copies", "p2_sa_15_version": 1, "copies": 2, "grant_haste": True, "sacrifice_step": "next_end_step"},),
        mechanics=("token_copy", "haste", "delayed_sacrifice_next_end_step"),
        capability_deps=VENSER_FERVENT_FORGER_CAPS,
        reason="Venser, Fervent Forger token-copy mode requires trusted sa-15 capability closure.",
        target_schema={"count": 1, "filter": "opponent_permanent"},
        node_index=3,
        exact_text=(
            "• Create two tokens that are copies of target permanent an opponent controls. "
            "They gain haste. At the beginning of the next end step, sacrifice them."
        ),
        preserve_fields=_PRESERVE,
    ),
)

_EXCHANGE_OF_WORDS_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="permanent.enter.self",
    template_id="p2-sa-15-exchange-of-words-v1",
    effects=({"op": "exchange_text_boxes_duration", "p2_sa_15_version": 1},),
    mechanics=("triggered_ability", "text_changing_effect", "layer_3"),
    capability_deps=EXCHANGE_OF_WORDS_CAPS,
    reason="Exchange of Words requires trusted sa-15 capability closure.",
    target_schema={"count": 2, "filter": "creature"},
    node_index=0,
    exact_text=(
        "When this enchantment enters, choose two target creatures. "
        "For as long as this enchantment remains on the battlefield, exchange the text boxes of those creatures."
    ),
    preserve_fields=_PRESERVE,
)

_EXTINCTION_EVENT_SPEC = NodeWireSpec(
    kind="spell_ability", active_zone="stack", event="resolve",
    template_id="p2-sa-15-extinction-event-v1",
    effects=({"op": "extinction_event_parity_exile", "p2_sa_15_version": 1, "choices": ("odd", "even"), "zero_is_even": True},),
    mechanics=("spell_ability", "choose_parity", "mass_exile"),
    capability_deps=EXTINCTION_EVENT_CAPS,
    reason="Extinction Event requires trusted sa-15 capability closure.",
    node_index=0,
    exact_text="Choose odd or even. Exile each creature with mana value of the chosen quality. (Zero is even.)",
    preserve_fields=_PRESERVE,
)


def compile_plan_for_all_outcomes_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Plan for All Outcomes", node_specs=_PLAN_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_proteus_staff_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Proteus Staff", node_specs=(_PROTEUS_STAFF_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_venser_fervent_forger_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Venser, Fervent Forger", node_specs=_VENSER_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=4, require_siblings_exact=True,
    )


def compile_exchange_of_words_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Exchange of Words", node_specs=(_EXCHANGE_OF_WORDS_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_extinction_event_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Extinction Event", node_specs=(_EXTINCTION_EVENT_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Plan for All Outcomes", _PLAN_SPECS, expected_node_count=2),
    build_face_handler("Proteus Staff", (_PROTEUS_STAFF_SPEC,), expected_node_count=1),
    build_face_handler("Venser, Fervent Forger", _VENSER_SPECS, expected_node_count=4, require_siblings_exact=True),
    build_face_handler("Exchange of Words", (_EXCHANGE_OF_WORDS_SPEC,), expected_node_count=1),
    build_face_handler("Extinction Event", (_EXTINCTION_EVENT_SPEC,), expected_node_count=1),
)

__all__ = [
    "EXCHANGE_OF_WORDS_CAPABILITY",
    "EXCHANGE_OF_WORDS_CAPS",
    "EXTINCTION_EVENT_CAPABILITY",
    "EXTINCTION_EVENT_CAPS",
    "P2_FACE_HANDLERS",
    "PLAN_FOR_ALL_OUTCOMES_CAPABILITY",
    "PLAN_FOR_ALL_OUTCOMES_CAPS",
    "PROTEUS_STAFF_CAPABILITY",
    "PROTEUS_STAFF_CAPS",
    "VENSER_FERVENT_FORGER_CAPABILITY",
    "VENSER_FERVENT_FORGER_CAPS",
    "compile_exchange_of_words_faces",
    "compile_extinction_event_faces",
    "compile_plan_for_all_outcomes_faces",
    "compile_proteus_staff_faces",
    "compile_venser_fervent_forger_faces",
]
