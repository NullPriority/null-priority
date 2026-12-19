"""P2 face-handler wiring for Stage A ``sa-34`` (6 newest Commander precon cards).

Preserves every already-exact node and face untouched:
- Hateful Eidolon (``front:n2`` wired; ``front:n1`` Lifelink preserved)
- Herald of Amity (``front:n2`` wired; ``front:n1`` Flying and ``front:n3`` attack +X/+X preserved)
- Inspired Skypainter // Maestro's Gift (``Inspired Skypainter:n2`` wired;
  ``Inspired Skypainter:n1`` Flying and ``Maestro's Gift`` face preserved)
- Intermediate Chirography (``front:n4`` and ``front:n6`` wired; reminder, ``front:n2``,
  and Class level activations/scopes preserved)
- Killian, Decisive Mentor (``front:n1`` and ``front:n2`` wired)
- Leitmotif Composer (``front:n2`` and ``front:n3`` wired; ``front:n1`` combat damage draw preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

HATEFUL_EIDOLON_CAPABILITY = "trigger.dies.enchanted_creature_draw_per_controlled_aura"
HERALD_OF_AMITY_CAPABILITY = (
    "trigger.etb.exile_top_eight_may_cast_aura_free_rest_bottom_random"
)
INSPIRED_SKYPAINTER_CAPABILITY = "trigger.etb_and_token_combat_damage.become_prepared"
INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY = (
    "trigger.first_life_loss_each_turn.put_plus_one_counter_target_creature"
)
INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY = (
    "trigger.end_step.if_modified_creature_died_create_inkling"
)
KILLIAN_ETB_CAPABILITY = "trigger.enchantment_enters.tap_up_to_one_and_goad"
KILLIAN_ATTACK_CAPABILITY = "trigger.attack.enchanted_by_controlled_aura_draw_card"
LEITMOTIF_CAST_CAPABILITY = (
    "trigger.spell_cast.instant_or_sorcery_mv5_create_self_copy_token"
)
LEITMOTIF_UNBLOCKABLE_CAPABILITY = (
    "activated.creatures_named_self_cant_be_blocked_this_turn"
)

HATEFUL_EIDOLON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HATEFUL_EIDOLON_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

HERALD_OF_AMITY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HERALD_OF_AMITY_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)

INSPIRED_SKYPAINTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INSPIRED_SKYPAINTER_CAPABILITY,
            "card.preparation.fixed_entry_spell",
            "card.preparation.source_result",
            "trigger.event.normalized_damage",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

INTERMEDIATE_CHIROGRAPHY_L2_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY,
            "permanent.class.fixed_lifecycle",
            "trigger.event.normalized_life_loss",
            "trigger.placement.apnap",
        }
    )
)

INTERMEDIATE_CHIROGRAPHY_L3_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY,
            "combat.block.flying",
            "permanent.class.fixed_lifecycle",
            "token.creation.fixed_definition",
            "trigger.placement.apnap",
        }
    )
)

INTERMEDIATE_CHIROGRAPHY_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(INTERMEDIATE_CHIROGRAPHY_L2_CAPS) | set(INTERMEDIATE_CHIROGRAPHY_L3_CAPS))
)

KILLIAN_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLIAN_ETB_CAPABILITY,
            "combat.goad.fixed_instruction",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

KILLIAN_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLIAN_ATTACK_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

KILLIAN_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(KILLIAN_ETB_CAPS) | set(KILLIAN_ATTACK_CAPS))
)

LEITMOTIF_CAST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LEITMOTIF_CAST_CAPABILITY,
            "token.creation.fixed_copy",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)

LEITMOTIF_UNBLOCKABLE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LEITMOTIF_UNBLOCKABLE_CAPABILITY,
            "continuous.resolution.source_optional_unblockable",
        }
    )
)

LEITMOTIF_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(LEITMOTIF_CAST_CAPS) | set(LEITMOTIF_UNBLOCKABLE_CAPS))
)

_MARKER_FIELD = "p2_sa_34_version"

_HATEFUL_EIDOLON_TEXT = (
    "Whenever an enchanted creature dies, draw a card for each Aura you "
    "controlled that was attached to it."
)
_HERALD_OF_AMITY_TEXT = (
    "When this creature enters, exile the top eight cards of your library. "
    "You may cast an Aura spell from among them without paying its mana cost. "
    "Then put the rest on the bottom of your library in a random order."
)
_INSPIRED_SKYPAINTER_TEXT = (
    "When this creature enters and whenever one or more creature tokens you "
    "control deal combat damage to a player, this creature becomes prepared. "
    "(While it's prepared, you may cast a copy of its spell. Doing so unprepares it.)"
)
_INTERMEDIATE_CHIROGRAPHY_L2_TEXT = (
    "Whenever you lose life for the first time each turn, put a +1/+1 counter "
    "on target creature you control."
)
_INTERMEDIATE_CHIROGRAPHY_L3_TEXT = (
    "At the beginning of each end step, if a modified creature died under your "
    "control this turn, create a 2/1 white and black Inkling creature token with "
    "flying. (Equipment, Auras you control, and counters are modifications.)"
)
_KILLIAN_ETB_TEXT = (
    "Whenever an enchantment you control enters, tap up to one target creature "
    "and goad it. (Until your next turn, that creature attacks each combat if "
    "able and attacks a player other than you if able.)"
)
_KILLIAN_ATTACK_TEXT = (
    "Whenever one or more creatures that are enchanted by an Aura you control "
    "attack, draw a card."
)
_LEITMOTIF_CAST_TEXT = (
    "Whenever you cast an instant or sorcery spell with mana value 5 or greater, "
    "create a token that's a copy of this creature."
)
_LEITMOTIF_UNBLOCKABLE_TEXT = (
    "{2}{U}: Creatures named Leitmotif Composer can't be blocked this turn."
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


def compile_hateful_eidolon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Hateful Eidolon",
        node_id="front:n2",
        expected_text=_HATEFUL_EIDOLON_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=HATEFUL_EIDOLON_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.dies",
        template_id="p2-sa-34-hateful-eidolon-dies-draw-v1",
        op_name="p2_sa_34_hateful_eidolon_dies_draw",
        mechanics=("dies-trigger", "last-known-information", "aura-count-draw"),
        reason=(
            "Hateful Eidolon requires a dies trigger that draws a card for each "
            "Aura you controlled attached to the dying enchanted creature using LKI."
        ),
    )


def compile_herald_of_amity_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Herald of Amity",
        node_id="front:n2",
        expected_text=_HERALD_OF_AMITY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=HERALD_OF_AMITY_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="card.enters_battlefield",
        template_id="p2-sa-34-herald-of-amity-etb-v1",
        op_name="p2_sa_34_herald_of_amity_etb",
        mechanics=("exile-top-n", "free-cast-aura", "random-bottom"),
        reason=(
            "Herald of Amity requires an ETB trigger that exiles top 8, may cast "
            "an Aura without paying its mana cost, and bottoms the rest randomly."
        ),
    )


def compile_inspired_skypainter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Inspired Skypainter",
        node_id="Inspired Skypainter:n2",
        expected_text=_INSPIRED_SKYPAINTER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=INSPIRED_SKYPAINTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="card.enters_or_token_combat_damage_player",
        template_id="p2-sa-34-inspired-skypainter-prepare-v1",
        op_name="p2_sa_34_inspired_skypainter_prepare",
        mechanics=("prepare", "token-combat-damage-trigger", "etb-trigger"),
        reason=(
            "Inspired Skypainter requires a combined ETB and creature-token "
            "combat damage trigger that makes it prepared."
        ),
    )


def compile_intermediate_chirography_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Intermediate Chirography",
        node_id="front:n4",
        expected_text=_INTERMEDIATE_CHIROGRAPHY_L2_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=INTERMEDIATE_CHIROGRAPHY_L2_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="player.loses_life",
        template_id="p2-sa-34-intermediate-chirography-l2-v1",
        op_name="p2_sa_34_intermediate_chirography_l2",
        mechanics=("class-level-2", "first-life-loss-each-turn", "plus-one-counter"),
        reason=(
            "Intermediate Chirography Level 2 requires a once-per-turn first "
            "life-loss trigger putting a +1/+1 counter on target creature you control."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Intermediate Chirography",
        node_id="front:n6",
        expected_text=_INTERMEDIATE_CHIROGRAPHY_L3_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=INTERMEDIATE_CHIROGRAPHY_L3_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.end",
        template_id="p2-sa-34-intermediate-chirography-l3-v1",
        op_name="p2_sa_34_intermediate_chirography_l3",
        mechanics=("class-level-3", "intervening-if", "modified-creature", "inkling-token"),
        reason=(
            "Intermediate Chirography Level 3 requires an end-step intervening-if "
            "trigger creating a 2/1 Inkling token if a modified creature died under your control."
        ),
    )


def compile_killian_decisive_mentor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Killian, Decisive Mentor",
        node_id="front:n1",
        expected_text=_KILLIAN_ETB_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=KILLIAN_ETB_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="card.enters_battlefield",
        template_id="p2-sa-34-killian-enchantment-etb-goad-v1",
        op_name="p2_sa_34_killian_enchantment_etb_goad",
        mechanics=("enchantment-etb", "tap-target", "goad"),
        reason=(
            "Killian, Decisive Mentor requires an enchantment-ETB trigger that "
            "taps up to one target creature and goads it."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Killian, Decisive Mentor",
        node_id="front:n2",
        expected_text=_KILLIAN_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=KILLIAN_ATTACK_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-34-killian-aura-attack-draw-v1",
        op_name="p2_sa_34_killian_aura_attack_draw",
        mechanics=("batch-attack-trigger", "controlled-aura", "draw-card"),
        reason=(
            "Killian, Decisive Mentor requires a batch attack trigger drawing a "
            "card when one or more creatures enchanted by an Aura you control attack."
        ),
    )


def compile_leitmotif_composer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Leitmotif Composer",
        node_id="front:n2",
        expected_text=_LEITMOTIF_CAST_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=LEITMOTIF_CAST_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-34-leitmotif-cast-copy-v1",
        op_name="p2_sa_34_leitmotif_cast_copy",
        mechanics=("spell-cast-trigger", "mana-value-5-or-greater", "self-copy-token"),
        reason=(
            "Leitmotif Composer requires a cast trigger for instant/sorcery spells "
            "with mana value 5+ that creates a token copy of itself."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Leitmotif Composer",
        node_id="front:n3",
        expected_text=_LEITMOTIF_UNBLOCKABLE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=LEITMOTIF_UNBLOCKABLE_CAPS,
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-34-leitmotif-named-unblockable-v1",
        op_name="p2_sa_34_leitmotif_named_unblockable",
        mechanics=("activated-ability", "named-creatures", "unblockable-this-turn"),
        reason=(
            "Leitmotif Composer requires an activated ability making creatures "
            "named Leitmotif Composer unblockable this turn."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Hateful Eidolon"}),
        compile_fn=compile_hateful_eidolon_faces,
        source="p2_wire_sa_34",
        required_capabilities=HATEFUL_EIDOLON_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Herald of Amity"}),
        compile_fn=compile_herald_of_amity_faces,
        source="p2_wire_sa_34",
        required_capabilities=HERALD_OF_AMITY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Inspired Skypainter"}),
        compile_fn=compile_inspired_skypainter_faces,
        source="p2_wire_sa_34",
        required_capabilities=INSPIRED_SKYPAINTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Intermediate Chirography"}),
        compile_fn=compile_intermediate_chirography_faces,
        source="p2_wire_sa_34",
        required_capabilities=INTERMEDIATE_CHIROGRAPHY_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Killian, Decisive Mentor"}),
        compile_fn=compile_killian_decisive_mentor_faces,
        source="p2_wire_sa_34",
        required_capabilities=KILLIAN_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Leitmotif Composer"}),
        compile_fn=compile_leitmotif_composer_faces,
        source="p2_wire_sa_34",
        required_capabilities=LEITMOTIF_ALL_CAPS,
    ),
)
