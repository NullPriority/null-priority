"""Auto-discovered P2 face handlers for the ``p2-trample-men`` family.

Wires all 7 cards backed by ``quorune.rules.p2_trample_menace`` into exact,
capability-gated ``OracleFaceIR`` contracts via ``P2_FACE_HANDLERS``:

Trample (4):
- Crimson Honor Guard
- Moldgraf Monstrosity
- Umaro, Raging Yeti
- Abaddon the Despoiler

Menace (3):
- Kari Zev, Skyship Raider
- Vincent, Vengeful Atoner
- Anikthea, Hand of Erebos

Every handler preserves already-exact sibling nodes verbatim (keywords,
Vincent's +1/+1 counter trigger, Anikthea's menace lord static), uses
``lowerable=False`` so ``generated_programs(...)`` emits only generic
``SemanticProgram`` nodes without invalid ops, and fails closed under
``explicit_capabilities_gate`` when any required capability is missing or
untrusted.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_trample_menace import (
    ABADDON_NAME,
    ANIKTHEA_NAME,
    CRIMSON_HONOR_GUARD_DAMAGE,
    CRIMSON_HONOR_GUARD_NAME,
    KARI_ZEV_NAME,
    MOLDGRAF_MONSTROSITY_NAME,
    MOLDGRAF_RETURN_COUNT,
    RAGAVAN_TOKEN_NAME,
    UMARO_BURN_DAMAGE,
    UMARO_DRAW_COUNT,
    UMARO_NAME,
    UMARO_POWER_BUFF,
    VINCENT_CHAOS_POWER_THRESHOLD,
    VINCENT_NAME,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

SOURCE = "p2_wire_trample_menace"

# ---------------------------------------------------------------------------
# Capability IDs (fragment: P2_wire_trample_menace_capabilities.json)
# ---------------------------------------------------------------------------

CAP_CRIMSON_HONOR_GUARD = "trigger.end_step.each_player_damage_unless_controls_commander"
CAP_MOLDGRAF_MONSTROSITY = "trigger.dies.self_exile_then_return_random_creatures"
CAP_UMARO = "trigger.combat_begin.random_modal_pump_wheel_burn"
CAP_ABADDON = "static.cast_from_hand.life_lost_cascade_grant"
CAP_KARI_ZEV = "trigger.attack.create_tapped_attacking_legendary_token_exile_eoc"
CAP_VINCENT = "trigger.combat_damage.chaos_power_threshold_other_opponents"
CAP_ANIKTHEA = "trigger.etb_or_attack.exile_graveyard_enchantment_zombie_token_copy"

# Sorted capability dependency tuples (each includes its own cap + trusted existing deps).
CRIMSON_HONOR_GUARD_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_CRIMSON_HONOR_GUARD,
            "combat.damage.assignment.trample",
            "trigger.placement.apnap",
        }
    )
)
MOLDGRAF_MONSTROSITY_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_MOLDGRAF_MONSTROSITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.return.random_own_graveyard_creature_branch",
        }
    )
)
UMARO_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_UMARO,
            "combat.damage.assignment.trample",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
ABADDON_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_ABADDON,
            "combat.damage.assignment.trample",
            "continuous.ability.conditional_stack_cascade",
            "trigger.keyword.cascade",
        }
    )
)
KARI_ZEV_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_KARI_ZEV,
            "combat.block.menace",
            "token.creation.fixed_attacking_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
VINCENT_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_VINCENT,
            "combat.block.menace",
            "counter.producer.fixed_effect",
            "damage.result.commander_combat_other_opponents",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)
ANIKTHEA_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_ANIKTHEA,
            "combat.block.menace",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

# ---------------------------------------------------------------------------
# Template IDs & exact Oracle text signatures
# ---------------------------------------------------------------------------

CRIMSON_HONOR_GUARD_TEMPLATE = "p2-trample-crimson-honor-guard-end-step-v1"
CRIMSON_HONOR_GUARD_TEXT = (
    "At the beginning of each player's end step, this creature deals 4 damage to that "
    "player unless they control a commander."
)

MOLDGRAF_MONSTROSITY_TEMPLATE = "p2-trample-moldgraf-monstrosity-dies-v1"
MOLDGRAF_MONSTROSITY_TEXT = (
    "When this creature dies, exile it, then return two creature cards at random from "
    "your graveyard to the battlefield."
)

UMARO_TEMPLATE = "p2-trample-umaro-begin-combat-modal-v1"
UMARO_HEADER_TEXT = "At the beginning of combat on your turn, choose one at random —"
UMARO_MODE_TEXTS: tuple[str, ...] = (
    "• Other creatures you control get +3/+0 and gain trample until end of turn.",
    "• Discard your hand, then draw four cards.",
    "• Umaro deals 5 damage to any target.",
)

ABADDON_TEMPLATE = "p2-trample-abaddon-life-lost-cascade-v1"
ABADDON_TEXT = (
    "Mark of Chaos Ascendant — During your turn, spells you cast from your hand with "
    "mana value X or less have cascade, where X is the total amount of life your "
    "opponents have lost this turn."
)

KARI_ZEV_TEMPLATE = "p2-menace-kari-zev-attack-ragavan-v1"
KARI_ZEV_TEXT = (
    "Whenever Kari Zev attacks, create Ragavan, a legendary 2/1 red Monkey creature "
    "token. Ragavan enters tapped and attacking. Exile that token at end of combat."
)

VINCENT_TEMPLATE = "p2-menace-vincent-chaos-trigger-v1"
VINCENT_TEXT = (
    "Chaos — Whenever Vincent deals combat damage to an opponent, it deals that much "
    "damage to each other opponent if Vincent's power is 7 or greater."
)

ANIKTHEA_TEMPLATE = "p2-menace-anikthea-etb-attack-token-copy-v1"
ANIKTHEA_TEXT = (
    "Whenever Anikthea enters or attacks, exile up to one target non-Aura enchantment "
    "card from your graveyard. Create a token that's a copy of that card, except it's "
    "a 3/3 black Zombie creature in addition to its other types."
)


def _normalize_line(text: str) -> str:
    return normalize_line(text)


def _replace_node_range(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    start_index: int,
    end_index: int,
    expected_lines: Sequence[str],
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    reason: str,
    node_kind: str,
    event: str | None,
    event_condition: dict[str, Any] | None,
    template_id: str,
    effects: tuple[dict[str, Any], ...],
    mechanics: tuple[str, ...],
    target_schema: dict[str, Any] | None = None,
) -> tuple[OracleFaceIR, ...]:
    norm_expected = tuple(_normalize_line(line) for line in expected_lines)
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        if any(
            not (start_index <= i < end_index) and node.residual_ids
            for i, node in enumerate(nodes)
        ):
            updated.append(face)
            continue
        target_slice = nodes[start_index:end_index]
        actual_lines = tuple(_normalize_line(node.text) for node in target_slice)
        if actual_lines != norm_expected:
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(
            target_slice[0].span.start,
            target_slice[-1].span.end,
            target_slice[0].span.line,
        )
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
        new_node = OracleNode(
            node_id=target_slice[0].node_id,
            kind=node_kind,
            text=text,
            span=span,
            active_zone="battlefield",
            event=event,
            event_condition=event_condition,
            target_schema=target_schema,
            # Dedicated p2_trample_menace contract; op is not a generic SemanticProgram op.
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=effects,
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        new_nodes = tuple(nodes[:start_index] + [new_node] + nodes[end_index:])
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=new_nodes,
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_crimson_honor_guard_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_node_range(
        faces,
        face_name=CRIMSON_HONOR_GUARD_NAME,
        expected_node_count=2,
        start_index=1,
        end_index=2,
        expected_lines=(CRIMSON_HONOR_GUARD_TEXT,),
        dependencies=CRIMSON_HONOR_GUARD_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Crimson Honor Guard requires an each-player end-step trigger checking "
            "at resolution time whether that player controls any commander."
        ),
        node_kind="triggered_ability",
        event="step.end.begin",
        event_condition={"player": "each_player", "intervening_if": False},
        template_id=CRIMSON_HONOR_GUARD_TEMPLATE,
        effects=(
            {
                "op": "p2_crimson_honor_guard_end_step",
                "damage": CRIMSON_HONOR_GUARD_DAMAGE,
                "recipient": "active_player",
                "unless_controls_any_commander": True,
                "checked_at_resolution": True,
            },
        ),
        mechanics=(
            "p2-trample-crimson-honor-guard",
            "cr-513-end-step",
            "cr-603-handling-triggered-abilities",
            "cr-903-commander",
        ),
    )


def compile_moldgraf_monstrosity_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_node_range(
        faces,
        face_name=MOLDGRAF_MONSTROSITY_NAME,
        expected_node_count=2,
        start_index=1,
        end_index=2,
        expected_lines=(MOLDGRAF_MONSTROSITY_TEXT,),
        dependencies=MOLDGRAF_MONSTROSITY_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Moldgraf Monstrosity requires a dies trigger that attempts to exile itself "
            "and still returns up to two random creature cards from the controller's "
            "graveyard even if self-exile fails."
        ),
        node_kind="triggered_ability",
        event="zone.move.dies.self",
        event_condition={"card": "$source.ref"},
        template_id=MOLDGRAF_MONSTROSITY_TEMPLATE,
        effects=(
            {
                "op": "p2_moldgraf_monstrosity_dies",
                "exile_self_if_in_graveyard": True,
                "return_count": MOLDGRAF_RETURN_COUNT,
                "return_filter": "creature_card_in_own_graveyard",
                "selection": "random",
                "returns_even_if_self_not_exiled": True,
            },
        ),
        mechanics=(
            "p2-trample-moldgraf-monstrosity",
            "cr-400-7-zone-change-new-object",
            "cr-603-10a-leaves-the-battlefield-trigger",
            "cr-700-4-dies",
        ),
    )


def compile_umaro_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_node_range(
        faces,
        face_name=UMARO_NAME,
        expected_node_count=5,
        start_index=1,
        end_index=5,
        expected_lines=(UMARO_HEADER_TEXT, *UMARO_MODE_TEXTS),
        dependencies=UMARO_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Umaro, Raging Yeti requires a beginning-of-combat modal trigger choosing "
            "one eligible mode at random when placed on the stack (excluding burn if "
            "no legal target exists)."
        ),
        node_kind="triggered_ability",
        event="step.combat_begin.controller",
        event_condition={"turn": "controller"},
        template_id=UMARO_TEMPLATE,
        effects=(
            {
                "op": "p2_umaro_random_modal",
                "choose_at_random_on_stack": True,
                "exclude_burn_without_legal_target": True,
                "modes": (
                    {
                        "mode": "pump_trample",
                        "filter": "other_creatures_you_control",
                        "power_delta": UMARO_POWER_BUFF,
                        "toughness_delta": 0,
                        "grant_keywords": ("trample",),
                        "duration": "until_end_of_turn",
                    },
                    {
                        "mode": "wheel",
                        "discard_hand": True,
                        "draw_count": UMARO_DRAW_COUNT,
                    },
                    {
                        "mode": "burn",
                        "damage": UMARO_BURN_DAMAGE,
                        "target": "any_target",
                    },
                ),
            },
        ),
        mechanics=(
            "p2-trample-umaro-random-modal",
            "cr-507-beginning-of-combat-step",
            "cr-603-3c-modal-trigger-selection",
            "cr-700-2a-modal-spells-and-abilities",
        ),
    )


def compile_abaddon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_node_range(
        faces,
        face_name=ABADDON_NAME,
        expected_node_count=2,
        start_index=1,
        end_index=2,
        expected_lines=(ABADDON_TEXT,),
        dependencies=ABADDON_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Abaddon the Despoiler requires a continuous grant of cascade to spells "
            "you cast from your hand during your turn with mana value <= total opponent "
            "life lost this turn."
        ),
        node_kind="static_ability",
        event=None,
        event_condition=None,
        template_id=ABADDON_TEMPLATE,
        effects=(
            {
                "op": "p2_abaddon_grant_cascade",
                "during_controller_turn": True,
                "spell_origin": "hand",
                "mana_value_max_metric": "opponents_cumulative_life_lost_this_turn",
                "granted_keyword": "cascade",
            },
        ),
        mechanics=(
            "p2-trample-abaddon-cascade-grant",
            "cr-601-2i-cast-announcement",
            "cr-702-85-cascade",
        ),
    )


def compile_kari_zev_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_node_range(
        faces,
        face_name=KARI_ZEV_NAME,
        expected_node_count=2,
        start_index=1,
        end_index=2,
        expected_lines=(KARI_ZEV_TEXT,),
        dependencies=KARI_ZEV_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Kari Zev, Skyship Raider requires an attack trigger creating a legendary "
            "2/1 red Monkey token named Ragavan tapped and attacking a chosen defender, "
            "with a delayed end-of-combat exile trigger independent of Kari Zev."
        ),
        node_kind="triggered_ability",
        event="creature.attacks",
        event_condition={"card": "$source.ref"},
        template_id=KARI_ZEV_TEMPLATE,
        effects=(
            {
                "op": "p2_kari_zev_create_ragavan",
                "token_name": RAGAVAN_TOKEN_NAME,
                "supertypes": ("Legendary",),
                "types": ("Creature",),
                "subtypes": ("Monkey",),
                "colors": ("R",),
                "power": 2,
                "toughness": 1,
                "enters_tapped_and_attacking": True,
                "choose_defender_on_creation": True,
                "triggers_attack_abilities": False,
                "delayed_exile_at_end_of_combat": True,
                "delayed_exile_independent_of_source": True,
            },
        ),
        mechanics=(
            "p2-menace-kari-zev-ragavan",
            "cr-508-4-enters-attacking",
            "cr-511-2-end-of-combat-step",
            "cr-603-7-delayed-triggered-abilities",
        ),
    )


def compile_vincent_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_node_range(
        faces,
        face_name=VINCENT_NAME,
        expected_node_count=3,
        start_index=2,
        end_index=3,
        expected_lines=(VINCENT_TEXT,),
        dependencies=VINCENT_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Vincent, Vengeful Atoner's Chaos trigger requires a combat-damage-to-opponent "
            "trigger checking power >= 7 at resolution (or LKI) and dealing noncombat damage "
            "equal to the combat damage to each other opponent."
        ),
        node_kind="triggered_ability",
        event="damage.dealt.self",
        event_condition={"combat_only": True, "recipient": "opponent"},
        template_id=VINCENT_TEMPLATE,
        effects=(
            {
                "op": "p2_vincent_chaos_trigger",
                "power_threshold": VINCENT_CHAOS_POWER_THRESHOLD,
                "power_check": "at_resolution_or_lki",
                "recipient": "each_other_opponent",
                "damage_metric": "triggering_combat_damage",
                "deals_combat_damage": False,
            },
        ),
        mechanics=(
            "p2-menace-vincent-chaos",
            "cr-510-2-combat-damage-step",
            "cr-603-4-intervening-if-trailing-check",
        ),
    )


def compile_anikthea_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    return _replace_node_range(
        faces,
        face_name=ANIKTHEA_NAME,
        expected_node_count=3,
        start_index=2,
        end_index=3,
        expected_lines=(ANIKTHEA_TEXT,),
        dependencies=ANIKTHEA_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason=(
            "Anikthea, Hand of Erebos requires an enters-or-attacks trigger targeting up "
            "to one non-Aura enchantment card in your graveyard, exiling it, and creating "
            "a 3/3 black Zombie creature token copy with printed characteristics (X=0)."
        ),
        node_kind="triggered_ability",
        event="permanent.enters_or_attacks.self",
        event_condition={"card": "$source.ref"},
        target_schema={
            "zone": "graveyard",
            "owner": "controller",
            "card_type": "enchantment",
            "excluded_subtype": "aura",
            "min_targets": 0,
            "max_targets": 1,
        },
        template_id=ANIKTHEA_TEMPLATE,
        effects=(
            {
                "op": "p2_anikthea_exile_and_token_copy",
                "exile_target": True,
                "token_colors": ("B",),
                "token_base_power": 3,
                "token_base_toughness": 3,
                "added_types": ("Creature",),
                "added_subtypes": ("Zombie",),
                "copies_printed_characteristics_only": True,
                "x_is_zero": True,
            },
        ),
        mechanics=(
            "p2-menace-anikthea-token-copy",
            "cr-707-9b-copy-exceptions",
            "cr-707-9d-copy-color-pt-exceptions",
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({CRIMSON_HONOR_GUARD_NAME}),
        compile_fn=compile_crimson_honor_guard_faces,
        source=SOURCE,
        required_capabilities=CRIMSON_HONOR_GUARD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({MOLDGRAF_MONSTROSITY_NAME}),
        compile_fn=compile_moldgraf_monstrosity_faces,
        source=SOURCE,
        required_capabilities=MOLDGRAF_MONSTROSITY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({UMARO_NAME}),
        compile_fn=compile_umaro_faces,
        source=SOURCE,
        required_capabilities=UMARO_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ABADDON_NAME}),
        compile_fn=compile_abaddon_faces,
        source=SOURCE,
        required_capabilities=ABADDON_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({KARI_ZEV_NAME}),
        compile_fn=compile_kari_zev_faces,
        source=SOURCE,
        required_capabilities=KARI_ZEV_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({VINCENT_NAME}),
        compile_fn=compile_vincent_faces,
        source=SOURCE,
        required_capabilities=VINCENT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ANIKTHEA_NAME}),
        compile_fn=compile_anikthea_faces,
        source=SOURCE,
        required_capabilities=ANIKTHEA_DEPS,
    ),
)

__all__ = [
    "ABADDON_DEPS",
    "ABADDON_TEMPLATE",
    "ANIKTHEA_DEPS",
    "ANIKTHEA_TEMPLATE",
    "CAP_ABADDON",
    "CAP_ANIKTHEA",
    "CAP_CRIMSON_HONOR_GUARD",
    "CAP_KARI_ZEV",
    "CAP_MOLDGRAF_MONSTROSITY",
    "CAP_UMARO",
    "CAP_VINCENT",
    "CRIMSON_HONOR_GUARD_DEPS",
    "CRIMSON_HONOR_GUARD_TEMPLATE",
    "KARI_ZEV_DEPS",
    "KARI_ZEV_TEMPLATE",
    "MOLDGRAF_MONSTROSITY_DEPS",
    "MOLDGRAF_MONSTROSITY_TEMPLATE",
    "P2_FACE_HANDLERS",
    "SOURCE",
    "UMARO_DEPS",
    "UMARO_TEMPLATE",
    "VINCENT_DEPS",
    "VINCENT_TEMPLATE",
    "compile_abaddon_faces",
    "compile_anikthea_faces",
    "compile_crimson_honor_guard_faces",
    "compile_kari_zev_faces",
    "compile_moldgraf_monstrosity_faces",
    "compile_umaro_faces",
    "compile_vincent_faces",
]
