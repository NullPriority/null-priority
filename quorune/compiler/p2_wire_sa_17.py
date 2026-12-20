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

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

SOOTHSAYING_CAPABILITY = "activation.announced_x.look_top_x_reorder"
SPACE_BELEREN_CAPABILITY = "planeswalker.space_sculptor.sector_abilities"
VESUVAN_DRIFTER_CAPABILITY = "trigger.combat_begin.reveal_top_copy_until_eot_with_flying"
ANCIENT_CORNUCOPIA_CAPABILITY = "trigger.spell_cast.colored_gain_life_per_color_once_each_turn"
GRUFF_TRIPLETS_CAPABILITY = "trigger.etb_nontoken_copy_two_and_dies_counters_named"

SOOTHSAYING_CAPS: tuple[str, ...] = tuple(
    sorted({SOOTHSAYING_CAPABILITY, "activation.mana_cost.announced_x", "library.order.fixed_target_then_optional_shuffle"})
)
SPACE_BELEREN_CAPS: tuple[str, ...] = tuple(
    sorted({SPACE_BELEREN_CAPABILITY, "activation.loyalty.committed_usage", "activation.loyalty.positive_counter_cost", "combat.block.bounded_as_though", "counter.placement.mixed_controlled_recipients_plus_one", "permanent.destroy.chosen_type_set"})
)
VESUVAN_DRIFTER_CAPS: tuple[str, ...] = tuple(
    sorted({VESUVAN_DRIFTER_CAPABILITY, "combat.block.flying", "copy.card.retained_snapshot", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
ANCIENT_CORNUCOPIA_CAPS: tuple[str, ...] = tuple(
    sorted({ANCIENT_CORNUCOPIA_CAPABILITY, "life.gain.fixed_public_scope", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
GRUFF_TRIPLETS_CAPS: tuple[str, ...] = tuple(
    sorted({GRUFF_TRIPLETS_CAPABILITY, "counter.placement.mixed_controlled_recipients_plus_one", "token.copy.optional_controlled_set", "token.creation.fixed_definition", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)

_PRESERVE = frozenset({"event_condition"})

_SOOTHSAYING_SPEC = NodeWireSpec(
    kind="activated_ability", active_zone="battlefield", event=None,
    template_id="p2-sa-17-soothsaying-look-x-v1",
    effects=({"op": "p2_sa_17_soothsaying_look_x", "p2_sa_17_version": 1},),
    capability_deps=SOOTHSAYING_CAPS,
    mechanics=("announced-x", "library-look-reorder", "cr-401-library"),
    reason="Soothsaying requires an announced-{X} activated ability to look at the top X cards of your library and put them back in any order.",
    node_id="front:n2", exact_text="{X}: Look at the top X cards of your library, then put them back in any order.", preserve_fields=_PRESERVE,
)

_SPACE_BELEREN_SPECS = (
    NodeWireSpec(
        kind="static_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-17-space-beleren-sculptor-v1",
        effects=({"op": "p2_sa_17_space_beleren_sculptor", "p2_sa_17_version": 1},),
        capability_deps=SPACE_BELEREN_CAPS,
        mechanics=("space-sculptor", "battlefield-sectors", "cr-704-sba"),
        reason="Space Beleren requires space sculptor sector assignment state-based actions dividing the battlefield into alpha, beta, and gamma sectors.",
        node_id="front:n1",
        exact_text="Space sculptor (Space Beleren divides the battlefield into alpha, beta, and gamma sectors. If a creature isn't assigned to a sector, its controller assigns it to one. Opponents assign first.)",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="activated_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-17-space-beleren-plus1-v1",
        effects=({"op": "p2_sa_17_space_beleren_plus1", "p2_sa_17_version": 1},),
        capability_deps=SPACE_BELEREN_CAPS,
        mechanics=("loyalty-ability", "sector-blocking-restriction", "cr-509-blockers"),
        reason="Space Beleren's +1 restricts blocking this turn so creatures in each sector can be blocked only by creatures in the same sector.",
        node_id="front:n2",
        exact_text="+1: Creatures in each sector can be blocked this turn only by creatures in the same sector.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="activated_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-17-space-beleren-minus1-v1",
        effects=({"op": "p2_sa_17_space_beleren_minus1", "p2_sa_17_version": 1},),
        capability_deps=SPACE_BELEREN_CAPS,
        mechanics=("loyalty-ability", "sector-counters", "cr-122-counters"),
        reason="Space Beleren's -1 puts a +1/+1 counter on each creature in a sector chosen on resolution.",
        node_id="front:n3",
        exact_text="−1: Put a +1/+1 counter on each creature in the sector of your choice.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="activated_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-17-space-beleren-minus5-v1",
        effects=({"op": "p2_sa_17_space_beleren_minus5", "p2_sa_17_version": 1},),
        capability_deps=SPACE_BELEREN_CAPS,
        mechanics=("loyalty-ability", "sector-mass-destroy", "cr-606-loyalty"),
        reason="Space Beleren's -5 destroys all creatures in a sector chosen on resolution.",
        node_id="front:n4",
        exact_text="−5: Destroy all creatures in the sector of your choice.",
        preserve_fields=_PRESERVE,
    ),
)

_VESUVAN_DRIFTER_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="step.beginning_of_combat",
    template_id="p2-sa-17-vesuvan-drifter-copy-v1",
    effects=({"op": "p2_sa_17_vesuvan_drifter_copy", "p2_sa_17_version": 1},),
    capability_deps=VESUVAN_DRIFTER_CAPS,
    mechanics=("beginning-of-combat", "reveal-top-copy-eot", "cr-707-copy"),
    reason="Vesuvan Drifter requires a beginning-of-combat trigger to optionally reveal the top card and copy a creature card until end of turn with flying.",
    node_id="front:n3",
    exact_text="At the beginning of each combat, you may reveal the top card of your library. If you reveal a creature card this way, this creature becomes a copy of that card until end of turn, except it has flying.",
    preserve_fields=_PRESERVE,
)

_ANCIENT_CORNUCOPIA_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="spell.cast",
    template_id="p2-sa-17-ancient-cornucopia-cast-v1",
    effects=({"op": "p2_sa_17_ancient_cornucopia_cast", "p2_sa_17_version": 1},),
    capability_deps=ANCIENT_CORNUCOPIA_CAPS,
    mechanics=("spell-cast-trigger", "gain-life-per-color", "once-each-turn"),
    reason="Ancient Cornucopia requires a once-each-turn optional life gain trigger counting distinct colors of a cast spell using LKI if countered.",
    node_id="front:n1",
    exact_text="Whenever you cast a spell that's one or more colors, you may gain 1 life for each of that spell's colors. Do this only once each turn.",
    preserve_fields=_PRESERVE,
)

_GRUFF_TRIPLETS_SPECS = (
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="permanent.enters",
        template_id="p2-sa-17-gruff-triplets-etb-v1",
        effects=({"op": "p2_sa_17_gruff_triplets_etb", "p2_sa_17_version": 1},),
        capability_deps=GRUFF_TRIPLETS_CAPS,
        mechanics=("intervening-if-nontoken", "create-token-copies", "cr-111-tokens"),
        reason="Gruff Triplets requires an intervening-if nontoken ETB trigger creating two token copies of itself.",
        node_id="front:n2",
        exact_text="When this creature enters, if it isn't a token, create two tokens that are copies of it.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="permanent.dies",
        template_id="p2-sa-17-gruff-triplets-dies-v1",
        effects=({"op": "p2_sa_17_gruff_triplets_dies", "p2_sa_17_version": 1},),
        capability_deps=GRUFF_TRIPLETS_CAPS,
        mechanics=("dies-trigger", "lki-power-counters-named", "cr-608-2h-lki"),
        reason="Gruff Triplets requires a dies trigger putting +1/+1 counters equal to last-known power on each controlled creature named Gruff Triplets.",
        node_id="front:n3",
        exact_text="When this creature dies, put a number of +1/+1 counters equal to its power on each creature you control named Gruff Triplets.",
        preserve_fields=_PRESERVE,
    ),
)


def compile_soothsaying_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Soothsaying", node_specs=(_SOOTHSAYING_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_space_beleren_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Space Beleren", node_specs=_SPACE_BELEREN_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_vesuvan_drifter_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Vesuvan Drifter", node_specs=(_VESUVAN_DRIFTER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_ancient_cornucopia_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Ancient Cornucopia", node_specs=(_ANCIENT_CORNUCOPIA_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_gruff_triplets_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Gruff Triplets", node_specs=_GRUFF_TRIPLETS_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Soothsaying", (_SOOTHSAYING_SPEC,), source="p2_wire_sa_17"),
    build_face_handler("Space Beleren", _SPACE_BELEREN_SPECS, source="p2_wire_sa_17"),
    build_face_handler("Vesuvan Drifter", (_VESUVAN_DRIFTER_SPEC,), source="p2_wire_sa_17"),
    build_face_handler("Ancient Cornucopia", (_ANCIENT_CORNUCOPIA_SPEC,), source="p2_wire_sa_17"),
    build_face_handler("Gruff Triplets", _GRUFF_TRIPLETS_SPECS, source="p2_wire_sa_17"),
)
