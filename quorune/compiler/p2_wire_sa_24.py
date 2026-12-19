"""P2 face-handler wiring for Stage A ``sa-24`` (2026 Commander precon cards).

Covers all 6 cards in ``quorune/rules/p2_sa_24.py``:
- Kimoyo Beads (front:n1..n4 collapsed into modal end-step trigger with blink reset)
- Klaw, Master of Sound (front:n2, front:n3; front:n1 Deathtouch already exact and preserved)
- Lady Loki, Agent of Chaos (front:n1)
- Living Laser (front:n2; front:n1 Haste already exact and preserved)
- Loki, the Deceiver (front:n1; front:n2 Villain combat damage draw already exact and preserved)
- Love on the Battlefield (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

KIMOYO_BEADS_CAPABILITY = "trigger.end_step.kimoyo_beads_modal_unchosen_blink_reset"
KLAW_PLAY_FROM_EXILE_CAPABILITY = "trigger.play_from_exile.self_indestructible_eot"
KLAW_COMBAT_EXILE_PLAY_CAPABILITY = (
    "trigger.combat_damage.exile_opponent_top_facedown_play_any_mana"
)
LADY_LOKI_CAPABILITY = (
    "trigger.spell_cast.first_instant_sorcery_villain_exile_cascade_diff_damage"
)
LIVING_LASER_CAPABILITY = (
    "trigger.attack.token_copy_self_nonlegendary_per_discard_exile_end_step"
)
LOKI_DECEIVER_CAPABILITY = (
    "trigger.attack.token_copy_other_villain_nonlegendary_illusion_sacrifice_end_step"
)
LOVE_ON_BATTLEFIELD_CAPABILITY = (
    "trigger.attack.exactly_two_first_strike_draw_delayed_combat_counter"
)

KIMOYO_BEADS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KIMOYO_BEADS_CAPABILITY,
            "life.gain.fixed_public_scope",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

KLAW_PLAY_FROM_EXILE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KLAW_PLAY_FROM_EXILE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

KLAW_COMBAT_EXILE_PLAY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KLAW_COMBAT_EXILE_PLAY_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

KLAW_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(KLAW_PLAY_FROM_EXILE_CAPS) | set(KLAW_COMBAT_EXILE_PLAY_CAPS))
)

LADY_LOKI_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LADY_LOKI_CAPABILITY,
            "damage.amount.positive",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

LIVING_LASER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LIVING_LASER_CAPABILITY,
            "token.copy.optional_controlled_set",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

LOKI_DECEIVER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LOKI_DECEIVER_CAPABILITY,
            "token.copy.optional_controlled_set",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

LOVE_ON_BATTLEFIELD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LOVE_ON_BATTLEFIELD_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

_MARKER_FIELD = "p2_sa_24_version"

_KIMOYO_HEADER = "At the beginning of your end step, choose one that hasn't been chosen —"
_KIMOYO_AV = "• AV Bead — Draw a card."
_KIMOYO_COMM = "• Communication Bead — Create two 1/1 white Soldier creature tokens."
_KIMOYO_PRIME = (
    "• Prime Bead — You gain 3 life. Exile this artifact, then return it to the "
    "battlefield under its owner's control."
)

_KLAW_PLAY_EXILE_TEXT = (
    "Whenever you play a card from exile, Klaw gains indestructible until end of turn."
)
_KLAW_COMBAT_TEXT = (
    "Whenever Klaw deals combat damage to a player, look at the top card of that "
    "player's library, then exile it face down. You may play it for as long as it "
    "remains exiled. Mana of any type can be spent to cast a spell this way."
)

_LADY_LOKI_TEXT = (
    "Whenever you cast your first instant, sorcery, or Villain spell each turn, exile it, "
    "then exile cards from the top of your library until you exile a nonland card. "
    "Lady Loki deals damage to each opponent equal to the difference between that spell's "
    "mana value and that nonland card's mana value. You may cast that card without paying "
    "its mana cost."
)

_LIVING_LASER_TEXT = (
    "Whenever Living Laser attacks, for each card you've discarded this turn, create a "
    "token that's a copy of Living Laser, except the token isn't legendary. The tokens "
    "enter tapped and attacking. Exile the tokens at the beginning of the next end step."
)

_LOKI_DECEIVER_TEXT = (
    "Whenever Loki attacks, create a tapped and attacking token that's a copy of another "
    "target Villain you control, except it isn't legendary and it's an Illusion in "
    "addition to its other types. Sacrifice that token at the beginning of the next end step."
)

_LOVE_ON_BATTLEFIELD_TEXT = (
    "Whenever you attack with exactly two creatures, those creatures gain first strike "
    "until end of turn, then draw a card. Whenever either of those creatures deals combat "
    "damage to a player this combat, put a +1/+1 counter on it."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    expected = _norm_text(expected_text)
    return _norm_text(line) == expected or _norm_text(node.text) == expected


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str | None,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    span_override: SourceSpan | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = span_override or SourceSpan(node.span.start, node.span.end, node.span.line)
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
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-24 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=(effect_payload,),
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_kimoyo_beads_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Collapse Kimoyo Beads' 4 modal lines into one gated triggered_ability node."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Kimoyo Beads"
            or len(face.nodes) != 4
            or not _node_matches(face.nodes[0], _KIMOYO_HEADER, material_line_for)
            or not _node_matches(face.nodes[1], _KIMOYO_AV, material_line_for)
            or not _node_matches(face.nodes[2], _KIMOYO_COMM, material_line_for)
            or not _node_matches(face.nodes[3], _KIMOYO_PRIME, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        full_span = SourceSpan(
            face.nodes[0].span.start,
            face.nodes[3].span.end,
            face.nodes[0].span.line,
        )
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.begin",
            active_zone="battlefield",
            template_id="p2-sa-24-kimoyo-beads-modal-v1",
            operation="p2_sa_24_kimoyo_beads_end_step",
            mechanics=(
                "p2-sa-24-kimoyo-beads-modal-blink-reset",
                "cr-400-7-new-object-after-zone-change",
                "cr-700-2d-mode-not-chosen",
            ),
            required_capabilities=KIMOYO_BEADS_CAPS,
            reason=(
                "Kimoyo Beads requires an end-step modal trigger choosing an unchosen mode "
                "per incarnation with Prime Bead blinking it to reset chosen modes."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            span_override=full_span,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_klaw_master_of_sound_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Klaw, Master of Sound's front:n2 and front:n3 while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Klaw, Master of Sound"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _KLAW_PLAY_EXILE_TEXT, material_line_for)
            or not _node_matches(face.nodes[2], _KLAW_COMBAT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="card.played",
            active_zone="battlefield",
            template_id="p2-sa-24-klaw-play-from-exile-v1",
            operation="p2_sa_24_klaw_play_from_exile_trigger",
            mechanics=(
                "p2-sa-24-klaw-play-from-exile-indestructible",
                "cr-702-12-indestructible",
            ),
            required_capabilities=KLAW_PLAY_FROM_EXILE_CAPS,
            reason=(
                "Klaw, Master of Sound requires granting indestructible until end of turn "
                "whenever its controller plays a card from exile."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt.self",
            active_zone="battlefield",
            template_id="p2-sa-24-klaw-combat-exile-play-v1",
            operation="p2_sa_24_klaw_combat_damage_trigger",
            mechanics=(
                "p2-sa-24-klaw-facedown-exile-any-mana",
                "cr-406-3-face-down-exile",
                "cr-708-2-face-down-visibility",
            ),
            required_capabilities=KLAW_COMBAT_EXILE_PLAY_CAPS,
            reason=(
                "Klaw, Master of Sound requires exiling the damaged player's top card face "
                "down with persistent play permission and mana of any type to cast it."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2, wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_lady_loki_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Lady Loki, Agent of Chaos's front:n1 first-spell trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Lady Loki, Agent of Chaos"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _LADY_LOKI_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="spell.cast",
            active_zone="battlefield",
            template_id="p2-sa-24-lady-loki-chaos-cascade-v1",
            operation="p2_sa_24_lady_loki_trigger",
            mechanics=(
                "p2-sa-24-lady-loki-first-spell-mv-diff",
                "cr-118-9-without-paying-mana-cost",
                "cr-202-3-mana-value",
            ),
            required_capabilities=LADY_LOKI_CAPS,
            reason=(
                "Lady Loki, Agent of Chaos requires exiling the first instant/sorcery/Villain "
                "spell each turn, exiling until a nonland card, dealing the mana value difference "
                "to each opponent, and optionally casting that card for free."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_living_laser_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Living Laser's front:n2 attack trigger while preserving exact front:n1."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Living Laser"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _LIVING_LASER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-24-living-laser-attack-v1",
            operation="p2_sa_24_living_laser_attack_trigger",
            mechanics=(
                "p2-sa-24-living-laser-discard-scaled-copies",
                "cr-508-4-tapped-and-attacking",
                "cr-707-9b-copy-exception",
            ),
            required_capabilities=LIVING_LASER_CAPS,
            reason=(
                "Living Laser requires creating nonlegendary tapped-and-attacking self copies "
                "equal to cards discarded this turn and exiling them at the next end step."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_loki_the_deceiver_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Loki, the Deceiver's front:n1 attack trigger while preserving exact front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Loki, the Deceiver"
            or len(face.nodes) != 2
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[0], _LOKI_DECEIVER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-24-loki-deceiver-attack-v1",
            operation="p2_sa_24_loki_deceiver_attack_trigger",
            mechanics=(
                "p2-sa-24-loki-villain-illusion-copy",
                "cr-508-4-tapped-and-attacking",
                "cr-707-9b-copy-exception",
                "cr-707-9d-copy-additional-subtype",
            ),
            required_capabilities=LOKI_DECEIVER_CAPS,
            reason=(
                "Loki, the Deceiver requires creating a nonlegendary Illusion tapped-and-attacking "
                "token copy of another target Villain you control and sacrificing it at the next end step."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, face.nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_love_on_the_battlefield_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Love on the Battlefield's front:n1 attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Love on the Battlefield"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _LOVE_ON_BATTLEFIELD_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-24-love-on-the-battlefield-v1",
            operation="p2_sa_24_love_on_the_battlefield_trigger",
            mechanics=(
                "p2-sa-24-exact-two-attackers-delayed-counter",
                "cr-603-7-delayed-triggered-ability",
                "cr-702-7-first-strike",
            ),
            required_capabilities=LOVE_ON_BATTLEFIELD_CAPS,
            reason=(
                "Love on the Battlefield requires triggering only when attacking with exactly two "
                "creatures, granting them first strike, drawing a card, and setting delayed "
                "combat-damage +1/+1 counter triggers for this combat."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Kimoyo Beads"}),
        compile_kimoyo_beads_faces,
        required_capabilities=KIMOYO_BEADS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Klaw, Master of Sound"}),
        compile_klaw_master_of_sound_faces,
        required_capabilities=KLAW_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Lady Loki, Agent of Chaos"}),
        compile_lady_loki_faces,
        required_capabilities=LADY_LOKI_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Living Laser"}),
        compile_living_laser_faces,
        required_capabilities=LIVING_LASER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Loki, the Deceiver"}),
        compile_loki_the_deceiver_faces,
        required_capabilities=LOKI_DECEIVER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Love on the Battlefield"}),
        compile_love_on_the_battlefield_faces,
        required_capabilities=LOVE_ON_BATTLEFIELD_CAPS,
    ),
)

__all__ = [
    "KIMOYO_BEADS_CAPABILITY",
    "KIMOYO_BEADS_CAPS",
    "KLAW_ALL_CAPS",
    "KLAW_COMBAT_EXILE_PLAY_CAPABILITY",
    "KLAW_COMBAT_EXILE_PLAY_CAPS",
    "KLAW_PLAY_FROM_EXILE_CAPABILITY",
    "KLAW_PLAY_FROM_EXILE_CAPS",
    "LADY_LOKI_CAPABILITY",
    "LADY_LOKI_CAPS",
    "LIVING_LASER_CAPABILITY",
    "LIVING_LASER_CAPS",
    "LOKI_DECEIVER_CAPABILITY",
    "LOKI_DECEIVER_CAPS",
    "LOVE_ON_BATTLEFIELD_CAPABILITY",
    "LOVE_ON_BATTLEFIELD_CAPS",
    "P2_FACE_HANDLERS",
    "compile_kimoyo_beads_faces",
    "compile_klaw_master_of_sound_faces",
    "compile_lady_loki_faces",
    "compile_living_laser_faces",
    "compile_loki_the_deceiver_faces",
    "compile_love_on_the_battlefield_faces",
]
