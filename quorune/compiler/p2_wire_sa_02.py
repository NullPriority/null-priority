"""P2 face-handler wiring for Stage A ``sa-02`` (6 newest 2026-11-13 TRC Commander cards).

Covers:
- Borg Incursion (front:n1)
- Captain Kirk, Boldly Going (front:n2, front:n3; front:n1 Vigilance preserved untouched)
- Chief Montgomery Scott (front:n1)
- Chronomantic Escape (front:n1; front:n2 Suspend 3—{2}{W} preserved untouched)
- Cmdr. Troi, Outgoing Empath (front:n2; front:n1 Vigilance preserved untouched)
- Colossal Clone Master (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

BORG_INCURSION_CAPABILITY = "spell.tokens_and_artifact_creature_protection_choice"
CAPTAIN_KIRK_ANTHEM_CAPABILITY = "static.anthem.spacecraft_creatures_plus_three"
CAPTAIN_KIRK_SEARCH_CAPABILITY = "trigger.etb_or_attack.search_basic_land_or_named_card_to_hand"
CHIEF_MONTGOMERY_SCOTT_CAPABILITY = "activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters"
CHRONOMANTIC_ESCAPE_CAPABILITY = "spell.prevent_attacks_until_next_turn_and_exile_with_time_counters"
CMDR_TROI_CAPABILITY = "activation.target_active_opponent_free_hand_cast_copy_or_draw"
COLOSSAL_CLONE_MASTER_CAPABILITY = "replacement.entry.copy_creature_nonlegendary_distinct_lands_pt"

BORG_INCURSION_CAPS: tuple[str, ...] = tuple(
    sorted({BORG_INCURSION_CAPABILITY, "continuous.ability.temporary_each_color_protection", "token.creation.fixed_definition"})
)
CAPTAIN_KIRK_ANTHEM_CAPS: tuple[str, ...] = tuple(
    sorted({CAPTAIN_KIRK_ANTHEM_CAPABILITY, "continuous.power_toughness.fixed_anthem"})
)
CAPTAIN_KIRK_SEARCH_CAPS: tuple[str, ...] = tuple(
    sorted({CAPTAIN_KIRK_SEARCH_CAPABILITY, "library.search.basic_land_after_shuffle_untap", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
CAPTAIN_KIRK_CAPS: tuple[str, ...] = tuple(sorted(set(CAPTAIN_KIRK_ANTHEM_CAPS) | set(CAPTAIN_KIRK_SEARCH_CAPS)))
CHIEF_MONTGOMERY_SCOTT_CAPS: tuple[str, ...] = tuple(
    sorted({CHIEF_MONTGOMERY_SCOTT_CAPABILITY, "activation.condition.shared_land_name", "zone.reanimate.entry_counters"})
)
CHRONOMANTIC_ESCAPE_CAPS: tuple[str, ...] = tuple(
    sorted({CHRONOMANTIC_ESCAPE_CAPABILITY, "combat.attack.chosen_set_next_turn", "stack.exile.resolving_spell_suspend"})
)
CMDR_TROI_CAPS: tuple[str, ...] = tuple(
    sorted({CMDR_TROI_CAPABILITY, "casting.permission.one_shot_exile_without_mana", "stack.copy.cast_event_spell"})
)
COLOSSAL_CLONE_MASTER_CAPS: tuple[str, ...] = tuple(
    sorted({COLOSSAL_CLONE_MASTER_CAPABILITY, "activation.condition.shared_land_name", "continuous.characteristics.composition_copiable_values", "zone.change.destination_replacement"})
)

_PRESERVE = frozenset({"cost", "target_schema", "event_condition"})

_BORG_INCURSION_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-02-borg-incursion-v1",
    effects=({"op": "p2_sa_02_borg_incursion_resolve", "p2_sa_02_version": 1},),
    capability_deps=BORG_INCURSION_CAPS,
    mechanics=("p2-sa-02-borg-incursion", "cr-111-tokens", "cr-702-16-protection"),
    reason=(
        "Borg Incursion requires creating two 1/1 colorless Borg artifact creature "
        "tokens and granting artifact creatures you control protection from a chosen "
        "color until end of turn."
    ),
    node_index=0,
    exact_text=(
        "Create two 1/1 colorless Borg artifact creature tokens, then artifact creatures you "
        "control gain protection from the color of your choice until end of turn."
    ),
    preserve_fields=_PRESERVE,
)

_CAPTAIN_KIRK_SPECS = (
    NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-02-captain-kirk-anthem-v1",
        effects=({"op": "p2_sa_02_captain_kirk_anthem", "p2_sa_02_version": 1},),
        capability_deps=CAPTAIN_KIRK_ANTHEM_CAPS,
        mechanics=("p2-sa-02-captain-kirk-anthem", "cr-613-4c-pt-modify"),
        reason="Captain Kirk requires a static +3/+3 anthem for Spacecraft creatures you control.",
        node_index=1,
        exact_text="Spacecraft creatures you control get +3/+3.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enters_or_attacks",
        template_id="p2-sa-02-captain-kirk-search-v1",
        effects=({"op": "p2_sa_02_captain_kirk_search", "p2_sa_02_version": 1},),
        capability_deps=CAPTAIN_KIRK_SEARCH_CAPS,
        mechanics=("p2-sa-02-captain-kirk-search", "cr-603-2-triggers", "cr-701-23-search"),
        reason=(
            "Captain Kirk requires searching library and/or graveyard for a basic land "
            "or Starship Enterprise and shuffling only if library was searched."
        ),
        node_index=2,
        exact_text=(
            "Whenever Captain Kirk enters or attacks, search your library and/or graveyard for a "
            "basic land card or a card named Starship Enterprise, reveal it, and put it into your "
            "hand. If you search your library this way, shuffle."
        ),
        preserve_fields=_PRESERVE,
    ),
)

_CHIEF_SCOTT_SPEC = NodeWireSpec(
    kind="activated_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-02-chief-montgomery-scott-v1",
    effects=({"op": "p2_sa_02_chief_montgomery_scott_activate", "p2_sa_02_version": 1},),
    capability_deps=CHIEF_MONTGOMERY_SCOTT_CAPS,
    mechanics=("p2-sa-02-chief-scott", "cr-122-counters", "cr-614-1c-entry-counters"),
    reason=(
        "Chief Montgomery Scott requires putting a creature or Spacecraft from hand "
        "onto the battlefield with +1/+1 and/or charge counters equal to differently named lands."
    ),
    node_index=0,
    exact_text=(
        "Strange new worlds — {6}, {T}: You may put a creature or Spacecraft card from your "
        "hand onto the battlefield. It enters with X additional +1/+1 counters on it if it's "
        "a creature and X additional charge counters on it if it's a Spacecraft, where X is "
        "the number of differently named lands you control."
    ),
    preserve_fields=_PRESERVE,
)

_CHRONOMANTIC_ESCAPE_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-02-chronomantic-escape-v1",
    effects=({"op": "p2_sa_02_chronomantic_escape_resolve", "p2_sa_02_version": 1},),
    capability_deps=CHRONOMANTIC_ESCAPE_CAPS,
    mechanics=("p2-sa-02-chronomantic-escape", "cr-508-1c-attack-restrictions", "cr-702-62-suspend"),
    reason=(
        "Chronomantic Escape requires preventing attacks on you until your next turn "
        "and exiling itself with three time counters."
    ),
    node_index=0,
    exact_text=(
        "Until your next turn, creatures can't attack you. Exile Chronomantic Escape with "
        "three time counters on it."
    ),
    preserve_fields=_PRESERVE,
)

_CMDR_TROI_SPEC = NodeWireSpec(
    kind="activated_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-02-cmdr-troi-v1",
    effects=({"op": "p2_sa_02_cmdr_troi_activate", "p2_sa_02_version": 1},),
    capability_deps=CMDR_TROI_CAPS,
    mechanics=("p2-sa-02-cmdr-troi", "cr-118-9-without-paying-mana-cost", "cr-707-10-copying-spells"),
    reason=(
        "Cmdr. Troi requires targeting an opponent whose turn it is for an optional "
        "free hand cast that you copy with new targets, or drawing a card if declined."
    ),
    node_index=1,
    exact_text=(
        "{T}: Target opponent whose turn it is may cast a spell from their hand without "
        "paying its mana cost. If they do, you copy that spell. You may choose new targets "
        "for the copy. If they don't, you draw a card."
    ),
    preserve_fields=_PRESERVE,
)

_COLOSSAL_CLONE_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-02-colossal-clone-master-v1",
    effects=({"op": "p2_sa_02_colossal_clone_master_entry", "p2_sa_02_version": 1},),
    capability_deps=COLOSSAL_CLONE_MASTER_CAPS,
    mechanics=("p2-sa-02-colossal-clone-master", "cr-614-1c-enters-as-copy", "cr-707-9-copy-exceptions"),
    reason=(
        "Colossal Clone Master requires entering as a nonlegendary copy of any "
        "creature with P/T equal to differently named lands you control."
    ),
    node_index=0,
    exact_text=(
        'Strange new worlds — You may have this creature enter as a copy of any creature on '
        'the battlefield, except it isn\'t legendary and it has "This creature\'s power and '
        'toughness are each equal to the number of differently named lands you control."'
    ),
    preserve_fields=_PRESERVE,
)


def compile_borg_incursion_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Borg Incursion's token creation and artifact-creature protection choice."""
    return rewrite_residual_nodes(
        faces, face_name="Borg Incursion", node_specs=(_BORG_INCURSION_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_captain_kirk_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Captain Kirk's Spacecraft anthem and search trigger, preserving Vigilance."""
    return rewrite_residual_nodes(
        faces, face_name="Captain Kirk, Boldly Going", node_specs=_CAPTAIN_KIRK_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3, require_siblings_exact=True,
    )


def compile_chief_montgomery_scott_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Chief Montgomery Scott's activated hand-to-battlefield counter deployment."""
    return rewrite_residual_nodes(
        faces, face_name="Chief Montgomery Scott", node_specs=(_CHIEF_SCOTT_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_chronomantic_escape_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Chronomantic Escape's spell effect while preserving exact Suspend node."""
    return rewrite_residual_nodes(
        faces, face_name="Chronomantic Escape", node_specs=(_CHRONOMANTIC_ESCAPE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2, require_siblings_exact=True,
    )


def compile_cmdr_troi_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Cmdr. Troi's activated ability while preserving exact Vigilance node."""
    return rewrite_residual_nodes(
        faces, face_name="Cmdr. Troi, Outgoing Empath", node_specs=(_CMDR_TROI_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2, require_siblings_exact=True,
    )


def compile_colossal_clone_master_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Colossal Clone Master's entry-copy replacement with nonlegendary CDA exception."""
    return rewrite_residual_nodes(
        faces, face_name="Colossal Clone Master", node_specs=(_COLOSSAL_CLONE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Borg Incursion", (_BORG_INCURSION_SPEC,), expected_node_count=1),
    build_face_handler("Captain Kirk, Boldly Going", _CAPTAIN_KIRK_SPECS, expected_node_count=3, require_siblings_exact=True),
    build_face_handler("Chief Montgomery Scott", (_CHIEF_SCOTT_SPEC,), expected_node_count=1),
    build_face_handler("Chronomantic Escape", (_CHRONOMANTIC_ESCAPE_SPEC,), expected_node_count=2, require_siblings_exact=True),
    build_face_handler("Cmdr. Troi, Outgoing Empath", (_CMDR_TROI_SPEC,), expected_node_count=2, require_siblings_exact=True),
    build_face_handler("Colossal Clone Master", (_COLOSSAL_CLONE_SPEC,), expected_node_count=1),
)

__all__ = [
    "BORG_INCURSION_CAPABILITY",
    "BORG_INCURSION_CAPS",
    "CAPTAIN_KIRK_ANTHEM_CAPABILITY",
    "CAPTAIN_KIRK_ANTHEM_CAPS",
    "CAPTAIN_KIRK_CAPS",
    "CAPTAIN_KIRK_SEARCH_CAPABILITY",
    "CAPTAIN_KIRK_SEARCH_CAPS",
    "CHIEF_MONTGOMERY_SCOTT_CAPABILITY",
    "CHIEF_MONTGOMERY_SCOTT_CAPS",
    "CHRONOMANTIC_ESCAPE_CAPABILITY",
    "CHRONOMANTIC_ESCAPE_CAPS",
    "CMDR_TROI_CAPABILITY",
    "CMDR_TROI_CAPS",
    "COLOSSAL_CLONE_MASTER_CAPABILITY",
    "COLOSSAL_CLONE_MASTER_CAPS",
    "P2_FACE_HANDLERS",
    "compile_borg_incursion_faces",
    "compile_captain_kirk_faces",
    "compile_chief_montgomery_scott_faces",
    "compile_chronomantic_escape_faces",
    "compile_cmdr_troi_faces",
    "compile_colossal_clone_master_faces",
]
