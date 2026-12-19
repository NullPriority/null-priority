"""P2 face-handler wiring for Stage A ``sa-14`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Fatehold Charm (front:n1..front:n4 residuals)
- Ginger, Queen of Sweets (front:n3 residual; front:n1 become-monarch & front:n2 gain-6-life preserved)
- Jace, Multiverse Architect (front:n1..front:n3 residuals; front:n4 commander-eligibility preserved)
- Jhoira, Weatherlight Corsair (front:n1 residual)
- Mass Polymorph (front:n1 residual)
- Nissa, Leyline Tamer (front:n2 residual; front:n1 deathtouch/vigilance preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

FATEHOLD_CHARM_CAPABILITY = "spell.modal.fatehold_charm_draw_empower_bounce_pump"
GINGER_QUEEN_CAPABILITY = "trigger.upkeep.monarch_create_gingerbrute_token"
JACE_ARCHITECT_CAPABILITY = "planeswalker.jace_multiverse_architect_tax_draw_polymorph"
JHOIRA_CORSAIR_CAPABILITY = "trigger.etb_or_attack.opponent_reveal_historic_steal_life_loss"
MASS_POLYMORPH_CAPABILITY = "spell.polymorph.exile_all_creatures_reveal_same_count_shuffle"
NISSA_LEYLINE_CAPABILITY = "trigger.landfall.draw_first_time_reveal_creature_to_battlefield"

FATEHOLD_CHARM_CAPS: tuple[str, ...] = tuple(sorted({FATEHOLD_CHARM_CAPABILITY, "keyword_action.empower_jace.fixed"}))
GINGER_QUEEN_CAPS: tuple[str, ...] = tuple(
    sorted({GINGER_QUEEN_CAPABILITY, "token.creation.fixed_definition", "trigger.event.normalized_public_action", "trigger.placement.apnap", "variant.monarch.designate"})
)
JACE_ARCHITECT_CAPS: tuple[str, ...] = tuple(
    sorted({JACE_ARCHITECT_CAPABILITY, "activation.loyalty.fixed_spell_results", "activation.loyalty.positive_counter_cost", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
JHOIRA_CORSAIR_CAPS: tuple[str, ...] = tuple(
    sorted({JHOIRA_CORSAIR_CAPABILITY, "library.reveal.announced_permanent_set", "life.change.effect", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
MASS_POLYMORPH_CAPS: tuple[str, ...] = tuple(sorted({MASS_POLYMORPH_CAPABILITY, "library.reveal.announced_permanent_set"}))
NISSA_LEYLINE_CAPS: tuple[str, ...] = tuple(
    sorted({NISSA_LEYLINE_CAPABILITY, "library.reveal.announced_permanent_set", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)

_PRESERVE = frozenset({"event_condition"})

_FATEHOLD_REASON = (
    "Fatehold Charm requires modal choice resolution across draw + Empower Jace 2, "
    "bounce target spell or creature, and +1/+2 anthem until end of turn."
)
_FATEHOLD_SPECS = (
    NodeWireSpec(
        kind="spell_ability", active_zone="stack", event="spell.resolve",
        template_id="p2-sa-14-fatehold-charm-modal-v1",
        effects=({"op": "p2_sa_14_fatehold_charm_modal", "p2_sa_14_version": 1},),
        capability_deps=FATEHOLD_CHARM_CAPS, mechanics=("modal-spell", "cr-700-2-modal"),
        reason=_FATEHOLD_REASON, node_id="front:n1", exact_text="Choose one —", preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="spell_ability", active_zone="stack", event="spell.resolve",
        template_id="p2-sa-14-fatehold-charm-mode1-v1",
        effects=({"op": "p2_sa_14_fatehold_charm_mode1", "p2_sa_14_version": 1},),
        capability_deps=FATEHOLD_CHARM_CAPS, mechanics=("draw-card", "empower-jace", "cr-700-2-modal"),
        reason=_FATEHOLD_REASON, node_id="front:n2", exact_text="• Draw a card. Empower Jace 2.", preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="spell_ability", active_zone="stack", event="spell.resolve",
        template_id="p2-sa-14-fatehold-charm-mode2-v1",
        effects=({"op": "p2_sa_14_fatehold_charm_mode2", "p2_sa_14_version": 1},),
        capability_deps=FATEHOLD_CHARM_CAPS, mechanics=("bounce-spell-or-creature", "cr-608-2b-targets"),
        reason=_FATEHOLD_REASON, node_id="front:n3", exact_text="• Return target spell or creature to its owner's hand.", preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="spell_ability", active_zone="stack", event="spell.resolve",
        template_id="p2-sa-14-fatehold-charm-mode3-v1",
        effects=({"op": "p2_sa_14_fatehold_charm_mode3", "p2_sa_14_version": 1},),
        capability_deps=FATEHOLD_CHARM_CAPS, mechanics=("team-pump-eot", "cr-613-continuous-effects"),
        reason=_FATEHOLD_REASON, node_id="front:n4", exact_text="• Creatures you control get +1/+2 until end of turn.", preserve_fields=_PRESERVE,
    ),
)

_GINGER_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="step.upkeep",
    template_id="p2-sa-14-ginger-upkeep-token-v1",
    effects=({"op": "p2_sa_14_ginger_upkeep_token", "p2_sa_14_version": 1},),
    capability_deps=GINGER_QUEEN_CAPS,
    mechanics=("intervening-if-monarch", "gingerbrute-token", "cr-724-monarch"),
    reason="Ginger, Queen of Sweets requires an intervening-if upkeep monarch trigger creating a Gingerbrute token.",
    node_id="front:n3",
    exact_text=(
        "At the beginning of each upkeep, if you're the monarch, create a Gingerbrute token. "
        '(It\'s a {1} 1/1 Food Golem artifact creature with haste, "{1}: This token can\'t '
        'be blocked this turn except by creatures with haste," and "{2}, {T}, Sacrifice this '
        'token: You gain 3 life.")'
    ),
    preserve_fields=_PRESERVE,
)

_JACE_REASON = (
    "Jace, Multiverse Architect requires beginning-of-combat attack tax for Jaces, "
    "+1 draw two / bottom one, and −3 exile-and-reveal creature or planeswalker."
)
_JACE_SPECS = (
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="step.begin_combat",
        template_id="p2-sa-14-jace-combat-tax-v1",
        effects=({"op": "p2_sa_14_jace_combat_tax", "p2_sa_14_version": 1},),
        capability_deps=JACE_ARCHITECT_CAPS, mechanics=("combat-tax", "attack-restriction-jace", "cr-508-attackers"),
        reason=_JACE_REASON, node_id="front:n1",
        exact_text=(
            "At the beginning of combat on each opponent's turn, they may pay {2}. "
            "If they don't, creatures they control can't attack Jaces you control this turn."
        ),
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="activated_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-14-jace-plus-one-v1",
        effects=({"op": "p2_sa_14_jace_plus_one", "p2_sa_14_version": 1},),
        capability_deps=JACE_ARCHITECT_CAPS, mechanics=("loyalty-ability", "draw-two-bottom-one", "cr-606-loyalty"),
        reason=_JACE_REASON, node_id="front:n2",
        exact_text="+1: Draw two cards, then put a card from your hand on the bottom of your library.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="activated_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-14-jace-minus-three-v1",
        effects=({"op": "p2_sa_14_jace_minus_three", "p2_sa_14_version": 1},),
        capability_deps=JACE_ARCHITECT_CAPS, mechanics=("loyalty-ability", "polymorph-reveal-bottom-random", "cr-606-loyalty"),
        reason=_JACE_REASON, node_id="front:n3",
        exact_text=(
            "−3: Exile another target planeswalker or creature you control. Reveal cards "
            "from the top of your library until you reveal a creature or planeswalker card. "
            "Put that card onto the battlefield and the rest on the bottom of your library "
            "in a random order."
        ),
        preserve_fields=_PRESERVE,
    ),
)

_JHOIRA_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="permanent.enters_or_attacks",
    template_id="p2-sa-14-jhoira-historic-steal-v1",
    effects=({"op": "p2_sa_14_jhoira_historic_steal", "p2_sa_14_version": 1},),
    capability_deps=JHOIRA_CORSAIR_CAPS,
    mechanics=("enters-or-attacks-trigger", "historic-reveal-steal", "cr-603-triggers"),
    reason=(
        "Jhoira, Weatherlight Corsair requires an enters-or-attacks trigger revealing "
        "an opponent's library until a historic permanent card, putting it onto the "
        "battlefield under your control, and losing life equal to its mana value."
    ),
    node_id="front:n1",
    exact_text=(
        "Whenever Jhoira enters or attacks, target opponent reveals cards from the top of "
        "their library until they reveal a historic permanent card. You put that card onto "
        "the battlefield under your control and lose life equal to that permanent's mana "
        "value. That player puts the rest of the revealed cards on the bottom of their "
        "library in a random order. (Artifacts, legendaries, and Sagas are historic.)"
    ),
    preserve_fields=_PRESERVE,
)

_MASS_POLYMORPH_SPEC = NodeWireSpec(
    kind="spell_ability", active_zone="stack", event="spell.resolve",
    template_id="p2-sa-14-mass-polymorph-v1",
    effects=({"op": "p2_sa_14_mass_polymorph", "p2_sa_14_version": 1},),
    capability_deps=MASS_POLYMORPH_CAPS,
    mechanics=("mass-polymorph", "simultaneous-entry", "cr-608-resolving-spells"),
    reason=(
        "Mass Polymorph requires exiling all creatures you control, revealing that many "
        "creature cards, putting them onto the battlefield simultaneously, and shuffling "
        "the rest back into your library."
    ),
    node_id="front:n1",
    exact_text=(
        "Exile all creatures you control, then reveal cards from the top of your library "
        "until you reveal that many creature cards. Put all creature cards revealed this way "
        "onto the battlefield, then shuffle the rest of the revealed cards into your library."
    ),
    preserve_fields=_PRESERVE,
)

_NISSA_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="permanent.land_enters",
    template_id="p2-sa-14-nissa-landfall-v1",
    effects=({"op": "p2_sa_14_nissa_landfall", "p2_sa_14_version": 1},),
    capability_deps=NISSA_LEYLINE_CAPS,
    mechanics=("landfall", "first-resolution-per-turn", "reveal-creature-to-battlefield"),
    reason=(
        "Nissa, Leyline Tamer requires a Landfall trigger drawing a card and, on its "
        "first resolution each turn, revealing until a creature card to put onto the "
        "battlefield with the rest on the bottom in a random order."
    ),
    node_id="front:n2",
    exact_text=(
        "Landfall — Whenever a land you control enters, draw a card. Then if this is the "
        "first time this ability has resolved this turn, reveal cards from the top of your "
        "library until you reveal a creature card. Put that card onto the battlefield and "
        "the rest on the bottom of your library in a random order."
    ),
    preserve_fields=_PRESERVE,
)


def compile_fatehold_charm_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Fatehold Charm", node_specs=_FATEHOLD_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_ginger_queen_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Ginger, Queen of Sweets", node_specs=(_GINGER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_jace_architect_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Jace, Multiverse Architect", node_specs=_JACE_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_jhoira_corsair_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Jhoira, Weatherlight Corsair", node_specs=(_JHOIRA_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_mass_polymorph_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Mass Polymorph", node_specs=(_MASS_POLYMORPH_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_nissa_leyline_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Nissa, Leyline Tamer", node_specs=(_NISSA_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Fatehold Charm", _FATEHOLD_SPECS, source="p2_wire_sa_14"),
    build_face_handler("Ginger, Queen of Sweets", (_GINGER_SPEC,), source="p2_wire_sa_14"),
    build_face_handler("Jace, Multiverse Architect", _JACE_SPECS, source="p2_wire_sa_14"),
    build_face_handler("Jhoira, Weatherlight Corsair", (_JHOIRA_SPEC,), source="p2_wire_sa_14"),
    build_face_handler("Mass Polymorph", (_MASS_POLYMORPH_SPEC,), source="p2_wire_sa_14"),
    build_face_handler("Nissa, Leyline Tamer", (_NISSA_SPEC,), source="p2_wire_sa_14"),
)
