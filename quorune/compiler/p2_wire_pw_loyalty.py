"""Compiler auto-discovery wire module for ``p2-pw-loyalty`` planeswalkers.

Wires the 12 residual loyalty abilities across 7 planeswalkers covered by
``quorune.rules.p2_pw_loyalty`` into exact, capability-gated ``OracleNode`` entries:

- ``Jace, Architect of Thought`` (``+1``, ``-2``, ``-8``)
- ``Gideon Jura`` (``+2``; ``-2`` and ``0`` already exact)
- ``Nahiri, the Harbinger`` (``-2``, ``-8``; ``+2`` already exact)
- ``Nissa, Steward of Elements`` (``0``, ``-6``; ``+2`` already exact)
- ``Ral Zarek`` (``+1``, ``-7``; ``-2`` already exact)
- ``Ugin, the Ineffable`` (``+1``; static cost reduction and ``-3`` already exact)
- ``Ajani, Strength of the Pride`` (``0``; ``+1``, ``-2``, and token ability already exact)

``Ajani Unyielding`` already compiles to ``status="exact"`` natively and is left untouched.

Every wired node sets ``lowerable=False`` (dedicated helper runtime contract rather than a
generic ``SemanticProgram`` op), records sorted ``capability_dependencies``, and fails closed
via ``explicit_capabilities_gate`` when any required capability is missing or untrusted.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from ..rules import p2_pw_loyalty as pw
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

DEP_LOYALTY_COMMITTED_USAGE = "activation.loyalty.committed_usage"
DEP_LOYALTY_POSITIVE_COST = "activation.loyalty.positive_counter_cost"
DEP_TRIGGER_PLACEMENT_APNAP = "trigger.placement.apnap"
DEP_COMBAT_ATTACK_DEFENDER = "combat.attack.defender"


@dataclass(frozen=True, slots=True)
class _WiredAbilitySpec:
    card_name: str
    loyalty_delta: int
    oracle_text: str
    template_id: str
    op: str
    capability_id: str
    dependencies: tuple[str, ...]
    mechanics: tuple[str, ...]
    reason: str
    target_mode: str


def _base_deps(cap_id: str, loyalty_delta: int, *extra: str) -> tuple[str, ...]:
    deps = [cap_id, DEP_LOYALTY_COMMITTED_USAGE]
    if loyalty_delta > 0:
        deps.append(DEP_LOYALTY_POSITIVE_COST)
    deps.extend(extra)
    return tuple(sorted(set(deps)))


_WIRED_SPECS: tuple[_WiredAbilitySpec, ...] = (
    _WiredAbilitySpec(
        card_name="Jace, Architect of Thought",
        loyalty_delta=1,
        oracle_text=(
            "Until your next turn, whenever a creature an opponent controls attacks, "
            "it gets -1/-0 until end of turn."
        ),
        template_id="p2-jace-aot-attack-shrink-v1",
        op="p2_jace_attack_shrink",
        capability_id=pw.CAP_JACE_ATTACK_SHRINK,
        dependencies=_base_deps(pw.CAP_JACE_ATTACK_SHRINK, 1, DEP_TRIGGER_PLACEMENT_APNAP),
        mechanics=("p2-pw-loyalty", "cr-603-7-delayed-triggers", "cr-611-2a-duration", "cr-613-4c-pt-modify"),
        reason="Jace, Architect of Thought +1 requires delayed until-next-turn opponent attack shrink.",
        target_mode="none",
    ),
    _WiredAbilitySpec(
        card_name="Jace, Architect of Thought",
        loyalty_delta=-2,
        oracle_text=(
            "Reveal the top three cards of your library. An opponent separates those cards "
            "into two piles. Put one pile into your hand and the other on the bottom of "
            "your library in any order."
        ),
        template_id="p2-jace-aot-pile-split-v1",
        op="p2_jace_pile_split",
        capability_id=pw.CAP_JACE_PILE_SPLIT,
        dependencies=_base_deps(pw.CAP_JACE_PILE_SPLIT, -2),
        mechanics=("p2-pw-loyalty", "cr-401-2-library-order", "cr-608-2d-untargeted-choice", "cr-700-3-piles"),
        reason="Jace, Architect of Thought -2 requires reveal-top-three opponent two-pile split.",
        target_mode="untargeted_opponent_on_resolution",
    ),
    _WiredAbilitySpec(
        card_name="Jace, Architect of Thought",
        loyalty_delta=-8,
        oracle_text=(
            "For each player, search that player's library for a nonland card and exile it, "
            "then that player shuffles. You may cast those cards without paying their mana costs."
        ),
        template_id="p2-jace-aot-each-player-search-v1",
        op="p2_jace_each_player_search",
        capability_id=pw.CAP_JACE_EACH_PLAYER_SEARCH,
        dependencies=_base_deps(pw.CAP_JACE_EACH_PLAYER_SEARCH, -8),
        mechanics=("p2-pw-loyalty", "cr-118-9-without-paying-mana-cost", "cr-701-19-search"),
        reason="Jace, Architect of Thought -8 requires each-player nonland search, exile, shuffle, and free cast.",
        target_mode="none",
    ),
    _WiredAbilitySpec(
        card_name="Gideon Jura",
        loyalty_delta=2,
        oracle_text=(
            "During target opponent's next turn, creatures that player controls attack "
            "Gideon Jura if able."
        ),
        template_id="p2-gideon-jura-attack-requirement-v1",
        op="p2_gideon_attack_requirement",
        capability_id=pw.CAP_GIDEON_ATTACK_REQ,
        dependencies=_base_deps(pw.CAP_GIDEON_ATTACK_REQ, 2, DEP_COMBAT_ATTACK_DEFENDER),
        mechanics=("p2-pw-loyalty", "cr-115-1-targets", "cr-508-1d-attack-requirements"),
        reason="Gideon Jura +2 requires target opponent forced-attack-planeswalker requirement during their next turn.",
        target_mode="target_opponent",
    ),
    _WiredAbilitySpec(
        card_name="Nahiri, the Harbinger",
        loyalty_delta=-2,
        oracle_text="Exile target enchantment, tapped artifact, or tapped creature.",
        template_id="p2-nahiri-harbinger-disjunctive-exile-v1",
        op="p2_nahiri_disjunctive_exile",
        capability_id=pw.CAP_NAHIRI_DISJUNCTIVE_EXILE,
        dependencies=_base_deps(pw.CAP_NAHIRI_DISJUNCTIVE_EXILE, -2),
        mechanics=("p2-pw-loyalty", "cr-115-1-targets", "cr-608-2b-target-revalidation", "cr-701-10-exile"),
        reason="Nahiri, the Harbinger -2 requires disjunctive exile target (enchantment, tapped artifact, or tapped creature).",
        target_mode="enchantment_or_tapped_artifact_or_tapped_creature",
    ),
    _WiredAbilitySpec(
        card_name="Nahiri, the Harbinger",
        loyalty_delta=-8,
        oracle_text=(
            "Search your library for an artifact or creature card, put it onto the battlefield, "
            "then shuffle. It gains haste. Return it to your hand at the beginning of the next end step."
        ),
        template_id="p2-nahiri-harbinger-tutor-bounce-v1",
        op="p2_nahiri_tutor_bounce",
        capability_id=pw.CAP_NAHIRI_TUTOR_BOUNCE,
        dependencies=_base_deps(pw.CAP_NAHIRI_TUTOR_BOUNCE, -8, DEP_TRIGGER_PLACEMENT_APNAP),
        mechanics=("p2-pw-loyalty", "cr-400-7-new-object", "cr-603-7-delayed-triggers", "cr-701-19-search", "cr-702-10-haste"),
        reason="Nahiri, the Harbinger -8 requires artifact/creature tutor to battlefield with haste and delayed end-step return.",
        target_mode="none",
    ),
    _WiredAbilitySpec(
        card_name="Nissa, Steward of Elements",
        loyalty_delta=0,
        oracle_text=(
            "Look at the top card of your library. If it's a land card or a creature card with "
            "mana value less than or equal to the number of loyalty counters on Nissa, you may "
            "put that card onto the battlefield."
        ),
        template_id="p2-nissa-steward-top-look-v1",
        op="p2_nissa_top_look",
        capability_id=pw.CAP_NISSA_TOP_LOOK_LOYALTY,
        dependencies=_base_deps(pw.CAP_NISSA_TOP_LOOK_LOYALTY, 0),
        mechanics=("p2-pw-loyalty", "cr-401-2-private-look", "cr-608-2h-lki-loyalty"),
        reason="Nissa, Steward of Elements 0 requires private top-card look and conditional land or loyalty-bounded creature entry.",
        target_mode="none",
    ),
    _WiredAbilitySpec(
        card_name="Nissa, Steward of Elements",
        loyalty_delta=-6,
        oracle_text=(
            "Untap up to two target lands you control. They become 5/5 Elemental creatures "
            "with flying and haste until end of turn. They're still lands."
        ),
        template_id="p2-nissa-steward-land-animation-v1",
        op="p2_nissa_land_animation",
        capability_id=pw.CAP_NISSA_LAND_ANIMATION,
        dependencies=_base_deps(pw.CAP_NISSA_LAND_ANIMATION, -6),
        mechanics=("p2-pw-loyalty", "cr-115-1-targets", "cr-613-1d-type-changing", "cr-613-4b-pt-setting"),
        reason="Nissa, Steward of Elements -6 requires untap up to two controlled lands and EOT 5/5 Elemental flying/haste animation.",
        target_mode="up_to_two_controlled_lands",
    ),
    _WiredAbilitySpec(
        card_name="Ral Zarek",
        loyalty_delta=1,
        oracle_text="Tap target permanent, then untap another target permanent.",
        template_id="p2-ral-zarek-tap-untap-v1",
        op="p2_ral_tap_untap",
        capability_id=pw.CAP_RAL_TAP_UNTAP,
        dependencies=_base_deps(pw.CAP_RAL_TAP_UNTAP, 1),
        mechanics=("p2-pw-loyalty", "cr-115-3-distinct-targets", "cr-608-2b-target-revalidation", "cr-701-21-tap-untap"),
        reason="Ral Zarek +1 requires tapping a target permanent and untapping another distinct target permanent.",
        target_mode="two_distinct_permanents",
    ),
    _WiredAbilitySpec(
        card_name="Ral Zarek",
        loyalty_delta=-7,
        oracle_text=(
            "Flip five coins. Take an extra turn after this one for each coin that comes up heads."
        ),
        template_id="p2-ral-zarek-coin-extra-turns-v1",
        op="p2_ral_coin_extra_turns",
        capability_id=pw.CAP_RAL_COIN_EXTRA_TURNS,
        dependencies=_base_deps(pw.CAP_RAL_COIN_EXTRA_TURNS, -7),
        mechanics=("p2-pw-loyalty", "cr-500-7-extra-turns", "cr-705-2-uncalled-coin-flips"),
        reason="Ral Zarek -7 requires five uncalled coin flips granting one extra turn per heads.",
        target_mode="none",
    ),
    _WiredAbilitySpec(
        card_name="Ugin, the Ineffable",
        loyalty_delta=1,
        oracle_text=(
            "Exile the top card of your library face down and look at it. Create a 2/2 colorless "
            "Spirit creature token. When that token leaves the battlefield, put the exiled card "
            "into your hand."
        ),
        template_id="p2-ugin-ineffable-face-down-spirit-v1",
        op="p2_ugin_face_down_spirit",
        capability_id=pw.CAP_UGIN_FACE_DOWN_SPIRIT,
        dependencies=_base_deps(pw.CAP_UGIN_FACE_DOWN_SPIRIT, 1, DEP_TRIGGER_PLACEMENT_APNAP),
        mechanics=("p2-pw-loyalty", "cr-406-3-face-down-exile", "cr-603-6c-ltb-trigger", "cr-607-2a-linked-abilities"),
        reason="Ugin, the Ineffable +1 requires linked face-down exile with 2/2 Spirit token departure return to hand.",
        target_mode="none",
    ),
    _WiredAbilitySpec(
        card_name="Ajani, Strength of the Pride",
        loyalty_delta=0,
        oracle_text=(
            "If you have at least 15 life more than your starting life total, exile Ajani and "
            "each artifact and creature your opponents control."
        ),
        template_id="p2-ajani-strength-life-board-exile-v1",
        op="p2_ajani_life_board_exile",
        capability_id=pw.CAP_AJANI_LIFE_BOARD_EXILE,
        dependencies=_base_deps(pw.CAP_AJANI_LIFE_BOARD_EXILE, 0),
        mechanics=("p2-pw-loyalty", "cr-103-4-starting-life", "cr-608-2-resolution-check", "cr-701-10-exile"),
        reason="Ajani, Strength of the Pride 0 requires resolution-time starting_life + 15 check and board exile.",
        target_mode="none",
    ),
)

_SPECS_BY_CARD: dict[str, tuple[_WiredAbilitySpec, ...]] = {}
for _spec in _WIRED_SPECS:
    _SPECS_BY_CARD.setdefault(_spec.card_name, ())
    _SPECS_BY_CARD[_spec.card_name] = (*_SPECS_BY_CARD[_spec.card_name], _spec)


def _normalize_effect_body(raw_text: str, *, material_line_for: Any) -> str:
    line = " ".join(material_line_for(raw_text).split())
    if ":" in line:
        prefix, body = line.split(":", 1)
        cleaned_prefix = prefix.strip().replace("\u2212", "-")
        if cleaned_prefix.lstrip("+-").isdigit():
            return body.strip().casefold()
    return line.casefold()


def _node_loyalty_delta(node: OracleNode) -> int | None:
    cost = node.cost
    if not isinstance(cost, dict):
        return None
    val = cost.get("loyalty_delta")
    return val if type(val) is int else None


def _compile_card_faces(
    card_name: str,
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    card_specs = _SPECS_BY_CARD.get(card_name, ())
    if not card_specs:
        return tuple(faces)

    updated_faces: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != card_name:
            updated_faces.append(face)
            continue

        # Index residuals by id so untouched already-exact or unrelated residuals are preserved.
        residual_by_id = {res.residual_id: res for res in face.residuals}
        new_nodes: list[OracleNode] = []
        replaced_residual_ids: set[str] = set()
        added_residuals: list[Any] = []
        matched_any = False

        # Start numbering newly added residuals past any existing ones.
        next_res_index = len(face.residuals) + 1

        for node in face.nodes:
            if node.exact or node.kind != "activated_ability":
                new_nodes.append(node)
                continue

            node_delta = _node_loyalty_delta(node)
            node_body = _normalize_effect_body(node.text, material_line_for=material_line_for)
            matched_spec = next(
                (
                    spec
                    for spec in card_specs
                    if spec.loyalty_delta == node_delta
                    and spec.oracle_text.casefold() == node_body
                ),
                None,
            )
            if matched_spec is None:
                new_nodes.append(node)
                continue

            matched_any = True
            replaced_residual_ids.update(node.residual_ids)

            gate = explicit_capabilities_gate(
                matched_spec.dependencies,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(node.span.start, node.span.end, node.span.line)
            text = face.oracle_text[span.start:span.end]

            blocked: tuple[str, ...] = ()
            if gate.blockers:
                temp_list: list[Any] = []
                temp_id = append_residual(
                    temp_list,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=matched_spec.reason,
                    blockers=gate.blockers,
                )
                # Ensure unique residual_id relative to kept residuals.
                res_obj = temp_list[0]
                if temp_id in residual_by_id or any(r.residual_id == temp_id for r in added_residuals):
                    res_cls = type(res_obj)
                    unique_id = f"r{next_res_index}"
                    while unique_id in residual_by_id or any(r.residual_id == unique_id for r in added_residuals):
                        next_res_index += 1
                        unique_id = f"r{next_res_index}"
                    next_res_index += 1
                    res_obj = replace(res_obj, residual_id=unique_id)
                added_residuals.append(res_obj)
                blocked = (res_obj.residual_id,)

            wired_node = OracleNode(
                node_id=node.node_id,
                kind="activated_ability",
                text=text,
                span=span,
                active_zone="battlefield",
                event=node.event,
                cost=node.cost,
                lowerable=False,
                exact=not blocked,
                template_id=matched_spec.template_id,
                effects=(
                    {
                        "op": matched_spec.op,
                        "family": pw.FAMILY_ID,
                        "loyalty_delta": matched_spec.loyalty_delta,
                        "target_mode": matched_spec.target_mode,
                        "capability_id": matched_spec.capability_id,
                        "schema_version": pw.SCHEMA_VERSION,
                    },
                ),
                mechanics=matched_spec.mechanics,
                residual_ids=blocked,
                capability_dependencies=tuple(sorted(gate.capabilities)),
                capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
            )
            new_nodes.append(wired_node)

        if not matched_any:
            updated_faces.append(face)
            continue

        kept_residuals = [
            res for res in face.residuals if res.residual_id not in replaced_residual_ids
        ]
        updated_faces.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple((*kept_residuals, *added_residuals)),
            )
        )
    return tuple(updated_faces)


def _make_compile_fn(card_name: str):
    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        return _compile_card_faces(
            card_name,
            faces,
            material_line_for=material_line_for,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )

    _compile.__name__ = f"compile_{card_name.lower().replace(',', '').replace(' ', '_')}_faces"
    return _compile


def _required_caps_for(card_name: str) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                dep
                for spec in _SPECS_BY_CARD[card_name]
                for dep in spec.dependencies
            }
        )
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = tuple(
    P2FaceHandler(
        face_names=frozenset({card_name}),
        compile_fn=_make_compile_fn(card_name),
        required_capabilities=_required_caps_for(card_name),
    )
    for card_name in _SPECS_BY_CARD
)

WIRED_CAPABILITY_IDS: tuple[str, ...] = tuple(sorted({spec.capability_id for spec in _WIRED_SPECS}))
WIRED_CARD_NAMES: tuple[str, ...] = tuple(_SPECS_BY_CARD.keys())

__all__ = [
    "P2_FACE_HANDLERS",
    "WIRED_CAPABILITY_IDS",
    "WIRED_CARD_NAMES",
]
