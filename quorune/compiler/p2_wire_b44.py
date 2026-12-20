"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b44.py`` cards.

Covers all 7 cards in family ``p2-b44``:
- Suffer the Past
- Summon: Esper Valigarmanda
- Summon: Good King Mog XII
- Summon: Kujata
- Summon: Magus Sisters
- Summon: Valefor
- Summoner's Sending

Each handler preserves already-exact nodes (such as printed keyword abilities and
already-exact ordinary Saga chapter nodes under a verified registry) and replaces
only the card's residual nodes with typed, capability-gated ``OracleNode`` entries
(``lowerable=False`` because the helpers execute outside generic ``SemanticProgram``
ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

# Card names
SUFFER_THE_PAST_NAME = "Suffer the Past"
SUMMON_ESPER_VALIGARMANDA_NAME = "Summon: Esper Valigarmanda"
SUMMON_GOOD_KING_MOG_XII_NAME = "Summon: Good King Mog XII"
SUMMON_KUJATA_NAME = "Summon: Kujata"
SUMMON_MAGUS_SISTERS_NAME = "Summon: Magus Sisters"
SUMMON_VALEFOR_NAME = "Summon: Valefor"
SUMMONERS_SENDING_NAME = "Summoner's Sending"

# Canonical oracle IDs (verified against pinned cards.sqlite3)
P2_WIRE_B44_ORACLE_IDS: dict[str, str] = {
    SUFFER_THE_PAST_NAME: "edf46ef0-159d-4f0b-ae14-14e0c8446382",
    SUMMON_ESPER_VALIGARMANDA_NAME: "cecd2f49-8ccb-472d-9cf1-fd0f4d93546d",
    SUMMON_GOOD_KING_MOG_XII_NAME: "2148820c-85b6-4598-adf2-10873001a779",
    SUMMON_KUJATA_NAME: "9fe77f70-85cf-4a18-9451-2fad4c341f07",
    SUMMON_MAGUS_SISTERS_NAME: "06f11ff8-cc99-411d-b00b-464ba4b7b87d",
    SUMMON_VALEFOR_NAME: "67d29e56-9ca8-46bc-9ee0-20184e867ce4",
    SUMMONERS_SENDING_NAME: "46b01055-4839-4b95-aa53-b954e9669e03",
}

# Capability IDs
SUFFER_THE_PAST_CAPABILITY = "spell.graveyard.exile_x_target_life_swing"
SUMMON_ESPER_VALIGARMANDA_CAPABILITY = "saga.valigarmanda.linked_exile_mana_cast"
SUMMON_GOOD_KING_MOG_XII_CAPABILITY = "saga.good_king_mog_xii.delayed_copy_non_saga_token"
SUMMON_KUJATA_CAPABILITY = "saga.kujata.chapters_and_reflexive_discard_burn"
SUMMON_MAGUS_SISTERS_CAPABILITY = "saga.magus_sisters.random_modal_shield_fight"
SUMMON_VALEFOR_CAPABILITY = "saga.valefor.turn_order_greatest_mv_bounce_stun"
SUMMONERS_SENDING_CAPABILITY = "trigger.end_step.exile_creature_gy_spirit_mv4"

P2_WIRE_B44_CAPABILITIES: dict[str, str] = {
    SUFFER_THE_PAST_NAME: SUFFER_THE_PAST_CAPABILITY,
    SUMMON_ESPER_VALIGARMANDA_NAME: SUMMON_ESPER_VALIGARMANDA_CAPABILITY,
    SUMMON_GOOD_KING_MOG_XII_NAME: SUMMON_GOOD_KING_MOG_XII_CAPABILITY,
    SUMMON_KUJATA_NAME: SUMMON_KUJATA_CAPABILITY,
    SUMMON_MAGUS_SISTERS_NAME: SUMMON_MAGUS_SISTERS_CAPABILITY,
    SUMMON_VALEFOR_NAME: SUMMON_VALEFOR_CAPABILITY,
    SUMMONERS_SENDING_NAME: SUMMONERS_SENDING_CAPABILITY,
}

# Capability dependency tuples (sorted)
SUFFER_THE_PAST_DEPENDENCIES: tuple[str, ...] = (SUFFER_THE_PAST_CAPABILITY,)
SUMMON_ESPER_VALIGARMANDA_DEPENDENCIES: tuple[str, ...] = (
    SUMMON_ESPER_VALIGARMANDA_CAPABILITY,
)
SUMMON_GOOD_KING_MOG_XII_DEPENDENCIES: tuple[str, ...] = (
    SUMMON_GOOD_KING_MOG_XII_CAPABILITY,
)
SUMMON_KUJATA_DEPENDENCIES: tuple[str, ...] = (SUMMON_KUJATA_CAPABILITY,)
SUMMON_MAGUS_SISTERS_DEPENDENCIES: tuple[str, ...] = (SUMMON_MAGUS_SISTERS_CAPABILITY,)
SUMMON_VALEFOR_DEPENDENCIES: tuple[str, ...] = (SUMMON_VALEFOR_CAPABILITY,)
SUMMONERS_SENDING_DEPENDENCIES: tuple[str, ...] = (SUMMONERS_SENDING_CAPABILITY,)

# Template IDs
SUFFER_THE_PAST_TEMPLATE_ID = "suffer-the-past-exile-x-life-swing-v1"
VALIGARMANDA_CH1_TEMPLATE_ID = "summon-esper-valigarmanda-chapter-1-v1"
VALIGARMANDA_CH234_TEMPLATE_ID = "summon-esper-valigarmanda-chapter-234-v1"
MOG_XII_CH23_TEMPLATE_ID = "summon-good-king-mog-xii-chapter-23-v1"
KUJATA_CH3_TEMPLATE_ID = "summon-kujata-chapter-3-v1"
MAGUS_SISTERS_MODAL_TEMPLATE_ID = "summon-magus-sisters-modal-chapter-v1"
VALEFOR_CH1_TEMPLATE_ID = "summon-valefor-chapter-1-v1"
SUMMONERS_SENDING_TEMPLATE_ID = "summoners-sending-end-step-spirit-v1"

# Canonical oracle clause text (normalized whitespace) for exact matching.
_SUFFER_THE_PAST_TEXT = (
    "Exile X target cards from target player's graveyard. For each card exiled this way, "
    "that player loses 1 life and you gain 1 life."
)
_VALIGARMANDA_CH1_TEXT = "I — Exile an instant or sorcery card from each graveyard."
_VALIGARMANDA_CH234_TEXT = (
    "II, III, IV — Add {R} for each lore counter on this Saga. You may cast an instant or "
    "sorcery card exiled with this Saga, and mana of any type can be spent to cast that spell."
)
_MOG_XII_CH23_TEXT = (
    "II, III — Whenever you cast a noncreature spell this turn, create a token that's a "
    "copy of a non-Saga token you control."
)
_KUJATA_CH3_TEXT = (
    "III — Fire — Discard a card, then draw two cards. When you discard a card this way, "
    "this creature deals damage equal to that card's mana value to each opponent."
)
_MAGUS_HEADER_TEXT = "I, II, III — Choose one at random —"
_MAGUS_COMBINE_TEXT = "• Combine Powers! — Put three +1/+1 counters on target creature."
_MAGUS_DEFENSE_TEXT = "• Defense! — Put a shield counter on target creature. You gain 3 life."
_MAGUS_FIGHT_TEXT = "• Fight! — This creature fights up to one target creature an opponent controls."
_VALEFOR_CH1_TEXT = (
    "I — Sonic Wings — Each opponent chooses a creature with the greatest mana value among "
    "creatures they control. Return those creatures to their owners' hands."
)
_SUMMONERS_SENDING_TEXT = (
    "At the beginning of your end step, you may exile target creature card from a graveyard. "
    "If you do, create a 1/1 white Spirit creature token with flying. Put a +1/+1 counter on "
    "it if the exiled card's mana value is 4 or greater."
)


def _norm(text: str, material_line_for: Any) -> str:
    return normalize_line(material_line_for(text))


def _kept_residuals_for_nodes(face: OracleFaceIR, replaced_indices: set[int]) -> list[Any]:
    removed_ids = {
        rid
        for idx, node in enumerate(face.nodes)
        if idx in replaced_indices
        for rid in node.residual_ids
    }
    return [r for r in face.residuals if r.residual_id not in removed_ids]


def _make_gated_node(
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    *,
    kind: str,
    active_zone: str,
    template_id: str,
    effect: dict[str, Any],
    mechanics: tuple[str, ...],
    reason: str,
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    event: str | None = None,
    event_condition: dict[str, Any] | None = None,
    override_text: str | None = None,
    override_span: SourceSpan | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = (
        override_span
        if override_span is not None
        else SourceSpan(node.span.start, node.span.end, node.span.line)
    )
    text = (
        override_text
        if override_text is not None
        else face.oracle_text[span.start : span.end]
    )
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
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=(effect,),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_suffer_the_past_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Suffer the Past ({X}{B} Instant)."""
    updated: list[OracleFaceIR] = []
    target_norm = _norm(_SUFFER_THE_PAST_TEXT, material_line_for)
    for face in faces:
        if face.face_name != SUFFER_THE_PAST_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if _norm(node.text, material_line_for) != target_norm:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        new_node = _make_gated_node(
            face,
            node,
            residuals,
            kind="spell_ability",
            active_zone="stack",
            template_id=SUFFER_THE_PAST_TEMPLATE_ID,
            effect={"op": "p2_b44_suffer_the_past", "version": 1},
            mechanics=(
                "p2-b44-suffer-the-past",
                "cr-115-targets",
                "cr-608-resolving-spells-and-abilities",
            ),
            reason=(
                "Suffer the Past requires X-target graveyard exile with life loss/gain "
                "equal to actually exiled count as a single life-gain event."
            ),
            dependencies=SUFFER_THE_PAST_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_valigarmanda_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Summon: Esper Valigarmanda chapter abilities, preserving keyword node."""
    updated: list[OracleFaceIR] = []
    ch1_norm = _norm(_VALIGARMANDA_CH1_TEXT, material_line_for)
    ch234_norm = _norm(_VALIGARMANDA_CH234_TEXT, material_line_for)
    for face in faces:
        if face.face_name != SUMMON_ESPER_VALIGARMANDA_NAME:
            updated.append(face)
            continue
        replaced: set[int] = set()
        for idx, node in enumerate(face.nodes):
            norm_text = _norm(node.text, material_line_for)
            if norm_text in (ch1_norm, ch234_norm):
                replaced.add(idx)
        if replaced != {0, 1} or len(face.nodes) < 2:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, replaced)
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(face.nodes):
            if idx not in replaced:
                new_nodes.append(node)
                continue
            if idx == 0:
                new_nodes.append(
                    _make_gated_node(
                        face,
                        node,
                        residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="saga.chapter",
                        event_condition={"chapters": [1]},
                        template_id=VALIGARMANDA_CH1_TEMPLATE_ID,
                        effect={"op": "p2_b44_valigarmanda_ch1", "version": 1},
                        mechanics=(
                            "p2-b44-summon-esper-valigarmanda",
                            "cr-607-linked-abilities",
                            "cr-714-saga-cards",
                        ),
                        reason=(
                            "Summon: Esper Valigarmanda Chapter I requires linked exile of "
                            "an instant or sorcery card from each graveyard."
                        ),
                        dependencies=SUMMON_ESPER_VALIGARMANDA_DEPENDENCIES,
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
            else:
                new_nodes.append(
                    _make_gated_node(
                        face,
                        node,
                        residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="saga.chapter",
                        event_condition={"chapters": [2, 3, 4]},
                        template_id=VALIGARMANDA_CH234_TEMPLATE_ID,
                        effect={
                            "op": "p2_b44_valigarmanda_ch234",
                            "version": 1,
                            "uses_stack": True,
                            "is_mana_ability": False,
                        },
                        mechanics=(
                            "p2-b44-summon-esper-valigarmanda",
                            "cr-603-handling-triggered-abilities",
                            "cr-607-linked-abilities",
                            "cr-714-saga-cards",
                        ),
                        reason=(
                            "Summon: Esper Valigarmanda Chapters II-IV require non-mana-ability "
                            "mana addition and casting a linked exiled spell during resolution."
                        ),
                        dependencies=SUMMON_ESPER_VALIGARMANDA_DEPENDENCIES,
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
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


def compile_good_king_mog_xii_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Summon: Good King Mog XII Chapters II-III, preserving exact Ch I/IV and keywords."""
    updated: list[OracleFaceIR] = []
    ch23_norm = _norm(_MOG_XII_CH23_TEXT, material_line_for)
    for face in faces:
        if face.face_name != SUMMON_GOOD_KING_MOG_XII_NAME:
            updated.append(face)
            continue
        target_idx = next(
            (i for i, n in enumerate(face.nodes) if _norm(n.text, material_line_for) == ch23_norm),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {target_idx})
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(face.nodes):
            if idx != target_idx:
                new_nodes.append(node)
                continue
            new_nodes.append(
                _make_gated_node(
                    face,
                    node,
                    residuals,
                    kind="triggered_ability",
                    active_zone="battlefield",
                    event="saga.chapter",
                    event_condition={"chapters": [2, 3]},
                    template_id=MOG_XII_CH23_TEMPLATE_ID,
                    effect={"op": "p2_b44_mog_xii_ch23", "version": 1},
                    mechanics=(
                        "p2-b44-summon-good-king-mog-xii",
                        "cr-603-handling-triggered-abilities",
                        "cr-707-copying-objects",
                        "cr-714-saga-cards",
                    ),
                    reason=(
                        "Summon: Good King Mog XII Chapters II-III require a turn-scoped "
                        "delayed trigger that copies a non-Saga token on noncreature spell cast."
                    ),
                    dependencies=SUMMON_GOOD_KING_MOG_XII_DEPENDENCIES,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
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


def compile_kujata_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Summon: Kujata Chapter III, preserving exact Ch I/II and keywords."""
    updated: list[OracleFaceIR] = []
    ch3_norm = _norm(_KUJATA_CH3_TEXT, material_line_for)
    for face in faces:
        if face.face_name != SUMMON_KUJATA_NAME:
            updated.append(face)
            continue
        target_idx = next(
            (i for i, n in enumerate(face.nodes) if _norm(n.text, material_line_for) == ch3_norm),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {target_idx})
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(face.nodes):
            if idx != target_idx:
                new_nodes.append(node)
                continue
            new_nodes.append(
                _make_gated_node(
                    face,
                    node,
                    residuals,
                    kind="triggered_ability",
                    active_zone="battlefield",
                    event="saga.chapter",
                    event_condition={"chapters": [3]},
                    template_id=KUJATA_CH3_TEMPLATE_ID,
                    effect={"op": "p2_b44_kujata_ch3", "version": 1},
                    mechanics=(
                        "p2-b44-summon-kujata",
                        "cr-603-handling-triggered-abilities",
                        "cr-714-saga-cards",
                    ),
                    reason=(
                        "Summon: Kujata Chapter III requires discard-then-draw with a "
                        "reflexive trigger dealing discarded mana value damage to each opponent."
                    ),
                    dependencies=SUMMON_KUJATA_DEPENDENCIES,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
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


def compile_magus_sisters_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Summon: Magus Sisters modal chapter header + 3 bullets, preserving keyword node."""
    updated: list[OracleFaceIR] = []
    expected_norms = (
        _norm(_MAGUS_HEADER_TEXT, material_line_for),
        _norm(_MAGUS_COMBINE_TEXT, material_line_for),
        _norm(_MAGUS_DEFENSE_TEXT, material_line_for),
        _norm(_MAGUS_FIGHT_TEXT, material_line_for),
    )
    for face in faces:
        if face.face_name != SUMMON_MAGUS_SISTERS_NAME or len(face.nodes) < 4:
            updated.append(face)
            continue
        actual_norms = tuple(_norm(n.text, material_line_for) for n in face.nodes[:4])
        if actual_norms != expected_norms:
            updated.append(face)
            continue
        replaced = {0, 1, 2, 3}
        residuals = _kept_residuals_for_nodes(face, replaced)
        start = face.nodes[0].span.start
        end = face.nodes[3].span.end
        combined_span = SourceSpan(start, end, face.nodes[0].span.line)
        combined_text = face.oracle_text[start:end]
        modal_node = _make_gated_node(
            face,
            face.nodes[0],
            residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="saga.chapter",
            event_condition={"chapters": [1, 2, 3]},
            template_id=MAGUS_SISTERS_MODAL_TEMPLATE_ID,
            effect={"op": "p2_b44_magus_sisters_modal", "version": 1},
            mechanics=(
                "p2-b44-summon-magus-sisters",
                "cr-122-counters",
                "cr-701-fight",
                "cr-714-saga-cards",
            ),
            reason=(
                "Summon: Magus Sisters requires random eligible-mode selection before "
                "targets, shield counters, and up-to-one fight."
            ),
            dependencies=SUMMON_MAGUS_SISTERS_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            override_text=combined_text,
            override_span=combined_span,
        )
        new_nodes = (modal_node, *face.nodes[4:])
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=new_nodes,
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_valefor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Summon: Valefor Chapter I, preserving exact Ch II-IV and keyword node."""
    updated: list[OracleFaceIR] = []
    ch1_norm = _norm(_VALEFOR_CH1_TEXT, material_line_for)
    for face in faces:
        if face.face_name != SUMMON_VALEFOR_NAME:
            updated.append(face)
            continue
        target_idx = next(
            (i for i, n in enumerate(face.nodes) if _norm(n.text, material_line_for) == ch1_norm),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {target_idx})
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(face.nodes):
            if idx != target_idx:
                new_nodes.append(node)
                continue
            new_nodes.append(
                _make_gated_node(
                    face,
                    node,
                    residuals,
                    kind="triggered_ability",
                    active_zone="battlefield",
                    event="saga.chapter",
                    event_condition={"chapters": [1]},
                    template_id=VALEFOR_CH1_TEMPLATE_ID,
                    effect={"op": "p2_b44_valefor_ch1", "version": 1},
                    mechanics=(
                        "p2-b44-summon-valefor",
                        "cr-603-handling-triggered-abilities",
                        "cr-714-saga-cards",
                    ),
                    reason=(
                        "Summon: Valefor Chapter I requires turn-order opponent choice of "
                        "greatest-mana-value creature with simultaneous return to owners' hands."
                    ),
                    dependencies=SUMMON_VALEFOR_DEPENDENCIES,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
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


def compile_summoners_sending_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Summoner's Sending end-step trigger."""
    updated: list[OracleFaceIR] = []
    target_norm = _norm(_SUMMONERS_SENDING_TEXT, material_line_for)
    for face in faces:
        if face.face_name != SUMMONERS_SENDING_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if _norm(node.text, material_line_for) != target_norm:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        new_node = _make_gated_node(
            face,
            node,
            residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="step.end",
            event_condition={"player": "controller"},
            template_id=SUMMONERS_SENDING_TEMPLATE_ID,
            effect={"op": "p2_b44_summoners_sending", "version": 1},
            mechanics=(
                "p2-b44-summoners-sending",
                "cr-111-tokens",
                "cr-603-handling-triggered-abilities",
            ),
            reason=(
                "Summoner's Sending requires an end-step optional creature graveyard exile "
                "creating a 1/1 flying Spirit with a conditional +1/+1 counter at MV >= 4."
            ),
            dependencies=SUMMONERS_SENDING_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({SUFFER_THE_PAST_NAME}),
        compile_fn=compile_suffer_the_past_faces,
        required_capabilities=SUFFER_THE_PAST_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SUMMON_ESPER_VALIGARMANDA_NAME}),
        compile_fn=compile_valigarmanda_faces,
        required_capabilities=SUMMON_ESPER_VALIGARMANDA_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SUMMON_GOOD_KING_MOG_XII_NAME}),
        compile_fn=compile_good_king_mog_xii_faces,
        required_capabilities=SUMMON_GOOD_KING_MOG_XII_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SUMMON_KUJATA_NAME}),
        compile_fn=compile_kujata_faces,
        required_capabilities=SUMMON_KUJATA_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SUMMON_MAGUS_SISTERS_NAME}),
        compile_fn=compile_magus_sisters_faces,
        required_capabilities=SUMMON_MAGUS_SISTERS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SUMMON_VALEFOR_NAME}),
        compile_fn=compile_valefor_faces,
        required_capabilities=SUMMON_VALEFOR_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SUMMONERS_SENDING_NAME}),
        compile_fn=compile_summoners_sending_faces,
        required_capabilities=SUMMONERS_SENDING_DEPENDENCIES,
    ),
)

__all__ = [
    "KUJATA_CH3_TEMPLATE_ID",
    "MAGUS_SISTERS_MODAL_TEMPLATE_ID",
    "MOG_XII_CH23_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
    "P2_WIRE_B44_CAPABILITIES",
    "P2_WIRE_B44_ORACLE_IDS",
    "SUFFER_THE_PAST_CAPABILITY",
    "SUFFER_THE_PAST_DEPENDENCIES",
    "SUFFER_THE_PAST_NAME",
    "SUFFER_THE_PAST_TEMPLATE_ID",
    "SUMMONERS_SENDING_CAPABILITY",
    "SUMMONERS_SENDING_DEPENDENCIES",
    "SUMMONERS_SENDING_NAME",
    "SUMMONERS_SENDING_TEMPLATE_ID",
    "SUMMON_ESPER_VALIGARMANDA_CAPABILITY",
    "SUMMON_ESPER_VALIGARMANDA_DEPENDENCIES",
    "SUMMON_ESPER_VALIGARMANDA_NAME",
    "SUMMON_GOOD_KING_MOG_XII_CAPABILITY",
    "SUMMON_GOOD_KING_MOG_XII_DEPENDENCIES",
    "SUMMON_GOOD_KING_MOG_XII_NAME",
    "SUMMON_KUJATA_CAPABILITY",
    "SUMMON_KUJATA_DEPENDENCIES",
    "SUMMON_KUJATA_NAME",
    "SUMMON_MAGUS_SISTERS_CAPABILITY",
    "SUMMON_MAGUS_SISTERS_DEPENDENCIES",
    "SUMMON_MAGUS_SISTERS_NAME",
    "SUMMON_VALEFOR_CAPABILITY",
    "SUMMON_VALEFOR_DEPENDENCIES",
    "SUMMON_VALEFOR_NAME",
    "VALEFOR_CH1_TEMPLATE_ID",
    "VALIGARMANDA_CH1_TEMPLATE_ID",
    "VALIGARMANDA_CH234_TEMPLATE_ID",
    "compile_good_king_mog_xii_faces",
    "compile_kujata_faces",
    "compile_magus_sisters_faces",
    "compile_suffer_the_past_faces",
    "compile_summoners_sending_faces",
    "compile_valefor_faces",
    "compile_valigarmanda_faces",
]
