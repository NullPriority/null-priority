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

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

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

PROTEUS_STAFF_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PROTEUS_STAFF_CAPABILITY,
            "zone.change.destination_replacement",
        }
    )
)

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

EXCHANGE_OF_WORDS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXCHANGE_OF_WORDS_CAPABILITY,
            "trigger.placement.apnap",
        }
    )
)

EXTINCTION_EVENT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXTINCTION_EVENT_CAPABILITY,
            "permanent.exile.effect",
            "zone.change.destination_replacement",
        }
    )
)

_MARKER_FIELD = "p2_sa_15_version"

_PLAN_ETB_TEXT = (
    "When this enchantment enters, the owner of up to one other target nonland permanent "
    "puts it on their choice of the top or bottom of their library."
)
_PLAN_EMPOWER_TEXT = (
    "Whenever you cast your first noncreature spell each turn, empower Jace 1. "
    '(Put a loyalty counter on a Jace token you control. If you don\'t control one, '
    'first create a blue Jace planeswalker token with "[−1]: Surveil 1" and "[−3]: Draw a card.")'
)
_PROTEUS_STAFF_TEXT = (
    "{2}{U}, {T}: Put target creature on the bottom of its owner's library. "
    "That creature's controller reveals cards from the top of their library until they reveal "
    "a creature card. The player puts that card onto the battlefield and the rest on the bottom "
    "of their library in any order. Activate only as a sorcery."
)
_VENSER_HEADER_TEXT = "When Venser enters, choose one —"
_VENSER_MODE1_TEXT = (
    "• Copy target instant or sorcery spell an opponent controls twice. "
    "You may choose new targets for the copies."
)
_VENSER_MODE2_TEXT = (
    "• Create two tokens that are copies of target permanent an opponent controls. "
    "They gain haste. At the beginning of the next end step, sacrifice them."
)
_EXCHANGE_OF_WORDS_TEXT = (
    "When this enchantment enters, choose two target creatures. "
    "For as long as this enchantment remains on the battlefield, exchange the text boxes of those creatures."
)
_EXTINCTION_EVENT_TEXT = (
    "Choose odd or even. Exile each creature with mana value of the chosen quality. (Zero is even.)"
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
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
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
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
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    if effect_extra:
        effect_payload.update(effect_extra)
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated p2-sa-15 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=cost if cost is not None else node.cost,
        effects=(effect_payload,),
        target_schema=target_schema if target_schema is not None else node.target_schema,
        event_condition=event_condition if event_condition is not None else node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_plan_for_all_outcomes_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Plan for All Outcomes' ETB library move and empower Jace 1 trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Plan for All Outcomes"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _PLAN_ETB_TEXT, material_line_for)
            or not _node_matches(face.nodes[1], _PLAN_EMPOWER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter.self",
            active_zone="battlefield",
            template_id="p2-sa-15-plan-etb-owner-library-v1",
            operation="plan_etb_owner_library_choice",
            mechanics=("triggered_ability", "library_top_or_bottom_owner_choice"),
            required_capabilities=PLAN_FOR_ALL_OUTCOMES_CAPS,
            reason="Plan for All Outcomes ETB requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            target_schema={"up_to": 1, "filter": "other_nonland_permanent"},
        )
        n1 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="spell.cast",
            active_zone="battlefield",
            template_id="p2-sa-15-plan-first-noncreature-empower-jace-v1",
            operation="plan_first_noncreature_empower_jace",
            mechanics=("triggered_ability", "empower_jace"),
            required_capabilities=PLAN_FOR_ALL_OUTCOMES_CAPS,
            reason="Plan for All Outcomes empower Jace trigger requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            event_condition={"spell_filter": "first_noncreature_each_turn", "controller_only": True},
            effect_extra={"empower_amount": 1},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_proteus_staff_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Proteus Staff's sorcery-speed activated ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Proteus Staff"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _PROTEUS_STAFF_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-sa-15-proteus-staff-v1",
            operation="proteus_staff_polymorph",
            mechanics=("activated_ability", "sorcery_timing", "library_reveal_until_creature"),
            required_capabilities=PROTEUS_STAFF_CAPS,
            reason="Proteus Staff requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            cost={"mana": "{2}{U}", "tap": True, "timing": "sorcery"},
            target_schema={"count": 1, "filter": "creature"},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_venser_fervent_forger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Venser, Fervent Forger's modal ETB while preserving Flash untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Venser, Fervent Forger" or len(face.nodes) != 4:
            updated.append(face)
            continue
        if (
            not face.nodes[0].exact
            or face.nodes[0].residual_ids
            or not _node_matches(face.nodes[1], _VENSER_HEADER_TEXT, material_line_for)
            or not _node_matches(face.nodes[2], _VENSER_MODE1_TEXT, material_line_for)
            or not _node_matches(face.nodes[3], _VENSER_MODE2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter.self",
            active_zone="battlefield",
            template_id="p2-sa-15-venser-modal-etb-v1",
            operation="venser_modal_etb_header",
            mechanics=("triggered_ability", "modal_choose_one"),
            required_capabilities=VENSER_FERVENT_FORGER_CAPS,
            reason="Venser, Fervent Forger modal ETB requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            effect_extra={"mode_count": 2, "choose_count": 1},
        )
        n2 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability_mode",
            event="permanent.enter.self",
            active_zone="battlefield",
            template_id="p2-sa-15-venser-mode-copy-spell-v1",
            operation="venser_mode_copy_opponent_spell_twice",
            mechanics=("copy_spell", "retarget_optional"),
            required_capabilities=VENSER_FERVENT_FORGER_CAPS,
            reason="Venser, Fervent Forger spell-copy mode requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            target_schema={"count": 1, "filter": "opponent_instant_or_sorcery_spell"},
            effect_extra={"copies": 2},
        )
        n3 = _wired_node(
            face=face,
            node=face.nodes[3],
            residuals=residuals,
            kind="triggered_ability_mode",
            event="permanent.enter.self",
            active_zone="battlefield",
            template_id="p2-sa-15-venser-mode-copy-permanent-v1",
            operation="venser_mode_two_hasty_permanent_copies",
            mechanics=("token_copy", "haste", "delayed_sacrifice_next_end_step"),
            required_capabilities=VENSER_FERVENT_FORGER_CAPS,
            reason="Venser, Fervent Forger token-copy mode requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            target_schema={"count": 1, "filter": "opponent_permanent"},
            effect_extra={"copies": 2, "grant_haste": True, "sacrifice_step": "next_end_step"},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], n1, n2, n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_exchange_of_words_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Exchange of Words' ETB text-box exchange trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Exchange of Words"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _EXCHANGE_OF_WORDS_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enter.self",
            active_zone="battlefield",
            template_id="p2-sa-15-exchange-of-words-v1",
            operation="exchange_text_boxes_duration",
            mechanics=("triggered_ability", "text_changing_effect", "layer_3"),
            required_capabilities=EXCHANGE_OF_WORDS_CAPS,
            reason="Exchange of Words requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            target_schema={"count": 2, "filter": "creature"},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_extinction_event_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Extinction Event's odd/even creature exile resolution."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Extinction Event"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _EXTINCTION_EVENT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-sa-15-extinction-event-v1",
            operation="extinction_event_parity_exile",
            mechanics=("spell_ability", "choose_parity", "mass_exile"),
            required_capabilities=EXTINCTION_EVENT_CAPS,
            reason="Extinction Event requires trusted sa-15 capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            effect_extra={"choices": ("odd", "even"), "zero_is_even": True},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Plan for All Outcomes"}),
        compile_plan_for_all_outcomes_faces,
        required_capabilities=PLAN_FOR_ALL_OUTCOMES_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Proteus Staff"}),
        compile_proteus_staff_faces,
        required_capabilities=PROTEUS_STAFF_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Venser, Fervent Forger"}),
        compile_venser_fervent_forger_faces,
        required_capabilities=VENSER_FERVENT_FORGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Exchange of Words"}),
        compile_exchange_of_words_faces,
        required_capabilities=EXCHANGE_OF_WORDS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Extinction Event"}),
        compile_extinction_event_faces,
        required_capabilities=EXTINCTION_EVENT_CAPS,
    ),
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
