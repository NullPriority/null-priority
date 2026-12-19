"""P2 face-handler wiring for the ``p2-vigilance`` precon creature family.

Covers all 6 cards in ``quorune/rules/p2_vigilance_util.py``:
- Adarkar Valkyrie (``front:n2``; ``front:n1`` Flying, vigilance already exact)
- Ambassador K'Ehleyr (``front:n2``; ``front:n1`` Vigilance already exact)
- Kimahri, Valiant Guardian (``front:n2``; ``front:n1`` Vigilance already exact)
- Riders of Gavony (``front:n3``; ``front:n1`` Vigilance and ``front:n2`` as-enters choice already exact)
- Tariel, Reckoner of Souls (``front:n2``; ``front:n1`` Flying, vigilance already exact)
- Yennett, Cryptic Sovereign (``front:n2``; ``front:n1`` Flying, vigilance, menace already exact)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

ADARKAR_DELAYED_RETURN_CAPABILITY = "activation.vigilance.adarkar_delayed_dies_return"
AMBASSADOR_PARLEY_CAPABILITY = "trigger.vigilance.parley_beginning_combat_counters"
KIMAHRI_RONSO_RAGE_CAPABILITY = "trigger.vigilance.ronso_rage_counter_tap_copy"
RIDERS_PROTECTION_CAPABILITY = "static.vigilance.riders_human_protection_chosen_type"
TARIEL_REANIMATE_CAPABILITY = "activation.vigilance.tariel_random_opponent_graveyard_reanimate"
YENNETT_ATTACK_TRIGGER_CAPABILITY = "trigger.vigilance.yennett_attack_reveal_odd_free_cast_or_draw"

ADARKAR_VALKYRIE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ADARKAR_DELAYED_RETURN_CAPABILITY,
            "combat.attack.vigilance",
            "combat.block.flying",
            "trigger.delayed.fixed_object_action",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

AMBASSADOR_KEHLEYR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AMBASSADOR_PARLEY_CAPABILITY,
            "combat.attack.vigilance",
            "counter.producer.fixed_effect",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

KIMAHRI_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KIMAHRI_RONSO_RAGE_CAPABILITY,
            "combat.attack.vigilance",
            "counter.producer.fixed_effect",
            "trigger.placement.apnap",
        }
    )
)

RIDERS_OF_GAVONY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RIDERS_PROTECTION_CAPABILITY,
            "combat.attack.vigilance",
            "zone.change.destination_replacement",
        }
    )
)

TARIEL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TARIEL_REANIMATE_CAPABILITY,
            "combat.attack.vigilance",
            "combat.block.flying",
            "zone.change.destination_replacement",
        }
    )
)

YENNETT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            YENNETT_ATTACK_TRIGGER_CAPABILITY,
            "combat.attack.vigilance",
            "combat.block.flying",
            "combat.block.menace",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

_MARKER_FIELD = "p2_vigilance_util_version"

_ADARKAR_TEXT = (
    "{T}: When target creature other than this creature dies this turn, "
    "return that card to the battlefield under your control."
)
_AMBASSADOR_TEXT = (
    "Parley — At the beginning of combat on your turn, each player reveals the top "
    "card of their library, then draws a card. For each nonland card revealed this way, "
    "put a +1/+1 counter on Ambassador K'Ehleyr."
)
_KIMAHRI_TEXT = (
    "Ronso Rage — At the beginning of combat on your turn, put a +1/+1 counter on "
    "Kimahri and tap target creature an opponent controls. Then you may have Kimahri "
    "become a copy of that creature, except its name is Kimahri, Valiant Guardian and "
    "it has vigilance and this ability."
)
_RIDERS_TEXT = "Human creatures you control have protection from creatures of the chosen type."
_TARIEL_TEXT = (
    "{T}: Choose a creature card at random from target opponent's graveyard. "
    "Put that card onto the battlefield under your control."
)
_YENNETT_TEXT = (
    "Whenever Yennett attacks, reveal the top card of your library. You may cast it "
    "without paying its mana cost if its mana value is odd. If you don't cast it, draw a card."
)


def _normalize_line(text: str, material_line_for: Any) -> str:
    return normalize_line(material_line_for(text))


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
) -> OracleNode:
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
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


def compile_adarkar_valkyrie_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Adarkar Valkyrie's delayed dies-this-turn return ability; leave front:n1 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Adarkar Valkyrie" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids or not nodes[0].exact:
            updated.append(face)
            continue
        if _normalize_line(nodes[1].text, material_line_for).casefold() != _ADARKAR_TEXT.casefold():
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-vigilance-adarkar-valkyrie-delayed-return-v1",
            operation="p2_vigilance_adarkar_delayed_return",
            mechanics=(
                "p2-vigilance-adarkar-delayed-return",
                "cr-602-activated-abilities",
                "cr-603-7-delayed-triggered-abilities",
                "cr-702-20-vigilance",
            ),
            required_capabilities=ADARKAR_VALKYRIE_CAPS,
            reason=(
                "Adarkar Valkyrie requires a one-shot delayed trigger watching a targeted "
                "other creature (including tokens, which cease to exist in graveyard) and "
                "returning it to the battlefield under your control when it dies this turn."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ambassador_kehleyr_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ambassador K'Ehleyr's Parley combat trigger; leave front:n1 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Ambassador K'Ehleyr" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids or not nodes[0].exact:
            updated.append(face)
            continue
        if _normalize_line(nodes[1].text, material_line_for).casefold() != _AMBASSADOR_TEXT.casefold():
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="step.begin",
            active_zone="battlefield",
            template_id="p2-vigilance-ambassador-kehleyr-parley-v1",
            operation="p2_vigilance_ambassador_parley",
            mechanics=(
                "p2-vigilance-parley-combat-counters",
                "cr-507-beginning-of-combat",
                "cr-603-handling-triggered-abilities",
                "cr-702-20-vigilance",
            ),
            required_capabilities=AMBASSADOR_KEHLEYR_CAPS,
            reason=(
                "Ambassador K'Ehleyr requires Parley beginning-of-combat top-card reveal "
                "and draw for each player, adding one +1/+1 counter per nonland revealed."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_kimahri_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kimahri, Valiant Guardian's Ronso Rage trigger; leave front:n1 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Kimahri, Valiant Guardian" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids or not nodes[0].exact:
            updated.append(face)
            continue
        if _normalize_line(nodes[1].text, material_line_for).casefold() != _KIMAHRI_TEXT.casefold():
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="step.begin",
            active_zone="battlefield",
            template_id="p2-vigilance-kimahri-ronso-rage-v1",
            operation="p2_vigilance_kimahri_ronso_rage",
            mechanics=(
                "p2-vigilance-ronso-rage-copy",
                "cr-507-beginning-of-combat",
                "cr-603-handling-triggered-abilities",
                "cr-707-2-copying-objects",
                "cr-702-20-vigilance",
            ),
            required_capabilities=KIMAHRI_CAPS,
            reason=(
                "Kimahri, Valiant Guardian requires Ronso Rage counter, opponent creature "
                "tap, and optional copiable-values copy retaining name, vigilance, and Ronso Rage."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_riders_of_gavony_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Riders of Gavony's static protection grant; leave front:n1 and front:n2 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Riders of Gavony" or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or not nodes[0].exact
            or nodes[1].residual_ids
            or not nodes[1].exact
        ):
            updated.append(face)
            continue
        if _normalize_line(nodes[2].text, material_line_for).casefold() != _RIDERS_TEXT.casefold():
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[2],
            residuals=residuals,
            kind="static_ability",
            event="continuous",
            active_zone="battlefield",
            template_id="p2-vigilance-riders-of-gavony-protection-v1",
            operation="p2_vigilance_riders_protection",
            mechanics=(
                "p2-vigilance-riders-human-protection",
                "cr-613-1f-layer-6-abilities",
                "cr-702-16-protection",
                "cr-702-20-vigilance",
            ),
            required_capabilities=RIDERS_OF_GAVONY_CAPS,
            reason=(
                "Riders of Gavony requires a linked chosen-creature-type static grant "
                "giving Human creatures you control protection from creatures of the chosen type."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tariel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Tariel, Reckoner of Souls's random reanimate ability; leave front:n1 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Tariel, Reckoner of Souls" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids or not nodes[0].exact:
            updated.append(face)
            continue
        if _normalize_line(nodes[1].text, material_line_for).casefold() != _TARIEL_TEXT.casefold():
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-vigilance-tariel-random-reanimate-v1",
            operation="p2_vigilance_tariel_random_reanimate",
            mechanics=(
                "p2-vigilance-tariel-random-reanimate",
                "cr-602-activated-abilities",
                "cr-608-resolving-spells-and-abilities",
                "cr-702-20-vigilance",
            ),
            required_capabilities=TARIEL_CAPS,
            reason=(
                "Tariel, Reckoner of Souls requires targeting an opponent and choosing a "
                "creature card at random from that opponent's graveyard on resolution."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_yennett_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Yennett, Cryptic Sovereign's attack trigger; leave front:n1 exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Yennett, Cryptic Sovereign" or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids or not nodes[0].exact:
            updated.append(face)
            continue
        if _normalize_line(nodes[1].text, material_line_for).casefold() != _YENNETT_TEXT.casefold():
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-vigilance-yennett-attack-trigger-v1",
            operation="p2_vigilance_yennett_attack_trigger",
            mechanics=(
                "p2-vigilance-yennett-odd-free-cast",
                "cr-107-3b-x-as-zero",
                "cr-118-9-without-paying-mana-cost",
                "cr-603-handling-triggered-abilities",
                "cr-702-20-vigilance",
            ),
            required_capabilities=YENNETT_CAPS,
            reason=(
                "Yennett, Cryptic Sovereign requires attack-time top-card reveal, optional "
                "odd-mana-value nonland free cast with X=0 and no alternative costs, or draw."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Adarkar Valkyrie"}),
        compile_adarkar_valkyrie_faces,
        required_capabilities=ADARKAR_VALKYRIE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ambassador K'Ehleyr"}),
        compile_ambassador_kehleyr_faces,
        required_capabilities=AMBASSADOR_KEHLEYR_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Kimahri, Valiant Guardian"}),
        compile_kimahri_faces,
        required_capabilities=KIMAHRI_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Riders of Gavony"}),
        compile_riders_of_gavony_faces,
        required_capabilities=RIDERS_OF_GAVONY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Tariel, Reckoner of Souls"}),
        compile_tariel_faces,
        required_capabilities=TARIEL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Yennett, Cryptic Sovereign"}),
        compile_yennett_faces,
        required_capabilities=YENNETT_CAPS,
    ),
)

__all__ = [
    "ADARKAR_DELAYED_RETURN_CAPABILITY",
    "ADARKAR_VALKYRIE_CAPS",
    "AMBASSADOR_KEHLEYR_CAPS",
    "AMBASSADOR_PARLEY_CAPABILITY",
    "KIMAHRI_CAPS",
    "KIMAHRI_RONSO_RAGE_CAPABILITY",
    "P2_FACE_HANDLERS",
    "RIDERS_OF_GAVONY_CAPS",
    "RIDERS_PROTECTION_CAPABILITY",
    "TARIEL_CAPS",
    "TARIEL_REANIMATE_CAPABILITY",
    "YENNETT_ATTACK_TRIGGER_CAPABILITY",
    "YENNETT_CAPS",
    "compile_adarkar_valkyrie_faces",
    "compile_ambassador_kehleyr_faces",
    "compile_kimahri_faces",
    "compile_riders_of_gavony_faces",
    "compile_tariel_faces",
    "compile_yennett_faces",
]
