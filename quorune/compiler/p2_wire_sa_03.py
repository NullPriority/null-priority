"""P2 face-handler wiring for Stage A ``sa-03`` cards.

Covers all 5 cards with baseline compiler residuals in ``quorune/rules/p2_sa_03.py``:
- Command Chair (front:n3; front:n1/n2 already exact and preserved)
- Commander Spock (front:n1)
- Concerted Effort (front:n1)
- Conquest Mission (front:n1)
- Ensign Harry Kim, Operations (front:n1; front:n2 already exact and preserved)

``Curzon Dax, Bound by Blood`` is already ``exact`` in the baseline compiler and is
intentionally left unregistered / untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

COMMAND_CHAIR_CAPABILITY = "mana.activated.any_color_greatest_commander_mv"
COMMANDER_SPOCK_CAPABILITY = "trigger.enter_or_attack.reveal_top_free_cast_by_unique_lands"
CONCERTED_EFFORT_CAPABILITY = "trigger.upkeep.share_keywords_until_eot"
CONQUEST_MISSION_CAPABILITY = "trigger.nontoken_artifact_etb.quest_counter_borg_tokens"
ENSIGN_HARRY_KIM_CAPABILITY = "trigger.other_creature_etb.intervening_if_greater_power_counter"

COMMAND_CHAIR_CAPS: tuple[str, ...] = tuple(sorted({COMMAND_CHAIR_CAPABILITY, "mana.activated.fixed_output"}))
COMMANDER_SPOCK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            COMMANDER_SPOCK_CAPABILITY,
            "casting.permission.one_shot_exile_without_mana",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
CONCERTED_EFFORT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONCERTED_EFFORT_CAPABILITY,
            "combat.block.landwalk.basic_type",
            "continuous.ability.fixed_query_keyword_grant",
            "trigger.placement.apnap",
        }
    )
)
CONQUEST_MISSION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONQUEST_MISSION_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
ENSIGN_HARRY_KIM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ENSIGN_HARRY_KIM_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

_PRESERVE = frozenset({"cost", "target_schema", "event_condition"})

_COMMAND_CHAIR_SPEC = NodeWireSpec(
    kind="mana_ability",
    active_zone="battlefield",
    event="activate",
    template_id="p2-sa-03-command-chair-commander-mana-v1",
    effects=({"op": "p2_sa_03_command_chair_mana", "p2_sa_03_version": 1},),
    capability_deps=COMMAND_CHAIR_CAPS,
    mechanics=("p2-sa-03-command-chair-dynamic-mana", "cr-605-1a-mana-abilities", "cr-903-3-commanders"),
    reason=(
        "Command Chair requires a mana ability that adds X mana of any one color, "
        "where X is the greatest mana value among any commanders you control."
    ),
    node_index=2,
    exact_text=(
        "{T}: Add X mana of any one color, where X is the greatest mana value "
        "among commanders you control."
    ),
    preserve_fields=_PRESERVE,
)

_COMMANDER_SPOCK_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter",
    template_id="p2-sa-03-commander-spock-strange-new-worlds-v1",
    effects=({"op": "p2_sa_03_commander_spock_trigger", "p2_sa_03_version": 1},),
    capability_deps=COMMANDER_SPOCK_CAPS,
    mechanics=(
        "p2-sa-03-commander-spock-reveal-cast-land-draw",
        "cr-107-3b-x-with-free-cast",
        "cr-118-9-without-paying-mana-cost",
        "cr-202-3e-x-mana-value",
    ),
    reason=(
        "Commander Spock requires revealing the top card of your library on enter or "
        "attack, optionally free-casting it if mana value <= differently named lands "
        "you control, putting a land onto the battlefield tapped, or drawing it."
    ),
    node_index=0,
    exact_text=(
        "Strange new worlds — Whenever Commander Spock enters or attacks, reveal the top card "
        "of your library. You may cast that card without paying its mana cost if that spell's "
        "mana value is equal to or less than the number of differently named lands you control. "
        "If it's a land card, you may put it onto the battlefield tapped. If that card is still "
        "on top of your library, draw a card."
    ),
    preserve_fields=_PRESERVE,
)

_CONCERTED_EFFORT_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="step.begin",
    template_id="p2-sa-03-concerted-effort-upkeep-v1",
    effects=({"op": "p2_sa_03_concerted_effort_upkeep", "p2_sa_03_version": 1},),
    capability_deps=CONCERTED_EFFORT_CAPS,
    mechanics=(
        "p2-sa-03-concerted-effort-keyword-share",
        "cr-503-1-upkeep",
        "cr-611-2c-continuous-effect-lock",
        "cr-613-1f-layer-6-abilities",
    ),
    reason=(
        "Concerted Effort requires sharing flying, fear, first strike, double strike, "
        "all landwalk variants, all protection variants, trample, and vigilance across "
        "creatures you control until end of turn at each upkeep."
    ),
    node_index=0,
    exact_text=(
        "At the beginning of each upkeep, creatures you control gain flying until end of turn "
        "if a creature you control has flying. The same is true for fear, first strike, double "
        "strike, landwalk, protection, trample, and vigilance."
    ),
    preserve_fields=_PRESERVE,
)

_CONQUEST_MISSION_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter",
    template_id="p2-sa-03-conquest-mission-borg-tokens-v1",
    effects=({"op": "p2_sa_03_conquest_mission_trigger", "p2_sa_03_version": 1},),
    capability_deps=CONQUEST_MISSION_CAPS,
    mechanics=(
        "p2-sa-03-conquest-mission-quest-borg",
        "cr-111-1-tokens",
        "cr-122-1a-counters",
        "cr-608-2h-last-known-information",
    ),
    reason=(
        "Conquest Mission requires putting a quest counter on itself and creating "
        "one or two 1/1 colorless Borg artifact creature tokens using LKI if it left "
        "the battlefield before resolution."
    ),
    node_index=0,
    exact_text=(
        "Whenever a nontoken artifact you control enters, put a quest counter on this "
        "enchantment. Create a 1/1 colorless Borg artifact creature token. If this enchantment "
        "has six or more quest counters on it, create two of those tokens instead."
    ),
    preserve_fields=_PRESERVE,
)

_ENSIGN_KIM_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter",
    template_id="p2-sa-03-ensign-harry-kim-intervening-if-v1",
    effects=({"op": "p2_sa_03_ensign_harry_kim_trigger", "p2_sa_03_version": 1},),
    capability_deps=ENSIGN_HARRY_KIM_CAPS,
    mechanics=(
        "p2-sa-03-ensign-kim-intervening-if-power",
        "cr-603-4-intervening-if-clauses",
        "cr-608-2h-last-known-information",
    ),
    reason=(
        "Ensign Harry Kim, Operations requires an intervening-if ETB trigger comparing "
        "the entering creature's power (or LKI power if it left) to Ensign Kim's power."
    ),
    node_index=0,
    exact_text=(
        "Whenever another creature you control enters, if it has greater power than Ensign Kim, "
        "put a +1/+1 counter on Ensign Kim."
    ),
    preserve_fields=_PRESERVE,
)


def compile_command_chair_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Command Chair's front:n3 while preserving exact nodes front:n1 and front:n2."""
    return rewrite_residual_nodes(
        faces, face_name="Command Chair", node_specs=(_COMMAND_CHAIR_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3, require_siblings_exact=True,
    )


def compile_commander_spock_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Commander Spock's Strange new worlds enters-or-attacks trigger."""
    return rewrite_residual_nodes(
        faces, face_name="Commander Spock", node_specs=(_COMMANDER_SPOCK_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_concerted_effort_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Concerted Effort's upkeep keyword-sharing trigger."""
    return rewrite_residual_nodes(
        faces, face_name="Concerted Effort", node_specs=(_CONCERTED_EFFORT_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_conquest_mission_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Conquest Mission's nontoken artifact ETB quest counter + Borg token trigger."""
    return rewrite_residual_nodes(
        faces, face_name="Conquest Mission", node_specs=(_CONQUEST_MISSION_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_ensign_harry_kim_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Ensign Harry Kim, Operations's front:n1 while preserving exact front:n2."""
    return rewrite_residual_nodes(
        faces, face_name="Ensign Harry Kim, Operations", node_specs=(_ENSIGN_KIM_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2, require_siblings_exact=True,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Command Chair", (_COMMAND_CHAIR_SPEC,), expected_node_count=3, require_siblings_exact=True),
    build_face_handler("Commander Spock", (_COMMANDER_SPOCK_SPEC,), expected_node_count=1),
    build_face_handler("Concerted Effort", (_CONCERTED_EFFORT_SPEC,), expected_node_count=1),
    build_face_handler("Conquest Mission", (_CONQUEST_MISSION_SPEC,), expected_node_count=1),
    build_face_handler("Ensign Harry Kim, Operations", (_ENSIGN_KIM_SPEC,), expected_node_count=2, require_siblings_exact=True),
)

__all__ = [
    "COMMANDER_SPOCK_CAPABILITY",
    "COMMANDER_SPOCK_CAPS",
    "COMMAND_CHAIR_CAPABILITY",
    "COMMAND_CHAIR_CAPS",
    "CONCERTED_EFFORT_CAPABILITY",
    "CONCERTED_EFFORT_CAPS",
    "CONQUEST_MISSION_CAPABILITY",
    "CONQUEST_MISSION_CAPS",
    "ENSIGN_HARRY_KIM_CAPABILITY",
    "ENSIGN_HARRY_KIM_CAPS",
    "P2_FACE_HANDLERS",
    "compile_command_chair_faces",
    "compile_commander_spock_faces",
    "compile_concerted_effort_faces",
    "compile_conquest_mission_faces",
    "compile_ensign_harry_kim_faces",
]
