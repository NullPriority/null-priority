"""P2 face-handler wiring for the ``p2-b46`` family.

Covers all 7 cards with baseline compiler residuals in ``quorune/rules/p2_b46.py``:
- Thieving Amalgam (front:n1, front:n2)
- Thundercloud Shaman (front:n1)
- Thundermane Dragon (front:n3; preserves exact front:n1 Flying and front:n2 top-library look)
- Timothar, Baron of Bats (front:n2; preserves exact front:n1 Ward—Discard a card)
- Trenzalore Clocktower (front:n1, front:n2)
- Ugin's Mastery (front:n1, front:n2)
- Ukkima, Stalking Shadow (front:n3; preserves exact front:n1:pairing, front:n1:search, front:n2)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

THIEVING_AMALGAM_CAPABILITY = "trigger.manifest.thieving_amalgam_upkeep_and_nonowned_drain"
THUNDERCLOUD_SHAMAN_CAPABILITY = "trigger.etb.giants_count_damage_nongiant_creatures"
THUNDERMANE_DRAGON_CAPABILITY = "static.library_top.cast_power4_creature_haste_eot"
TIMOTHAR_CAPABILITY = "trigger.dies.vampire_optional_exile_linked_bat_token"
TRENZALORE_CLOCKTOWER_CAPABILITY = "activation.clocktower.time_counter_mana_and_wheel"
UGINS_MASTERY_CAPABILITY = "trigger.manifest.colorless_creature_cast_and_power6_turn_face_up"
UKKIMA_CAPABILITY = "trigger.ltb.source_power_damage_and_life_gain"

THIEVING_AMALGAM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            THIEVING_AMALGAM_CAPABILITY,
            "keyword_action.manifest.card",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

THUNDERCLOUD_SHAMAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            THUNDERCLOUD_SHAMAN_CAPABILITY,
            "damage.result.replacement_order",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

THUNDERMANE_DRAGON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            THUNDERMANE_DRAGON_CAPABILITY,
            "combat.attack.haste",
            "library.visibility.top.static",
        }
    )
)

TIMOTHAR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TIMOTHAR_CAPABILITY,
            "card.exile.public_graveyard",
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

TRENZALORE_CLOCKTOWER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TRENZALORE_CLOCKTOWER_CAPABILITY,
            "library.shuffle.fixed_controller",
            "mana.activated.fixed_output",
            "permanent.exile.effect",
        }
    )
)

UGINS_MASTERY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            UGINS_MASTERY_CAPABILITY,
            "keyword_action.manifest.card",
            "permanent.face_up.effect",
            "state_query.permanent.face_down_creature",
            "trigger.event.face_down_entry",
            "trigger.event.normalized_public_action",
            "trigger.event.turn_face_up_actor",
            "trigger.placement.apnap",
        }
    )
)

UKKIMA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            UKKIMA_CAPABILITY,
            "damage.result.replacement_order",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_b46_version"

_THIEVING_AMALGAM_N1_TEXT = (
    "At the beginning of each opponent's upkeep, you manifest the top card of that player's library."
)
_THIEVING_AMALGAM_N2_TEXT = (
    "Whenever a creature you control but don't own dies, its owner loses 2 life and you gain 2 life."
)
_THUNDERCLOUD_SHAMAN_N1_TEXT = (
    "When this creature enters, it deals damage equal to the number of Giants you control "
    "to each non-Giant creature."
)
_THUNDERMANE_DRAGON_N3_TEXT = (
    "You may cast creature spells with power 4 or greater from the top of your library. "
    "If you cast a creature spell this way, it gains haste until end of turn."
)
_TIMOTHAR_N2_TEXT = (
    "Whenever another nontoken Vampire you control dies, you may pay {1} and exile it. "
    "If you do, create a 1/1 black Bat creature token with flying. It gains "
    '"When this token deals combat damage to a player, sacrifice it and return the exiled '
    'card to the battlefield tapped."'
)
_TRENZALORE_CLOCKTOWER_N1_TEXT = (
    "{T}: Add {U}. Put a time counter on Trenzalore Clocktower."
)
_TRENZALORE_CLOCKTOWER_N2_TEXT = (
    "{1}{U}, {T}, Remove twelve time counters from Trenzalore Clocktower and exile it: "
    "Shuffle your graveyard and hand into your library, then draw seven cards. "
    "Activate only if you control a Time Lord."
)
_UGINS_MASTERY_N1_TEXT = (
    "Whenever you cast a colorless creature spell, manifest the top card of your library."
)
_UGINS_MASTERY_N2_TEXT = (
    "Whenever you attack with creatures with total power 6 or greater, you may turn a "
    "face-down creature you control face up."
)
_UKKIMA_N3_TEXT = (
    "When Ukkima leaves the battlefield, it deals X damage to target player and you gain "
    "X life, where X is its power."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    expected = _norm_text(expected_text)
    return _norm_text(material_line_for(node.text)) == expected or _norm_text(node.text) == expected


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
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    if effect_extra:
        effect_payload.update(effect_extra)
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=(effect_payload,),
        capability_deps=required_capabilities,
        reason=reason,
        mechanics=mechanics,
        node_id=node.node_id,
        cost=cost,
        target_schema=target_schema,
        event_condition=event_condition,
        preserve_fields=frozenset({"cost", "target_schema", "event_condition"}),
        matcher=lambda _n, _mlf: True,
    )
    existing_ids = {r.residual_id for r in residuals}
    sentinel = OracleNode(
        node_id="__preserve__",
        kind="keyword",
        text="",
        span=node.span,
        active_zone=node.active_zone,
        event=None,
        lowerable=False,
        exact=True,
        residual_ids=tuple(sorted(existing_ids)),
    )
    target = node if not (node.exact and not node.residual_ids) else OracleNode(
        node_id=node.node_id,
        kind=node.kind,
        text=node.text,
        span=node.span,
        active_zone=node.active_zone,
        event=node.event,
        lowerable=node.lowerable,
        exact=False,
        cost=node.cost,
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        residual_ids=node.residual_ids,
    )
    temp_face = OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=(target, sentinel),
        residuals=tuple(residuals),
    )
    rewritten = rewrite_residual_nodes(
        (temp_face,),
        face_name=face.face_name,
        node_specs=(spec,),
        material_line_for=lambda t: t,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )[0]
    for res in rewritten.residuals:
        if res.residual_id not in existing_ids:
            residuals.append(res)
    return rewritten.nodes[0]


def _preserved_residuals(face: OracleFaceIR, replaced_residual_ids: set[str]) -> list[Any]:
    return [res for res in face.residuals if res.residual_id not in replaced_residual_ids]


def compile_thieving_amalgam_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Thieving Amalgam's opponent upkeep manifest and non-owned death drain triggers."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Thieving Amalgam" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n1, n2 = face.nodes
        if not (
            _node_matches(n1, _THIEVING_AMALGAM_N1_TEXT, material_line_for)
            and _node_matches(n2, _THIEVING_AMALGAM_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        replaced_ids = set(n1.residual_ids) | set(n2.residual_ids)
        residuals = _preserved_residuals(face, replaced_ids)
        wired_n1 = _wired_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            event="step.upkeep",
            active_zone="battlefield",
            template_id="thieving-amalgam-upkeep-manifest-v1",
            operation="thieving_amalgam_upkeep_manifest",
            mechanics=(
                "thieving-amalgam-upkeep-manifest",
                "cr-603-handling-triggered-abilities",
                "cr-701-34-manifest",
            ),
            required_capabilities=THIEVING_AMALGAM_CAPS,
            reason="Thieving Amalgam requires trusted manifest and trigger capability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.dies",
            active_zone="battlefield",
            template_id="thieving-amalgam-nonowned-death-drain-v1",
            operation="thieving_amalgam_nonowned_death_drain",
            mechanics=(
                "thieving-amalgam-nonowned-death-drain",
                "cr-603-handling-triggered-abilities",
                "cr-800-4a-player-departure",
            ),
            required_capabilities=THIEVING_AMALGAM_CAPS,
            reason="Thieving Amalgam requires trusted non-owned death drain trigger closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_thundercloud_shaman_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Thundercloud Shaman's ETB Giant-count damage trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Thundercloud Shaman" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n1 = face.nodes[0]
        if not _node_matches(n1, _THUNDERCLOUD_SHAMAN_N1_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _preserved_residuals(face, set(n1.residual_ids))
        wired_n1 = _wired_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enters_battlefield",
            active_zone="battlefield",
            template_id="thundercloud-shaman-etb-giant-damage-v1",
            operation="thundercloud_shaman_etb_giant_damage",
            mechanics=(
                "thundercloud-shaman-etb-giant-damage",
                "cr-603-handling-triggered-abilities",
                "cr-120-damage",
            ),
            required_capabilities=THUNDERCLOUD_SHAMAN_CAPS,
            reason="Thundercloud Shaman requires trusted resolution-time Giant-count damage closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_thundermane_dragon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Thundermane Dragon's top-of-library power-4+ creature cast permission with EOT haste."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Thundermane Dragon" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n1, n2, n3 = face.nodes
        if not _node_matches(n3, _THUNDERMANE_DRAGON_N3_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _preserved_residuals(face, set(n3.residual_ids))
        wired_n3 = _wired_node(
            face=face,
            node=n3,
            residuals=residuals,
            kind="static_ability",
            event="static.continuous",
            active_zone="battlefield",
            template_id="thundermane-dragon-library-top-cast-haste-v1",
            operation="thundermane_dragon_library_top_cast_haste",
            mechanics=(
                "thundermane-dragon-library-top-cast-haste",
                "cr-601-2-casting-spells",
                "cr-702-10-haste",
            ),
            required_capabilities=THUNDERMANE_DRAGON_CAPS,
            reason="Thundermane Dragon requires trusted library-top cast permission and haste grant closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2, wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_timothar_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Timothar, Baron of Bats' dies trigger creating linked Bat tokens."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Timothar, Baron of Bats" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n1, n2 = face.nodes
        if not _node_matches(n2, _TIMOTHAR_N2_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _preserved_residuals(face, set(n2.residual_ids))
        wired_n2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.dies",
            active_zone="battlefield",
            template_id="timothar-vampire-dies-linked-bat-token-v1",
            operation="timothar_vampire_dies_linked_bat_token",
            mechanics=(
                "timothar-vampire-dies-linked-bat-token",
                "cr-603-handling-triggered-abilities",
                "cr-607-linked-abilities",
            ),
            required_capabilities=TIMOTHAR_CAPS,
            reason="Timothar, Baron of Bats requires trusted linked-exile Bat token trigger closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_trenzalore_clocktower_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Trenzalore Clocktower's time-counter mana ability and twelve-counter wheel ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Trenzalore Clocktower" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n1, n2 = face.nodes
        if not (
            _node_matches(n1, _TRENZALORE_CLOCKTOWER_N1_TEXT, material_line_for)
            and _node_matches(n2, _TRENZALORE_CLOCKTOWER_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        replaced_ids = set(n1.residual_ids) | set(n2.residual_ids)
        residuals = _preserved_residuals(face, replaced_ids)
        wired_n1 = _wired_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="mana_ability",
            event="ability.activate",
            active_zone="battlefield",
            template_id="trenzalore-clocktower-mana-time-counter-v1",
            operation="trenzalore_clocktower_mana_time_counter",
            mechanics=(
                "trenzalore-clocktower-mana-time-counter",
                "cr-605-mana-abilities",
            ),
            required_capabilities=TRENZALORE_CLOCKTOWER_CAPS,
            reason="Trenzalore Clocktower requires trusted time-counter mana ability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="activated_ability",
            event="ability.activate",
            active_zone="battlefield",
            template_id="trenzalore-clocktower-twelve-counter-wheel-v1",
            operation="trenzalore_clocktower_twelve_counter_wheel",
            mechanics=(
                "trenzalore-clocktower-twelve-counter-wheel",
                "cr-602-activating-activated-abilities",
            ),
            required_capabilities=TRENZALORE_CLOCKTOWER_CAPS,
            reason="Trenzalore Clocktower requires trusted twelve-counter exile wheel ability closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ugins_mastery_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ugin's Mastery's colorless-creature manifest and power-6+ attack turn-face-up triggers."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Ugin's Mastery" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n1, n2 = face.nodes
        if not (
            _node_matches(n1, _UGINS_MASTERY_N1_TEXT, material_line_for)
            and _node_matches(n2, _UGINS_MASTERY_N2_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        replaced_ids = set(n1.residual_ids) | set(n2.residual_ids)
        residuals = _preserved_residuals(face, replaced_ids)
        wired_n1 = _wired_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            event="spell.cast",
            active_zone="battlefield",
            template_id="ugins-mastery-colorless-cast-manifest-v1",
            operation="ugins_mastery_colorless_cast_manifest",
            mechanics=(
                "ugins-mastery-colorless-cast-manifest",
                "cr-603-handling-triggered-abilities",
                "cr-701-34-manifest",
            ),
            required_capabilities=UGINS_MASTERY_CAPS,
            reason="Ugin's Mastery requires trusted manifest and cast-trigger closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="ugins-mastery-power6-attack-turn-face-up-v1",
            operation="ugins_mastery_power6_attack_turn_face_up",
            mechanics=(
                "ugins-mastery-power6-attack-turn-face-up",
                "cr-603-handling-triggered-abilities",
                "cr-708-face-down-spells-and-permanents",
            ),
            required_capabilities=UGINS_MASTERY_CAPS,
            reason="Ugin's Mastery requires trusted turn-face-up attack-trigger closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ukkima_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ukkima, Stalking Shadow's leaves-the-battlefield power damage + life gain trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Ukkima, Stalking Shadow" or len(face.nodes) != 4:
            updated.append(face)
            continue
        n1, n2, n3, n4 = face.nodes
        if not _node_matches(n4, _UKKIMA_N3_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _preserved_residuals(face, set(n4.residual_ids))
        wired_n4 = _wired_node(
            face=face,
            node=n4,
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.leaves_battlefield",
            active_zone="battlefield",
            template_id="ukkima-ltb-power-damage-life-gain-v1",
            operation="ukkima_ltb_power_damage_life_gain",
            mechanics=(
                "ukkima-ltb-power-damage-life-gain",
                "cr-603-handling-triggered-abilities",
                "cr-608-2h-last-known-information",
            ),
            required_capabilities=UKKIMA_CAPS,
            reason="Ukkima, Stalking Shadow requires trusted LTB last-known-power damage and life-gain closure.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2, n3, wired_n4),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Thieving Amalgam"}),
        compile_thieving_amalgam_faces,
        required_capabilities=THIEVING_AMALGAM_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Thundercloud Shaman"}),
        compile_thundercloud_shaman_faces,
        required_capabilities=THUNDERCLOUD_SHAMAN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Thundermane Dragon"}),
        compile_thundermane_dragon_faces,
        required_capabilities=THUNDERMANE_DRAGON_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Timothar, Baron of Bats"}),
        compile_timothar_faces,
        required_capabilities=TIMOTHAR_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Trenzalore Clocktower"}),
        compile_trenzalore_clocktower_faces,
        required_capabilities=TRENZALORE_CLOCKTOWER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ugin's Mastery"}),
        compile_ugins_mastery_faces,
        required_capabilities=UGINS_MASTERY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ukkima, Stalking Shadow"}),
        compile_ukkima_faces,
        required_capabilities=UKKIMA_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "THIEVING_AMALGAM_CAPABILITY",
    "THIEVING_AMALGAM_CAPS",
    "THUNDERCLOUD_SHAMAN_CAPABILITY",
    "THUNDERCLOUD_SHAMAN_CAPS",
    "THUNDERMANE_DRAGON_CAPABILITY",
    "THUNDERMANE_DRAGON_CAPS",
    "TIMOTHAR_CAPABILITY",
    "TIMOTHAR_CAPS",
    "TRENZALORE_CLOCKTOWER_CAPABILITY",
    "TRENZALORE_CLOCKTOWER_CAPS",
    "UGINS_MASTERY_CAPABILITY",
    "UGINS_MASTERY_CAPS",
    "UKKIMA_CAPABILITY",
    "UKKIMA_CAPS",
    "compile_thieving_amalgam_faces",
    "compile_thundercloud_shaman_faces",
    "compile_thundermane_dragon_faces",
    "compile_timothar_faces",
    "compile_trenzalore_clocktower_faces",
    "compile_ugins_mastery_faces",
    "compile_ukkima_faces",
]
