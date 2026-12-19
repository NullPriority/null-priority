"""P2 face-handler wiring for Stage A ``sa-17`` (6 Commander precon cards).

Preserves every already-exact card and node untouched:
- Soothsaying (front:n2 residual; front:n1 shuffle preserved)
- Space Beleren (front:n1..n4 residuals)
- Vesuvan Drifter (front:n3 residual; front:n1 Flying and front:n2 look-at-top preserved)
- Ancient Cornucopia (front:n1 residual; front:n2 any-color mana ability preserved)
- Grove of the Guardian (already ``exact=True`` — NOT registered here)
- Gruff Triplets (front:n2..n3 residuals; front:n1 Trample preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

SOOTHSAYING_CAPABILITY = "activation.announced_x.look_top_x_reorder"
SPACE_BELEREN_CAPABILITY = "planeswalker.space_sculptor.sector_abilities"
VESUVAN_DRIFTER_CAPABILITY = "trigger.combat_begin.reveal_top_copy_until_eot_with_flying"
ANCIENT_CORNUCOPIA_CAPABILITY = (
    "trigger.spell_cast.colored_gain_life_per_color_once_each_turn"
)
GRUFF_TRIPLETS_CAPABILITY = (
    "trigger.etb_nontoken_copy_two_and_dies_counters_named"
)

SOOTHSAYING_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SOOTHSAYING_CAPABILITY,
            "activation.mana_cost.announced_x",
            "library.order.fixed_target_then_optional_shuffle",
        }
    )
)

SPACE_BELEREN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SPACE_BELEREN_CAPABILITY,
            "activation.loyalty.committed_usage",
            "activation.loyalty.positive_counter_cost",
            "combat.block.bounded_as_though",
            "counter.placement.mixed_controlled_recipients_plus_one",
            "permanent.destroy.chosen_type_set",
        }
    )
)

VESUVAN_DRIFTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VESUVAN_DRIFTER_CAPABILITY,
            "combat.block.flying",
            "copy.card.retained_snapshot",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

ANCIENT_CORNUCOPIA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ANCIENT_CORNUCOPIA_CAPABILITY,
            "life.gain.fixed_public_scope",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

GRUFF_TRIPLETS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GRUFF_TRIPLETS_CAPABILITY,
            "counter.placement.mixed_controlled_recipients_plus_one",
            "token.copy.optional_controlled_set",
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_17_version"

_SOOTHSAYING_N2_TEXT = (
    "{X}: Look at the top X cards of your library, then put them back in any order."
)
_SPACE_BELEREN_N1_TEXT = (
    "Space sculptor (Space Beleren divides the battlefield into alpha, beta, and "
    "gamma sectors. If a creature isn't assigned to a sector, its controller "
    "assigns it to one. Opponents assign first.)"
)
_SPACE_BELEREN_N2_TEXT = (
    "+1: Creatures in each sector can be blocked this turn only by creatures in the same sector."
)
_SPACE_BELEREN_N3_TEXT = (
    "−1: Put a +1/+1 counter on each creature in the sector of your choice."
)
_SPACE_BELEREN_N4_TEXT = (
    "−5: Destroy all creatures in the sector of your choice."
)
_VESUVAN_DRIFTER_N3_TEXT = (
    "At the beginning of each combat, you may reveal the top card of your library. "
    "If you reveal a creature card this way, this creature becomes a copy of that "
    "card until end of turn, except it has flying."
)
_ANCIENT_CORNUCOPIA_N1_TEXT = (
    "Whenever you cast a spell that's one or more colors, you may gain 1 life for "
    "each of that spell's colors. Do this only once each turn."
)
_GRUFF_TRIPLETS_N2_TEXT = (
    "When this creature enters, if it isn't a token, create two tokens that are copies of it."
)
_GRUFF_TRIPLETS_N3_TEXT = (
    "When this creature dies, put a number of +1/+1 counters equal to its power "
    "on each creature you control named Gruff Triplets."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    specs: Sequence[dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        node_index_by_id = {node.node_id: idx for idx, node in enumerate(face.nodes)}
        matched_specs: list[tuple[int, dict[str, Any]]] = []
        all_matched = True
        for spec in specs:
            idx = node_index_by_id.get(spec["node_id"])
            if idx is None:
                all_matched = False
                break
            target = face.nodes[idx]
            line_text = material_line_for(target.text)
            expected = _normalize(spec["expected_text"])
            if _normalize(line_text) != expected and _normalize(target.text) != expected:
                all_matched = False
                break
            matched_specs.append((idx, spec))
        if not all_matched:
            updated.append(face)
            continue

        removed_residuals: set[str] = set()
        for idx, _spec in matched_specs:
            removed_residuals.update(face.nodes[idx].residual_ids)
        kept_residuals = [
            res for res in face.residuals if res.residual_id not in removed_residuals
        ]
        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        new_nodes = list(face.nodes)
        for idx, spec in matched_specs:
            target = face.nodes[idx]
            span = SourceSpan(target.span.start, target.span.end, target.span.line)
            text = face.oracle_text[span.start:span.end]
            blocked = (
                (
                    append_residual(
                        kept_residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason=spec["reason"],
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            new_nodes[idx] = OracleNode(
                node_id=target.node_id,
                kind=spec["kind"],
                text=text,
                span=span,
                active_zone=spec["active_zone"],
                event=spec["event"],
                event_condition=target.event_condition,
                lowerable=False,
                exact=not blocked,
                template_id=spec["template_id"],
                effects=({"op": spec["op_name"], _MARKER_FIELD: 1},),
                mechanics=spec["mechanics"],
                residual_ids=blocked,
                capability_dependencies=gate.capabilities,
                capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_soothsaying_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Soothsaying",
        specs=(
            {
                "node_id": "front:n2",
                "expected_text": _SOOTHSAYING_N2_TEXT,
                "kind": "activated_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-17-soothsaying-look-x-v1",
                "op_name": "p2_sa_17_soothsaying_look_x",
                "mechanics": ("announced-x", "library-look-reorder", "cr-401-library"),
                "reason": (
                    "Soothsaying requires an announced-{X} activated ability to look at "
                    "the top X cards of your library and put them back in any order."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SOOTHSAYING_CAPS,
    )


def compile_space_beleren_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Space Beleren",
        specs=(
            {
                "node_id": "front:n1",
                "expected_text": _SPACE_BELEREN_N1_TEXT,
                "kind": "static_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-17-space-beleren-sculptor-v1",
                "op_name": "p2_sa_17_space_beleren_sculptor",
                "mechanics": ("space-sculptor", "battlefield-sectors", "cr-704-sba"),
                "reason": (
                    "Space Beleren requires space sculptor sector assignment state-based "
                    "actions dividing the battlefield into alpha, beta, and gamma sectors."
                ),
            },
            {
                "node_id": "front:n2",
                "expected_text": _SPACE_BELEREN_N2_TEXT,
                "kind": "activated_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-17-space-beleren-plus1-v1",
                "op_name": "p2_sa_17_space_beleren_plus1",
                "mechanics": ("loyalty-ability", "sector-blocking-restriction", "cr-509-blockers"),
                "reason": (
                    "Space Beleren's +1 restricts blocking this turn so creatures in each "
                    "sector can be blocked only by creatures in the same sector."
                ),
            },
            {
                "node_id": "front:n3",
                "expected_text": _SPACE_BELEREN_N3_TEXT,
                "kind": "activated_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-17-space-beleren-minus1-v1",
                "op_name": "p2_sa_17_space_beleren_minus1",
                "mechanics": ("loyalty-ability", "sector-counters", "cr-122-counters"),
                "reason": (
                    "Space Beleren's -1 puts a +1/+1 counter on each creature in a sector "
                    "chosen on resolution."
                ),
            },
            {
                "node_id": "front:n4",
                "expected_text": _SPACE_BELEREN_N4_TEXT,
                "kind": "activated_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-17-space-beleren-minus5-v1",
                "op_name": "p2_sa_17_space_beleren_minus5",
                "mechanics": ("loyalty-ability", "sector-mass-destroy", "cr-606-loyalty"),
                "reason": (
                    "Space Beleren's -5 destroys all creatures in a sector chosen on resolution."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SPACE_BELEREN_CAPS,
    )


def compile_vesuvan_drifter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Vesuvan Drifter",
        specs=(
            {
                "node_id": "front:n3",
                "expected_text": _VESUVAN_DRIFTER_N3_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "step.beginning_of_combat",
                "template_id": "p2-sa-17-vesuvan-drifter-copy-v1",
                "op_name": "p2_sa_17_vesuvan_drifter_copy",
                "mechanics": ("beginning-of-combat", "reveal-top-copy-eot", "cr-707-copy"),
                "reason": (
                    "Vesuvan Drifter requires a beginning-of-combat trigger to optionally "
                    "reveal the top card and copy a creature card until end of turn with flying."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=VESUVAN_DRIFTER_CAPS,
    )


def compile_ancient_cornucopia_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Ancient Cornucopia",
        specs=(
            {
                "node_id": "front:n1",
                "expected_text": _ANCIENT_CORNUCOPIA_N1_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "spell.cast",
                "template_id": "p2-sa-17-ancient-cornucopia-cast-v1",
                "op_name": "p2_sa_17_ancient_cornucopia_cast",
                "mechanics": ("spell-cast-trigger", "gain-life-per-color", "once-each-turn"),
                "reason": (
                    "Ancient Cornucopia requires a once-each-turn optional life gain trigger "
                    "counting distinct colors of a cast spell using LKI if countered."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=ANCIENT_CORNUCOPIA_CAPS,
    )


def compile_gruff_triplets_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Gruff Triplets",
        specs=(
            {
                "node_id": "front:n2",
                "expected_text": _GRUFF_TRIPLETS_N2_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "permanent.enters",
                "template_id": "p2-sa-17-gruff-triplets-etb-v1",
                "op_name": "p2_sa_17_gruff_triplets_etb",
                "mechanics": ("intervening-if-nontoken", "create-token-copies", "cr-111-tokens"),
                "reason": (
                    "Gruff Triplets requires an intervening-if nontoken ETB trigger "
                    "creating two token copies of itself."
                ),
            },
            {
                "node_id": "front:n3",
                "expected_text": _GRUFF_TRIPLETS_N3_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "permanent.dies",
                "template_id": "p2-sa-17-gruff-triplets-dies-v1",
                "op_name": "p2_sa_17_gruff_triplets_dies",
                "mechanics": ("dies-trigger", "lki-power-counters-named", "cr-608-2h-lki"),
                "reason": (
                    "Gruff Triplets requires a dies trigger putting +1/+1 counters equal "
                    "to last-known power on each controlled creature named Gruff Triplets."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=GRUFF_TRIPLETS_CAPS,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Soothsaying"}),
        compile_fn=compile_soothsaying_faces,
        source="p2_wire_sa_17",
        required_capabilities=SOOTHSAYING_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Space Beleren"}),
        compile_fn=compile_space_beleren_faces,
        source="p2_wire_sa_17",
        required_capabilities=SPACE_BELEREN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Vesuvan Drifter"}),
        compile_fn=compile_vesuvan_drifter_faces,
        source="p2_wire_sa_17",
        required_capabilities=VESUVAN_DRIFTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Ancient Cornucopia"}),
        compile_fn=compile_ancient_cornucopia_faces,
        source="p2_wire_sa_17",
        required_capabilities=ANCIENT_CORNUCOPIA_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Gruff Triplets"}),
        compile_fn=compile_gruff_triplets_faces,
        source="p2_wire_sa_17",
        required_capabilities=GRUFF_TRIPLETS_CAPS,
    ),
)
