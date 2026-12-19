"""P2 face-handler wiring for Stage A ``sa-22`` (6 newest Commander precon cards).

Covers the 6 residual cards backed by ``quorune/rules/p2_sa_22.py``:
- Glorious Purpose (front:n1, front:n2)
- Hawkeye, Avenging Archer (front:n2; front:n1 Reach & front:n3 ping already exact and preserved)
- Heart-Shaped Herb (front:n2; front:n1 damage prevention already exact and preserved)
- Helmut Zemo, Mastermind (front:n1)
- Hercules, Olympian Hero (front:n1, front:n2)
- Human Torch (front:n1, front:n2)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

GLORIOUS_PURPOSE_CAPABILITY = (
    "trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast"
)
HAWKEYE_CAPABILITY = (
    "trigger.dies.opponent_creature_damaged_by_source_this_turn_draw"
)
HEART_SHAPED_HERB_CAPABILITY = (
    "activation.sacrifice_self_optional_sac_creature_return_three_counters_monarch"
)
HELMUT_ZEMO_CAPABILITY = (
    "trigger.attack.graveyard_cast_mv_le_power_exile_rider_counter"
)
HERCULES_CAPABILITY = (
    "trigger.attack_counter_indestructible_and_first_damage_counters"
)
HUMAN_TORCH_CAPABILITY = (
    "trigger.combat_noncreature_keywords_and_attack_pay_rgwu_splash_combat_damage"
)
GLORIOUS_PURPOSE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GLORIOUS_PURPOSE_CAPABILITY,
            "counter.producer.fixed_effect",
            "hand.connive.fixed_count",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
HAWKEYE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HAWKEYE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
HEART_SHAPED_HERB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HEART_SHAPED_HERB_CAPABILITY,
            "counter.producer.fixed_effect",
            "monarch.become_controller",
            "zone.reanimate.entry_counters",
        }
    )
)
HELMUT_ZEMO_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HELMUT_ZEMO_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
HERCULES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HERCULES_CAPABILITY,
            "counter.producer.fixed_effect",
            "permanent.indestructible.ordinary",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
HUMAN_TORCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HUMAN_TORCH_CAPABILITY,
            "combat.attack.haste",
            "combat.block.flying",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
_MARKER_FIELD = "p2_sa_22_version"
_GLORIOUS_PURPOSE_N1_TEXT = (
    "Whenever a creature you control connives, put a +1/+1 counter on that creature "
    "and a plan counter on this enchantment."
)
_GLORIOUS_PURPOSE_N2_TEXT = (
    "When the sixth plan counter is put on this enchantment, sacrifice it. If you do, "
    "exile the top four cards of your library. You may cast any number of spells from "
    "among them without paying their mana costs. Put the rest into your hand."
)
_HAWKEYE_N2_TEXT = (
    "Whenever a creature an opponent controls dies, if Hawkeye dealt damage to it "
    "this turn, draw a card."
)
_HEART_SHAPED_HERB_N2_TEXT = (
    "{2}, {T}, Sacrifice this artifact: You may sacrifice a creature. If you do, "
    "return that card to the battlefield under its owner's control with three +1/+1 "
    "counters on it and you become the monarch."
)
_HELMUT_ZEMO_N1_TEXT = (
    "Whenever Helmut Zemo attacks, you may cast target instant or sorcery card with "
    "mana value less than or equal to his power from your graveyard. If that spell "
    "would be put into your graveyard, exile it instead. If you cast a spell this way, "
    "put a +1/+1 counter on Helmut Zemo."
)
_HERCULES_N1_TEXT = (
    "Whenever Hercules attacks, put a +1/+1 counter on him. He gains indestructible "
    "until end of turn."
)
_HERCULES_N2_TEXT = (
    "Whenever Hercules is dealt damage for the first time each turn, put that many "
    "+1/+1 counters on him. (He must survive the damage to get the counters.)"
)
_HUMAN_TORCH_N1_TEXT = (
    "At the beginning of combat on your turn, if you've cast a noncreature spell this "
    "turn, Human Torch gains flying, double strike, and haste until end of turn."
)
_HUMAN_TORCH_N2_TEXT = (
    "Whenever Human Torch attacks, you may pay {R}{G}{W}{U}. If you do, until end of "
    "turn, whenever he deals combat damage to an opponent, he deals that much damage "
    "to each other opponent."
)

_PRESERVE = frozenset({'cost', 'event_condition', 'target_schema'})

_GLORIOUS_PURPOSE_HANDLER = build_face_handler(
    'Glorious Purpose',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.connives',
            template_id='p2-sa-22-glorious-purpose-connive-v1',
            effects=({"op": 'p2_sa_22_glorious_purpose_connive_trigger', _MARKER_FIELD: 1},),
            capability_deps=GLORIOUS_PURPOSE_CAPS,
            mechanics=('p2-sa-22-glorious-purpose-connive-plan-counter', 'cr-122-1a-counters', 'cr-701-50-connive'),
            reason='Glorious Purpose requires putting a +1/+1 counter on a conniving creature you control and a plan counter on itself.',
            exact_text=_GLORIOUS_PURPOSE_N1_TEXT,
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='counter.added',
            template_id='p2-sa-22-glorious-purpose-sixth-plan-v1',
            effects=({"op": 'p2_sa_22_glorious_purpose_sixth_plan_trigger', _MARKER_FIELD: 1},),
            capability_deps=GLORIOUS_PURPOSE_CAPS,
            mechanics=('p2-sa-22-glorious-purpose-sixth-plan-sacrifice', 'cr-118-9-without-paying-mana-cost', 'cr-603-12-reflexive-style-if-you-do'),
            reason='Glorious Purpose requires sacrificing itself on its sixth plan counter, exiling four cards, casting any number without paying mana costs, and putting the rest into hand.',
            exact_text=_GLORIOUS_PURPOSE_N2_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_22",
    expected_node_count=2,
    required_capabilities=GLORIOUS_PURPOSE_CAPS,
)

_HAWKEYE_AVENGING_ARCHER_HANDLER = build_face_handler(
    'Hawkeye, Avenging Archer',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.dies',
            template_id='p2-sa-22-hawkeye-dies-draw-v1',
            effects=({"op": 'p2_sa_22_hawkeye_dies_draw_trigger', _MARKER_FIELD: 1},),
            capability_deps=HAWKEYE_CAPS,
            mechanics=('p2-sa-22-hawkeye-damaged-this-turn-dies', 'cr-603-4-intervening-if', 'cr-700-4-dies'),
            reason='Hawkeye, Avenging Archer requires drawing a card when a creature an opponent controls dies after Hawkeye dealt damage to it this turn.',
            exact_text=_HAWKEYE_N2_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_22",
    expected_node_count=3,
    require_siblings_exact=True,
    required_capabilities=HAWKEYE_CAPS,
)

_HEART_SHAPED_HERB_HANDLER = build_face_handler(
    'Heart-Shaped Herb',
    (
        NodeWireSpec(
            kind='activated_ability',
            active_zone='battlefield',
            event='activate',
            template_id='p2-sa-22-heart-shaped-herb-activate-v1',
            effects=({"op": 'p2_sa_22_heart_shaped_herb_activate', _MARKER_FIELD: 1},),
            capability_deps=HEART_SHAPED_HERB_CAPS,
            mechanics=('p2-sa-22-heart-shaped-herb-sac-return-monarch', 'cr-614-1c-enters-with-counters', 'cr-726-1-the-monarch'),
            reason="Heart-Shaped Herb requires optionally sacrificing a creature, returning it under its owner's control with three +1/+1 counters, and becoming the monarch.",
            exact_text=_HEART_SHAPED_HERB_N2_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_22",
    expected_node_count=2,
    require_siblings_exact=True,
    required_capabilities=HEART_SHAPED_HERB_CAPS,
)

_HELMUT_ZEMO_MASTERMIND_HANDLER = build_face_handler(
    'Helmut Zemo, Mastermind',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-22-helmut-zemo-attack-v1',
            effects=({"op": 'p2_sa_22_helmut_zemo_attack_trigger', _MARKER_FIELD: 1},),
            capability_deps=HELMUT_ZEMO_CAPS,
            mechanics=('p2-sa-22-helmut-zemo-graveyard-cast-exile-rider', 'cr-601-3-permission-to-cast', 'cr-614-1a-exile-instead'),
            reason='Helmut Zemo, Mastermind requires attack-triggered permission to cast a targeted instant or sorcery with MV <= power from graveyard, exile rider, and a +1/+1 counter if cast.',
            exact_text=_HELMUT_ZEMO_N1_TEXT,
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_22",
    expected_node_count=1,
    required_capabilities=HELMUT_ZEMO_CAPS,
)

_HERCULES_OLYMPIAN_HERO_HANDLER = build_face_handler(
    'Hercules, Olympian Hero',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-22-hercules-attack-v1',
            effects=({"op": 'p2_sa_22_hercules_attack_trigger', _MARKER_FIELD: 1},),
            capability_deps=HERCULES_CAPS,
            mechanics=('p2-sa-22-hercules-attack-counter-indestructible', 'cr-122-1a-counters', 'cr-702-12-indestructible'),
            reason='Hercules, Olympian Hero requires putting a +1/+1 counter on himself and gaining indestructible until end of turn whenever he attacks.',
            exact_text=_HERCULES_N1_TEXT,
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='damage.dealt',
            template_id='p2-sa-22-hercules-first-damage-v1',
            effects=({"op": 'p2_sa_22_hercules_first_damage_trigger', _MARKER_FIELD: 1},),
            capability_deps=HERCULES_CAPS,
            mechanics=('p2-sa-22-hercules-first-damage-counters', 'cr-120-3e-damage-to-creature', 'cr-704-5g-lethal-damage-sba'),
            reason='Hercules, Olympian Hero requires putting +1/+1 counters equal to the first damage dealt to him each turn if he survives.',
            exact_text=_HERCULES_N2_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_22",
    expected_node_count=2,
    required_capabilities=HERCULES_CAPS,
)

_HUMAN_TORCH_HANDLER = build_face_handler(
    'Human Torch',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.begin',
            template_id='p2-sa-22-human-torch-boc-keywords-v1',
            effects=({"op": 'p2_sa_22_human_torch_boc_trigger', _MARKER_FIELD: 1},),
            capability_deps=HUMAN_TORCH_CAPS,
            mechanics=('p2-sa-22-human-torch-noncreature-keywords', 'cr-507-1-beginning-of-combat', 'cr-603-4-intervening-if'),
            reason='Human Torch requires granting flying, double strike, and haste until end of turn at beginning of combat if a noncreature spell was cast this turn.',
            exact_text=_HUMAN_TORCH_N1_TEXT,
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-22-human-torch-attack-splash-v1',
            effects=({"op": 'p2_sa_22_human_torch_attack_trigger', _MARKER_FIELD: 1},),
            capability_deps=HUMAN_TORCH_CAPS,
            mechanics=('p2-sa-22-human-torch-rgwu-splash-damage', 'cr-510-2-combat-damage', 'cr-603-7-delayed-triggered-ability'),
            reason='Human Torch requires paying {R}{G}{W}{U} on attack to create a delayed trigger splashing combat damage dealt to an opponent to each other opponent.',
            exact_text=_HUMAN_TORCH_N2_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_22",
    expected_node_count=2,
    required_capabilities=HUMAN_TORCH_CAPS,
)

compile_glorious_purpose_faces = _GLORIOUS_PURPOSE_HANDLER.compile_fn
compile_hawkeye_avenging_archer_faces = _HAWKEYE_AVENGING_ARCHER_HANDLER.compile_fn
compile_heart_shaped_herb_faces = _HEART_SHAPED_HERB_HANDLER.compile_fn
compile_helmut_zemo_mastermind_faces = _HELMUT_ZEMO_MASTERMIND_HANDLER.compile_fn
compile_hercules_olympian_hero_faces = _HERCULES_OLYMPIAN_HERO_HANDLER.compile_fn
compile_human_torch_faces = _HUMAN_TORCH_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _GLORIOUS_PURPOSE_HANDLER,
    _HAWKEYE_AVENGING_ARCHER_HANDLER,
    _HEART_SHAPED_HERB_HANDLER,
    _HELMUT_ZEMO_MASTERMIND_HANDLER,
    _HERCULES_OLYMPIAN_HERO_HANDLER,
    _HUMAN_TORCH_HANDLER,
)

__all__ = [
    "GLORIOUS_PURPOSE_CAPABILITY",
    "GLORIOUS_PURPOSE_CAPS",
    "HAWKEYE_CAPABILITY",
    "HAWKEYE_CAPS",
    "HEART_SHAPED_HERB_CAPABILITY",
    "HEART_SHAPED_HERB_CAPS",
    "HELMUT_ZEMO_CAPABILITY",
    "HELMUT_ZEMO_CAPS",
    "HERCULES_CAPABILITY",
    "HERCULES_CAPS",
    "HUMAN_TORCH_CAPABILITY",
    "HUMAN_TORCH_CAPS",
    "P2_FACE_HANDLERS",
    "compile_glorious_purpose_faces",
    "compile_hawkeye_avenging_archer_faces",
    "compile_heart_shaped_herb_faces",
    "compile_helmut_zemo_mastermind_faces",
    "compile_hercules_olympian_hero_faces",
    "compile_human_torch_faces",
]
