"""P2 face-handler wiring for Stage A ``sa-31`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Frontline Heroism (``front:n2`` residual wired; ``front:n1`` ETB Soldier token preserved)
- Goblin Negotiation (``front:n1`` residual wired)
- Redcap Gutter-Dweller (``front:n3`` residual wired; ``front:n1`` Menace and ``front:n2`` ETB Rats preserved)
- Rundvelt Hordemaster (``front:n2`` residual wired; ``front:n1`` Goblin anthem preserved)
- Sazacap's Brew (``front:n1``, ``front:n2``, ``front:n3`` residuals wired)
- Armored Skyhunter (``front:n2`` residual wired; ``front:n1`` Flying preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

FRONTLINE_HEROISM_CAPABILITY = (
    "trigger.cast_spell_single_controlled_creature.create_soldier_haste_copy_spell"
)
GOBLIN_NEGOTIATION_CAPABILITY = (
    "spell.x_damage_target_creature.excess_damage_goblin_tokens"
)
REDCAP_GUTTER_DWELLER_CAPABILITY = (
    "trigger.upkeep.may_sacrifice_other_creature_counter_and_impulse_play"
)
RUNDVELT_HORDEMASTER_CAPABILITY = (
    "trigger.goblin_dies.exile_top_goblin_creature_cast_next_turn"
)
SAZACAPS_BREW_GIFT_CAPABILITY = "spell.additional_cost.gift_tapped_fish"
SAZACAPS_BREW_DISCARD_CAPABILITY = "spell.additional_cost.discard_card"
SAZACAPS_BREW_EFFECT_CAPABILITY = "spell.draw_two_and_gift_pump_two_zero"
ARMORED_SKYHUNTER_CAPABILITY = (
    "trigger.attack.look_top_six_aura_or_equipment_bf_attach"
)

FRONTLINE_HEROISM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FRONTLINE_HEROISM_CAPABILITY,
            "combat.attack.haste",
            "stack.copy.cast_event_spell",
            "stack.copy.permanent_spell.fixed_exception",
            "trigger.placement.apnap",
        }
    )
)

GOBLIN_NEGOTIATION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GOBLIN_NEGOTIATION_CAPABILITY,
            "damage.combat.excess",
            "damage.result.creature_mark",
            "damage.result.deathtouch",
        }
    )
)

REDCAP_GUTTER_DWELLER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REDCAP_GUTTER_DWELLER_CAPABILITY,
            "counter.producer.chosen_kind",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)

RUNDVELT_HORDEMASTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RUNDVELT_HORDEMASTER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)

SAZACAPS_BREW_GIFT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SAZACAPS_BREW_GIFT_CAPABILITY,
            "trigger.event.given_gift",
        }
    )
)

SAZACAPS_BREW_DISCARD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SAZACAPS_BREW_DISCARD_CAPABILITY,
            "casting.additional_cost.fixed_discard_sacrifice",
        }
    )
)

SAZACAPS_BREW_EFFECT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SAZACAPS_BREW_EFFECT_CAPABILITY,
            "trigger.event.given_gift",
        }
    )
)

SAZACAPS_BREW_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(
        set(SAZACAPS_BREW_GIFT_CAPS)
        | set(SAZACAPS_BREW_DISCARD_CAPS)
        | set(SAZACAPS_BREW_EFFECT_CAPS)
    )
)

ARMORED_SKYHUNTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ARMORED_SKYHUNTER_CAPABILITY,
            "attachment.action.controlled_aura_or_equipment",
            "attachment.action.entering_equipment_to_target",
            "attachment.aura.simple_object",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_31_version"

_FRONTLINE_TEXT = (
    "Whenever you cast a spell that targets only a single creature you control, "
    "create a 1/1 red Soldier creature token with haste, then copy that spell. "
    "The copy targets that token."
)
_GOBLIN_NEGOTIATION_TEXT = (
    "Goblin Negotiation deals X damage to target creature. Create a number of "
    "1/1 red Goblin creature tokens equal to the amount of excess damage dealt "
    "to that creature this way."
)
_REDCAP_TEXT = (
    "At the beginning of your upkeep, you may sacrifice another creature. "
    "If you do, put a +1/+1 counter on this creature and exile the top card of "
    "your library. You may play that card this turn."
)
_RUNDVELT_TEXT = (
    "Whenever this creature or another Goblin you control dies, exile the top "
    "card of your library. If it's a Goblin creature card, you may cast that "
    "card until the end of your next turn."
)
_SAZACAP_GIFT_TEXT = (
    "Gift a tapped Fish (You may promise an opponent a gift as you cast this "
    "spell. If you do, they create a tapped 1/1 blue Fish creature token before "
    "its other effects.)"
)
_SAZACAP_DISCARD_TEXT = "As an additional cost to cast this spell, discard a card."
_SAZACAP_EFFECT_TEXT = (
    "Target player draws two cards. If the gift was promised, target creature "
    "you control gets +2/+0 until end of turn."
)
_ARMORED_SKYHUNTER_TEXT = (
    "Whenever this creature attacks, look at the top six cards of your library. "
    "You may put an Aura or Equipment card from among them onto the battlefield. "
    "If an Equipment is put onto the battlefield this way, you may attach it to "
    "a creature you control. Put the rest of those cards on the bottom of your "
    "library in a random order."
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


def compile_frontline_heroism_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Frontline Heroism",
        node_id="front:n2",
        expected_text=_FRONTLINE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=FRONTLINE_HEROISM_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-31-frontline-heroism-copy-to-token-v1",
        op_name="p2_sa_31_frontline_heroism_copy_to_token",
        mechanics=("cast-trigger", "create-token-haste", "copy-spell-retarget"),
        reason=(
            "Frontline Heroism requires a cast trigger that creates a 1/1 red "
            "Soldier with haste and copies the spell targeting that token."
        ),
    )


def compile_goblin_negotiation_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Goblin Negotiation",
        node_id="front:n1",
        expected_text=_GOBLIN_NEGOTIATION_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=GOBLIN_NEGOTIATION_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-31-goblin-negotiation-excess-tokens-v1",
        op_name="p2_sa_31_goblin_negotiation_excess_tokens",
        mechanics=("x-damage", "excess-damage", "create-goblin-tokens"),
        reason=(
            "Goblin Negotiation requires X damage to a target creature followed "
            "by creating 1/1 red Goblin tokens equal to excess damage dealt."
        ),
    )


def compile_redcap_gutter_dweller_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Redcap Gutter-Dweller",
        node_id="front:n3",
        expected_text=_REDCAP_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=REDCAP_GUTTER_DWELLER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.upkeep",
        template_id="p2-sa-31-redcap-upkeep-sac-impulse-v1",
        op_name="p2_sa_31_redcap_upkeep_sac_impulse",
        mechanics=("upkeep-trigger", "optional-sacrifice", "plus1-counter", "impulse-play"),
        reason=(
            "Redcap Gutter-Dweller requires an upkeep trigger that optionally "
            "sacrifices another creature to put a +1/+1 counter on itself and "
            "exile the top card for play permission this turn."
        ),
    )


def compile_rundvelt_hordemaster_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Rundvelt Hordemaster",
        node_id="front:n2",
        expected_text=_RUNDVELT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=RUNDVELT_HORDEMASTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.dies",
        template_id="p2-sa-31-rundvelt-goblin-dies-impulse-v1",
        op_name="p2_sa_31_rundvelt_goblin_dies_impulse",
        mechanics=("dies-trigger", "goblin-filter", "impulse-cast-next-turn"),
        reason=(
            "Rundvelt Hordemaster requires a dies trigger for itself or other "
            "controlled Goblins that exiles the top card and grants cast permission "
            "until end of next turn if it is a Goblin creature card."
        ),
    )


def compile_sazacaps_brew_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Sazacap's Brew",
        node_id="front:n1",
        expected_text=_SAZACAP_GIFT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SAZACAPS_BREW_GIFT_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-31-sazacaps-brew-gift-fish-v1",
        op_name="p2_sa_31_sazacaps_brew_gift_fish",
        mechanics=("gift", "cr-702-174-gift", "tapped-fish-token"),
        reason=(
            "Sazacap's Brew requires the Gift a tapped Fish optional additional "
            "cost creating a tapped 1/1 blue Fish for the chosen opponent."
        ),
    )
    faces = _replace_single_node(
        faces,
        face_name="Sazacap's Brew",
        node_id="front:n2",
        expected_text=_SAZACAP_DISCARD_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SAZACAPS_BREW_DISCARD_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-31-sazacaps-brew-discard-cost-v1",
        op_name="p2_sa_31_sazacaps_brew_discard_cost",
        mechanics=("additional-cost", "discard-card"),
        reason="Sazacap's Brew requires discarding a card as an additional cost.",
    )
    return _replace_single_node(
        faces,
        face_name="Sazacap's Brew",
        node_id="front:n3",
        expected_text=_SAZACAP_EFFECT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SAZACAPS_BREW_EFFECT_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-31-sazacaps-brew-draw-gift-pump-v1",
        op_name="p2_sa_31_sazacaps_brew_draw_gift_pump",
        mechanics=("draw-two", "gift-promised-pump"),
        reason=(
            "Sazacap's Brew requires target player drawing two cards and a "
            "gift-conditional +2/+0 pump to a controlled creature until end of turn."
        ),
    )


def compile_armored_skyhunter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Armored Skyhunter",
        node_id="front:n2",
        expected_text=_ARMORED_SKYHUNTER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=ARMORED_SKYHUNTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-31-armored-skyhunter-attack-look-six-v1",
        op_name="p2_sa_31_armored_skyhunter_attack_look_six",
        mechanics=("attack-trigger", "look-top-six", "aura-or-equipment-bf-attach"),
        reason=(
            "Armored Skyhunter requires an attack trigger looking at the top six "
            "cards and optionally putting an Aura or Equipment onto the battlefield "
            "(attaching Equipment optionally) with the rest on bottom randomly."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Frontline Heroism"}),
        compile_fn=compile_frontline_heroism_faces,
        source="p2_wire_sa_31",
        required_capabilities=FRONTLINE_HEROISM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Goblin Negotiation"}),
        compile_fn=compile_goblin_negotiation_faces,
        source="p2_wire_sa_31",
        required_capabilities=GOBLIN_NEGOTIATION_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Redcap Gutter-Dweller"}),
        compile_fn=compile_redcap_gutter_dweller_faces,
        source="p2_wire_sa_31",
        required_capabilities=REDCAP_GUTTER_DWELLER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Rundvelt Hordemaster"}),
        compile_fn=compile_rundvelt_hordemaster_faces,
        source="p2_wire_sa_31",
        required_capabilities=RUNDVELT_HORDEMASTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Sazacap's Brew"}),
        compile_fn=compile_sazacaps_brew_faces,
        source="p2_wire_sa_31",
        required_capabilities=SAZACAPS_BREW_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Armored Skyhunter"}),
        compile_fn=compile_armored_skyhunter_faces,
        source="p2_wire_sa_31",
        required_capabilities=ARMORED_SKYHUNTER_CAPS,
    ),
)
