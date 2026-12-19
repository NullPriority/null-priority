"""Auto-discovered P2 compiler wiring for ``quorune/rules/p2_b28_reanim_gy.py``.

Wires the seven non-exact cards from ``p2_b28_reanim_gy.py`` under strict
fail-closed capability gating while leaving already-exact nodes untouched:

- ``Angel of Sanctions`` is already ``exact`` under the existing registry and
  is intentionally NOT registered here.
- ``Diabolic Servitude`` node 0 (``reanimate-target-you-graveyard-permanent-v1``)
  is already ``exact`` and ``lowerable=True`` and is preserved untouched.

Cards wired:
1. ``Cauldron of Souls`` — {T}: any number of target creatures gain persist until EOT.
2. ``Diabolic Servitude`` (nodes 1 & 2) — linked dies exile+bounce and LTB exile.
3. ``Dredge the Mire`` — APNAP opponent graveyard choices, simultaneous reanimate.
4. ``Epochrasite`` — non-hand entry +1/+1 counters and death exile with suspend 3.
5. ``General Leo Cristophe`` — ETB up-to-one MV<=3 reanimate then +1/+1 counters per creature.
6. ``Grave Sifter`` — ETB per-player independent creature type choice, return any # from GY.
7. ``Havengul Lich`` — {1}: cast target GY creature this turn + delayed copy activated abilities.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

CAP_CAULDRON_OF_SOULS = "activation.grant_persist.any_number_target_creatures_eot"
CAP_DIABOLIC_SERVITUDE = "enchantment.linked_reanimate_dies_exile_bounce_ltb_exile"
CAP_DREDGE_THE_MIRE = "spell.reanimate.apnap_opponent_graveyard_choice_simultaneous"
CAP_EPOCHRASITE = "permanent.nonhand_entry_counters_and_death_suspend"
CAP_GENERAL_LEO_CRISTOPHE = "trigger.etb.reanimate_mv_le_3_then_counters_per_creature"
CAP_GRAVE_SIFTER = "trigger.etb.each_player_creature_type_return_from_graveyard"
CAP_HAVENGUL_LICH = "activation.graveyard_cast_creature_this_turn_delayed_copy_activated"

FACE_CAULDRON_OF_SOULS = "Cauldron of Souls"
FACE_DIABOLIC_SERVITUDE = "Diabolic Servitude"
FACE_DREDGE_THE_MIRE = "Dredge the Mire"
FACE_EPOCHRASITE = "Epochrasite"
FACE_GENERAL_LEO_CRISTOPHE = "General Leo Cristophe"
FACE_GRAVE_SIFTER = "Grave Sifter"
FACE_HAVENGUL_LICH = "Havengul Lich"

_CAULDRON_LINE = (
    "{T}: Choose any number of target creatures. Each of those creatures gains persist "
    "until end of turn."
)
_DIABOLIC_N1_LINE = (
    "When the creature put onto the battlefield with this enchantment dies, exile it "
    "and return this enchantment to its owner's hand."
)
_DIABOLIC_N2_LINE = (
    "When this enchantment leaves the battlefield, exile the creature put onto the "
    "battlefield with this enchantment."
)
_DREDGE_LINE = (
    "Each opponent chooses a creature card in their graveyard. Put those cards onto "
    "the battlefield under your control."
)
_EPOCHRASITE_N0_LINE = (
    "This creature enters with three +1/+1 counters on it if you didn't cast it from your hand."
)
_EPOCHRASITE_N1_LINE = (
    "When this creature dies, exile it with three time counters on it and it gains suspend."
)
_GENERAL_LEO_LINE = (
    "When General Leo Cristophe enters, return up to one target creature card with mana "
    "value 3 or less from your graveyard to the battlefield. Then put a +1/+1 counter on "
    "General Leo Cristophe for each creature you control."
)
_GRAVE_SIFTER_LINE = (
    "When this creature enters, each player chooses a creature type and returns any "
    "number of cards of that type from their graveyard to their hand."
)
_HAVENGUL_LICH_LINE = (
    "{1}: You may cast target creature card in a graveyard this turn. When you cast it "
    "this turn, this creature gains all activated abilities of that card until end of turn."
)


def _norm_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    residuals: list[Any],
    gate: Any,
    kind: str,
    template_id: str,
    effects: tuple[dict[str, Any], ...],
    mechanics: tuple[str, ...],
    reason: str,
    active_zone: str | None = None,
    event: str | None = None,
    event_condition: dict[str, str] | None = None,
) -> OracleNode:
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start:span.end]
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
        active_zone=active_zone if active_zone is not None else node.active_zone,
        event=event if event is not None else node.event,
        event_condition=event_condition if event_condition is not None else node.event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=effects,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=tuple(sorted(gate.capabilities)),
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_cauldron_of_souls_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Cauldron of Souls' persist-granting activated ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_CAULDRON_OF_SOULS or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _CAULDRON_LINE.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_CAULDRON_OF_SOULS,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="activated_ability",
            template_id="p2-cauldron-grant-persist-eot-v1",
            effects=({"op": "grant_persist_any_number_targets_eot", "p2_b28_version": 1},),
            mechanics=("grant-persist-eot", "cr-702-79-persist", "cr-603-3b-apnap"),
            reason=(
                "Cauldron of Souls requires targeting any number of creatures to grant persist "
                "until end of turn with APNAP LKI death triggers (CR 702.79a)."
            ),
            active_zone="battlefield",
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


def compile_diabolic_servitude_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Diabolic Servitude nodes 1 & 2; preserve already-exact node 0 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_DIABOLIC_SERVITUDE or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or not nodes[0].exact
            or _norm_line(material_line_for, nodes[1].text).casefold() != _DIABOLIC_N1_LINE.casefold()
            or _norm_line(material_line_for, nodes[2].text).casefold() != _DIABOLIC_N2_LINE.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_DIABOLIC_SERVITUDE,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n1 = _wire_node(
            face,
            nodes[1],
            residuals=residuals,
            gate=gate,
            kind="triggered_ability",
            template_id="p2-diabolic-linked-creature-dies-v1",
            effects=({"op": "diabolic_servitude_linked_dies_exile_and_bounce", "p2_b28_version": 1},),
            mechanics=("linked-reanimate-dies", "cr-400-7-new-object", "cr-607-linked-abilities"),
            reason=(
                "Diabolic Servitude requires linked creature-dies exile and self-return to "
                "owner's hand with incarnation tracking (CR 400.7, 607)."
            ),
            active_zone="battlefield",
            event="creature.dies",
            event_condition={"field": "linked_source", "op": "eq", "value": "$source.ref"},
        )
        n2 = _wire_node(
            face,
            nodes[2],
            residuals=residuals,
            gate=gate,
            kind="triggered_ability",
            template_id="p2-diabolic-ltb-exile-linked-v1",
            effects=({"op": "diabolic_servitude_ltb_exile_linked", "p2_b28_version": 1},),
            mechanics=("linked-reanimate-ltb", "cr-400-7-new-object", "cr-607-linked-abilities"),
            reason=(
                "Diabolic Servitude requires linked leaves-the-battlefield exile of the "
                "still-tracked creature (CR 400.7, 607)."
            ),
            active_zone="battlefield",
            event="permanent.leaves_battlefield",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_dredge_the_mire_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Dredge the Mire's APNAP opponent-choice simultaneous reanimation."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_DREDGE_THE_MIRE or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _DREDGE_LINE.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_DREDGE_THE_MIRE,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="spell_ability",
            template_id="p2-dredge-the-mire-apnap-reanimate-v1",
            effects=({"op": "dredge_the_mire_apnap_reanimate", "p2_b28_version": 1},),
            mechanics=("apnap-opponent-gy-choice", "simultaneous-reanimate", "cr-101-4-apnap"),
            reason=(
                "Dredge the Mire requires sequential APNAP opponent graveyard choices followed "
                "by simultaneous battlefield entry and multiplayer leave-game cleanup."
            ),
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


def compile_epochrasite_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Epochrasite's non-hand entry counters and death-to-suspend trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_EPOCHRASITE or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            _norm_line(material_line_for, nodes[0].text).casefold() != _EPOCHRASITE_N0_LINE.casefold()
            or _norm_line(material_line_for, nodes[1].text).casefold() != _EPOCHRASITE_N1_LINE.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_EPOCHRASITE,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="static_ability",
            template_id="p2-epochrasite-nonhand-entry-counters-v1",
            effects=(
                {
                    "op": "epochrasite_nonhand_entry_counters",
                    "counter": "+1/+1",
                    "count": 3,
                    "p2_b28_version": 1,
                },
            ),
            mechanics=("nonhand-entry-counters", "cr-614-1c-entry-replacement"),
            reason=(
                "Epochrasite requires +1/+1 entry counter replacement whenever not cast from hand "
                "(CR 614.1c)."
            ),
            active_zone="battlefield",
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals=residuals,
            gate=gate,
            kind="triggered_ability",
            template_id="p2-epochrasite-dies-exile-suspend-v1",
            effects=(
                {
                    "op": "epochrasite_dies_exile_suspend",
                    "time_counters": 3,
                    "p2_b28_version": 1,
                },
            ),
            mechanics=("death-exile-suspend", "cr-702-62-suspend"),
            reason=(
                "Epochrasite requires death exile face up with 3 time counters and suspend "
                "(CR 702.62)."
            ),
            active_zone="battlefield",
            event="creature.dies",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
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


def compile_general_leo_cristophe_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower General Leo Cristophe's ETB MV<=3 reanimation and counter placement."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_GENERAL_LEO_CRISTOPHE or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _GENERAL_LEO_LINE.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_GENERAL_LEO_CRISTOPHE,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="triggered_ability",
            template_id="p2-general-leo-reanimate-counters-v1",
            effects=(
                {
                    "op": "general_leo_reanimate_mv_le_3_and_counters",
                    "max_mana_value": 3,
                    "p2_b28_version": 1,
                },
            ),
            mechanics=("reanimate-mv-le-3", "cr-202-3e-x-is-zero", "cr-608-2b-fizzle"),
            reason=(
                "General Leo Cristophe requires up-to-one MV<=3 graveyard creature reanimation "
                "with fizzle-cancels-counters semantics (CR 202.3e, 608.2b)."
            ),
            active_zone="battlefield",
            event=nodes[0].event,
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


def compile_grave_sifter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Grave Sifter's per-player creature type graveyard-to-hand ETB trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_GRAVE_SIFTER or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _GRAVE_SIFTER_LINE.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_GRAVE_SIFTER,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="triggered_ability",
            template_id="p2-grave-sifter-per-player-type-return-v1",
            effects=({"op": "grave_sifter_per_player_type_return", "p2_b28_version": 1},),
            mechanics=("per-player-creature-type-return", "cr-101-4-apnap", "cr-205-3m-creature-types"),
            reason=(
                "Grave Sifter requires independent APNAP per-player creature type choices "
                "returning any number of matching cards from own graveyard to hand."
            ),
            active_zone="battlefield",
            event=nodes[0].event,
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


def compile_havengul_lich_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Havengul Lich's graveyard cast permission and delayed activated-ability copy."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_HAVENGUL_LICH or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _HAVENGUL_LICH_LINE.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_HAVENGUL_LICH,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="activated_ability",
            template_id="p2-havengul-lich-cast-copy-activated-v1",
            effects=({"op": "havengul_lich_cast_and_copy_activated", "p2_b28_version": 1},),
            mechanics=("graveyard-cast-permission", "delayed-ability-grant", "cr-603-7-delayed-triggers"),
            reason=(
                "Havengul Lich requires same-turn graveyard creature cast permission with "
                "normal timing and a delayed trigger granting its activated abilities until EOT."
            ),
            active_zone="battlefield",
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
        face_names=frozenset({FACE_CAULDRON_OF_SOULS}),
        compile_fn=compile_cauldron_of_souls_faces,
        required_capabilities=(CAP_CAULDRON_OF_SOULS,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_DIABOLIC_SERVITUDE}),
        compile_fn=compile_diabolic_servitude_faces,
        required_capabilities=(CAP_DIABOLIC_SERVITUDE,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_DREDGE_THE_MIRE}),
        compile_fn=compile_dredge_the_mire_faces,
        required_capabilities=(CAP_DREDGE_THE_MIRE,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_EPOCHRASITE}),
        compile_fn=compile_epochrasite_faces,
        required_capabilities=(CAP_EPOCHRASITE,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_GENERAL_LEO_CRISTOPHE}),
        compile_fn=compile_general_leo_cristophe_faces,
        required_capabilities=(CAP_GENERAL_LEO_CRISTOPHE,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_GRAVE_SIFTER}),
        compile_fn=compile_grave_sifter_faces,
        required_capabilities=(CAP_GRAVE_SIFTER,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_HAVENGUL_LICH}),
        compile_fn=compile_havengul_lich_faces,
        required_capabilities=(CAP_HAVENGUL_LICH,),
    ),
)

__all__ = [
    "CAP_CAULDRON_OF_SOULS",
    "CAP_DIABOLIC_SERVITUDE",
    "CAP_DREDGE_THE_MIRE",
    "CAP_EPOCHRASITE",
    "CAP_GENERAL_LEO_CRISTOPHE",
    "CAP_GRAVE_SIFTER",
    "CAP_HAVENGUL_LICH",
    "P2_FACE_HANDLERS",
    "compile_cauldron_of_souls_faces",
    "compile_diabolic_servitude_faces",
    "compile_dredge_the_mire_faces",
    "compile_epochrasite_faces",
    "compile_general_leo_cristophe_faces",
    "compile_grave_sifter_faces",
    "compile_havengul_lich_faces",
]
