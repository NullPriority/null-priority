"""Auto-discovered P2 compiler wiring for ``quorune.rules.p2_sac_source``.

Wires the six residual-bearing cards from the ``p2-sac-source`` family so every
card in the family compiles to ``status="exact"``, ``material_residuals=()`` under
``compile_oracle_card(..., capability_registry=reg_with_caps, capability_profile="commander_review")``:

- Aeon Engine (node 1: reverse turn order)
- Cliffside Rescuer (node 1: grant protection from each opponent until EOT)
- Coin of Fate (node 1: exile 2 graveyard creatures, opponent split, monarch)
- Magus of the Balance (node 0: equalize lands, hands, creatures)
- Surveyor's Scope (node 0: search up to X basic lands untapped, shuffle)
- Whisperwood Elemental (node 1: snapshot face-up nontoken creatures for death manifest)

Tectonic Edge and Tyrite Sanctum are already ``exact`` in the base compiler and
are intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler


@dataclass(frozen=True, slots=True)
class _WiredNodeSpec:
    face_name: str
    node_index: int
    expected_node_count: int
    expected_text: str
    template_id: str
    effect_spec: dict[str, Any]
    mechanics: tuple[str, ...]
    capabilities: tuple[str, ...]
    residual_reason: str


AEON_ENGINE_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "turn_order.reverse.effect",
)
CLIFFSIDE_RESCUER_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "protection.permanent.from_each_opponent_until_eot",
    "target.revalidate_resolution",
)
COIN_OF_FATE_CAPS: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "activation.source_zone_change.fixed",
    "choice.opponent_split_linked_exile",
    "monarch.become_controller",
)
MAGUS_OF_THE_BALANCE_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "balance.equalize_lands_hands_creatures",
)
SURVEYORS_SCOPE_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "library.search.basic_lands_opponent_lead_count",
)
WHISPERWOOD_ELEMENTAL_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "continuous.grant_death_manifest_face_up_nontoken_until_eot",
    "keyword_action.manifest.card",
)

P2_WIRE_SAC_SOURCE_CAPABILITIES: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "balance.equalize_lands_hands_creatures",
    "choice.opponent_split_linked_exile",
    "continuous.grant_death_manifest_face_up_nontoken_until_eot",
    "library.search.basic_lands_opponent_lead_count",
    "monarch.become_controller",
    "protection.permanent.from_each_opponent_until_eot",
    "turn_order.reverse.effect",
)

_SPECS: dict[str, _WiredNodeSpec] = {
    "Aeon Engine": _WiredNodeSpec(
        face_name="Aeon Engine",
        node_index=1,
        expected_node_count=2,
        expected_text="{T}, Exile this artifact: Reverse the game's turn order.",
        template_id="p2-aeon-engine-reverse-turn-order-v1",
        effect_spec={"op": "p2_sac_source_aeon_engine_reverse_turn_order", "version": 1},
        mechanics=("p2-sac-source", "cr-101-4-turn-order-reversal", "cr-602-activated-abilities"),
        capabilities=AEON_ENGINE_CAPS,
        residual_reason="Aeon Engine requires turn-order reversal capability.",
    ),
    "Cliffside Rescuer": _WiredNodeSpec(
        face_name="Cliffside Rescuer",
        node_index=1,
        expected_node_count=2,
        expected_text=(
            "{T}, Sacrifice this creature: Target permanent you control gains protection "
            "from each of your opponents until end of turn."
        ),
        template_id="p2-cliffside-rescuer-protection-from-opponents-v1",
        effect_spec={"op": "p2_sac_source_cliffside_rescuer_protection", "version": 1},
        mechanics=("p2-sac-source", "cr-702-16-protection", "cr-602-activated-abilities"),
        capabilities=CLIFFSIDE_RESCUER_CAPS,
        residual_reason=(
            "Cliffside Rescuer requires protection from a resolution-time snapshot of "
            "each opponent until end of turn."
        ),
    ),
    "Coin of Fate": _WiredNodeSpec(
        face_name="Coin of Fate",
        node_index=1,
        expected_node_count=2,
        expected_text=(
            "{3}{W}, {T}, Exile two creature cards from your graveyard, Sacrifice this artifact: "
            "An opponent chooses one of the exiled cards. You put that card on the bottom of your "
            "library and return the other to the battlefield tapped. You become the monarch."
        ),
        template_id="p2-coin-of-fate-graveyard-split-monarch-v1",
        effect_spec={"op": "p2_sac_source_coin_of_fate_split_monarch", "version": 1},
        mechanics=("p2-sac-source", "cr-609-3-linked-exile", "cr-722-2-monarch"),
        capabilities=COIN_OF_FATE_CAPS,
        residual_reason=(
            "Coin of Fate requires graveyard exile cost, opponent linked-exile split, "
            "and monarch transition capabilities."
        ),
    ),
    "Magus of the Balance": _WiredNodeSpec(
        face_name="Magus of the Balance",
        node_index=0,
        expected_node_count=1,
        expected_text=(
            "{4}{W}, {T}, Sacrifice this creature: Each player chooses a number of lands they "
            "control equal to the number of lands controlled by the player who controls the fewest, "
            "then sacrifices the rest. Players discard cards and sacrifice creatures the same way."
        ),
        template_id="p2-magus-of-the-balance-equalize-v1",
        effect_spec={"op": "p2_sac_source_magus_of_the_balance_equalize", "version": 1},
        mechanics=("p2-sac-source", "cr-101-4-apnap", "cr-608-2-resolving-abilities"),
        capabilities=MAGUS_OF_THE_BALANCE_CAPS,
        residual_reason="Magus of the Balance requires sequential land/hand/creature equalization.",
    ),
    "Surveyor's Scope": _WiredNodeSpec(
        face_name="Surveyor's Scope",
        node_index=0,
        expected_node_count=1,
        expected_text=(
            "{T}, Exile this artifact: Search your library for up to X basic land cards, "
            "where X is the number of players who control at least two more lands than you. "
            "Put those cards onto the battlefield, then shuffle."
        ),
        template_id="p2-surveyors-scope-basic-land-search-v1",
        effect_spec={"op": "p2_sac_source_surveyors_scope_search", "version": 1},
        mechanics=("p2-sac-source", "cr-701-23-shuffle", "cr-602-activated-abilities"),
        capabilities=SURVEYORS_SCOPE_CAPS,
        residual_reason=(
            "Surveyor's Scope requires searching up to X basic land cards where X counts "
            "players controlling at least two more lands than the activator."
        ),
    ),
    "Whisperwood Elemental": _WiredNodeSpec(
        face_name="Whisperwood Elemental",
        node_index=1,
        expected_node_count=2,
        expected_text=(
            'Sacrifice this creature: Until end of turn, face-up nontoken creatures you control '
            'gain "When this creature dies, manifest the top card of your library."'
        ),
        template_id="p2-whisperwood-elemental-death-manifest-grant-v1",
        effect_spec={"op": "p2_sac_source_whisperwood_death_manifest_grant", "version": 1},
        mechanics=("p2-sac-source", "cr-611-2c-snapshot", "cr-701-34-manifest"),
        capabilities=WHISPERWOOD_ELEMENTAL_CAPS,
        residual_reason=(
            "Whisperwood Elemental requires granting a death-manifest trigger to the "
            "resolution-time snapshot of face-up nontoken creatures you control."
        ),
    ),
}


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _make_face_compiler(spec: _WiredNodeSpec):
    def _compile_faces(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        updated: list[OracleFaceIR] = []
        for face in faces:
            if face.face_name != spec.face_name or len(face.nodes) != spec.expected_node_count:
                updated.append(face)
                continue
            nodes = list(face.nodes)
            target_node = nodes[spec.node_index]
            if any(
                n.residual_ids
                for idx, n in enumerate(nodes)
                if idx != spec.node_index
            ):
                updated.append(face)
                continue
            if _normalize(material_line_for(target_node.text)) != _normalize(spec.expected_text):
                updated.append(face)
                continue

            other_residual_ids = {
                rid
                for idx, n in enumerate(nodes)
                if idx != spec.node_index
                for rid in n.residual_ids
            }
            residuals = [r for r in face.residuals if r.residual_id in other_residual_ids]
            gate = explicit_capabilities_gate(
                spec.capabilities,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(target_node.span.start, target_node.span.end, target_node.span.line)
            text = face.oracle_text[span.start:span.end]
            blocked = (
                (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason=spec.residual_reason,
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            wired_node = OracleNode(
                node_id=target_node.node_id,
                kind=target_node.kind,
                text=text,
                span=span,
                active_zone=target_node.active_zone,
                event=target_node.event,
                event_condition=target_node.event_condition,
                lowerable=False,
                exact=not blocked,
                template_id=spec.template_id,
                effects=(dict(spec.effect_spec),),
                mechanics=spec.mechanics,
                residual_ids=blocked,
                capability_dependencies=tuple(sorted(gate.capabilities)),
                capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
            )
            nodes[spec.node_index] = wired_node
            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=tuple(nodes),
                    residuals=tuple(residuals),
                )
            )
        return tuple(updated)

    return _compile_faces


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = tuple(
    P2FaceHandler(
        face_names=frozenset({spec.face_name}),
        compile_fn=_make_face_compiler(spec),
        source="p2_wire_sac_source",
        required_capabilities=spec.capabilities,
    )
    for spec in _SPECS.values()
)

__all__ = [
    "P2_FACE_HANDLERS",
    "P2_WIRE_SAC_SOURCE_CAPABILITIES",
]
