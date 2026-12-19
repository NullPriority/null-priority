"""P2 face-handler wiring for the ``p2-sel-sac`` selected sacrifice & discard family.

Covers the 5 cards with baseline compiler residuals in ``quorune/rules/p2_selected_sac.py``:
- Audacious Reshapers (front:n1)
- Grimoire of the Dead (front:n2; front:n1 is already exact and left untouched)
- Mercurial Chemister (front:n2; front:n1 is already exact and left untouched)
- Turntimber Sower (front:n1; front:n2 is already exact and left untouched)
- Bag of Devouring (front:n1, front:n3; front:n2 is already exact and left untouched)

``Titan Hunter`` is already ``status="exact"`` (both ``front:n1`` and ``front:n2``) under the
default compiler and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_selected_sac import match_p2_selected_sac_clause
from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

AUDACIOUS_RESHAPERS_CAPABILITY = "activation.sel_sac.reveal_until_artifact_damage"
GRIMOIRE_REANIMATE_CAPABILITY = "activation.sel_sac.reanimate_all_creatures_black_zombies"
MERCURIAL_DAMAGE_CAPABILITY = "activation.sel_discard.damage_target_creature_mv"
TURNTIMBER_PLANT_CAPABILITY = "trigger.gy_batch.land_cards_create_plant"
BAG_OF_DEVOURING_CAPABILITY = "trigger.sel_sac.linked_exile_d10_return"

AUDACIOUS_RESHAPERS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AUDACIOUS_RESHAPERS_CAPABILITY,
            "activation.selected_zone_change.fixed",
            "damage.amount.positive",
            "damage.result.player_life",
            "library.select.battlefield_controller",
            "library.select.reveal_until_controller",
            "zone.change.destination_replacement",
        }
    )
)

GRIMOIRE_REANIMATE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GRIMOIRE_REANIMATE_CAPABILITY,
            "activation.source_zone_change.fixed",
            "counter.producer.fixed_effect",
            "zone.change.destination_replacement",
        }
    )
)

MERCURIAL_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MERCURIAL_DAMAGE_CAPABILITY,
            "activation.selected_zone_change.fixed",
            "damage.amount.positive",
            "damage.result.creature_mark",
        }
    )
)

TURNTIMBER_PLANT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TURNTIMBER_PLANT_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

BAG_OF_DEVOURING_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BAG_OF_DEVOURING_CAPABILITY,
            "activation.selected_zone_change.fixed",
            "activation.source_zone_change.fixed",
            "permanent.exile.effect",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.draw.library_to_hand",
        }
    )
)

_MARKER_FIELD = "p2_selected_sac_version"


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


def _node_matches(
    node: OracleNode,
    *,
    card_name: str,
    mechanic_id: str,
    material_line_for: Any,
) -> bool:
    line = " ".join(material_line_for(node.text).split())
    matched = match_p2_selected_sac_clause(line, card_name=card_name)
    return matched is not None and matched.mechanic_id == mechanic_id


def compile_audacious_reshapers_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Audacious Reshapers' activated reveal-until-artifact ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Audacious Reshapers" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if not _node_matches(
            node,
            card_name="Audacious Reshapers",
            mechanic_id="sel_sac.reveal_until_artifact_damage",
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=node,
            residuals=residuals,
            kind="activated_ability",
            event="ability.activated",
            active_zone="battlefield",
            template_id="p2-sel-sac-audacious-reshapers-reveal-artifact-v1",
            operation="p2_sel_sac_audacious_reshapers_activation",
            mechanics=(
                "p2-sel-sac-reveal-until-artifact-damage",
                "cr-602-activated-abilities",
                "cr-701-17-sacrifice",
                "cr-701-20-reveal",
            ),
            required_capabilities=AUDACIOUS_RESHAPERS_CAPS,
            reason=(
                "Audacious Reshapers requires dedicated selected-artifact sacrifice, "
                "reveal-until-artifact battlefield entry, random-order bottoming, and "
                "source damage equal to revealed count."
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


def compile_grimoire_of_the_dead_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Grimoire of the Dead's second activated ability; leave front:n1 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Grimoire of the Dead" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids or not nodes[0].exact:
            updated.append(face)
            continue
        if not _node_matches(
            nodes[1],
            card_name="Grimoire of the Dead",
            mechanic_id="sel_sac.reanimate_all_creatures_black_zombies",
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_second = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event="ability.activated",
            active_zone="battlefield",
            template_id="p2-sel-sac-grimoire-reanimate-black-zombies-v1",
            operation="p2_sel_sac_grimoire_reanimate_activation",
            mechanics=(
                "p2-sel-sac-grimoire-reanimate-black-zombies",
                "cr-602-activated-abilities",
                "cr-613-continuous-effects",
                "cr-701-17-sacrifice",
            ),
            required_capabilities=GRIMOIRE_REANIMATE_CAPS,
            reason=(
                "Grimoire of the Dead requires removing three study counters and sacrificing "
                "itself to reanimate all creature cards from all graveyards as black Zombies."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], wired_second),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_mercurial_chemister_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Mercurial Chemister's discard-for-MV-damage ability; leave front:n1 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Mercurial Chemister" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids or not nodes[0].exact:
            updated.append(face)
            continue
        if not _node_matches(
            nodes[1],
            card_name="Mercurial Chemister",
            mechanic_id="sel_discard.damage_target_creature_mv",
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_second = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event="ability.activated",
            active_zone="battlefield",
            template_id="p2-sel-sac-mercurial-chemister-discard-mv-damage-v1",
            operation="p2_sel_sac_mercurial_damage_activation",
            mechanics=(
                "p2-sel-sac-discard-damage-target-creature-mv",
                "cr-202-3-mana-value",
                "cr-602-activated-abilities",
                "cr-701-8-discard",
            ),
            required_capabilities=MERCURIAL_DAMAGE_CAPS,
            reason=(
                "Mercurial Chemister requires discarding a card as a cost and dealing damage "
                "to target creature equal to the discarded card's mana value (lands/X = 0)."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], wired_second),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_turntimber_sower_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Turntimber Sower's batched land-to-graveyard trigger; leave front:n2 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Turntimber Sower" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[1].residual_ids or not nodes[1].exact:
            updated.append(face)
            continue
        if not _node_matches(
            nodes[0],
            card_name="Turntimber Sower",
            mechanic_id="gy_batch.land_cards_create_plant",
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_first = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="zone.batch_put_into_graveyard",
            active_zone="battlefield",
            template_id="p2-sel-sac-turntimber-sower-land-batch-plant-v1",
            operation="p2_sel_sac_turntimber_plant_token",
            mechanics=(
                "p2-sel-sac-gy-batch-land-plant-token",
                "cr-111-tokens",
                "cr-603-handling-triggered-abilities",
                "cr-603-2c-one-or-more-batch",
            ),
            required_capabilities=TURNTIMBER_PLANT_CAPS,
            reason=(
                "Turntimber Sower requires a batched graveyard-entry trigger that fires once "
                "when one or more land cards enter its controller's graveyard simultaneously."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_first, nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_bag_of_devouring_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Bag of Devouring's exile trigger and d10 return ability; leave front:n2 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Bag of Devouring" or len(nodes) != 3:
            updated.append(face)
            continue
        if nodes[1].residual_ids or not nodes[1].exact:
            updated.append(face)
            continue
        if not _node_matches(
            nodes[0],
            card_name="Bag of Devouring",
            mechanic_id="sel_sac.exile_another_nontoken_artifact_or_creature",
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        if not _node_matches(
            nodes[2],
            card_name="Bag of Devouring",
            mechanic_id="sel_sac.d10_return_linked_exile",
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_first = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.sacrificed",
            active_zone="battlefield",
            template_id="p2-sel-sac-bag-of-devouring-exile-trigger-v1",
            operation="p2_sel_sac_bag_of_devouring_exile_trigger",
            mechanics=(
                "p2-sel-sac-bag-exile-trigger",
                "cr-603-handling-triggered-abilities",
                "cr-607-linked-abilities",
                "cr-701-17-sacrifice",
            ),
            required_capabilities=BAG_OF_DEVOURING_CAPS,
            reason=(
                "Bag of Devouring requires a sacrifice trigger that exiles another nontoken "
                "artifact or creature only if it is still in the graveyard on resolution."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_third = _wired_node(
            face=face,
            node=nodes[2],
            residuals=residuals,
            kind="activated_ability",
            event="ability.activated",
            active_zone="battlefield",
            template_id="p2-sel-sac-bag-of-devouring-d10-return-v1",
            operation="p2_sel_sac_bag_of_devouring_d10_return",
            mechanics=(
                "p2-sel-sac-bag-d10-linked-return",
                "cr-602-activated-abilities",
                "cr-607-linked-abilities",
                "cr-706-rolling-a-die",
            ),
            required_capabilities=BAG_OF_DEVOURING_CAPS,
            reason=(
                "Bag of Devouring requires rolling a d10 on self-sacrifice and returning up to "
                "X cards from its linked exile pile to their owners' hands."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_first, nodes[1], wired_third),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Audacious Reshapers"}),
        compile_audacious_reshapers_faces,
        required_capabilities=AUDACIOUS_RESHAPERS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Grimoire of the Dead"}),
        compile_grimoire_of_the_dead_faces,
        required_capabilities=GRIMOIRE_REANIMATE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Mercurial Chemister"}),
        compile_mercurial_chemister_faces,
        required_capabilities=MERCURIAL_DAMAGE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Turntimber Sower"}),
        compile_turntimber_sower_faces,
        required_capabilities=TURNTIMBER_PLANT_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Bag of Devouring"}),
        compile_bag_of_devouring_faces,
        required_capabilities=BAG_OF_DEVOURING_CAPS,
    ),
)

__all__ = [
    "AUDACIOUS_RESHAPERS_CAPABILITY",
    "AUDACIOUS_RESHAPERS_CAPS",
    "BAG_OF_DEVOURING_CAPABILITY",
    "BAG_OF_DEVOURING_CAPS",
    "GRIMOIRE_REANIMATE_CAPABILITY",
    "GRIMOIRE_REANIMATE_CAPS",
    "MERCURIAL_DAMAGE_CAPABILITY",
    "MERCURIAL_DAMAGE_CAPS",
    "P2_FACE_HANDLERS",
    "TURNTIMBER_PLANT_CAPABILITY",
    "TURNTIMBER_PLANT_CAPS",
    "compile_audacious_reshapers_faces",
    "compile_bag_of_devouring_faces",
    "compile_grimoire_of_the_dead_faces",
    "compile_mercurial_chemister_faces",
    "compile_turntimber_sower_faces",
]
