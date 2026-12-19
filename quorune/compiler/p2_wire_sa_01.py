"""P2 face-handler wiring for Stage A ``sa-01`` (2026-11-13 TRC Commander cards).

Covers the 5 residual cards in ``quorune/rules/p2_sa_01.py``:
- Alexander, Ship's Fool (front:n2; front:n1 Vigilance, haste already exact and preserved)
- Assimilate the Wounded (front:n1)
- Assimilation Assessor (front:n2; front:n1 ETB exile graveyard already exact and preserved)
- B'Elanna Torres, Scrapper (front:n2; front:n1 Vigilance, trample already exact and preserved)
- Battle of Wolf 359 (front:n1)

``Amanda Grayson, Logic's Link`` is already ``exact`` in the baseline compiler and is NOT
registered here so it remains completely untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

ALEXANDER_CAPABILITY = "activation.reveal_top_each_player_draw_random_opponent_max_mv_damage"
ASSIMILATE_THE_WOUNDED_CAPABILITY = "spell.assimilate.each_opponent_graveyard_died_this_turn"
ASSIMILATION_ASSESSOR_CAPABILITY = "trigger.attack.assimilate_linked_exiled_creature"
BELANNA_TORRES_CAPABILITY = "activation.surveil_two_optional_reveal_artifact_draw_or_counters"
BATTLE_OF_WOLF_359_CAPABILITY = "spell.pump.nonartifact_creatures_minus_controlled_artifact_creatures"

ALEXANDER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ALEXANDER_CAPABILITY,
            "damage.result.random_opponent_creature",
            "zone.draw.library_to_hand",
        }
    )
)
ASSIMILATE_THE_WOUNDED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ASSIMILATE_THE_WOUNDED_CAPABILITY,
            "zone.reanimate.entry_counters",
            "zone.reanimate.fixed_target_set",
        }
    )
)
ASSIMILATION_ASSESSOR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ASSIMILATION_ASSESSOR_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.reanimate.entry_counters",
        }
    )
)
BELANNA_TORRES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BELANNA_TORRES_CAPABILITY,
            "counter.producer.fixed_effect",
            "library.surveil.fixed_controller",
            "zone.draw.library_to_hand",
        }
    )
)
BATTLE_OF_WOLF_359_CAPS: tuple[str, ...] = (BATTLE_OF_WOLF_359_CAPABILITY,)

_PRESERVE = frozenset({"cost", "target_schema", "event_condition"})

_ALEXANDER_SPEC = NodeWireSpec(
    kind="activated_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-01-alexander-ships-fool-v1",
    effects=({"op": "p2_sa_01_alexander_ships_fool_activate", "p2_sa_01_version": 1},),
    capability_deps=ALEXANDER_CAPS,
    mechanics=(
        "p2-sa-01-alexander-reveal-draw-random-damage",
        "cr-202-3e-x-mana-value-zero",
        "cr-701-20-reveal",
    ),
    reason=(
        "Alexander, Ship's Fool requires each player to reveal the top card of their "
        "library, draw a card, and deal damage equal to the greatest revealed mana value "
        "to a random opponent."
    ),
    node_index=1,
    exact_text=(
        "{T}: Each player reveals the top card of their library, then draws a card. "
        "Alexander deals X damage to a random opponent, where X is the greatest mana "
        "value among cards revealed this way."
    ),
    preserve_fields=_PRESERVE,
)

_ASSIMILATE_THE_WOUNDED_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-01-assimilate-the-wounded-v1",
    effects=({"op": "p2_sa_01_assimilate_the_wounded_resolve", "p2_sa_01_version": 1},),
    capability_deps=ASSIMILATE_THE_WOUNDED_CAPS,
    mechanics=(
        "p2-sa-01-assimilate-keyword-action",
        "cr-608-2b-partial-resolution",
        "cr-701-72-assimilate",
    ),
    reason=(
        "Assimilate the Wounded requires assimilating up to one target creature card "
        "from each opponent's graveyard that was put there from the battlefield this turn."
    ),
    node_index=0,
    exact_text=(
        "For each opponent, assimilate up to one target creature card from that player's "
        "graveyard that was put there from the battlefield this turn. (Put it onto the "
        "battlefield under your control with a +1/+1 counter. It's a Borg artifact "
        "creature and loses all other creature types.)"
    ),
    preserve_fields=_PRESERVE,
)

_ASSIMILATION_ASSESSOR_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.attacks",
    template_id="p2-sa-01-assimilation-assessor-attack-v1",
    effects=({"op": "p2_sa_01_assimilation_assessor_trigger", "p2_sa_01_version": 1},),
    capability_deps=ASSIMILATION_ASSESSOR_CAPS,
    mechanics=(
        "p2-sa-01-assimilate-keyword-action",
        "cr-607-2a-linked-exile",
        "cr-701-72-assimilate",
    ),
    reason=(
        "Assimilation Assessor requires assimilating a creature card exiled with it "
        "whenever it attacks."
    ),
    node_index=1,
    exact_text=(
        "Whenever this creature attacks, assimilate a creature card exiled with it. "
        "(Put it onto the battlefield under your control with a +1/+1 counter. It's a "
        "Borg artifact creature and loses all other creature types.)"
    ),
    preserve_fields=_PRESERVE,
)

_BELANNA_TORRES_SPEC = NodeWireSpec(
    kind="activated_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-01-belanna-torres-scrapper-v1",
    effects=({"op": "p2_sa_01_belanna_torres_activate", "p2_sa_01_version": 1},),
    capability_deps=BELANNA_TORRES_CAPS,
    mechanics=(
        "p2-sa-01-belanna-surveil-reveal-artifact-draw",
        "cr-701-20-reveal",
        "cr-701-25-surveil",
    ),
    reason=(
        "B'Elanna Torres, Scrapper requires surveil 2, optional top-card reveal, "
        "draw if an artifact is revealed this way, or two +1/+1 counters if no card "
        "was drawn this way."
    ),
    node_index=1,
    exact_text=(
        "{2}, {T}: Surveil 2, then you may reveal the top card of your library. If an "
        "artifact card is revealed this way, draw a card. If you don't draw a card this "
        "way, put two +1/+1 counters on B'Elanna Torres."
    ),
    preserve_fields=_PRESERVE,
)

_BATTLE_OF_WOLF_359_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-01-battle-of-wolf-359-v1",
    effects=({"op": "p2_sa_01_battle_of_wolf_359_resolve", "p2_sa_01_version": 1},),
    capability_deps=BATTLE_OF_WOLF_359_CAPS,
    mechanics=(
        "p2-sa-01-battle-of-wolf-359-minus-x",
        "cr-611-2c-locked-affected-set",
        "cr-613-4c-pt-modifying-effects",
    ),
    reason=(
        "Battle of Wolf 359 requires locking X to the number of artifact creatures "
        "you control on resolution and giving all nonartifact creatures -X/-X until end of turn."
    ),
    node_index=0,
    exact_text=(
        "All nonartifact creatures get -X/-X until end of turn, where X is the number "
        "of artifact creatures you control."
    ),
    preserve_fields=_PRESERVE,
)


def compile_alexander_ships_fool_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Alexander, Ship's Fool's front:n2 while preserving exact front:n1."""
    return rewrite_residual_nodes(
        faces,
        face_name="Alexander, Ship's Fool",
        node_specs=(_ALEXANDER_SPEC,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_assimilate_the_wounded_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Assimilate the Wounded's spell effect."""
    return rewrite_residual_nodes(
        faces,
        face_name="Assimilate the Wounded",
        node_specs=(_ASSIMILATE_THE_WOUNDED_SPEC,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
    )


def compile_assimilation_assessor_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Assimilation Assessor's front:n2 while preserving exact front:n1."""
    return rewrite_residual_nodes(
        faces,
        face_name="Assimilation Assessor",
        node_specs=(_ASSIMILATION_ASSESSOR_SPEC,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_belanna_torres_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire B'Elanna Torres, Scrapper's front:n2 while preserving exact front:n1."""
    return rewrite_residual_nodes(
        faces,
        face_name="B'Elanna Torres, Scrapper",
        node_specs=(_BELANNA_TORRES_SPEC,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_battle_of_wolf_359_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Battle of Wolf 359's spell effect."""
    return rewrite_residual_nodes(
        faces,
        face_name="Battle of Wolf 359",
        node_specs=(_BATTLE_OF_WOLF_359_SPEC,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Alexander, Ship's Fool", (_ALEXANDER_SPEC,), expected_node_count=2, require_siblings_exact=True),
    build_face_handler("Assimilate the Wounded", (_ASSIMILATE_THE_WOUNDED_SPEC,), expected_node_count=1),
    build_face_handler("Assimilation Assessor", (_ASSIMILATION_ASSESSOR_SPEC,), expected_node_count=2, require_siblings_exact=True),
    build_face_handler("B'Elanna Torres, Scrapper", (_BELANNA_TORRES_SPEC,), expected_node_count=2, require_siblings_exact=True),
    build_face_handler("Battle of Wolf 359", (_BATTLE_OF_WOLF_359_SPEC,), expected_node_count=1),
)

__all__ = [
    "ALEXANDER_CAPABILITY",
    "ALEXANDER_CAPS",
    "ASSIMILATE_THE_WOUNDED_CAPABILITY",
    "ASSIMILATE_THE_WOUNDED_CAPS",
    "ASSIMILATION_ASSESSOR_CAPABILITY",
    "ASSIMILATION_ASSESSOR_CAPS",
    "BATTLE_OF_WOLF_359_CAPABILITY",
    "BATTLE_OF_WOLF_359_CAPS",
    "BELANNA_TORRES_CAPABILITY",
    "BELANNA_TORRES_CAPS",
    "P2_FACE_HANDLERS",
    "compile_alexander_ships_fool_faces",
    "compile_assimilate_the_wounded_faces",
    "compile_assimilation_assessor_faces",
    "compile_battle_of_wolf_359_faces",
    "compile_belanna_torres_faces",
]
