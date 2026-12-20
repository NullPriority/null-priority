"""P2 face-handler wiring for the ``p2-b41`` family.

Covers all 7 cards in ``quorune/rules/p2_b41.py``:
- ``Reyhan, Last of the Abzan`` (``front:n2`` wired; already-exact ``front:n1`` and ``front:n3`` preserved untouched)
- ``Rose Room Treasurer`` (``front:n1``)
- ``Ruinous Intrusion`` (``front:n1``)
- ``Scrap Mastery`` (``front:n1``)
- ``Sephiroth, Fallen Hero`` (``front:n1``, ``front:n2``)
- ``Setzer, Wandering Gambler`` (``front:n1``, ``front:n2``, ``front:n3``)
- ``Seven of Nine, Tertiary Adjunct`` (``front:n1``)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

REYHAN_CAPABILITY = "counters.zone_change.transfer_plus_one_counters_dies_or_command"
ROSE_ROOM_CAPABILITY = "trigger.alliance.resolution_count_treasure_or_reflexive_x_damage"
RUINOUS_INTRUSION_CAPABILITY = "removal.exile.artifact_or_enchantment_and_lki_mv_counters"
SCRAP_MASTERY_CAPABILITY = "zone.mass_swap.graveyard_artifacts_exile_sacrifice_return"
SEPHIROTH_CAPABILITY = "combat.modified.jenova_base_pt_and_graveyard_reunion"
SETZER_CAPABILITY = "token.vehicle_blackjack_and_coin_flip_win_treasures"
SEVEN_OF_NINE_CAPABILITY = "activated.loot.reflexive_nonland_discard_charge_counters"

REYHAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REYHAN_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

ROSE_ROOM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ROSE_ROOM_CAPABILITY,
            "damage.amount.positive",
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

RUINOUS_INTRUSION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RUINOUS_INTRUSION_CAPABILITY,
            "counter.producer.fixed_effect",
            "permanent.exile.effect",
            "zone.change.destination_replacement",
        }
    )
)

SCRAP_MASTERY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SCRAP_MASTERY_CAPABILITY,
            "card.exile.public_graveyard",
            "zone.change.destination_replacement",
        }
    )
)

SEPHIROTH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SEPHIROTH_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "zone.self_move.activated",
        }
    )
)

SETZER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SETZER_CAPABILITY,
            "token.creation.fixed_definition",
            "token.creation.fixed_vehicle_crew",
            "trigger.event.qualified_damage_singular",
            "trigger.placement.apnap",
        }
    )
)

SEVEN_OF_NINE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SEVEN_OF_NINE_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.placement.apnap",
            "zone.discard.typed_cause",
            "zone.draw.library_to_hand",
        }
    )
)

_MARKER_FIELD = "p2_b41_version"

_REYHAN_TRIGGER_TEXT = (
    "Whenever a creature you control dies or is put into the command zone, "
    "if it had one or more +1/+1 counters on it, you may put that many +1/+1 counters on target creature."
)
_ROSE_ROOM_TEXT = (
    "Alliance — Whenever another creature you control enters, create a Treasure token "
    "if this is the first or second time this ability has resolved this turn. "
    "Otherwise, you may pay {X}. When you do, this creature deals X damage to any target."
)
_RUINOUS_INTRUSION_TEXT = (
    "Exile target artifact or enchantment. Put X +1/+1 counters on target creature you control, "
    "where X is the mana value of the permanent exiled this way."
)
_SCRAP_MASTERY_TEXT = (
    "Each player exiles all artifact cards from their graveyard, then sacrifices all artifacts "
    "they control, then puts all cards they exiled this way onto the battlefield."
)
_SEPHIROTH_JENOVA_TEXT = (
    "Jenova Cells — Whenever Sephiroth attacks, you may put a cell counter on target creature. "
    "Until end of turn, each modified creature you control has base power and toughness 7/5. "
    "(Equipment, Auras you control, and counters are modifications.)"
)
_SEPHIROTH_REUNION_TEXT = (
    "The Reunion — {3}, Sacrifice a modified creature: "
    "Return this card from your graveyard to the battlefield tapped."
)
_SETZER_ETB_TEXT = (
    "When Setzer enters, create The Blackjack, a legendary 3/3 colorless Vehicle artifact token "
    "with flying and crew 2."
)
_SETZER_VEHICLE_DAMAGE_TEXT = (
    "Whenever a Vehicle you control deals combat damage to a player, flip a coin."
)
_SETZER_COIN_WIN_TEXT = (
    "Whenever you win a coin flip, create two tapped Treasure tokens."
)
_SEVEN_OF_NINE_TEXT = (
    "That Is Irrelevant — {T}: Draw a card, then discard a card. "
    "When you discard a nonland card this way, put two charge counters on up to one target artifact."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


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


def _matches_single_node(
    face: OracleFaceIR,
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
) -> bool:
    if face.face_name != face_name or len(face.nodes) != 1:
        return False
    return _node_matches(face.nodes[0], expected_text, material_line_for)


def compile_reyhan_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Reyhan, Last of the Abzan's trigger while keeping front:n1 and front:n3 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Reyhan, Last of the Abzan" or len(face.nodes) != 3:
            updated.append(face)
            continue
        if (
            not face.nodes[0].exact
            or face.nodes[0].residual_ids
            or not face.nodes[2].exact
            or face.nodes[2].residual_ids
            or not _node_matches(face.nodes[1], _REYHAN_TRIGGER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="zone.change",
            active_zone="battlefield",
            template_id="p2-b41-reyhan-counter-transfer-v1",
            operation="p2_b41_reyhan_counter_transfer_trigger",
            mechanics=(
                "p2-b41-reyhan-counter-transfer",
                "cr-122-1a-plus-one-counters",
                "cr-603-4-intervening-if",
                "cr-704-5q-sba-annihilation",
                "cr-903-9a-command-zone",
            ),
            required_capabilities=REYHAN_CAPS,
            reason=(
                "Reyhan, Last of the Abzan requires a dies-or-command-zone trigger transferring "
                "pre-SBA +1/+1 counters onto target creature."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2, face.nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_rose_room_treasurer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Rose Room Treasurer's Alliance resolution-counting trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Rose Room Treasurer",
            expected_text=_ROSE_ROOM_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="zone.change",
            active_zone="battlefield",
            template_id="p2-b41-rose-room-treasurer-alliance-v1",
            operation="p2_b41_rose_room_alliance_trigger",
            mechanics=(
                "p2-b41-rose-room-alliance",
                "cr-111-10a-treasure-token",
                "cr-603-12-reflexive-triggered-abilities",
                "cr-608-2h-resolution-count",
            ),
            required_capabilities=ROSE_ROOM_CAPS,
            reason=(
                "Rose Room Treasurer requires per-turn resolution counting to create a Treasure "
                "token on resolutions 1-2 and offer an optional {X} reflexive damage trigger thereafter."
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


def compile_ruinous_intrusion_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ruinous Intrusion's exile + LKI mana-value +1/+1 counters spell."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Ruinous Intrusion",
            expected_text=_RUINOUS_INTRUSION_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b41-ruinous-intrusion-exile-mv-counters-v1",
            operation="p2_b41_ruinous_intrusion_resolve",
            mechanics=(
                "p2-b41-ruinous-intrusion",
                "cr-202-3-mana-value",
                "cr-608-2b-partial-resolution",
                "cr-608-2h-last-known-information",
            ),
            required_capabilities=RUINOUS_INTRUSION_CAPS,
            reason=(
                "Ruinous Intrusion requires exiling target artifact or enchantment and placing "
                "X +1/+1 counters using the exiled permanent's last-known battlefield mana value."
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


def compile_scrap_mastery_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Scrap Mastery's three-step sequential graveyard/battlefield artifact swap."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Scrap Mastery",
            expected_text=_SCRAP_MASTERY_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b41-scrap-mastery-mass-swap-v1",
            operation="p2_b41_scrap_mastery_resolve",
            mechanics=(
                "p2-b41-scrap-mastery",
                "cr-101-4-apnap",
                "cr-400-7-exiled-this-way",
                "cr-608-2f-sequential-steps",
                "cr-701-17a-sacrifice",
            ),
            required_capabilities=SCRAP_MASTERY_CAPS,
            reason=(
                "Scrap Mastery requires three strict sequential steps returning only artifact "
                "cards exiled by step 1, excluding artifacts exiled by replacement during step 2."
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


def compile_sephiroth_fallen_hero_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Sephiroth, Fallen Hero's Jenova Cells and The Reunion abilities."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Sephiroth, Fallen Hero" or len(face.nodes) != 2:
            updated.append(face)
            continue
        if not (
            _node_matches(face.nodes[0], _SEPHIROTH_JENOVA_TEXT, material_line_for)
            and _node_matches(face.nodes[1], _SEPHIROTH_REUNION_TEXT, material_line_for)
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
            template_id="p2-b41-sephiroth-jenova-cells-v1",
            operation="p2_b41_sephiroth_jenova_cells_trigger",
            mechanics=(
                "p2-b41-sephiroth-jenova-cells",
                "cr-613-4b-layer-7b-set-pt",
                "cr-613-4c-layer-7c-modify-pt",
                "cr-700-9-modified",
            ),
            required_capabilities=SEPHIROTH_CAPS,
            reason=(
                "Sephiroth, Fallen Hero's Jenova Cells requires an optional cell counter "
                "and Layer 7b base P/T 7/5 on modified creatures you control until end of turn."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="graveyard",
            template_id="p2-b41-sephiroth-the-reunion-v1",
            operation="p2_b41_sephiroth_the_reunion_activate",
            mechanics=(
                "p2-b41-sephiroth-the-reunion",
                "cr-113-6m-graveyard-activation",
                "cr-700-9-modified",
            ),
            required_capabilities=SEPHIROTH_CAPS,
            reason=(
                "Sephiroth, Fallen Hero's The Reunion requires a graveyard-only {3} plus "
                "sacrifice-modified-creature activation returning Sephiroth tapped."
            ),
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


def compile_setzer_wandering_gambler_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Setzer, Wandering Gambler's three triggered abilities."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Setzer, Wandering Gambler" or len(face.nodes) != 3:
            updated.append(face)
            continue
        if not (
            _node_matches(face.nodes[0], _SETZER_ETB_TEXT, material_line_for)
            and _node_matches(face.nodes[1], _SETZER_VEHICLE_DAMAGE_TEXT, material_line_for)
            and _node_matches(face.nodes[2], _SETZER_COIN_WIN_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="zone.change",
            active_zone="battlefield",
            template_id="p2-b41-setzer-etb-blackjack-v1",
            operation="p2_b41_setzer_etb_blackjack_trigger",
            mechanics=(
                "p2-b41-setzer-blackjack",
                "cr-702-122-crew",
            ),
            required_capabilities=SETZER_CAPS,
            reason=(
                "Setzer, Wandering Gambler requires ETB creation of The Blackjack, "
                "a legendary 3/3 colorless Vehicle artifact token with flying and crew 2."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="damage.dealt",
            active_zone="battlefield",
            template_id="p2-b41-setzer-vehicle-coin-flip-v1",
            operation="p2_b41_setzer_vehicle_coin_flip_trigger",
            mechanics=(
                "p2-b41-setzer-vehicle-coin-flip",
                "cr-705-1-coin-flip",
            ),
            required_capabilities=SETZER_CAPS,
            reason=(
                "Setzer, Wandering Gambler requires a Vehicle combat-damage-to-player trigger "
                "that flips a coin."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="coin.flip.won",
            active_zone="battlefield",
            template_id="p2-b41-setzer-coin-win-treasures-v1",
            operation="p2_b41_setzer_coin_win_treasures_trigger",
            mechanics=(
                "p2-b41-setzer-coin-win-treasures",
                "cr-111-10a-treasure-token",
                "cr-705-2-win-coin-flip",
            ),
            required_capabilities=SETZER_CAPS,
            reason=(
                "Setzer, Wandering Gambler requires creating two tapped Treasure tokens on winning "
                "a coin flip while ignoring heads/tails-only flips with no winner."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, wired_n2, wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_seven_of_nine_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Seven of Nine, Tertiary Adjunct's That Is Irrelevant activated ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Seven of Nine, Tertiary Adjunct",
            expected_text=_SEVEN_OF_NINE_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-b41-seven-of-nine-that-is-irrelevant-v1",
            operation="p2_b41_seven_of_nine_loot_activate",
            mechanics=(
                "p2-b41-seven-of-nine-loot",
                "cr-302-6-summoning-sickness",
                "cr-602-1-activated-abilities",
                "cr-603-12-reflexive-triggered-abilities",
                "cr-701-8a-discard",
            ),
            required_capabilities=SEVEN_OF_NINE_CAPS,
            reason=(
                "Seven of Nine, Tertiary Adjunct requires a {T} draw-then-discard ability "
                "whose nonland discard triggers a reflexive ability targeting up to one artifact."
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
        frozenset({"Reyhan, Last of the Abzan"}),
        compile_reyhan_faces,
        required_capabilities=REYHAN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Rose Room Treasurer"}),
        compile_rose_room_treasurer_faces,
        required_capabilities=ROSE_ROOM_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ruinous Intrusion"}),
        compile_ruinous_intrusion_faces,
        required_capabilities=RUINOUS_INTRUSION_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Scrap Mastery"}),
        compile_scrap_mastery_faces,
        required_capabilities=SCRAP_MASTERY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Sephiroth, Fallen Hero"}),
        compile_sephiroth_fallen_hero_faces,
        required_capabilities=SEPHIROTH_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Setzer, Wandering Gambler"}),
        compile_setzer_wandering_gambler_faces,
        required_capabilities=SETZER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Seven of Nine, Tertiary Adjunct"}),
        compile_seven_of_nine_faces,
        required_capabilities=SEVEN_OF_NINE_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "REYHAN_CAPABILITY",
    "REYHAN_CAPS",
    "ROSE_ROOM_CAPABILITY",
    "ROSE_ROOM_CAPS",
    "RUINOUS_INTRUSION_CAPABILITY",
    "RUINOUS_INTRUSION_CAPS",
    "SCRAP_MASTERY_CAPABILITY",
    "SCRAP_MASTERY_CAPS",
    "SEPHIROTH_CAPABILITY",
    "SEPHIROTH_CAPS",
    "SETZER_CAPABILITY",
    "SETZER_CAPS",
    "SEVEN_OF_NINE_CAPABILITY",
    "SEVEN_OF_NINE_CAPS",
    "compile_reyhan_faces",
    "compile_rose_room_treasurer_faces",
    "compile_ruinous_intrusion_faces",
    "compile_scrap_mastery_faces",
    "compile_sephiroth_fallen_hero_faces",
    "compile_setzer_wandering_gambler_faces",
    "compile_seven_of_nine_faces",
]
