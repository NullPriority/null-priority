"""P2 face-handler wiring for Stage A ``sa-19`` (6 newest ``2026-06-26`` Commander cards).

Preserves every already-exact node untouched:
- Batroc the Leaper (front:n2, front:n3 residual; front:n1 Multikicker {2} preserved)
- Black Bolt, Inhuman King (front:n3 residual; front:n1 Flying, front:n2 noncreature cast trigger preserved)
- Captain America, Team Leader (front:n1 residual)
- Captain Marvel, Apex Avenger (front:n2 residual; front:n1 Flying/double strike/indestructible preserved)
- Crystal, Inhuman Princess (front:n2 residual; front:n1 Flying, front:n3 mana ability preserved)
- Damocles Base, Sword of Kang (front:n2 residual; front:n1 Flying/deathtouch, front:n3 Crew 3 preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

BATROC_ENTRY_COUNTERS_CAPABILITY = "replacement.etb.batroc_multikicker_plus_one_counters"
BATROC_ETB_DAMAGE_CAPABILITY = "trigger.etb.batroc_damage_power_up_to_x_kicked_targets"
BLACK_BOLT_LETHAL_VOICE_CAPABILITY = "trigger.becomes_target.opponent_destroy_nonland_permanent"
CAPTAIN_AMERICA_HERO_ETB_CAPABILITY = "trigger.etb.other_hero_vigilance_haste_and_plus_one_counters"
CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY = "trigger.counters.copy_non_kree_creature_counters_optional"
CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY = "trigger.cast.noncreature_damage_each_opponent_spell_colors"
DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY = "trigger.combat_damage.villainous_choice_sac_nontoken_or_drain_draw"

BATROC_ENTRY_COUNTERS_CAPS: tuple[str, ...] = tuple(
    sorted({BATROC_ENTRY_COUNTERS_CAPABILITY, "casting.multikicker.fixed_mana", "quantity_expression.multikicker_count", "replacement.multikicker.named_entry_counters"})
)
BATROC_ETB_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted({BATROC_ETB_DAMAGE_CAPABILITY, "casting.multikicker.fixed_mana", "quantity_expression.multikicker_count", "target.cardinality.multikicker_distinct", "trigger.event.normalized_zone_change", "trigger.placement.apnap"})
)
BLACK_BOLT_LETHAL_VOICE_CAPS: tuple[str, ...] = tuple(
    sorted({BLACK_BOLT_LETHAL_VOICE_CAPABILITY, "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
CAPTAIN_AMERICA_HERO_ETB_CAPS: tuple[str, ...] = tuple(
    sorted({CAPTAIN_AMERICA_HERO_ETB_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn", "trigger.event.normalized_zone_change", "trigger.placement.apnap"})
)
CAPTAIN_MARVEL_COPY_COUNTERS_CAPS: tuple[str, ...] = tuple(
    sorted({CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY, "counter.placement.mixed_controlled_recipients_plus_one", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
CRYSTAL_NONCREATURE_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted({CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.placement.apnap"})
)
DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPS: tuple[str, ...] = tuple(
    sorted({DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY, "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)

_PRESERVE = frozenset({"event_condition"})

_BATROC_SPECS = (
    NodeWireSpec(
        kind="static_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-19-batroc-entry-counters-v1",
        effects=({"op": "batroc_multikicker_entry_counters", "p2_sa_19_version": 1},),
        capability_deps=BATROC_ENTRY_COUNTERS_CAPS,
        mechanics=("multikicker", "entry_counters"),
        reason="Batroc multikicker entry counter replacement requires trusted capability closure",
        node_id="front:n2", exact_text="Batroc enters with a +1/+1 counter on him for each time he was kicked.", preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="zone_change",
        template_id="p2-sa-19-batroc-etb-damage-v1",
        effects=({"op": "batroc_etb_damage_up_to_x_targets", "p2_sa_19_version": 1},),
        capability_deps=BATROC_ETB_DAMAGE_CAPS,
        mechanics=("multikicker", "etb_damage"),
        reason="Batroc multikicker ETB damage trigger requires trusted capability closure",
        node_id="front:n3", exact_text="When Batroc enters, he deals damage equal to his power to each of up to X targets, where X is the number of times he was kicked.", preserve_fields=_PRESERVE,
    ),
)

_BLACK_BOLT_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="becomes_target",
    template_id="p2-sa-19-black-bolt-lethal-voice-v1",
    effects=({"op": "black_bolt_lethal_voice_destroy", "p2_sa_19_version": 1},),
    capability_deps=BLACK_BOLT_LETHAL_VOICE_CAPS,
    mechanics=("becomes_target", "destroy_nonland"),
    reason="Black Bolt Lethal Voice trigger requires trusted capability closure",
    node_id="front:n3", exact_text="Lethal Voice — Whenever Black Bolt becomes the target of a spell or ability an opponent controls, destroy target nonland permanent that player controls.", preserve_fields=_PRESERVE,
)

_CAPTAIN_AMERICA_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="zone_change",
    template_id="p2-sa-19-captain-america-hero-etb-v1",
    effects=({"op": "captain_america_hero_etb_buff", "p2_sa_19_version": 1},),
    capability_deps=CAPTAIN_AMERICA_HERO_ETB_CAPS,
    mechanics=("hero_etb", "keyword_grant_eot", "plus_one_counters"),
    reason="Captain America Hero ETB trigger requires trusted capability closure",
    node_id="front:n1", exact_text="Whenever another Hero you control enters, it gains vigilance and haste until end of turn. Put a +1/+1 counter on that Hero and a +1/+1 counter on Captain America.", preserve_fields=_PRESERVE,
)

_CAPTAIN_MARVEL_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="counters_put",
    template_id="p2-sa-19-captain-marvel-copy-counters-v1",
    effects=({"op": "captain_marvel_copy_non_kree_counters", "p2_sa_19_version": 1},),
    capability_deps=CAPTAIN_MARVEL_COPY_COUNTERS_CAPS,
    mechanics=("counters_put", "copy_counters"),
    reason="Captain Marvel counter-copy trigger requires trusted capability closure",
    node_id="front:n2", exact_text="Whenever you put one or more counters on another creature, if it's not a Kree, you may put the same number and kind of counters on Captain Marvel.", preserve_fields=_PRESERVE,
)

_CRYSTAL_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="spell_cast",
    template_id="p2-sa-19-crystal-noncreature-damage-v1",
    effects=({"op": "crystal_noncreature_color_damage", "p2_sa_19_version": 1},),
    capability_deps=CRYSTAL_NONCREATURE_DAMAGE_CAPS,
    mechanics=("spell_cast", "color_count_damage"),
    reason="Crystal noncreature color-count damage trigger requires trusted capability closure",
    node_id="front:n2", exact_text="Whenever you cast a noncreature spell, Crystal deals X damage to each opponent, where X is the number of colors that spell is.", preserve_fields=_PRESERVE,
)

_DAMOCLES_BASE_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="combat_damage",
    template_id="p2-sa-19-damocles-base-villainous-choice-v1",
    effects=({"op": "damocles_base_villainous_choice", "p2_sa_19_version": 1},),
    capability_deps=DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPS,
    mechanics=("combat_damage", "villainous_choice"),
    reason="Damocles Base villainous choice trigger requires trusted capability closure",
    node_id="front:n2", exact_text="Whenever Damocles Base deals combat damage to a player, that player faces a villainous choice — They sacrifice a nontoken creature of their choice, or they lose 2 life and you draw two cards.", preserve_fields=_PRESERVE,
)


def compile_batroc_the_leaper_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Batroc the Leaper", node_specs=_BATROC_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_black_bolt_inhuman_king_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Black Bolt, Inhuman King", node_specs=(_BLACK_BOLT_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_captain_america_team_leader_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Captain America, Team Leader", node_specs=(_CAPTAIN_AMERICA_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_captain_marvel_apex_avenger_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Captain Marvel, Apex Avenger", node_specs=(_CAPTAIN_MARVEL_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_crystal_inhuman_princess_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Crystal, Inhuman Princess", node_specs=(_CRYSTAL_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_damocles_base_sword_of_kang_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Damocles Base, Sword of Kang", node_specs=(_DAMOCLES_BASE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Batroc the Leaper", _BATROC_SPECS, source="p2_wire_sa_19"),
    build_face_handler("Black Bolt, Inhuman King", (_BLACK_BOLT_SPEC,), source="p2_wire_sa_19"),
    build_face_handler("Captain America, Team Leader", (_CAPTAIN_AMERICA_SPEC,), source="p2_wire_sa_19"),
    build_face_handler("Captain Marvel, Apex Avenger", (_CAPTAIN_MARVEL_SPEC,), source="p2_wire_sa_19"),
    build_face_handler("Crystal, Inhuman Princess", (_CRYSTAL_SPEC,), source="p2_wire_sa_19"),
    build_face_handler("Damocles Base, Sword of Kang", (_DAMOCLES_BASE_SPEC,), source="p2_wire_sa_19"),
)
