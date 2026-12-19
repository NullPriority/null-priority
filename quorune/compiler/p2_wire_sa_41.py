"""P2 face-handler wiring for Stage A ``sa-41`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Cream of the Crop (front:n1 residual wired)
- Eventide's Shadow (front:n1 residual wired)
- Ferrafor, Young Yew (front:n1 residual wired; front:n2 all-kind-counter-doubling-v1 preserved)
- Haunting Voyage (front:n1 residual wired; front:n2 fixed-public-cast-lifecycle-v1 Foretell preserved)
- Hoarder's Greed (front:n1 residual wired)
- Incremental Blight (front:n1 residual wired)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

CREAM_OF_THE_CROP_CAPABILITY = (
    "trigger.creature_enter.look_top_power_one_top_rest_bottom"
)
EVENTIDES_SHADOW_CAPABILITY = (
    "spell.remove_any_counters_battlefield_draw_lose_life"
)
FERRAFOR_ETB_CAPABILITY = (
    "trigger.etb_self.create_saprolings_target_player_creature_counters"
)
HAUNTING_VOYAGE_CAPABILITY = (
    "spell.choose_creature_type_return_two_or_all_if_foretold"
)
HOARDERS_GREED_CAPABILITY = (
    "spell.lose_life_draw_clash_repeat_on_win"
)
INCREMENTAL_BLIGHT_CAPABILITY = (
    "spell.three_distinct_creatures_one_two_three_minus_counters"
)

CREAM_OF_THE_CROP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CREAM_OF_THE_CROP_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

EVENTIDES_SHADOW_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EVENTIDES_SHADOW_CAPABILITY,
            "counter.producer.all_kind_doubling",
            "life.change.effect",
        }
    )
)

FERRAFOR_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FERRAFOR_ETB_CAPABILITY,
            "counter.producer.all_kind_doubling",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

HAUNTING_VOYAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HAUNTING_VOYAGE_CAPABILITY,
            "choice.creature_type.own_graveyard_creature_return",
        }
    )
)

HOARDERS_GREED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HOARDERS_GREED_CAPABILITY,
            "life.change.effect",
            "trigger.attack.marvo_clash_and_win_free_cast",
        }
    )
)

INCREMENTAL_BLIGHT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INCREMENTAL_BLIGHT_CAPABILITY,
            "counter.producer.announced_three_target_allocation",
        }
    )
)

_MARKER_FIELD = "p2_sa_41_version"

_CREAM_OF_THE_CROP_TEXT = (
    "Whenever a creature you control enters, you may look at the top X cards of your "
    "library, where X is that creature's power. If you do, put one of those cards on "
    "top of your library and the rest on the bottom of your library in any order."
)
_EVENTIDES_SHADOW_TEXT = (
    "Remove any number of counters from among permanents on the battlefield. "
    "You draw cards and lose life equal to the number of counters removed this way."
)
_FERRAFOR_ETB_TEXT = (
    "When Ferrafor enters, create a number of 1/1 green Saproling creature tokens "
    "equal to the number of counters among creatures target player controls."
)
_HAUNTING_VOYAGE_TEXT = (
    "Choose a creature type. Return up to two creature cards of that type from your "
    "graveyard to the battlefield. If this spell was foretold, return all creature "
    "cards of that type from your graveyard to the battlefield instead."
)
_HOARDERS_GREED_TEXT = (
    "You lose 2 life and draw two cards, then clash with an opponent. If you win, "
    "repeat this process. (Each clashing player reveals the top card of their library, "
    "then puts that card on their choice of the top or bottom. A player wins if their "
    "card had a greater mana value.)"
)
_INCREMENTAL_BLIGHT_TEXT = (
    "Put a -1/-1 counter on target creature, two -1/-1 counters on another target "
    "creature, and three -1/-1 counters on a third target creature."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    node_id: str,
    expected_text: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    op_name: str,
    mechanics: tuple[str, ...],
    reason: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        target_idx = next(
            (idx for idx, node in enumerate(face.nodes) if node.node_id == node_id),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        target = face.nodes[target_idx]
        line_text = material_line_for(target.text)
        if (
            _normalize(line_text) != _normalize(expected_text)
            and _normalize(target.text) != _normalize(expected_text)
        ):
            updated.append(face)
            continue

        target_residuals = set(target.residual_ids)
        kept_residuals = [
            res for res in face.residuals if res.residual_id not in target_residuals
        ]
        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target.span.start, target.span.end, target.span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    kept_residuals,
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
        new_node = OracleNode(
            node_id=target.node_id,
            kind=kind,
            text=text,
            span=span,
            active_zone=active_zone,
            event=event,
            event_condition=target.event_condition,
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=({"op": op_name, _MARKER_FIELD: 1},),
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        new_nodes = list(face.nodes)
        new_nodes[target_idx] = new_node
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


def compile_cream_of_the_crop_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Cream of the Crop",
        node_id="front:n1",
        expected_text=_CREAM_OF_THE_CROP_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CREAM_OF_THE_CROP_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.enter",
        template_id="p2-sa-41-cream-of-the-crop-v1",
        op_name="p2_sa_41_cream_of_the_crop",
        mechanics=("creature-enter-trigger", "look-top-power-lki", "top-one-rest-bottom"),
        reason=(
            "Cream of the Crop requires a creature-enter trigger that looks at the top X cards "
            "using resolution/LKI power and puts one on top and the rest on the bottom."
        ),
    )


def compile_eventides_shadow_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Eventide's Shadow",
        node_id="front:n1",
        expected_text=_EVENTIDES_SHADOW_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=EVENTIDES_SHADOW_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-41-eventides-shadow-v1",
        op_name="p2_sa_41_eventides_shadow",
        mechanics=("remove-any-counters-battlefield", "draw-cards", "lose-life"),
        reason=(
            "Eventide's Shadow requires removing any number of counters from permanents "
            "controlled by any player and drawing cards / losing life equal to the count removed."
        ),
    )


def compile_ferrafor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Ferrafor, Young Yew",
        node_id="front:n1",
        expected_text=_FERRAFOR_ETB_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=FERRAFOR_ETB_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        template_id="p2-sa-41-ferrafor-etb-saprolings-v1",
        op_name="p2_sa_41_ferrafor_etb_saprolings",
        mechanics=("etb-self-trigger", "count-counters-on-resolution", "saproling-tokens"),
        reason=(
            "Ferrafor, Young Yew requires an ETB trigger creating 1/1 green Saproling tokens "
            "equal to the counters among creatures target player controls on resolution."
        ),
    )


def compile_haunting_voyage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Haunting Voyage",
        node_id="front:n1",
        expected_text=_HAUNTING_VOYAGE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=HAUNTING_VOYAGE_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-41-haunting-voyage-v1",
        op_name="p2_sa_41_haunting_voyage",
        mechanics=("choose-creature-type", "graveyard-reanimate-nontargeted", "foretell-upgrade"),
        reason=(
            "Haunting Voyage requires choosing an existing creature type on resolution and "
            "returning up to two matching creature cards, or all of them if foretold."
        ),
    )


def compile_hoarders_greed_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Hoarder's Greed",
        node_id="front:n1",
        expected_text=_HOARDERS_GREED_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=HOARDERS_GREED_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-41-hoarders-greed-v1",
        op_name="p2_sa_41_hoarders_greed",
        mechanics=("lose-life", "draw-cards", "clash", "mandatory-repeat-on-win"),
        reason=(
            "Hoarder's Greed requires losing 2 life, drawing 2 cards, clashing with an opponent, "
            "and automatically repeating until the controller does not win the clash."
        ),
    )


def compile_incremental_blight_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Incremental Blight",
        node_id="front:n1",
        expected_text=_INCREMENTAL_BLIGHT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=INCREMENTAL_BLIGHT_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-41-incremental-blight-v1",
        op_name="p2_sa_41_incremental_blight",
        mechanics=("three-distinct-targets", "minus-one-minus-one-counters"),
        reason=(
            "Incremental Blight requires three distinct target creatures receiving 1, 2, and 3 "
            "-1/-1 counters respectively."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Cream of the Crop"}),
        compile_fn=compile_cream_of_the_crop_faces,
        source="p2_wire_sa_41",
        required_capabilities=CREAM_OF_THE_CROP_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Eventide's Shadow"}),
        compile_fn=compile_eventides_shadow_faces,
        source="p2_wire_sa_41",
        required_capabilities=EVENTIDES_SHADOW_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Ferrafor, Young Yew"}),
        compile_fn=compile_ferrafor_faces,
        source="p2_wire_sa_41",
        required_capabilities=FERRAFOR_ETB_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Haunting Voyage"}),
        compile_fn=compile_haunting_voyage_faces,
        source="p2_wire_sa_41",
        required_capabilities=HAUNTING_VOYAGE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Hoarder's Greed"}),
        compile_fn=compile_hoarders_greed_faces,
        source="p2_wire_sa_41",
        required_capabilities=HOARDERS_GREED_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Incremental Blight"}),
        compile_fn=compile_incremental_blight_faces,
        source="p2_wire_sa_41",
        required_capabilities=INCREMENTAL_BLIGHT_CAPS,
    ),
)
