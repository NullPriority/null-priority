from __future__ import annotations

"""Closed subjects over canonical tap-state transitions, never targeting."""

from . import regex_working_set as re
from copy import deepcopy
from typing import Any, Mapping

from ..rules.source_references import SourceReferenceSpec
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
from .qualified_zone_event_bindings import _subject_condition, _subject_query


TAP_STATE_EVENT_VARIANT = "public_tap_state_transition"
TAP_STATE_EVENT_PLAYER_MECHANIC = "tap-state-event-player-result"
EVENT_CONTROLLER_REFERENCE = "$context.controller"
TAP_STATE_EVENT_VARIANTS = frozenset({TAP_STATE_EVENT_VARIANT, "source_" + TAP_STATE_EVENT_VARIANT})
_SOURCE_ATTACK_NEXT_UNTAP = re.compile(
    r"It doesn['’]t untap during its controller['’]s next untap step\.", re.IGNORECASE,
)
_TRANSITION = re.compile(
    r"^(?:When|Whenever) (?P<subject>.+?) becomes (?P<state>tapped|untapped)"
    r"(?P<turn> during your turn)?, (?P<body>.+)$",
    re.IGNORECASE,
)


_LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC = None

def _field(field: str, value: Any) -> Mapping[str, Any]:
    return {"field": field, "op": "eq", "value": value}


def tap_state_event_binding_spec(
    material_line: str, *, card_name: str | None = None,
) -> FixedPublicEventBindingSpec | None:
    match = _TRANSITION.fullmatch(material_line)
    if match is None:
        return None
    subject = match.group("subject")
    conditions: list[Mapping[str, Any]] = []
    source = bool(re.fullmatch(
        r"this (?:creature|land|artifact|enchantment|permanent)",
        subject, re.IGNORECASE,
    ) or (card_name is not None and SourceReferenceSpec(card_name).matches(subject)))
    if source:
        conditions.append(_field("card", "$source.ref"))
    elif re.fullmatch(
        r"(?:enchanted|equipped|fortified) (?:creature|land|artifact|permanent)",
        subject, re.IGNORECASE,
    ):
        conditions.append(_field("source_attachment_target_ref", "$context.card"))
    else:
        article = re.fullmatch(r"(?P<article>a|an|another) (?P<query>.+)", subject, re.IGNORECASE)
        if article is None:
            return None
        parsed = _subject_query(
            ("another target " if article.group("article").casefold() == "another" else "target ")
            + article.group("query")
        )
        if parsed is None:
            return None
        query, token = parsed
        if any((query.state_predicate, query.combat_state, query.damage_history,
                query.commander, query.numeric_characteristic, query.color_count_min,
                query.color_count_equal)):
            return None
        condition = _subject_condition(query)
        if condition is not None:
            conditions.append(condition)
        if token is not None:
            conditions.append(_field("token", token))
    if match.group("turn"):
        conditions.append(_field("active_player", "$source.controller"))
    body = match.group("body")
    if body.startswith("if it isn't being declared as an attacker, "):
        conditions.append(_field("declared_attacker", False))
        body = body[len("if it isn't being declared as an attacker, "):]
    return FixedPublicEventBindingSpec(
        event="permanent.tap" if match.group("state").casefold() == "tapped" else "permanent.untap",
        variant=("source_" if source else "") + TAP_STATE_EVENT_VARIANT,
        body=body, template_id="fixed-counter-tap-state-trigger-v1",
        mechanic="trigger-event-normalized-public-action",
        condition=conditions[0] if len(conditions) == 1 else {"all": conditions},
    )


def tap_state_event_player_effect_template(
    body: str, *, compile_effect, card_name: str,
):
    """Read current/LKI object-controller information without a target."""

    reference = r"(?:that (?:permanent|creature|land|artifact)['’]s controller|its controller)"
    if not re.search(reference, body, re.IGNORECASE):
        return None
    fixed = re.sub(reference, "target player", body, flags=re.IGNORECASE)
    template, effects, schema, mechanics = compile_effect(fixed, card_name=card_name)
    if (
        template is None or len(effects) != 1 or schema is None
        or schema.get("zones") != ["player"] or schema.get("count") != 1
    ):
        return None
    effect = deepcopy(dict(effects[0]))
    field = "target" if effect.get("op") == "damage" else "player"
    if (
        effect.get("op") not in {"life", "lose_life", "mill", "damage"}
        or effect.get(field) != "$target.0"
    ):
        return None
    effect[field] = {'kind':'occurrence_controller_information','schema_version':1}
    return (
        "tap-state-object-controller-result-v2", (effect,), None,
        tuple(dict.fromkeys((
            *(mechanic for mechanic in mechanics if mechanic != "cr-115-targets"),
            TAP_STATE_EVENT_PLAYER_MECHANIC,
        ))),
    )


def monarch_became_binding_spec(material_line, *, card_name=None):
    from ..rules.monarch_transition import (
        MONARCH_BECAME_CAPABILITY, MONARCH_BECAME_EVENT, MONARCH_BECAME_TEMPLATE,
        MONARCH_BECAME_VARIANT, MONARCH_CONTROLLER_CONDITION,
    )
    from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec

    match = re.fullmatch(
        r"Whenever you become the monarch, (?P<body>target player sacrifices a creature(?: of their choice)?\.)",
        material_line, re.I,
    )
    if match is None:
        return None
    return FixedPublicEventBindingSpec(
        event=MONARCH_BECAME_EVENT, variant=MONARCH_BECAME_VARIANT, body=match["body"],
        template_id=MONARCH_BECAME_TEMPLATE, mechanic="trigger-event-normalized-public-action",
        condition=dict(MONARCH_CONTROLLER_CONDITION), capabilities=(MONARCH_BECAME_CAPABILITY,),
    )


def tapped_entry_untap_binding(material_line, *, card_name=None):
    from ..rules.entry_permanent_results import TAPPED_ENTRY_VARIANT, tapped_entry_untap_condition

    match = re.fullmatch(r"Whenever (?:a permanent you control enters tapped|"
                         r"a permanent enters tapped and under your control), (?P<body>untap it\.)",
                         material_line, re.I)
    if match is None:
        return None
    return FixedPublicEventBindingSpec(
        event="permanent.enter", variant=TAPPED_ENTRY_VARIANT, body=match["body"],
        template_id="fixed-tapped-entry-untap-v1", mechanic="trigger-event-normalized-zone-change",
        condition=tapped_entry_untap_condition(),
    )


def untapped_opponent_entry_binding(material_line):
    from ..rules.entry_permanent_results import (
        UNTAPPED_ENTRY_TAP_TEMPLATE, UNTAPPED_ENTRY_TAP_VARIANT, untapped_opponent_entry_condition,
    )

    match = re.fullmatch(r"Whenever an artifact or creature an opponent controls enters untapped, (?P<body>.+)",
                         material_line, re.I)
    if match is None:
        return None
    return FixedPublicEventBindingSpec(
        event="permanent.enter", variant=UNTAPPED_ENTRY_TAP_VARIANT, body=match["body"],
        template_id=UNTAPPED_ENTRY_TAP_TEMPLATE, mechanic="trigger-event-normalized-zone-change",
        condition=untapped_opponent_entry_condition(),
    )



def final_saga_chapter_binding_spec(material_line: str, *, card_name: str | None):
    from ..saga_lifecycle import (
        FINAL_SAGA_CHAPTER_CONTROLLED_CONDITION, FINAL_SAGA_CHAPTER_RESOLVED_CAPABILITY,
        FINAL_SAGA_CHAPTER_RESOLVED_EVENT,
    )

    chapter = re.fullmatch(
        r"Whenever the final chapter ability of a Saga you control resolves, (?P<body>.+)",
        material_line, re.IGNORECASE,
    )
    if chapter is None:
        return None
    return FixedPublicEventBindingSpec(
        event=FINAL_SAGA_CHAPTER_RESOLVED_EVENT, variant="controlled_final_saga_chapter",
        body=chapter["body"], template_id="fixed-controlled-final-saga-chapter-trigger-v1",
        mechanic="trigger-event-normalized-public-action", condition=FINAL_SAGA_CHAPTER_CONTROLLED_CONDITION,
        capabilities=(FINAL_SAGA_CHAPTER_RESOLVED_CAPABILITY,),
    )


def _departure_token_binding(material_line: str) -> FixedPublicEventBindingSpec | None:
    """Bind one token result per matching, committed battlefield departure."""
    match = re.fullmatch(
        r"Whenever (?:this artifact or another nontoken artifact you control is put into a graveyard "
        r"from the battlefield or is put into exile from the battlefield, (?P<stone>create a tapped Powerstone token\.)"
        r"|another permanent you control leaves the battlefield during your turn, "
        r"(?P<creature>create a 1/1 white Ally creature token\.))",
        material_line, re.I,
    )
    if match is None:
        return None
    from .fixed_public_event_trigger_bindings import _all_conditions, _has, _ne, _zone_spec
    from .qualified_zone_event_bindings import QUALIFIED_ZONE_CAPABILITY, QUALIFIED_ZONE_VARIANT

    identity = "card_object_identity"
    other = (
        {"field": identity, "op": "truthy", "value": True},
        _ne(identity, "$source.logical_object_id"), _ne("card", "$source.ref"),
        _field("previous_controller", "$source.controller"),
    )
    origin = _field("from", "battlefield")
    if match["stone"]:
        # CR 603.10a and 700.7. The source can be a token or have lost its artifact type.
        subject = {"any": [
            _all_conditions(_field("card", "$source.ref"), _field(identity, "$source.logical_object_id")),
            _all_conditions(*other, _field("token", False), _has("types", "artifact")),
        ]}
        return _zone_spec(
            "permanent.leave", "source_or_controlled_nontoken_artifact_to_graveyard_or_exile", match["stone"],
            condition=_all_conditions(origin, subject, {"any": [_field("to", "graveyard"), _field("to", "exile")]}),
        )
    return _zone_spec(
        "permanent.leave", QUALIFIED_ZONE_VARIANT, match["creature"],
        condition=_all_conditions(origin, *other, _field("source_controller_is_active_player", True)),
        capabilities=(QUALIFIED_ZONE_CAPABILITY,),
    )


def public_trigger_binding_spec(material_line: str, *, card_name: str | None):
    """Keep established public grammar precedence before the tap extension."""
    global _LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC
    if _LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC is None:
        from . import (
            attacking_token_results as _attacking_token_results,
            event_card_return_templates as _event_card_return_templates,
            phase_occurrence_templates as _phase_occurrence_templates,
        )
        from .entrant_x_reflexive import fixed_public_binding_with_entrant_x as fixed_public_event_binding_spec
        from .qualified_zone_event_bindings import attached_player_creature_entry_binding_spec
        from .fixed_public_action_event_bindings import _point_combat_spec, fixed_public_action_event_binding_spec
        from .fixed_public_multi_event_bindings import opponent_attack_draw_cast_binding_spec
        from .room_bindings import eerie_binding_spec
        from .target_announcement_bindings import target_announcement_binding_spec
        from .counter_placement_event_bindings import counter_placement_event_binding_spec
        from .scheduled_player_triggers import scheduled_player_binding_spec
        from .source_damage_death_bindings import source_damage_death_binding
        from .token_creation_event_bindings import token_creation_event_binding_spec
        from .crime_bindings import crime_event_binding_spec
        from .chosen_color_event_bindings import chosen_color_event_binding_spec
        from .chosen_type_event_bindings import chosen_type_event_binding_spec
        from .explore_event_bindings import explore_event_binding_spec
        from .mutate_event_bindings import mutate_event_binding_spec
        from .unblocked_attacker_bindings import unblocked_attacker_binding_spec
        from .occurrence_object_results import entry_aura_reattachment_binding
        from ..native_rules import native
        _LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC = (fixed_public_event_binding_spec, attached_player_creature_entry_binding_spec, _point_combat_spec, fixed_public_action_event_binding_spec, opponent_attack_draw_cast_binding_spec, eerie_binding_spec, target_announcement_binding_spec, _phase_occurrence_templates, _event_card_return_templates, counter_placement_event_binding_spec, scheduled_player_binding_spec, source_damage_death_binding, token_creation_event_binding_spec, crime_event_binding_spec, chosen_color_event_binding_spec, chosen_type_event_binding_spec, explore_event_binding_spec, mutate_event_binding_spec, unblocked_attacker_binding_spec, _attacking_token_results, entry_aura_reattachment_binding, native)
    (fixed_public_event_binding_spec, attached_player_creature_entry_binding_spec, _point_combat_spec, fixed_public_action_event_binding_spec, opponent_attack_draw_cast_binding_spec, eerie_binding_spec, target_announcement_binding_spec, _phase_occurrence_templates, _event_card_return_templates, counter_placement_event_binding_spec, scheduled_player_binding_spec, source_damage_death_binding, token_creation_event_binding_spec, crime_event_binding_spec, chosen_color_event_binding_spec, chosen_type_event_binding_spec, explore_event_binding_spec, mutate_event_binding_spec, unblocked_attacker_binding_spec, _attacking_token_results, entry_aura_reattachment_binding, native) = _LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC
    from .fixed_public_multi_event_bindings import fixed_public_multi_event_binding_spec
    phase_occurrence_binding_spec = _phase_occurrence_templates.phase_occurrence_binding_spec
    self_death_return_binding = _event_card_return_templates.self_death_return_binding
    source_departure_hand_return_binding = _event_card_return_templates.source_departure_hand_return_binding
    source_departure_library_binding = _event_card_return_templates.source_departure_library_binding
    source_death_land_exile_binding = _event_card_return_templates.source_death_land_exile_binding
    entry_creature_pump_binding = _event_card_return_templates.entry_creature_pump_binding
    attacking_entry_copy_binding = _attacking_token_results.attacking_entry_copy_binding

    if mixed := opponent_attack_draw_cast_binding_spec(material_line):
        return mixed
    if entry := attacking_entry_copy_binding(material_line, card_name=card_name):
        return entry
    if points := _point_combat_spec(material_line):
        return points
    if departure := _departure_token_binding(material_line):
        return departure

    if aura_reattachment := entry_aura_reattachment_binding(material_line):
        return aura_reattachment

    if native.native_controlled_permanent_graveyard_energy_text(" ".join(material_line.split())):
        return FixedPublicEventBindingSpec(
            event="permanent.graveyard", variant="controlled_permanent_graveyard_energy", body="You get {E}.",
            template_id="controlled-permanent-graveyard-energy-v1", mechanic="trigger-event-normalized-zone-change",
            condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        )
    if tapped_entry := tapped_entry_untap_binding(material_line, card_name=card_name):
        return tapped_entry
    if untapped_entry := untapped_opponent_entry_binding(material_line):
        return untapped_entry
    for parser in (final_saga_chapter_binding_spec, monarch_became_binding_spec, source_death_land_exile_binding, source_departure_hand_return_binding, source_departure_library_binding, unblocked_attacker_binding_spec, attached_player_creature_entry_binding_spec,entry_creature_pump_binding,fixed_public_event_binding_spec, fixed_public_action_event_binding_spec,
                   tap_state_event_binding_spec, counter_placement_event_binding_spec, eerie_binding_spec, fixed_public_multi_event_binding_spec, phase_occurrence_binding_spec, target_announcement_binding_spec, self_death_return_binding, scheduled_player_binding_spec, source_damage_death_binding,token_creation_event_binding_spec,crime_event_binding_spec,chosen_color_event_binding_spec,chosen_type_event_binding_spec,explore_event_binding_spec,mutate_event_binding_spec):
        value = parser(material_line, card_name=card_name)
        if value is not None:
            return value
    return None


def tap_state_bound_result(binding, body: str, *, effect_template, card_name: str):
    from ..rules.tap_state_capability_shapes import SOURCE_ATTACK_CONDITION
    from ..rules.entry_permanent_results import (
        UNTAPPED_ENTRY_TAP_TEMPLATE, UNTAPPED_ENTRY_TAP_VARIANT, untapped_entry_tap_choice,
    )
    from .tap_state_templates import SourceTapStateEffectTemplate, TapStateAction

    if binding.variant == UNTAPPED_ENTRY_TAP_VARIANT and body == binding.body:
        from .token_templates import fixed_token_creation_effect_template

        match = re.fullmatch(r"They may tap that permanent\. If they don['’]t, "
                             r"(?P<token>you create a 1/1 white Vampire creature token with lifelink\.)",
                             body, re.I)
        token = fixed_token_creation_effect_template(match["token"]) if match is not None else None
        if token is not None:
            return (UNTAPPED_ENTRY_TAP_TEMPLATE, (untapped_entry_tap_choice(token.effect),), None,
                    token.mechanics), True
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        == ("creature.attacks", "source_attacks", "battlefield")
        and binding.event_condition == SOURCE_ATTACK_CONDITION
        and body == binding.body
        and _SOURCE_ATTACK_NEXT_UNTAP.fullmatch(body)
    ):
        return SourceTapStateEffectTemplate(TapStateAction.PROHIBIT_NEXT_UNTAP, "creature").compiled(), False
    if binding.variant not in TAP_STATE_EVENT_VARIANTS:
        return None
    if binding.variant == "source_" + TAP_STATE_EVENT_VARIANT:
        from ..rules.well_rested_untap import compile_result as granted_untap_result

        if granted_result := granted_untap_result(binding, body):
            return granted_result, False
        from .source_self_effect_templates import source_untap_counter_result

        if sequence := source_untap_counter_result(body, card_name, effect_template):
            return sequence, False
    from .per_player_query_life import source_tap_opponent_poison_threshold_life_result

    qualified = source_tap_opponent_poison_threshold_life_result(binding, body)
    if qualified is not None:
        return qualified, False
    value = tap_state_event_player_effect_template(
        body, compile_effect=effect_template, card_name=card_name,
    )
    return (value, True) if value is not None else None
